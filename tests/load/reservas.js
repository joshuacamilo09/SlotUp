// Teste de carga do SlotUp (K6), contra o cluster: https://localhost:8443
//
// Dois cenários ao mesmo tempo:
//   * mesmo_horario: 20 utilizadores virtuais reservam o MESMO horário no mesmo instante.
//     A regra anti-duplicidade (a constraint reservations_no_overlap, com a fila por
//     recurso) tem de deixar passar EXATAMENTE uma: um 201 e dezanove 409.
//   * navegacao: até 30 utilizadores a ver recursos e disponibilidade durante 1 min,
//     para medir a latência e os erros (e vê-los no Grafana).
//
// Correr (na raiz do repositório):
//   set -a; source infra/docker/.env; set +a
//   k6 run tests/load/reservas.js
import http from "k6/http";
import crypto from "k6/crypto";
import { check, sleep } from "k6";
import { Counter } from "k6/metrics";

const BASE = __ENV.BASE_URL || "https://localhost:8443";
const RECURSO = "Sala de Reunião B";

// Duração da navegação a plena carga. Nos testes de falha: DURACAO=5m k6 run ...
const DURACAO = __ENV.DURACAO || "30s";

// 409 é uma resposta CERTA neste teste (horário ocupado): não conta como falha
http.setResponseCallback(http.expectedStatuses(200, 201, 409));

// Contadores da corrida ao mesmo horário
const criadas = new Counter("reservas_criadas");          // 201
const recusadas = new Counter("reservas_recusadas");      // 409
const inesperadas = new Counter("respostas_inesperadas"); // qualquer outra (ex.: 503)

export const options = {
  scenarios: {
    mesmo_horario: {
      executor: "per-vu-iterations", // cada utilizador virtual faz 1 tentativa...
      vus: 20,
      iterations: 1,                 // ...e os 20 começam juntos
      exec: "corrida",
    },
    navegacao: {
      executor: "ramping-vus",
      startTime: "5s",               // depois da corrida
      stages: [
        { duration: "20s", target: 30 },
        { duration: DURACAO, target: 30 },
        { duration: "10s", target: 0 },
      ],
      exec: "navegar",
    },
  },
  thresholds: {
    reservas_criadas: ["count==1"],     // anti-duplicidade: uma, e só uma
    respostas_inesperadas: ["count==0"], // nenhum 503 nem 500
    "http_req_failed{scenario:navegacao}": ["rate<0.01"],
    "http_req_duration{scenario:navegacao}": ["p(95)<500"], // 95% abaixo de 0,5 s
  },
};

// ---------------------------------------------------------------- TOTP (como o Authenticator)
function base32(texto) {
  const alfabeto = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const c of texto.replace(/=+$/, "").toUpperCase()) {
    bits += alfabeto.indexOf(c).toString(2).padStart(5, "0");
  }
  const bytes = new Uint8Array(Math.floor(bits.length / 8));
  for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(bits.slice(i * 8, i * 8 + 8), 2);
  return bytes.buffer;
}

function totp(segredo) {
  // Contador = blocos de 30 s desde 1970, em 8 bytes (RFC 6238)
  let contador = Math.floor(Date.now() / 1000 / 30);
  const msg = new Uint8Array(8);
  for (let i = 7; i >= 0; i--) { msg[i] = contador & 0xff; contador = Math.floor(contador / 256); }
  const hex = crypto.hmac("sha1", base32(segredo), msg.buffer, "hex");
  const b = [];
  for (let i = 0; i < hex.length; i += 2) b.push(parseInt(hex.substr(i, 2), 16));
  const o = b[19] & 0x0f; // "truncagem dinâmica"
  const n = (((b[o] & 0x7f) << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) % 1000000;
  return String(n).padStart(6, "0");
}

// ---------------------------------------------------------------- preparação
const json = { headers: { "Content-Type": "application/json" } };
const comToken = (token) => ({ headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` } });

function arredondarA15(data) {
  const ms = 15 * 60 * 1000;
  return new Date(Math.ceil(data.getTime() / ms) * ms);
}

export function setup() {
  // 1) Login da Ana, com o 2FA (uma vez só: o mesmo código não pode ser usado duas vezes)
  const passo1 = http.post(`${BASE}/api/auth/login`,
    JSON.stringify({ email: "ana@slotup.pt", password: __ENV.SEED_USER_PASSWORD }), json);
  if (passo1.status !== 200) throw new Error(`Login falhou: ${passo1.status} ${passo1.body}`);
  const passo2 = http.post(`${BASE}/api/auth/2fa/verify`,
    JSON.stringify({ code: totp(__ENV.SEED_TOTP_SECRET) }), comToken(passo1.json("pre_auth_token")));
  if (passo2.status !== 200) throw new Error(`2FA falhou: ${passo2.status} ${passo2.body}`);
  const token = passo2.json("access_token");

  // 2) O recurso da corrida
  const recursos = http.get(`${BASE}/api/reservas/recursos?limit=200`, comToken(token)).json();
  const recurso = recursos.find((r) => r.name === RECURSO);
  if (!recurso) throw new Error(`Recurso "${RECURSO}" não encontrado: rode os seeds`);

  // 3) Um horário livre de 1 h, nos próximos dias
  for (let d = 1; d <= 7; d++) {
    const dia = new Date(Date.now() + d * 86400000).toISOString().slice(0, 10);
    const disp = http.get(`${BASE}/api/reservas/recursos/${recurso.id}/disponibilidade?day=${dia}`, comToken(token)).json();
    for (const livre of disp.free || []) {
      const inicio = arredondarA15(new Date(livre.start_at || livre.start));
      const fim = new Date(inicio.getTime() + 60 * 60 * 1000);
      if (fim <= new Date(livre.end_at || livre.end)) {
        console.log(`Corrida: ${RECURSO}, ${inicio.toISOString()} a ${fim.toISOString()}`);
        return { token, recursoId: recurso.id, inicio: inicio.toISOString(), fim: fim.toISOString() };
      }
    }
  }
  throw new Error("Sem horário livre de 1 h nos próximos 7 dias");
}

// ---------------------------------------------------------------- cenários
export function corrida(dados) {
  const r = http.post(`${BASE}/api/reservas/reservas`,
    JSON.stringify({ resource_id: dados.recursoId, start_at: dados.inicio, end_at: dados.fim }),
    comToken(dados.token));
  if (r.status === 201) criadas.add(1);
  else if (r.status === 409) recusadas.add(1);
  else { inesperadas.add(1); console.error(`Resposta inesperada: ${r.status} ${r.body}`); }
}

export function navegar(dados) {
  const r1 = http.get(`${BASE}/api/reservas/recursos?limit=50`, comToken(dados.token));
  check(r1, { "lista de recursos: 200": (r) => r.status === 200 });
  const dia = dados.inicio.slice(0, 10);
  const r2 = http.get(`${BASE}/api/reservas/recursos/${dados.recursoId}/disponibilidade?day=${dia}`, comToken(dados.token));
  check(r2, { "disponibilidade: 200": (r) => r.status === 200 });
  sleep(1);
}

// ---------------------------------------------------------------- limpeza
export function teardown(dados) {
  // Cancela a reserva ganha na corrida, para o teste poder ser repetido
  const minhas = http.get(`${BASE}/api/reservas/reservas/minhas?limit=200`, comToken(dados.token)).json();
  for (const r of minhas || []) {
    if (r.resource_id === dados.recursoId && r.status === "CONFIRMED" &&
        new Date(r.start_at).getTime() === new Date(dados.inicio).getTime()) {
      http.post(`${BASE}/api/reservas/reservas/${r.id}/cancelar`, null, comToken(dados.token));
    }
  }
}