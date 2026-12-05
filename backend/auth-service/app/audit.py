"""Registo de auditoria: os eventos de segurança, guardados na tabela security_events.

Serve para o suporte e para a segurança: "o que aconteceu a este utilizador, quando e
de onde?". Por exemplo, um cliente noutro país que não consegue entrar: vê-se se errou
a palavra-passe, se a conta ficou bloqueada, ou se o código do 2FA foi recusado.

Nunca se guardam palavras-passe, tokens nem códigos do 2FA, nem nos details.
"""
import logging
import uuid

from fastapi import Request
from sqlalchemy.orm import Session
from prometheus_client import Counter

from app.models import SecurityEvent
from app.request_id import request_id_var

log = logging.getLogger("auth.auditoria")

# Métrica: quantos eventos de cada tipo. Um pico de LOGIN_FAILED no Grafana é o sinal de um
# ataque de força bruta; a tabela de auditoria diz depois que contas e de que IPs.
# Conta a tentativa: se a transação for desfeita depois, o contador não volta atrás.
EVENTOS = Counter("slotup_eventos_seguranca_total", "Eventos de segurança registados na auditoria", ["event"])

# Os tipos de evento. Constantes, para um erro de escrita dar erro no Python, e não
# um evento com um nome diferente na tabela.
REGISTER = "REGISTER"                                    # conta criada
LOGIN_OK = "LOGIN_OK"                                    # login completo (com o 2FA)
LOGIN_FAILED = "LOGIN_FAILED"                            # palavra-passe ou código errados (motivo nos details)
LOGIN_REJECTED_LOCKED = "LOGIN_REJECTED_LOCKED"          # tentou entrar com a conta bloqueada
ACCOUNT_LOCKED = "ACCOUNT_LOCKED"                        # a conta acabou de ser bloqueada
TWO_FA_ENABLED = "TWO_FA_ENABLED"                        # 2FA configurado
TWO_FA_RESET = "TWO_FA_RESET"                            # o admin repôs o 2FA
PASSWORD_CHANGED = "PASSWORD_CHANGED"                    # o próprio trocou a palavra-passe
PASSWORD_CHANGE_FAILED = "PASSWORD_CHANGE_FAILED"        # errou a palavra-passe atual
PASSWORD_RESET_REQUESTED = "PASSWORD_RESET_REQUESTED"    # o admin gerou um token de redefinição
PASSWORD_RESET_USED = "PASSWORD_RESET_USED"              # o utilizador redefiniu com o token
PASSWORD_RESET_INVALID = "PASSWORD_RESET_INVALID"        # token errado, usado ou expirado
ROLE_CHANGED = "ROLE_CHANGED"                            # o admin mudou o papel de alguém


def _origem(request: Request | None) -> dict:
    """De onde veio o pedido: IP, navegador e o código do pedido."""
    if request is None:
        return {}
    # Atrás do Nginx, quem liga ao serviço é o Nginx: o IP do utilizador vem no X-Real-IP,
    # que o Nginx escreve. Sem o cabeçalho (ex.: nos testes), fica o IP de quem ligou.
    ip = request.headers.get("x-real-ip") or (request.client.host if request.client else None)
    agente = request.headers.get("user-agent")
    return {
        "ip": ip,
        "user_agent": agente[:300] if agente else None,  # corta: um cabeçalho gigante não enche a tabela
        "request_id": None if request_id_var.get() == "-" else request_id_var.get(),
    }


def registar_evento(
    db: Session,
    request: Request | None,
    event: str,
    *,
    user_id: uuid.UUID | None = None,
    user_email: str | None = None,
    actor_id: uuid.UUID | None = None,
    **details,
) -> None:
    """Acrescenta um evento à transação atual. NÃO faz commit.

    Fica na mesma transação da ação: se a troca de palavra-passe for gravada, o evento
    também é; se a ação falhar e for desfeita, o evento é desfeito junto.
    Os argumentos extra (ex.: motivo="password") vão para a coluna details.
    """
    db.add(SecurityEvent(
        event=event, user_id=user_id, user_email=user_email, actor_id=actor_id,
        details=details, **_origem(request),
    ))
    EVENTOS.labels(event=event).inc()
    log.info("auditoria evento=%s user_id=%s actor_id=%s", event, user_id, actor_id)