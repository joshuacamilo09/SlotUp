# SlotUp

Plataforma de reservas para um complexo empresarial (coworking, estacionamento e desporto), com autenticação de dois fatores, fila de espera e alocação por CSP. Três microserviços em Python (FastAPI), PostgreSQL, Docker e Kubernetes.

## O que mudou na branch `dev-sprint9`

A Sprint 9 juntou a observabilidade (logs, auditoria, métricas e painéis), os testes de carga e de falha e o backup. Inclui também as tarefas da `dev-sprint8.1`.

### Como atualizar

1. **No `infra/docker/.env`**, acrescente a senha do Grafana (só letras e números), como no `.env.example`:
   ```
   GRAFANA_ADMIN_PASSWORD=umasenhasua
   ```
2. **Bancos de teste** (uma vez, se o seu banco do Compose já existia), em `infra/docker`:
   ```bash
   docker compose exec db psql -U postgres -c "CREATE DATABASE auth_test OWNER auth_user" -c "CREATE DATABASE booking_test OWNER booking_user" -c "REVOKE CONNECT ON DATABASE auth_test FROM PUBLIC" -c "REVOKE CONNECT ON DATABASE booking_test FROM PUBLIC"
   ```
3. **Dependências novas** nos `.venv` do auth, do booking e do scheduling: `pip install -r requirements.txt` (entrou o `prometheus-client`).
4. **Compose:** `docker compose up -d --build` (o `auth-migrate` aplica a migração `0004`).
5. **kind:** `bash infra/k8s/deploy.sh`. As imagens usam a etiqueta `dev-sprint9`.

### 1. Registo de auditoria (o "quem fez o quê")

Pedido do professor de Segurança: saber, por exemplo, quem trocou a senha, quando e de onde.

- **Tabela `security_events`** no `auth_db` (migração `0004` do auth): uma linha por evento, com a data, o tipo, o usuário, quem fez (o `actor_id`, quando é um admin), o IP, o navegador e o código do pedido.
- **Eventos registados:** `REGISTER`, `LOGIN_OK`, `LOGIN_FAILED` (com o motivo: senha, código 2FA ou email desconhecido), `ACCOUNT_LOCKED`, `LOGIN_REJECTED_LOCKED`, `TWO_FA_ENABLED`, `TWO_FA_RESET`, `PASSWORD_CHANGED`, `PASSWORD_CHANGE_FAILED`, `PASSWORD_RESET_REQUESTED`, `PASSWORD_RESET_USED`, `PASSWORD_RESET_INVALID` e `ROLE_CHANGED`.
- **Na mesma transação da ação:** se a troca de senha for gravada, o evento também é. Se for desfeita, o evento vai junto.
- **Só de acrescentar:** um *trigger* no banco recusa `UPDATE`, `DELETE` e `TRUNCATE`. Nem um bug nem alguém com acesso à aplicação consegue apagar o rasto.
- **Nunca guarda** senhas, tokens nem códigos do 2FA.
- **Consulta (só ADMIN):** `GET /api/auth/auditoria`, com os filtros `email`, `event`, `request_id` (basta o início do código), `desde`, `ate`, `limit` e `offset`. O total vem no cabeçalho `X-Total-Count`.
- Código: `app/audit.py` e `app/routers/auditoria.py`. Testes: `tests/test_audit.py`.
- No Compose, o IP aparece sempre como `172.19.0.1` (a rede do Docker Desktop no Mac). Com usuários reais, aparece o IP de cada um.

### 2. Código por pedido (`X-Request-ID`)

Para o suporte encontrar um problema sem estar com o cliente: o cliente dá o código que aparece no erro, e encontra-se tudo o que aconteceu.

- O **Nginx** cria um código único para cada pedido e envia-o ao auth e ao booking. O booking passa-o ao scheduling. Um código enviado pelo navegador é substituído.
- O código aparece em **todas as linhas de log** do pedido (`req=...`), no cabeçalho `X-Request-ID` da resposta, no corpo dos erros e na auditoria.
- **Erros inesperados (`500`):** o erro completo vai para o log, com o código, e o usuário recebe só o código.
- **No site**, os erros do servidor mostram os 8 primeiros caracteres: *"Serviço temporariamente indisponível. (código: 66bbbdad)"*.
- Código: `app/request_id.py`, igual nos 3 serviços, e `frontend/js/api.js`.

### 3. Monitorização (Prometheus e Grafana)

- **`/metrics`** nos 3 serviços: pedidos por rota e código de resposta (`http_requests_total`), duração (`http_request_duration_seconds`) e, no auth, os eventos de segurança (`slotup_eventos_seguranca_total`). Pela entrada pública dá `404`: só o Prometheus, dentro do cluster, lhe chega.
- **Prometheus** (`infra/k8s/monitorizacao.yaml`, namespace `monitoring`): recolhe a cada 15 s os pods com a anotação `prometheus.io/scrape` (6 alvos) e o PostgreSQL (2 alvos, pelo CloudNativePG). Só tem permissão para ler a lista de pods do namespace `slotup`.
- **Grafana**: nasce já com o Prometheus e o Loki como fontes de dados e com o painel **SlotUp** (réplicas a responder, instâncias do banco, erros, logins falhados, pedidos por serviço e **por servidor**, latência, % de erros, atraso da réplica e eventos de segurança).
- O Prometheus, o Grafana e o Loki ficam no **nó de controlo**, que nunca cai nos testes: a monitorização continua de pé e mostra a falha.
- O Prometheus guarda as métricas num `emptyDir`: o histórico perde-se quando o cluster desliga.
- **Versões:** o `opentelemetry-api` ficou fixo em `1.45.1` (a `1.46.0` não arranca com o `fastapi 0.143.3`), e saiu o `prometheus-fastapi-instrumentator` (incompatível com o `fastapi 0.143`). As métricas são feitas direto com o `prometheus-client`.

### 4. Logs centralizados (Loki)

- O **Alloy** lê os logs de todos os pods do namespace `slotup` (pela API do Kubernetes) e envia-os ao **Loki** (`infra/k8s/logs.yaml`).
- O Loki guarda-os **3 dias**, num disco persistente: os logs sobrevivem ao reinício dos pods e do cluster.
- Cada linha tem as etiquetas `servico`, `pod`, `no` (o servidor) e `nivel`. As linhas das verificações de saúde e do `/metrics` são descartadas.
- **Consulta:** Grafana → Explore → Loki. Exemplos:

| O que mostra | Consulta |
|---|---|
| Tudo de um pedido, do Nginx ao CSP | `{namespace="slotup"} \|= "req=66bbbdad"` |
| Os logs do auth | `{servico="auth"}` |
| Só os erros | `{namespace="slotup", nivel="ERROR"}` |
| Os 503 do Nginx (início e fim de uma falha) | `{servico="frontend"} \|= "\" 503 "` |

### 5. Acesso às ferramentas (túneis)

Com o cluster ligado, cada comando numa aba à parte, deixada aberta:

| Ferramenta | Comando | Endereço |
|---|---|---|
| Grafana (painel e logs) | `kubectl -n monitoring port-forward svc/grafana 3000:3000` | http://localhost:3000 (`admin` e a `GRAFANA_ADMIN_PASSWORD`) |
| Prometheus | `kubectl -n monitoring port-forward svc/prometheus 9090:9090` | http://localhost:9090/targets |
| Mailpit | `kubectl -n slotup port-forward svc/mailpit 8026:8025` | http://localhost:8026 |
| Banco (DataGrip) | ver abaixo | `localhost:5437`, com `auth_user`/`auth_db` ou `booking_user`/`booking_db` |

O túnel do banco cai quando uma ligação é recusada, por isso este se reabre sozinho:

```bash
while true
do
  kubectl -n slotup port-forward svc/slotup-db-rw 5437:5432
  echo "Túnel caiu, a reabrir..."
  sleep 1
done
```

No cluster, o administrador `postgres` não tem acesso, e cada usuário só entra no seu banco. No Compose, o banco está em `localhost:5436`, com o `postgres` e o `POSTGRES_PASSWORD` do `.env`.

### 6. Teste de carga (K6)

`tests/load/reservas.js`, contra o cluster, com dois cenários:

- **`mesmo_horario`:** 20 usuários reservam o mesmo horário no mesmo instante. Tem de passar **exatamente um**.
- **`navegacao`:** até 30 usuários a ver recursos e disponibilidade.

```bash
brew install k6                               # uma vez
set -a; source infra/docker/.env; set +a      # a senha da Ana e o segredo TOTP do seed
k6 run tests/load/reservas.js                 # DURACAO=4m k6 run ... para os testes de falha
```

O script faz o login com 2FA sozinho e, no fim, cancela a reserva criada. **Resultado:** 1 reserva criada, 19 recusadas com `409`, 0 respostas inesperadas, e 95% dos pedidos abaixo de 39 ms, sem erros em 2670 pedidos.

### 7. Testes de falha no cluster

Cada teste com o K6 a correr (`DURACAO=4m`) numa aba, e a falha noutra. Provas: o resumo do K6, o painel do Grafana e os `503` no Loki.

| # | Falha | Comando | Esperado |
|---|---|---|---|
| 1 | Um pod do booking | `kubectl -n slotup delete pod <pod>` | o outro responde, e o Kubernetes cria um novo em segundos |
| 2 | Só o auth | `kubectl -n slotup scale deployment/auth --replicas=0` | a navegação continua (o booking valida o token sozinho); só o login falha |
| 3 | Só o booking | `kubectl -n slotup scale deployment/booking --replicas=0` | o login continua; as reservas dão `503` |
| 4 | O scheduling | `kubectl -n slotup scale deployment/scheduling --replicas=0` | as reservas continuam; o "Planear o meu dia" mostra a mensagem do plano B |
| 5 | O primário do banco | `kubectl -n slotup delete pod slotup-db-<N>` | a réplica é promovida em poucos segundos |
| 6 | O Servidor 1 | `bash infra/k8s/kind.sh falha 1` | sem interrupção, ou cerca de 1 min se o primário do banco estava nele |

Depois de cada teste, voltar com `--replicas=2` ou `kind.sh recuperar 1`, e confirmar com `kind.sh pods`.

### 8. Backup do PostgreSQL

A réplica não é um backup: ela copia tudo do primário, incluindo os erros (um `DELETE` por engano chega à réplica em menos de um segundo).

- **CronJob `backup-postgres`** (`infra/k8s/backup.yaml`): todos os dias às 3h (Lisboa), um `pg_dump` do `auth_db` e do `booking_db`, cada um com o seu usuário.
- Os arquivos ficam num disco no **nó de controlo**, fora dos servidores do banco, durante **7 dias**.
- **Backup agora, à mão:**
  ```bash
  kubectl -n slotup create job --from=cronjob/backup-postgres backup-manual-1
  kubectl -n slotup logs job/backup-manual-1
  ```
- **Restauro testado** no PostgreSQL do Compose (`pg_restore` num banco novo): os números de recursos e reservas batem com o cluster.

### 9. Também nesta branch (`dev-sprint8.1`)

- **Limites de duração dos recursos** nas telas: o admin vê o mínimo, o máximo e o intervalo entre reservas; o usuário vê *"Este recurso aceita reservas de X a Y"*, e os seletores de início e fim só deixam escolher durações válidas.
- **Fila por recurso contra os deadlocks:** com vários pedidos para o mesmo horário ao mesmo tempo, cada um pede um *advisory lock* do recurso antes do `INSERT`. O segundo só insere depois do commit do primeiro, e recebe logo o `409`. Antes, os pedidos bloqueavam-se uns aos outros, e alguns recebiam `503` ao fim de vários segundos. A nova tentativa (até 3 vezes) fica como rede de segurança.
- **Banco de testes separado:** o `pytest` usa o `auth_test` e o `booking_test`, migrados sozinhos no início dos testes. Os testes já não interferem com o `booking-worker`, e o SMTP fica sempre o do Mailpit, mesmo com o Gmail no `.env`.
- **`deploy.sh`:** tenta de novo (até 10 vezes) quando o webhook do CloudNativePG ainda está a arrancar, e põe o operador do PostgreSQL no nó de controlo, para ele não cair junto com o primário.
- **Configuração:** uma variável vazia no `.env` (ex.: `SMTP_PORT=`) conta como não definida (`env_ignore_empty`).

### Testes desta branch

- `pytest` do auth-service: **86 OK** (cobertura de 86%).
- `pytest` do booking-service: **227 OK**, 3 ignorados (cobertura de 92%).
- `pytest` do scheduling-service: **85 OK** (cobertura de 95%).
- K6: anti-duplicidade sob carga e latência (ver o ponto 6).
- No kind: os 8 alvos do Prometheus `UP`, o painel do Grafana, a pesquisa por código no Loki, o backup e o restauro, e os testes de falha 1 a 4.

## O que mudou na branch `dev-sprint8`

Três tarefas da Sprint 8 (backend): o scheduling e o worker no cluster, e emails a sério.

### 1. Scheduling no cluster

- **Já estava no kind desde a Sprint 6** (`infra/k8s/scheduling.yaml`): 2 réplicas, uma em cada nó, probes em `/health/live` e `/health/ready`, sem NodePort e sem rota no Nginx do frontend. O browser não lhe chega: `https://localhost:8443/api/scheduling/...` dá 404, e só o booking o chama.
- Com o núcleo do CSP já na branch, a imagem `slotup-scheduling` passa a levar o planeador.
- **Novo:** o Service `scheduling` passou a headless (`clusterIP: None`), como o do auth e o do booking. O nome devolve o IP de cada réplica, e o cliente do booking (httpx) tenta-os por ordem, com 0,5 s para cada um aceitar a ligação. Se um servidor cair, o "Planear o dia" continua a funcionar pela réplica do outro, em vez de falhar metade das vezes durante cerca de 1 min.
- O `deploy.sh` apaga o Service antigo, com IP, antes de criar o novo, porque o Kubernetes não deixa mudar o `clusterIP` de um Service.

### 2. Worker no cluster

- **Já estava no kind desde a Sprint 6**: Deployment `booking-worker` com 2 réplicas, uma em cada nó. Não há emails repetidos, porque cada worker reserva as linhas que trata (`FOR UPDATE SKIP LOCKED`).
- **Novo:** todas as variáveis do servidor de email do worker estão agora no Secret `smtp-secrets`: `SMTP_HOST`, `SMTP_PORT`, `SMTP_STARTTLS`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` e `MAIL_SKIP_DOMAINS`. Antes só o login estava no Secret, e o resto no ConfigMap.
- Vêm todas do `infra/docker/.env`, no Compose e no kind (`create-secrets.sh`). Vazio no `.env` = Mailpit, como até agora. Para trocar de servidor de email, muda-se só o `.env`.

### 3. Servidor SMTP na nuvem

**Decisão:** em desenvolvimento e nos testes continua o **Mailpit**. Para a demo, o **Gmail**, com uma conta só do projeto e uma palavra-passe de aplicação.

- Gmail: grátis, até 500 emails por dia, envia para qualquer endereço e não precisa de domínio.
- Brevo: pede um domínio verificado e que o suporte ative o SMTP, e não temos domínio.
- Mailpit na demo: não manda emails a sério, só os mostra numa página.

**Configurar o Gmail** (uma vez):

1. Criar uma conta Gmail só para o projeto (ex.: `slotup.projeto@gmail.com`). Não usar uma conta pessoal.
2. Na conta Google: Segurança → ativar a **Verificação em 2 passos** (sem isto, não há palavras-passe de aplicação).
3. Em https://myaccount.google.com/apppasswords, criar uma palavra-passe de aplicação chamada "SlotUp". O Google mostra 16 letras, só uma vez.
4. No `infra/docker/.env`, com as 16 letras sem espaços:
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_STARTTLS=true
   SMTP_USER=slotup.projeto@gmail.com
   SMTP_PASSWORD=as16letrassemespacos
   MAIL_FROM=SlotUp <slotup.projeto@gmail.com>
   MAIL_SKIP_DOMAINS=slotup.pt
   ```
5. Aplicar:
   - **Compose:** `cd infra/docker && docker compose up -d booking-worker`
   - **kind:** `bash infra/k8s/create-secrets.sh && kubectl -n slotup rollout restart deployment/booking-worker`

Para voltar ao Mailpit, é só esvaziar essas linhas e aplicar de novo.

**Cuidados:**

- `MAIL_FROM` tem de ser o próprio endereço da conta Gmail; o Gmail troca qualquer outro remetente por esse.
- `MAIL_SKIP_DOMAINS=slotup.pt`: as contas de exemplo (`ana@slotup.pt`, `admin@slotup.pt`) não são nossas, e o domínio pode ser de outra pessoa. Os emails para esse domínio não saem e ficam `FAILED`, com o motivo em `last_error`. **Na demo, usem contas registadas com os vossos emails.**
- A ligação ao Gmail é cifrada e o certificado do Gmail é confirmado (`starttls` com contexto). Antes, o `starttls()` aceitava qualquer certificado.
- A palavra-passe de aplicação fica só no `.env` e no Secret, e nunca vai para o Git. Se mudarem a palavra-passe da conta Google, o Google apaga as palavras-passe de aplicação, e é preciso criar outra.
- Testes: `tests/test_smtp.py`.


## O que mudou na branch `dev-sprint7`

Quatro tarefas da Sprint 7, todas no auth-service: segurança do login e das contas.

### 1. AES-GCM no segredo do 2FA

- **Já existia desde a Sprint 1** (`app/security.py`): o segredo TOTP é guardado no `auth_db` cifrado com AES-256-GCM. A chave vem de um Secret (`/run/secrets/totp_encryption_key` no Docker, Secret `totp-encryption-key` no Kubernetes) e nunca do banco. Cada cifragem usa um nonce aleatório de 12 bytes, e o id do utilizador entra como dados associados: o segredo de um utilizador não serve na linha de outro.
- **Novo:** o auth não arranca se a chave faltar ou não tiver 32 bytes. Antes só dava erro 500 no primeiro login com 2FA.
- **Novos testes** (`tests/test_totp_crypto.py`): nonce diferente em cada cifragem, chave errada recusada, um byte alterado no banco detetado, segredo copiado para outro utilizador recusado.

### 2. Limite de tentativas

- **5 erros bloqueiam a conta durante 15 min** (antes eram 10). Contam juntos os erros de palavra-passe e os de código 2FA.
- O contador fica no banco (`users.failed_login_attempts`) e sobe no próprio PostgreSQL, por isso vale para as 2 réplicas ao mesmo tempo.
- Durante o bloqueio, até a palavra-passe certa dá `429 "Conta bloqueada por demasiadas tentativas falhadas. Tente daqui a N min."`.
- Configuração: `MAX_FAILED_ATTEMPTS=5` e `LOCK_MINUTES=15` (`config/auth.env` e ConfigMap `auth-config`). Testes: `tests/test_lockout.py`.

### 3. Validade do token e troca de palavra-passe

- O token de acesso vale **30 min** (`ACCESS_TOKEN_MINUTES`, dentro dos 30 a 60 pedidos).
- **Novo endpoint** `POST /api/auth/password/change`, com `{"current_password": "...", "new_password": "..."}` e o token de acesso. Pede a palavra-passe atual (errar conta para o limite de tentativas) e devolve um token novo, para a sessão atual continuar.
- **Terminar as outras sessões:** cada utilizador tem uma `session_version` (migração `0003`), que vai dentro de cada token. A troca de palavra-passe, a redefinição pelo admin e o reset do 2FA sobem a versão, e o auth passa a recusar os tokens antigos: `401 "Sessão terminada. Entre outra vez."`.
- **Limite:** o booking só valida a assinatura do token e não sabe da versão. Num outro dispositivo, a sessão termina no auth logo, mas as reservas continuam a funcionar até o token expirar (no máximo 30 min).
- **Frase do mockup:** em vez de "as outras sessões são terminadas", usar "As sessões noutros dispositivos vão ser terminadas (pode levar até 30 minutos)."
- Testes: `tests/test_password_change.py`.

### 4. Reset de 2FA pelo admin

- **Já existia desde a Sprint 1**: `POST /api/auth/users/{id}/2fa/reset` (só ADMIN). Apaga o segredo antigo, e no próximo login o utilizador lê um QR code novo.
- **Novo:**
  - termina as sessões abertas, para o caso de o telemóvel ter sido roubado com o SlotUp aberto;
  - um admin já não repõe o próprio 2FA, tem de ser outro admin (como na troca de papel).
- Testes: `tests/test_reset_2fa.py`.

### Para o frontend

- Página "Alterar palavra-passe": `POST /api/auth/password/change`. Guardar o `access_token` que vem na resposta.
- Página de admin: `GET /api/auth/users` lista os utilizadores, e `POST /api/auth/users/{id}/2fa/reset` é o botão "Repor 2FA".
- Os `401` com `"Sessão terminada. Entre outra vez."` já levam ao login, porque o `api.js` termina a sessão em qualquer `401`.


## O que mudou na branch `dev-sprint6`

Seis tarefas da Sprint 6 (backend): o SlotUp inteiro a correr no cluster kind, com HTTPS e com cada serviço nos 2 servidores. Tudo está em `infra/k8s/`.

### 1. Manifests do sistema atual

- Um ficheiro por serviço, cada um com o seu **Deployment** (os pods) e o seu **Service** (o nome na rede do cluster):
  - `auth.yaml`: 2 réplicas do auth.
  - `booking.yaml`: 2 réplicas do booking e 2 do `booking-worker`.
  - `scheduling.yaml`: 2 réplicas do scheduling.
  - `frontend.yaml`: 2 réplicas do Nginx com o site (nova imagem `ghcr.io/joshuacamilo09/slotup-frontend`, de `frontend/Dockerfile`).
  - `mailpit.yaml`: o servidor de email falso.
- **ConfigMaps** (`configmaps.yaml` e o `frontend-nginx` no `frontend.yaml`) e **Secrets** (`create-secrets.sh`, a partir do mesmo `.env` e da mesma pasta `secrets/` do Docker). Nenhuma senha fica num YAML.
- **A mesma chave do JWT em todas as réplicas**: as do auth e do booking montam o mesmo Secret `jwt-public-key` (e o auth o `jwt-private-key`), na mesma pasta `/run/secrets` do Docker. Um token criado numa réplica vale em todas.
- O Service do auth e o do booking são **headless**: o nome devolve o IP de cada réplica pronta. Assim o Nginx do frontend faz o mesmo failover do Docker Compose: se uma réplica não responder, repete o pedido na outra.
- As imagens vêm do ghcr.io com a etiqueta `dev-sprint6`. Ao juntar na `main`, troca-se `dev-sprint6` por `main` nos YAML.

### 2. PostgreSQL com réplica (CloudNativePG)

- `postgres.yaml`: um cluster PostgreSQL 17 com **primário e réplica**, gerido pelo operador **CloudNativePG** (o `deploy.sh` instala-o).
- **Replicação síncrona**: um COMMIT só termina quando a réplica também tem os dados. Se a réplica cair, o primário continua sozinho (`dataDurability: preferred`) em vez de ficar parado.
- **Failover**: se o primário cair, o operador promove a réplica. Os serviços usam sempre `slotup-db-rw`, que passa a apontar para o novo primário, e voltam a ligar-se sozinhos.
- Os bancos `auth_db` e `booking_db`, cada um com o seu utilizador, como no Compose. Cada utilizador só entra no seu banco (`pg_hba`).
- O primário e a réplica ficam sempre em servidores diferentes.

### 3. Migrações e probes no cluster

- `migrations.yaml`: um **Job** para cada serviço (`auth-migrate` e `booking-migrate`) corre o `alembic upgrade head` **uma vez**, antes dos serviços. O `deploy.sh` espera que acabe.
- O `alembic/env.py` do auth e do booking passa a aceitar as mesmas variáveis do serviço (`DB_HOST`, `DB_PASSWORD`...), além da URL inteira que o Compose usa.
- **Probes** em todos os serviços:
  - `startup` e `liveness` em `/health/live`: se o processo encravar, o Kubernetes reinicia o pod.
  - `readiness` em `/health/ready`: se o banco não responder, o pod sai do Service e deixa de receber pedidos, mas não é reiniciado.
  - O Nginx do frontend responde em `/health`.

### 4. Entrada única, frontend e HTTPS

- O Nginx do frontend é a **única porta de entrada**: serve o site e encaminha `/api/auth` para o auth e `/api/reservas` para o booking.
- **HTTPS em https://localhost:8443**. O `http://localhost:8081` redireciona para o HTTPS.
- O certificado é gerado pelo `gen-cert.sh`. Com o **mkcert** instalado (`brew install mkcert`), o navegador confia nele e mostra o cadeado. Sem o mkcert, é autoassinado e o navegador avisa.
- Em vez de um domínio público, usamos `localhost`, porque o cluster corre no próprio computador. Com um domínio a sério, o certificado viria do Let's Encrypt.
- O `kind-cluster.yaml` liga as portas 8443 e 8081 do computador ao nó de controlo, que nunca é desligado nos testes. **Por isso é preciso recriar o cluster** (`apagar` e `criar`).

### 5. Pods nos 2 nós

- Cada serviço tem uma regra de **anti-affinity**: as 2 réplicas nunca ficam no mesmo nó. Uma fica no Servidor 1 e a outra no Servidor 2.
- `bash infra/k8s/kind.sh pods` mostra em que nó está cada pod (coluna `NODE`: `slotup-worker` é o Servidor 1, `slotup-worker2` o Servidor 2) e qual é o primário do PostgreSQL (coluna `INSTANCEROLE`).
- As réplicas são trocadas uma de cada vez nas atualizações (`maxSurge: 0`): com uma por nó, não há lugar para uma terceira ao mesmo tempo.

### 6. Fluxo completo no kind

- `deploy.sh` sobe tudo pela ordem certa: operador do PostgreSQL, configuração e segredos, PostgreSQL, migrações e serviços. Pode correr-se outra vez para atualizar.

#### Como subir (passo a passo)

```bash
# Só na primeira vez
brew install mkcert                    # opcional: cadeado sem avisos no navegador
cp infra/docker/.env.example infra/docker/.env   # e trocar as senhas
bash infra/docker/gen-secrets.sh
bash infra/k8s/gen-cert.sh

# Cluster novo, com as portas 8443 e 8081 (se já existia: apagar primeiro)
bash infra/k8s/kind.sh apagar
bash infra/k8s/kind.sh criar

# Subir o SlotUp (da primeira vez, 5 a 10 min: descarrega as imagens)
bash infra/k8s/deploy.sh
```

No fim, todos os pods ficam `Running`, com as réplicas de cada serviço em nós diferentes, e aparece `SlotUp no ar: https://localhost:8443`.

Dados de exemplo (opcional, com `SEED_ENABLED=true` no `.env`):

```bash
kubectl -n slotup exec deploy/auth -- python -m app.seed
kubectl -n slotup exec deploy/booking -- python -m app.seed
```

#### Testar o fluxo completo

1. Abrir **https://localhost:8443** e criar uma conta.
2. Entrar com a conta e configurar o 2FA na app de autenticação.
3. Fazer uma reserva e depois cancelá-la.
4. Ver os emails da reserva e do cancelamento: `kubectl -n slotup port-forward svc/mailpit 8026:8025` e abrir http://localhost:8026 (8026 para não chocar com o Mailpit do Docker Compose, que usa o 8025).

#### Teste de falha

```bash
bash infra/k8s/kind.sh pods          # onde está cada pod e qual é o primário do PostgreSQL
bash infra/k8s/kind.sh falha 1       # o Servidor 1 cai
bash infra/k8s/kind.sh pods
bash infra/k8s/kind.sh recuperar 1
```

- Com o Servidor 1 em baixo, o site continua a funcionar pelo Servidor 2. Se o primário do PostgreSQL estava no Servidor 1, a réplica passa a primário.
- Durante cerca de 1 minuto (até o Kubernetes dar o nó como caído), alguns pedidos podem demorar mais. Depois, tudo segue pelo Servidor 2.
- `for i in 1 2 3 4; do curl -sk https://localhost:8443/api/auth/whoami; echo; done` mostra que réplica respondeu: antes da falha alternam as duas, durante a falha responde só a do Servidor 2.

#### Se der erro

- Pods em `ImagePullBackOff`: as imagens no ghcr.io ainda não existem ou são privadas. Ver se o workflow "Imagens" da `dev-sprint6` passou e se os 4 pacotes estão públicos (GitHub → Packages → pacote → Package settings → Change visibility → Public).
- `Falta o certificado HTTPS`: correr `bash infra/k8s/gen-cert.sh`.
- `port is already allocated` no `criar`: outra coisa usa a porta 8443 ou 8081 no computador.
- Uma migração falhou: o `deploy.sh` mostra o log. Para ver de novo: `kubectl -n slotup logs job/auth-migrate`.


## O que mudou na branch `dev-sprint5`

Cinco tarefas da Sprint 5 (backend).

### 1. Limite de 1 vaga de estacionamento por dia

- Ao **criar uma reserva**, ao **entrar na fila** e ao **aceitar uma oferta da fila**, o booking recusa uma segunda vaga no mesmo dia: `409 "Já tem uma vaga de estacionamento reservada neste dia..."`.
- "Dia" é o **dia local do complexo** (`LOCAL_TIMEZONE`). Contam as reservas `HELD` e `CONFIRMED` em recursos da categoria `PARKING_CATEGORY` (por omissão, `Estacionamento`).
- **Cancelar liberta a vaga**: uma reserva cancelada deixa de contar.
- **Na mesma transação**, com um *advisory lock* do PostgreSQL por utilizador e por dia. Se chegarem dois pedidos ao mesmo tempo (até em réplicas diferentes), o segundo espera pelo primeiro e é recusado. Testado com 5 pedidos simultâneos: passa só 1.
- Código: `app/parking.py`. Testes: `tests/test_parking.py` (8).


### 2. Worker de emails

- Novo contentor **`booking-worker`** (mesma imagem do booking, comando `python -m app.worker`). A cada 10 s lê a tabela `notifications` e envia por SMTP os emails dos 4 eventos: reserva confirmada, reserva cancelada, entrada na fila e vaga oferecida.
- **Nova tentativa se falhar**: o email fica `PENDING` e é tentado outra vez daí a 30 s, 1 min, 2 min, 4 min... Ao fim de 5 tentativas passa a `FAILED`.
- **Mailpit**: um servidor de email falso, só para desenvolvimento. Os emails aparecem em **http://localhost:8025**.
- Pode haver mais do que um worker: com `FOR UPDATE SKIP LOCKED`, cada email é enviado por um só.
- Código: `app/emails.py` e `app/worker.py`. Testes: `tests/test_worker.py` (7).

### 3. Vagas seguradas na fila

- Já funcionava desde a Sprint 3: quando uma vaga abre, o próximo da fila recebe-a como reserva `HELD` durante 15 min, e ninguém mais a consegue reservar.
- **O que faltava:** quem fazia expirar as ofertas era um comando manual (`python -m app.expire_holds`). Agora é o `booking-worker`, a cada 10 s: se a pessoa não confirmar em 15 min, a oferta é cancelada e o horário passa ao seguinte da fila. Testado em `tests/test_worker.py`.

### 4. Registo de imagens

- Novo workflow do GitHub Actions: `.github/workflows/imagens.yml`. A cada push para a `main` ou para uma `dev-sprint*` que mexa no backend, constrói as imagens e publica-as no **GitHub Container Registry**:
  - `ghcr.io/joshuacamilo09/slotup-auth`
  - `ghcr.io/joshuacamilo09/slotup-booking`
  - `ghcr.io/joshuacamilo09/slotup-scheduling`
- Cada imagem tem duas etiquetas: o commit (versão exata, para o Kubernetes) e o nome da branch (a mais recente).
- Cada imagem sai para **amd64 e arm64**: funciona no kind tanto em Windows como em Macs M1 a M4.
- Também corre à mão: GitHub → Actions → Imagens → Run workflow.

### 5. Cluster Kubernetes com 2 nós (kind)

- **Trocámos o Azure (AKS) pelo kind**: o Kubernetes a correr dentro do Docker, no próprio computador. É grátis e não precisa de conta. O enunciado pede "múltiplas instâncias e/ou máquinas" e testes de falha "desligando um container ou servidor", e o kind cumpre os dois.
- `infra/k8s/kind-cluster.yaml`: 1 nó de controlo e 2 nós de trabalho, etiquetados `slotup/servidor=1` e `slotup/servidor=2` (Servidor 1 e Servidor 2). Cada nó é um contentor Docker.
- `infra/k8s/kind.sh`: `criar`, `estado`, `falha 1` (o Servidor 1 cai), `recuperar 1`, `desligar`, `ligar` e `apagar`.
- Precisa do Docker Desktop com **pelo menos 6 GB de memória** (Settings → Resources) e do kind (`brew install kind`; no Windows, `winget install Kubernetes.kind`).
- **Desligar quando não estiver em uso:** `bash infra/k8s/kind.sh desligar`, para libertar a memória do computador.

#### Como rodar o kind (passo a passo)

Todos os comandos correm na raiz do repositório, com o Docker Desktop aberto.

**1. Instalar (só na primeira vez)**

```bash
brew install kind          # Windows: winget install Kubernetes.kind
kind version               # confirma que ficou instalado
kubectl version --client   # o kubectl já vem com o Docker Desktop
```

No Docker Desktop, em Settings → Resources, a memória tem de ficar em **6 GB ou mais**.

**2. Criar o cluster (só na primeira vez, 1 a 2 min)**

```bash
bash infra/k8s/kind.sh criar
```

No fim aparecem os 3 nós, todos `Ready`:

```
NAME                   STATUS   ROLES           AGE   VERSION   SERVIDOR
slotup-control-plane   Ready    control-plane   1m    v1.x      
slotup-worker          Ready    <none>          1m    v1.x      1
slotup-worker2         Ready    <none>          1m    v1.x      2
```

- `slotup-control-plane`: o nó de controlo, onde corre a API do Kubernetes.
- `slotup-worker`: o Servidor 1.
- `slotup-worker2`: o Servidor 2.

**3. Ver o estado a qualquer momento**

```bash
bash infra/k8s/kind.sh estado
```

**4. Teste de falha: o Servidor 1 cai**

```bash
bash infra/k8s/kind.sh falha 1
```

O script desliga o contentor do Servidor 1 e espera que o Kubernetes dê pela falha, o que demora cerca de 1 minuto (é o tempo que o Kubernetes espera sem notícias de um nó antes de o dar como caído). No fim, o `slotup-worker` aparece `NotReady` e os outros dois continuam `Ready`.

**5. O Servidor 1 volta**

```bash
bash infra/k8s/kind.sh recuperar 1
```

Os 3 nós voltam a ficar `Ready`. O mesmo teste dá para fazer com o Servidor 2: `falha 2` e `recuperar 2`.

**6. Desligar quando não estiver em uso**

```bash
bash infra/k8s/kind.sh desligar   # liberta a memória do computador
bash infra/k8s/kind.sh ligar      # da próxima vez, em vez de "criar"
```

O `ligar` espera que os 3 nós fiquem `Ready` e mostra o estado.

**7. Apagar o cluster (só se quiser começar do zero)**

```bash
bash infra/k8s/kind.sh apagar
```

**Se der erro**

- `node(s) already exist for a cluster with the name "slotup"`: o cluster já existe. Use `ligar` em vez de `criar`, ou faça `apagar` e depois `criar`.
- `Cannot connect to the Docker daemon`: o Docker Desktop não está aberto.
- Um nó fica `NotReady` ou o `criar` demora muito: falta memória ao Docker. Suba para 6 GB ou mais, faça `apagar` e depois `criar`.
- `context "kind-slotup" does not exist`: o cluster ainda não foi criado neste computador. Corra o `criar`.

Por agora, o cluster só tem os nós. A aplicação continua a correr com o Docker Compose (`infra/docker`). Os pods do SlotUp entram no cluster no próximo passo.

### Como atualizar

Em `infra/docker`:

```bash
docker compose up -d --build --remove-orphans
docker compose logs -f booking-worker
```

O `.env` não precisa de mudanças. As linhas `SMTP_USER` e `SMTP_PASSWORD` do `.env.example` só são precisas com um servidor de email a sério.

# O QUE ESTA EM BAIXO É ANTIGO

## O que mudou na branch `dev-sprint4` (migrações, saúde e identificação do servidor)

Três tarefas da Sprint 4. Duas já estavam quase feitas pelas tarefas anteriores; aqui ficaram completas e com prova.

### Migrações automáticas

- O Alembic roda **uma única vez**, antes dos servidores subirem, nos contentores `auth-migrate` e `booking-migrate`. Eles rodam `alembic upgrade head` e terminam (`Exited (0)`).
- As réplicas (`auth-1`, `auth-2`, `booking-1`, `booking-2`) só arrancam depois de a migração terminar **sem erro** (`service_completed_successfully`). Se a migração falhar, nenhum servidor sobe com o banco pela metade.
- No Kubernetes, o equivalente é um `Job`.

### Verificação de saúde e ordem de subida

```
db (healthy) → auth-migrate / booking-migrate (Exited 0) → auth-1/2, booking-1/2 (healthy) → nginx
```

- Todos os serviços têm `healthcheck` em `/health/ready`, que testa a ligação ao banco.
- **Novo:** o Nginx só arranca quando as **4 réplicas** estão `healthy` (`condition: service_healthy`). Antes, ele arrancava assim que os contentores ligavam, e podia receber pedidos enquanto as réplicas ainda se ligavam ao banco.
- O `depends_on` só conta **no arranque**. Com tudo a correr, parar uma réplica não mexe no Nginx, e o failover continua a funcionar.

### Identificação do servidor: `X-Served-By`

- **Todas** as respostas do auth e do booking trazem o cabeçalho `X-Served-By` com o nome da réplica que atendeu (`auth-1`, `auth-2`, `booking-1` ou `booking-2`), inclusive as respostas de erro.
- Substitui o antigo `X-Instance`, que só mudou de nome. Nada mais dependia dele.
- Para ver: no browser, DevTools → separador Rede → um pedido → Cabeçalhos. Ou no terminal:

```bash
curl -si "http://localhost:8080/api/auth/whoami" | grep -i "x-served-by"
```

### Como atualizar

Em `infra/docker`:

```bash
docker compose up -d --build
docker compose ps -a
```

### Testes desta branch

- `pytest` do auth-service: **48 testes OK** (46 + 2 do `X-Served-By`).
- `pytest` do booking-service: **162 testes OK** (160 + 2 do `X-Served-By`).
- Os testes novos confirmam o cabeçalho numa resposta normal e numa resposta de erro (`404`).
- No Docker: `X-Served-By: auth-1` e `X-Served-By: booking-1` pelo Nginx, e `auth-2` com o servidor 1 parado.

## O que mudou na branch `dev-sprint4-feature/configuracoes-segredos`

A configuração (endereços, portas, regras) fica separada dos segredos (senhas e chaves). A configuração vai para o Git; os segredos nunca vão. Separei da mesma forma no Docker Compose e no Kubernetes.

| O quê | Docker Compose | Kubernetes | No Git? |
|---|---|---|---|
| Configuração: `DB_HOST`, `DB_PORT`, `SCHEDULING_URL`, `JWT_ISSUER`, regras de bloqueio... | `infra/docker/config/auth.env` e `booking.env` | ConfigMaps `auth-config` e `booking-config` | sim |
| Senhas: base de dados, administrador | `infra/docker/.env` (modelo: `.env.example`) | Secrets `auth-secrets` e `booking-secrets` | **não** |
| Chaves: JWT (privada e pública), cifra do 2FA | `infra/docker/secrets/` (`gen-secrets.sh`) | Secrets `jwt-private-key`, `jwt-public-key`, `totp-encryption-key` | **não** |

### O que mudou

- **`infra/docker/config/auth.env` e `config/booking.env` (novos):** toda a configuração de cada serviço, com comentários. O `docker-compose.yml` lê-os com `env_file`, e o `.env` passa a ter **só senhas**.
- **`.env.exemplo` → `.env.example`:** os READMEs já mandavam fazer `cp .env.example .env`, mas o ficheiro tinha outro nome. Agora o comando funciona. Também atualizei os comentários (`exec auth-1`).
- **A mesma chave do JWT nos dois servidores:** as réplicas `auth-1` e `auth-2` montam os **mesmos** ficheiros de `secrets/`. Um token criado no servidor 1 é aceite no servidor 2 e no booking. É isto que deixa o failover funcionar sem obrigar o utilizador a fazer login outra vez. No Kubernetes, é um único Secret montado em todos os pods.
- **`infra/k8s/` (novo):**
  - `namespace.yaml`: namespace `slotup`.
  - `configmaps.yaml`: `auth-config` e `booking-config`, com os mesmos valores do Compose. Só muda o endereço da base de dados (`slotup-db-rw`, o nome que o CloudNativePG dá ao serviço de escrita).
  - `create-secrets.sh`: cria os 5 Secrets a partir do **mesmo** `.env` e da **mesma** pasta `secrets/` do Docker. Nenhum segredo é escrito em YAML. Cada serviço só recebe o que precisa: o booking nunca vê a chave privada do JWT.
- **`config.py` dos serviços:** a docstring explica que os valores no código são só os de omissão. Quem manda é o `config/*.env` (Compose) ou o ConfigMap (Kubernetes).

### Precisa de fazer alguma coisa?

Não. O seu `.env` continua igual (os nomes das variáveis não mudaram). Basta:

```bash
cd infra/docker
docker compose up -d
```

Para mudar uma regra (ex.: `LOCK_MINUTES`), edite `config/auth.env` e repita o `docker compose up -d`. Não precisa de reconstruir a imagem.

### Testes desta branch

- `docker compose config`: válido. Cada réplica recebe a configuração do `config/*.env` e as senhas do `.env`.
- Os dois serviços leem todas as variáveis do `config/*.env` sem erros (pydantic).
- `kubeconform`: o namespace, os 2 ConfigMaps e os 5 Secrets gerados são válidos.
- `DRY_RUN=1 bash infra/k8s/create-secrets.sh`: gera os 5 Secrets. A chave pública dentro do Secret é igual ao ficheiro. Senhas com espaços, `#`, aspas ou fins de linha do Windows passam bem. Se faltar uma senha no `.env`, o script para e diz qual.
- `pytest` do auth (46) e do booking (160): tudo OK.


## O que mudou na branch `dev-sprint4-feature/nginx-failover`

O Nginx deixa de alternar entre os dois servidores. Agora o **servidor 1 é o principal** e o **servidor 2 fica de reserva** (`backup`). Os timeouts são curtos: se o servidor 1 falhar, o pedido é refeito no servidor 2 e o utilizador não vê erro nenhum.

```
browser ─► nginx :8080 ──► Servidor 1: auth-1 + booking-1   (todos os pedidos)
                      └ ─► Servidor 2: auth-2 + booking-2   (só se o 1 falhar)
```

### O que mudou (`infra/docker/nginx/default.conf`)

- **`upstream`:** `auth-1` e `booking-1` com `max_fails=1 fail_timeout=10s`. À primeira falha ficam 10 s de fora, e depois o Nginx volta a experimentá-los. `auth-2` e `booking-2` passam a ser `backup`.
- **Timeouts curtos:** 1 s para ligar (`proxy_connect_timeout`) e 5 s à espera de resposta (`proxy_read_timeout`).
- **Refazer no servidor 2:** `proxy_next_upstream error timeout http_502 http_503 http_504`, com 2 tentativas no máximo (servidor 1 e servidor 2) e 6 s no total.
- **Os dois servidores em baixo:** em vez da página HTML do Nginx, o cliente recebe `503` com `{"detail": "Serviço temporariamente indisponível. Tente daqui a pouco."}`, que o frontend mostra como os outros erros.
- **Log do Nginx com o caminho de cada pedido** (`log_format failover`): mostra que servidor tentou, o que respondeu e quanto demorou. Serve de prova para o "Teste de falha".

### Porque um POST pendurado não é repetido

Um `GET` (ex.: listar recursos) pode ser repetido no servidor 2 sem problema. Um `POST` só é repetido se ainda não tiver chegado ao servidor 1, por exemplo quando a ligação é recusada. Se já chegou e o servidor 1 ficou pendurado, repeti-lo podia fazer a mesma reserva duas vezes, ou gastar duas vezes o mesmo código 2FA (o segundo seria recusado como reutilizado). Nesse caso o utilizador recebe `504` uma vez, e os pedidos seguintes já vão para o servidor 2. É o comportamento por defeito do Nginx, e mantém-se de propósito.

### Como ver

Em `infra/docker`:

```bash
docker compose up -d
docker compose stop auth-1
for i in 1 2 3; do curl -s http://localhost:8080/api/auth/whoami; echo; done
docker compose logs --tail 3 nginx
docker compose start auth-1
```

Com o `auth-1` parado, responde o `auth-2`, e o log do Nginx mostra a tentativa no servidor 1 e a resposta do servidor 2. Os cenários todos estão no [README do Docker](infra/docker/README.md#failover).

### Testes desta branch

Com o Nginx 1.27.5, a configuração nova, quatro réplicas e um DNS como o do Docker:

| Cenário | Resultado |
|---|---|
| Tudo ligado | todos os pedidos vão para o servidor 1 |
| Servidor 1 morto, `GET` e `POST` | `200` e `401` (login errado de propósito) vindos do servidor 2, sem erro |
| Servidor 1 fora do DNS (como no `docker compose stop`) | `200` do servidor 2 |
| Servidor 1 pendurado, `GET` | `200` do servidor 2, ao fim de 5 s |
| Servidor 1 pendurado, `POST` | `504` (não repete, de propósito); os pedidos seguintes vão para o 2 |
| Servidor 1 volta | ao fim de cerca de 10 s, recebe outra vez os pedidos |
| Servidores 1 e 2 em baixo | `503` com o JSON `detail` |


## O que mudou na branch `dev-sprint4-feature/recuperar-password`
 
Recuperação de palavra-passe (o link "Esqueceu-se?"). O caminho escolhido é a **opção B com token**: é o administrador quem entrega o token ao utilizador, por isso não há envio de emails e **o diagrama não muda**. Quando existir o worker de emails, basta enviar o mesmo token por email (opção A), sem mudar a tabela nem a rota de redefinição.
 
### Como funciona
 
1. **O utilizador esqueceu-se da palavra-passe** e fala com o administrador. O "Esqueceu-se?" do login mostra "Contacte o administrador do complexo".
2. **O administrador pede a redefinição:** `POST /api/auth/users/{id}/password/reset`. O auth gera um **token aleatório de uso único** (256 bits), válido **30 minutos**, e devolve-o **só nessa resposta**.
3. **O administrador entrega o token** ao utilizador, pessoalmente (depois de confirmar quem é).
4. **O utilizador redefine** no ecrã `reset.html`, que chama `POST /api/auth/password/reset` com `{token, new_password}`.
5. **No login seguinte**, entra com a palavra-passe nova e **o 2FA continua a ser pedido**.
### Rotas novas (auth-service)
 
| Método e rota | Quem | Para quê |
|---|---|---|
| `POST /api/auth/users/{id}/password/reset` | ADMIN | gera o token → `201 {token, expires_at}`. Pedir outra vez anula o token anterior por usar |
| `POST /api/auth/password/reset` | público | `{token, new_password}` → `204`. Token errado, já usado ou expirado → `400` "Token inválido ou expirado" |
 
### Segurança (para o relatório da UC de Segurança)
 
- **Na base de dados fica só o hash SHA-256 do token**, nunca o token. Quem conseguir ler a tabela não consegue usar os tokens.
  - **Porque SHA-256 e não Argon2, como nas palavras-passe?** O token tem 256 bits aleatórios: não há dicionário nem força bruta possível. E, sem salt, o mesmo token dá sempre o mesmo hash, o que deixa procurá-lo com um índice.
- **Uso único e atómico.** Um único `UPDATE ... WHERE used_at IS NULL AND expires_at > now() RETURNING` gasta o token. Com vários pedidos ao mesmo tempo, mesmo em réplicas diferentes, só um consegue. Há um teste com 8 pedidos simultâneos: 1 recebe `204` e 7 recebem `400`.
- **No máximo um token ativo por utilizador:** índice único parcial `password_reset_tokens_one_active` (`WHERE used_at IS NULL`).
- **A mesma resposta para token errado, usado ou expirado.** Não se dá nenhuma pista a quem está a tentar adivinhar.
- **A resposta com o token leva `Cache-Control: no-store`.** O browser e os proxies não a guardam.
- **Redefinir desbloqueia a conta:** o contador de falhas volta a zero. O 2FA não muda.
- **Auditoria:** a tabela guarda que admin pediu (`created_by`) e quando o token foi usado (`used_at`). Os logs registam o pedido e a redefinição, sem o token.
- **Limitação assumida:** a palavra-passe antiga continua a funcionar até o token ser usado, e os tokens de acesso já emitidos valem até expirarem (30 min), porque não há revogação de JWT.
### Ecrãs (frontend)
 
- **`login.html`:** o "Esqueceu-se?" abre o aviso "Contacte o administrador do complexo", com o link "Já tenho um código".
- **`reset.html`** (novo, com `js/reset.js`): código + palavra-passe nova + confirmação. Valida no browser (mínimo 10 caracteres, as duas iguais) e chama `POST /api/auth/password/reset`. No fim manda para o login.
  - O código também pode vir num link `reset.html#token=...`. Vai depois do `#`, que o browser nunca envia ao servidor, por isso o código não fica nos logs do Nginx. A página tira-o logo da barra de endereço.
  - O `reset.js` usa o `request()` do `api.js` diretamente, sem mexer no objeto `api` (que é do Gabriel).
### Migração nova (auth)
 
- `0002`: tabela `password_reset_tokens` (`token_hash` único, `expires_at`, `used_at`, `created_by`, e `ON DELETE CASCADE` para o utilizador).
### Testes desta branch
 
- `pytest` do auth-service: **46 testes OK** (30 anteriores + 16 da recuperação).
- Migração testada na ida e na volta: `alembic upgrade head`, `alembic downgrade 0001`, `alembic upgrade head`.


## O que mudou na branch `dev-sprint4-feature/replicas`
 
Réplicas e balanceamento: o auth e o booking passam a correr em **dois servidores** cada, atrás do Nginx, ligados ao **mesmo PostgreSQL**.
 
```
                         ┌─► Servidor 1: auth-1 + booking-1 ─┐
browser ─► nginx :8080 ──┤                                    ├─► db (PostgreSQL)
                         └─► Servidor 2: auth-2 + booking-2 ─┘
```
 
### O que mudou
 
- **Compose:** `auth` e `booking` deram lugar a `auth-1`, `auth-2`, `booking-1` e `booking-2`. As réplicas usam a mesma imagem (`slotup-auth:dev` e `slotup-booking:dev`), o mesmo banco e **não têm `container_name` fixo**. Só mudam o `INSTANCE_NAME` e a porta no seu computador. A configuração comum está escrita uma vez, nos blocos `x-auth-service` e `x-booking-service` do `docker-compose.yml`.
- **Nginx:** dois blocos `upstream` (`auth_servers` e `booking_servers`) com as duas réplicas cada. Os pedidos alternam entre o servidor 1 e o servidor 2 (round-robin). Com `resolve`, o Nginx volta a perguntar o IP das réplicas ao DNS do Docker a cada 10 s. Por isso arranca mesmo que uma réplica ainda não exista e encontra-a sozinho se ela reiniciar com outro IP. A imagem passou a `nginx:1.27.5-alpine`, porque o `resolve` só existe a partir da 1.27.3.
- **Serviços:** a configuração nova `instance_name` (variável `INSTANCE_NAME`) aparece no `/whoami` e no cabeçalho `X-Instance`, presente em todas as respostas. Sem a variável, fica o hostname do contentor.
- **Rotas de demo no Nginx:** `/api/auth/whoami` e `/api/reservas/whoami` mostram que réplica respondeu.
### Portas
 
| Réplica | Porta no seu computador |
|---|---|
| `auth-1` / `auth-2` | `8001` / `8011` |
| `booking-1` / `booking-2` | `8002` / `8012` |
| Nginx (frontend + API) | `8080` |
 
### Comandos que mudam
 
Nos comandos `docker compose exec` e `logs`, use o nome da réplica. O seed basta correr numa réplica, porque o banco é o mesmo:
 
```bash
docker compose exec auth-1 python -m app.seed
docker compose exec booking-1 python -m app.seed
docker compose logs -f auth-2
```
 
Nas secções mais antigas deste README, onde está `exec auth` ou `exec booking`, leia `exec auth-1` ou `exec booking-1`.
 
### Como ver o balanceamento
 
```bash
for i in 1 2 3 4; do curl -s http://localhost:8080/api/auth/whoami; echo; done
```
 
A resposta alterna entre `auth-1` e `auth-2`. Se parar uma réplica (`docker compose stop auth-2`), todos os pedidos passam a ir para a `auth-1`. Ao ligá-la de novo (`docker compose start auth-2`), volta a alternar em cerca de 10 s. O failover afinado (tempos e tentativas) é a próxima tarefa, "Nginx com failover".
 
### Como atualizar
 
Em `infra/docker`. O `--remove-orphans` apaga os contentores antigos `slotup-auth` e `slotup-booking`, que já não existem no compose:
 
```bash
docker compose up -d --build --remove-orphans
docker compose ps
```
 
### Testes desta branch
 
- `pytest` do auth-service e do booking-service: tudo OK, sem testes novos (o `/whoami` já era testado).
- `docker compose config`: válido.
- Nginx 1.27.5 com a configuração nova, quatro réplicas e um DNS como o do Docker: os pedidos alternam 1, 2, 1, 2. Com uma réplica parada, tudo vai para a outra. Uma réplica que volta com IP novo é encontrada em cerca de 10 s. O Nginx arranca com uma réplica ainda em falta.


# ANTIGO (SE JA LEU NAO PRECISA LER MAIS)

## O que mudou na branch `dev-sprint3-feature/fila-de-espera`

As duas últimas tarefas da Sprint 3 do backend: a **fila de espera** ligada ao cancelamento e os **testes dos fluxos de reserva**. Tudo no `booking-service`, **sem migração nova**: as tabelas `waitlist_entries`, o estado `HELD` e os emails `WAITLIST_JOINED`/`WAITLIST_OFFERED` já existiam desde a migração `0002`.

### Como funciona a fila

1. **Entrar na fila.** Alguém quer um horário ocupado e entra na fila (`WAITING`). As regras de horário são as mesmas de uma reserva.
2. **Oferta.** Quando o horário fica livre (cancelamento, recusa ou oferta expirada), o primeiro da fila recebe uma **oferta**: uma reserva `HELD` guardada só para ele durante **15 minutos** (`OFFERED`). Ninguém mais consegue reservar esse horário, porque a constraint `reservations_no_overlap` também conta `HELD`.
3. **Resposta.**
   - **Aceita:** a reserva passa a `CONFIRMED`.
   - **Recusa ou não responde a tempo:** a reserva passa a `CANCELLED` e o horário vai para o seguinte da fila.

### Rotas novas (prefixo `/api/reservas/fila`)

| Método e rota | Quem | Para quê |
|---|---|---|
| `POST /` | usuário | entra na fila de um horário ocupado `{resource_id, start_at, end_at}` → `201`. Horário livre, horário já reservado pelo próprio, ou já está na fila → `409` |
| `GET /minhas` | usuário | os pedidos do próprio, com a `position` na fila (1 = o próximo) e, se houver oferta, o `reservation_id` e o `hold_expires_at` |
| `POST /{id}/aceitar` | dono do pedido | aceita a oferta → `200` com a reserva `CONFIRMED`. Sem oferta ou fora de prazo → `409` |
| `POST /{id}/sair` | dono do pedido | sai da fila. Se já tinha oferta, é uma recusa e o horário passa ao seguinte |

### Regras e decisões

- **Ordem de chegada:** a fila é por `created_at`. Só disputam um horário os pedidos que se sobrepõem a ele.
- **Horários parciais:** um horário libertado grande (10h–12h) pode servir dois pedidos pequenos (10h–11h e 11h–12h). Um pedido maior do que o horário libertado continua à espera.
- **Cancelar a reserva de uma oferta** (`POST /api/reservas/reservas/{id}/cancelar`) é o mesmo que recusá-la.
- **Concorrência entre réplicas:** a fila é lida com `SELECT ... FOR UPDATE SKIP LOCKED`, por isso duas réplicas nunca fazem duas ofertas para o mesmo pedido. Cada oferta é um `INSERT HELD` dentro de um `SAVEPOINT`: se o horário ainda estiver ocupado, só essa tentativa é desfeita e passa-se ao pedido seguinte.
- **Ordem dos bloqueios:** primeiro a reserva, depois o pedido, sempre na mesma ordem (cancelar, aceitar, sair, expirar). Assim duas transações nunca ficam à espera uma da outra (deadlock).
- **Pedido de outra pessoa:** `404`, como nas reservas.
- **A validação do horário foi partilhada:** passou para a função `check_slot()` em `routers/reservations.py`, usada ao criar reserva e ao entrar na fila. O comportamento do `POST /reservas` não mudou.

### Expirar ofertas: `python -m app.expire_holds`

O job fecha as ofertas fora de prazo e passa o horário ao seguinte. Também marca como `EXPIRED` os pedidos cujo horário já começou. Corre uma vez e sai.

- **No Kubernetes (Sprint 4):** fica num **CronJob** a correr a cada minuto. Pode correr em várias réplicas ao mesmo tempo, graças ao `SKIP LOCKED`.
- **Em desenvolvimento**, para correr à mão:

  ```bash
  docker compose exec booking python -m app.expire_holds
  ```
- **Mesmo sem o job,** aceitar uma oferta fora de prazo dá `409` e passa o horário ao seguinte.

### Testes dos fluxos de reserva

O ficheiro `tests/test_reservation_flows.py` conta 4 histórias completas, passo a passo:

1. **Reservar, conflitar, cancelar e outra pessoa reservar.** Confirma a disponibilidade, as "minhas reservas" de cada um e os emails.
2. **Permissões, usuário comum contra administrador:** ver, cancelar, listar e criar recursos.
3. **Fila de espera completa:** conflito, entrar na fila, oferta, recusa, oferta ao seguinte e aceitação.
4. **Oferta sem resposta:** expira e passa ao seguinte.

### Testes desta branch

- `pytest` do booking-service: **160 testes OK**. São 139 anteriores, mais 17 da fila (`test_waitlist.py`) e 4 fluxos (`test_reservation_flows.py`).
- **A limpeza da fixture `category`** (em `test_reservations.py`) passou a apagar também os pedidos da fila e os seus emails. Sem isso, as chaves estrangeiras impediam de apagar as reservas e os recursos de teste.

## O que mudou na branch `dev-sprint3-feature/gerir-reservas`

Mais três tarefas da Sprint 3 do backend: **minhas reservas**, **cancelar reserva** e **todas as reservas (admin)**. Tudo no `booking-service`, **sem migração nova**.

### Rotas novas (prefixo `/api/reservas/reservas`)

| Método e rota | Quem | Para quê |
|---|---|---|
| `GET /minhas` | usuário | as reservas de quem pede. `?periodo=futuras\|passadas\|todas` (padrão `todas`), `?status=`, `?limit=` (até 200) e `?offset=` |
| `GET /` | ADMIN | todas as reservas, com o `user_id`. Filtros: `periodo`, `status`, `resource_id`, `user_email`, `limit` e `offset` |
| `GET /{id}` | dono ou ADMIN | uma reserva |
| `POST /{id}/cancelar` | dono ou ADMIN | cancela a reserva → `200`, e o horário volta a ficar livre |

### Regras

- **Futura = ainda não acabou.** Uma reserva a decorrer conta como futura. As futuras vêm da mais próxima para a mais distante; as passadas e a lista completa, da mais recente para a mais antiga.
- **Paginação:** o total vai no cabeçalho `X-Total-Count`, para o frontend saber quantas páginas há.
- **As respostas trazem `resource_name`, `category_name`, `updated_at` e `cancelled_at`.** O frontend já não precisa de pedir o recurso à parte. O `POST /` (criar reserva) também passou a devolver estes campos.
- **A reserva de outra pessoa dá `404`, e não `403`**, tanto ao ver como ao cancelar. Assim ninguém consegue descobrir que ids de reservas existem (ataque IDOR).
- **Quem pode cancelar:**
  - o dono, só **antes** de a reserva começar;
  - o ADMIN, qualquer reserva, até ela **acabar**.
  
  Reserva já cancelada, ou já terminada, dá `409`.
- **O horário fica livre sem código extra:** a constraint `reservations_no_overlap` só conta `HELD` e `CONFIRMED`, por isso uma reserva `CANCELLED` deixa de ocupar o horário.
- **Email (outbox):** na mesma transação, grava um pedido `RESERVATION_CANCELLED` na tabela `notifications`, sempre para o **dono** da reserva, mesmo quando quem cancela é o admin. O `payload` diz quem cancelou (`"cancelled_by": "USER"` ou `"ADMIN"`).
- **Dois cancelamentos ao mesmo tempo** (por exemplo, o dono e o admin): a rota bloqueia a linha da reserva (`SELECT ... FOR UPDATE`) até ao commit. O segundo pedido espera, vê a reserva já `CANCELLED` e recebe `409`. Só sai um email. Há um teste que força esta corrida com 8 pedidos: 1 recebe `200` e 7 recebem `409`.
- **Corrigido:** a mensagem do `409` ao criar reserva dizia "resrevado".

### Para o frontend

- **Próximas reservas da página inicial:** `GET /api/reservas/reservas/minhas?periodo=futuras&limit=3`.
- **Página "As minhas reservas":** `?periodo=futuras` e `?periodo=passadas`, um em cada separador.
- **Botão "Cancelar":** `POST /api/reservas/reservas/{id}/cancelar`. Com `409`, mostrar a mensagem do campo `detail`.

### Ainda por fazer

- **Fila de espera:** quando uma reserva é cancelada, o horário deveria ser oferecido ao primeiro da fila (`HELD`). Fica para quando a fila de espera existir.

### Testes desta branch

- `pytest` do booking-service: **139 testes OK** (120 anteriores + 19 novos).

# ATUALIZACAO ANTIGA ABAIXO (NAO E NECESSARIO LEREM SE JA LERAM)

## O que mudou na branch `dev-sprint3`

Primeiras tarefas da Sprint 3 do backend: **dados de exemplo**, **consultar disponibilidade**, **criar reserva**, **evitar reservas duplicadas** e o **teste de concorrência**. Tudo no `booking-service`, menos o seed dos usuários, que fica no `auth-service`.

### Decisões desta sprint

- **Aulas de yoga saem por agora.** A regra de "vários lugares no mesmo horário" fica para a 3.ª entrega, se o grupo mantiver as aulas. **Todos os recursos são exclusivos**: uma reserva ocupa o recurso inteiro.
- A reserva nasce **`CONFIRMED`**. O estado `HELD` fica para a fila de espera.
- O pedido de email é gravado na tabela `notifications` **na mesma transação** da reserva (padrão outbox).
- **Regras de horário:** a reserva cabe inteira num intervalo de abertura do recurso, não começa no passado nem a mais de **30 dias**, e usa horas múltiplas de **15 minutos** (mínimo 15 min).
- O mesmo usuário **pode** ter reservas simultâneas em recursos diferentes. As regras por usuário (ex.: 1 vaga de estacionamento por dia) ficam para o CSP, na 3.ª entrega.
- **Horas sem fuso** (`2026-11-09T10:00`) valem como hora local do complexo (`Europe/Lisbon`).

### Dados de exemplo (seed)

```bash
docker compose exec auth python -m app.seed      # admin do .env + ana@slotup.pt, com 2FA já ativo
docker compose exec booking python -m app.seed   # apaga reservas, fila, notificações e recursos; recria 13 recursos
```

- **Usuários:** o admin do `.env` e `ana@slotup.pt` (senha `SEED_USER_PASSWORD`), os dois com o 2FA ativo e o mesmo segredo `SEED_TOTP_SECRET`. Adicione o segredo **uma vez** no Authenticator ("Inserir chave de configuração"). Ele continua valendo depois de um `down -v`.
- **Recursos (13):** 3 mesas e 3 salas (Coworking); 1 quadra de padel e 2 personal trainers (Desporto); 2 vagas de carro (uma elétrica) e 2 de moto (Estacionamento).
- **Ids fixos:** cada recurso tem sempre o mesmo id (`uuid5` a partir do nome), por isso scripts de demo podem usar ids conhecidos.
- **Idempotente:** pode rodar quantas vezes quiser, sem duplicar nada. **Só roda com `SEED_ENABLED=true`**, que nunca deve existir fora do desenvolvimento.

### Consultar disponibilidade

`GET /api/reservas/recursos/{id}/disponibilidade?day=AAAA-MM-DD` devolve três listas para o dia: `opening` (quando o recurso abre), `busy` (o que já está reservado) e `free` (o que está livre).

- O ocupado são as reservas `HELD` e `CONFIRMED`, os mesmos estados que o banco bloqueia. Então, um horário que aparece livre é um horário que o banco aceita.
- O ocupado mostra **só o horário**, nunca quem reservou. As horas que já passaram nunca aparecem como livres.
- O fuso vem de `LOCAL_TIMEZONE` (padrão `Europe/Lisbon`). O horário de funcionamento está em hora local, e o banco guarda as reservas em UTC. Entrou o pacote `tzdata` no `requirements.txt`, para o contentor conhecer os fusos.

### Criar reserva

`POST /api/reservas/reservas` com `{resource_id, start_at, end_at}` → `201`. Horário já ocupado → `409`.

- **O id e o email vêm do token (JWT)**, nunca do corpo do pedido. Campos extra, como `user_id` ou `status`, dão `422`.
- O recurso e a categoria têm de estar ativos (`404` caso contrário, até para o ADMIN).
- **Sem migração nova:** as tabelas `reservations` e `notifications` já existiam (migrações `0002` e `0003`). O `models.py` ganhou os modelos `Reservation` e `Notification`.

### Evitar reservas duplicadas

**Quem decide é o PostgreSQL**, e não o código. Por isso, o resultado é o mesmo com uma ou com várias réplicas do booking.

| Peça | Onde |
|---|---|
| Extensão `btree_gist` | migração `0001` do booking |
| Constraint de exclusão `reservations_no_overlap` (mesmo recurso + intervalos sobrepostos, para `HELD` e `CONFIRMED`) | migração `0002` |
| `CHECK` nos valores de `status`, para nenhum valor escapar da constraint | migração `0006` |
| A rota faz o `INSERT` direto, **sem `SELECT` antes**, e trata a violação como `409` | `app/routers/reservations.py` |

### Teste de concorrência (demo)

O script `backend/scripts/demo_concorrencia.py` faz login real, com 2FA, com a Ana e o admin, escolhe o primeiro horário livre da **Sala de Reunião B** e dispara vários pedidos **ao mesmo tempo**. O resultado tem de ser sempre **um `201` e o resto `409`**.

```bash
source ~/.venvs/slotup-e2e/bin/activate
set -a; source .env; set +a                                  # em infra/docker
DEMO_REQUESTS=2 python ../../backend/scripts/demo_concorrencia.py   # duas pessoas, um vencedor
python ../../backend/scripts/demo_concorrencia.py                   # 10 pedidos, continua só um
```

Depois do Nginx, é só apontar para ele: `BOOKING_URL=http://localhost:8080 python ...`.

### Como atualizar

1. **Acrescente ao seu `infra/docker/.env`** as linhas novas do `.env.example` (`SEED_ENABLED`, `SEED_TOTP_SECRET`, `SEED_USER_PASSWORD`). Gere o segredo com:
   `docker compose exec auth python -c "import pyotp; print(pyotp.random_base32())"`
2. Reconstrua e semeie, em `infra/docker`:

```bash
docker compose up -d --build
docker compose exec auth python -m app.seed
docker compose exec booking python -m app.seed
```

3. Para rodar os testes na sua máquina, reinstale as dependências do booking (entrou o `tzdata`): `pip install -r requirements-dev.txt`.

### Testes desta branch

- `pytest` do booking-service: **120 testes OK** (84 anteriores + 15 de disponibilidade + 21 de reservas), inclusive 8 pedidos simultâneos com só um vencedor.
- `pytest` do auth-service: **30 testes OK**.
- Demo de concorrência: 1 de 2 e 1 de 10 pedidos aceitos.

### Pendências e decisões em aberto

- **Aulas com vários lugares:** 3.ª entrega, se o grupo mantiver as aulas.
- **Reservas futuras** quando o admin muda o horário ou desativa um recurso: cancelar e notificar, ou impedir a mudança (continua em aberto desde a Sprint 2).
- **`HELD` expirado** continua a ocupar o horário até existir o job que o expira.
- **Estacionamento à noite:** as vagas fecham às 23:59 e as horas são múltiplas de 15 min, por isso a última reserva acaba às 23:45, e nenhuma reserva atravessa a meia-noite.
- **Worker de email (SMTP):** os pedidos ficam `PENDING` na tabela `notifications` até o worker existir.

## O que mudou na branch `dev-sprint2-feature/recursos`

## INFORMAÇÃO ABAIXO
*NOTA: ANTIGO (branches `dev-sprint2-feature/recursos`, `dev-sprint2-feature/categorias` e `merge-alembic`; se já leram, não precisam ler de novo)*
Segunda tarefa da Sprint 2 do backend: **Recursos** (mesa, sala, vaga, quadra de padel…), dentro do `booking-service`, com o horário de funcionamento de cada recurso.

### Rotas (prefixo `/api/reservas/recursos`)

| Método e rota | Quem | Para quê |
|---|---|---|
| `GET /` | usuário | lista os recursos ativos de categorias ativas, por categoria e nome. `?category_id=` filtra por categoria; `?include_inactive=true` inclui os desativados (só ADMIN) |
| `GET /{id}` | usuário | um recurso, com a categoria e o horário |
| `POST /` | ADMIN | cria `{category_id, name, resource_type, description?, capacity?, attributes?, schedule?}` → `201` |
| `PATCH /{id}` | ADMIN | altera só os campos enviados (inclusive mudar de categoria e `is_active`). O horário **não** muda aqui |
| `PUT /{id}/horarios` | ADMIN | substitui o horário inteiro: `{"rules": [...]}` |
| `DELETE /{id}` | ADMIN | apaga ou desativa (ver abaixo) |

### Regras

- **Nome único dentro da mesma categoria:** o mesmo nome em outra categoria é permitido. Quem garante é a restrição única do PostgreSQL, como nas categorias. Há um teste com 8 pedidos simultâneos: só um recebe `201`.
- **Normalização:** os espaços à volta do nome são removidos e o `resource_type` é guardado em minúsculas (`" SALA "` → `"sala"`).
- **Categoria:** se não existir, a resposta é `422`. Se estiver desativada, `409`.
- **Recurso desativado, ou de categoria desativada:** para o usuário comum, é como se não existisse (`404` e fora da lista). O ADMIN continua a vê-lo.
- **`DELETE`:** se o recurso **não** tem reservas nem entradas na fila de espera, é apagado de vez (`"action": "deleted"`). Se tem, é só desativado (`"action": "deactivated"`), para não quebrar o histórico.
- **`attributes`:** campo livre em JSON para extras, como `{"tem_projetor": true}`, com no máximo 4000 caracteres.

### Horário de funcionamento (tabela `availability_rules`)

- **Dia da semana na convenção do Python: `0` = segunda-feira … `6` = domingo.** Atenção: no PostgreSQL, o `EXTRACT(DOW ...)` usa `0` = domingo. Quem validar reservas contra o horário tem de usar a convenção do Python.
- **Sem horário no `POST`:** o recurso abre **todos os dias, das 08:00 às 20:00**. Com `"schedule": []`, o recurso fica sem horário, ou seja, fechado.
- **Pode haver vários intervalos no mesmo dia** (ex.: 09:00–13:00 e 14:00–18:00), mas sem sobreposição. O máximo é de 35 intervalos.
- **As horas são sem fuso horário** (`"09:00"`, e não `"09:00Z"`): é a hora local do complexo.

### Banco de dados

- **Sem migração nova.** As tabelas `resources` e `availability_rules` já existiam desde a migração `0001`. O `models.py` passou a mapeá-las, e as colunas foram conferidas contra a migração.
- **Arquivos novos ou alterados no booking:** `app/routers/resources.py`, `app/models.py` (`Resource` e `AvailabilityRule`), `app/schemas.py`, `app/main.py` e `tests/test_resources.py`.
- **No auth-service**, os arquivos `main.py`, `models.py` e `schemas.py` aparecem no histórico desta branch só porque perderam a quebra de linha no fim do arquivo. Não há mudança de código.

### Como atualizar

Em `infra/docker`:

```bash
git branch --show-current     # confirme que está na branch certa
docker compose up -d --build  # reconstrói as imagens com o código desta branch
```

**Sempre reconstrua as imagens depois de trocar de branch.** Os contentores rodam o código da última imagem construída, e não o da pasta. O `pytest` usa o código da pasta, por isso pode passar enquanto o Swagger ainda mostra a versão antiga.

### Testes desta branch

- `pytest` do booking-service: **84 testes OK** (36 anteriores + 48 de recursos).
- `pytest` do auth-service: **30 testes OK**.
- Testes manuais no Swagger: criar, nome repetido, visão de usuário × admin, desativar e reativar, trocar o horário e apagar.

### Para decidir na Sprint 3

- O que acontece com as **reservas futuras** quando o admin muda o horário ou desativa um recurso: cancelar e notificar por email, ou impedir a mudança.
- Trocar no `resources.py` a constante `HTTP_422_UNPROCESSABLE_ENTITY` pela nova `HTTP_422_UNPROCESSABLE_CONTENT`. É só o nome que mudou: o código devolvido continua sendo `422`.

## INFORMAÇÃO ABAIXO
*NOTA: ANTIGO (branches `dev-sprint2` (categorias) e `merge-alembic`; se já leram, não precisam ler de novo)*
## O que mudou na branch `dev-sprint2-feature/categorias`

Primeira tarefa da Sprint 2 do backend: **Categorias**, dentro do `booking-service`. Também foram corrigidos dois erros encontrados na revisão das migrações.

### Categorias (novo)

- **Rotas** (prefixo `/api/reservas`):
  - `GET /categorias`: qualquer usuário com login. Mostra só as categorias ativas, ordenadas por nome.
  - `GET /categorias/{id}`: uma categoria. Se estiver desativada, só o ADMIN a vê.
  - `POST /categorias`: só ADMIN. Cria `{name, description}`.
  - `PATCH /categorias/{id}`: só ADMIN. Altera só os campos enviados (`name`, `description`, `is_active`).
- **Não há `DELETE`.** Os recursos apontam para a categoria, e as reservas antigas apontam para os recursos. Apagar quebraria o histórico. Para tirar uma categoria do catálogo, o admin usa `PATCH {"is_active": false}`. Ela pode ser reativada depois.
- **Nome único sem diferenciar maiúsculas:** "Coworking" e "coworking" contam como a mesma categoria (resposta `409`). Os espaços à volta do nome são removidos.
- **Quem garante o nome único é o PostgreSQL, e não o código.** Com duas réplicas do booking, dois admins podiam criar o mesmo nome ao mesmo tempo: os dois fariam um `SELECT`, não encontrariam nada e os dois gravariam. Com um índice único no banco, só o primeiro `INSERT` passa. Há um teste com 8 pedidos simultâneos: 1 recebe `201` e 7 recebem `409`.
- **Arquivos novos:** `app/models.py` (tabela `categories`), `app/schemas.py` (formato dos pedidos e respostas), `app/routers/categories.py` (as rotas) e `tests/test_categories.py`.

### Migrações novas e corrigidas (booking)

- `0005`: troca o nome único de `categories` por um índice sobre `lower(name)` e adiciona a coluna `updated_at`.
- `0006`: adiciona um `CHECK` aos valores de `status` das reservas (`HELD`, `CONFIRMED`, `CANCELLED`).
  - **Por que era importante:** a proteção contra reservas sobrepostas só vale para `status IN ('HELD', 'CONFIRMED')`. Sem o `CHECK`, um valor mal escrito como `'confirmed'` (minúsculas) escapava da proteção e permitia duas reservas no mesmo horário. Os scripts SQL antigos tinham esse `CHECK`, mas ele se perdeu na passagem para o Alembic.
- `0004` (corrigida): o `downgrade` tinha `'Desposto'` em vez de `'Desporto'`, por isso a categoria Desporto não era apagada ao desfazer a migração. A `0004` ainda não está no `main`, por isso foi corrigida no próprio arquivo.

### Como atualizar

Em `infra/docker`:

```bash
docker compose up -d --build
```

O `booking-migrate` aplica a `0005` e a `0006` sozinho. Não é preciso apagar o banco.

### Testes desta branch

- `pytest` do booking-service: 36 testes OK (11 antigos + 25 das categorias).
- `pytest` do auth-service: 30 testes OK.
- Migrações testadas na ida e na volta: `alembic upgrade head`, `alembic downgrade 0004`, `alembic upgrade head`.


## INFORMACAO ABAIXO
*NOTA: ANTIGO (branch merge-alembic, se já leram, nn precisam ler de novo)*

## O que mudou na branch `merge-alembic`

Esta branch junta a **Sprint 1 do backend** (`dev-sprint1`) com a **migração da base de dados para Alembic** (`alembic_bd`). Ela é a base para a Sprint 2 do backend. Este resumo substitui a leitura dos commits um a um.

### Arquitetura (segue o diagrama de distribuição)

- **3 microserviços:**
  - `auth-service`: cadastro, login com 2FA, papéis e emissão do token JWT.
  - `booking-service`: recursos, reservas, fila de espera, notificações e worker.
  - `scheduling-service`: algoritmo CSP, **sem banco de dados**.
- **2 bancos:** `auth_db` (usuário `auth_user`) e `booking_db` (usuário `booking_user`).
- **Nomes antigos removidos:** `catalog_db`, `reservation_db`, `catalog_user` e `reservation_user` deixaram de existir. O catálogo (categorias e recursos) virou um módulo do booking.
- **Rotas:** o auth fica em `/api/auth` e o booking em `/api/reservas`. A rota antiga `/api/booking` foi trocada para seguir o diagrama.

### Banco de dados: agora com Alembic

- **As tabelas são criadas pelas migrações do Alembic**, e não mais por scripts SQL de arranque.
- O `infra/docker/db/init` tem agora **um único arquivo**, `01-roles-and-databases.sql`, que só cria os usuários e os bancos (vazios).
- **Removidos:** o `01-roles-and-databases.sh` e os `02-auth.sql`, `03-catalog.sql` e `04-reservation.sql`.
- **Por que `.sql` em vez de `.sh`:** no macOS o script bash falhava com `bad interpreter: Permission denied`. O `.sql` lê as senhas com o comando `\getenv` do psql e não depende de permissão de execução, por isso funciona igual em Mac, Windows e Linux.
- **Migrações atuais:**
  - auth `0001`: tabela `users`.
  - booking `0001`: extensão `btree_gist` e o catálogo (`categories`, `resources`, `availability_rules`).
  - booking `0002`: `reservations`, com proteção contra reservas sobrepostas, e `waitlist_entries`.
  - booking `0003`: `notifications`.
  - booking `0004`: as 3 categorias iniciais (Coworking, Estacionamento, Desporto).

### Notificações por email (decisão da reunião de 15/10)

- O email é enviado em **4 eventos**: fazer reserva, cancelar reserva, entrar na fila de espera e abrir vaga na fila de espera.
- **Padrão outbox:** o booking grava o pedido de email na tabela `notifications`, no `booking_db`, na mesma transação da reserva. Um **worker do booking** lê essa tabela e envia por **SMTP**.
- **No diagrama:** entrou a caixa externa "Servidor de email (SMTP)", ligada ao Booking. O texto do Booking passou a "recursos, reservas, fila, notificações, worker".
- **O email do usuário vem do token JWT** e é copiado para as reservas e para a fila (`user_email`). Assim, o booking não precisa consultar o auth: o auth fica fora do caminho crítico.
- **Estado atual:** a tabela já existe (migração `0003`). O worker e o envio ainda não estão implementados.

### Docker Compose

- Entraram dois contentores de uso único, `auth-migrate` e `booking-migrate`. Eles rodam `alembic upgrade head` e terminam. O auth e o booking **só sobem depois de as migrações terminarem sem erro**.
- Esses contentores são o equivalente a um `Job` do Kubernetes. Com várias réplicas, só um processo migra o banco, e não todas as réplicas ao mesmo tempo.
- Os `Dockerfile` do auth e do booking passaram a copiar a pasta `alembic/` e o `alembic.ini` para a imagem.
- **Senhas do `.env`: só letras e números.** Agora elas vão dentro de uma URL de conexão, e símbolos como `@`, `/`, `:` ou `#` quebram o endereço.

### Segurança do repositório

- O `.gitignore` não protegia a pasta `infra/docker/secrets/`, que guarda a **chave privada do JWT**. Agora protege, e também ignora `*.pem`, `.env`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `.DS_Store` e `._*`.
- **Antes de cada commit, confira o `git status`. Adicione os arquivos um por um e evite `git add .`.**

### Testes desta branch

- `e2e_smoke.py`: 15 de 15 OK. Cobre os serviços vivos, o registro, o login com 2FA, o token aceito no booking e os papéis.
- `pytest` do booking-service: 11 testes OK, contra o banco criado pelo Alembic.

## Início rápido

Pré-requisitos: Docker Desktop **aberto**, Python 3.12 ou superior e, no Windows, o Git Bash.

> **Já usou uma versão anterior do projeto?** Apague o banco antigo antes de subir. Ele foi criado com os scripts antigos e não é compatível com o Alembic:
> `cd infra/docker && docker compose down -v` (**apaga os dados locais**)

```bash
cd infra/docker

# 1) Senhas e administrador inicial: troque todos os "troque-me" (só letras e números)
cp .env.example .env

# 2) Chaves de desenvolvimento: JWT RS256 e chave de cifra do 2FA, na pasta secrets/ (fora do Git)
bash gen-secrets.sh

# 3) Construir e subir: banco, migrações, as 2 réplicas de cada serviço e o Nginx
docker compose up -d --build

# 4) Conferir: os 2 *-migrate devem estar "Exited (0)" e os outros 7 "healthy"
#    (db, auth-1, auth-2, booking-1, booking-2, scheduling, nginx)
docker compose ps -a

# 5) Dados de exemplo: admin do .env + ana@slotup.pt (2FA ativo) e 13 recursos
docker compose exec auth-1 python -m app.seed
docker compose exec booking-1 python -m app.seed
```

O sistema fica em **`http://localhost:8080`** (frontend e API, pelo Nginx).

Teste de ponta a ponta, que percorre o fluxo real entre os 3 serviços:

```bash
python3 -m venv ~/.venvs/slotup-e2e
source ~/.venvs/slotup-e2e/bin/activate      # Windows: ~/.venvs/slotup-e2e/Scripts/activate
pip install httpx pyotp
python ../../backend/scripts/e2e_smoke.py    # deve terminar com "Tudo certo."
```

Documentação interativa de cada API (Swagger), direto no servidor 1: `http://localhost:8001/docs` (auth), `:8002/docs` (booking) e `:8003/docs` (scheduling). O servidor 2 está em `:8011` e `:8012`.

## Estrutura do repositório

```
SlotUp/
├── backend/
│   ├── auth-service/          # cadastro, login com 2FA, papéis, JWT (+ alembic/)
│   ├── booking-service/       # recursos, reservas, fila, notificações (+ alembic/)
│   ├── scheduling-service/    # algoritmo CSP, sem banco
│   ├── scripts/e2e_smoke.py   # teste de ponta a ponta entre os 3 serviços
│   └── README.md              # guia do backend e do Alembic
├── frontend/
├── documentacao/
├── infra/
│   ├── docker/                # docker-compose, .env.example, db/init, gen-secrets.sh
│   │   └── README.md          # guia do ambiente Docker
│   └── k8s/                   # manifestos do Kubernetes
├── tests/
│   ├── fault-injection/       # testes de falhas
│   └── load/                  # testes de carga
└── README.md                  # este arquivo
```
## Onde ver mais detalhes

| Quero saber… | Leia |
|---|---|
| Como subir, parar e resetar o ambiente, conectar ao banco, resolver erros do Docker | [`infra/docker/README.md`](infra/docker/README.md) |
| Rotas, fluxo de login, decisões de segurança, testes, criar e rodar migrações do Alembic | [`backend/README.md`](backend/README.md) |

## Fluxo de branches

1. **`merge-alembic`:** Sprint 1 do backend + Alembic, já testada. É a base atual.
2. **`dev-sprint2`:** nasce da `merge-alembic` e leva as tarefas da Sprint 2 (categorias, recursos e listagem).
3. **Cada sprint seguinte** nasce da anterior, já testada.