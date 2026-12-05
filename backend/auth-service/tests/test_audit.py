"""Registo de auditoria (security_events): quem, o quê, quando e de onde.

Os testes correm no auth_test e não apagam eventos (o trigger não deixa). Cada teste
usa um utilizador novo, com um email único, e só olha para os eventos dele.
"""
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.database import SessionLocal
from app.models import SecurityEvent
from tests.conftest import PASSWORD, bearer, full_login, get_user, new_email, set_role

WRONG = "errada-errada-1"


def _eventos(email: str) -> list[SecurityEvent]:
    """Os eventos de um email, pela ordem em que aconteceram."""
    with SessionLocal() as db:
        return list(db.scalars(
            select(SecurityEvent).where(SecurityEvent.user_email == email).order_by(SecurityEvent.id)
        ))


def _tipos(email: str) -> list[str]:
    return [e.event for e in _eventos(email)]


def _login(client, email, password, **kwargs):
    return client.post("/api/auth/login", json={"email": email, "password": password}, **kwargs)


@pytest.fixture
def admin(client, user_with_2fa):
    """Um administrador com sessão iniciada (o utilizador com 2FA, promovido no banco)."""
    set_role(user_with_2fa["email"], "ADMIN")
    return user_with_2fa


# --------------------------------------------------------------------------- eventos das rotas
def test_registo_e_primeiro_login(client, user_with_2fa):
    assert _tipos(user_with_2fa["email"]) == ["REGISTER", "TWO_FA_ENABLED", "LOGIN_OK"]


def test_password_errada(client, registered):
    _login(client, registered, WRONG)
    [evento] = [e for e in _eventos(registered) if e.event == "LOGIN_FAILED"]
    assert evento.details == {"motivo": "password", "tentativas": 1}
    assert evento.user_id == get_user(registered).id


def test_email_desconhecido_tambem_fica_registado(client):
    email = new_email()  # nunca foi registado
    _login(client, email, WRONG)
    [evento] = _eventos(email)
    assert (evento.event, evento.details["motivo"], evento.user_id) == ("LOGIN_FAILED", "email_desconhecido", None)


def test_bloqueio_e_tentativa_com_a_conta_bloqueada(client, registered):
    for _ in range(5):
        _login(client, registered, WRONG)
    assert _login(client, registered, PASSWORD).status_code == 429
    tipos = _tipos(registered)
    assert tipos.count("LOGIN_FAILED") == 5
    assert tipos[-2:] == ["ACCOUNT_LOCKED", "LOGIN_REJECTED_LOCKED"]


def test_troca_de_password(client, user_with_2fa):
    r = client.post(
        "/api/auth/password/change",
        json={"current_password": PASSWORD, "new_password": "uma-password-nova-456"},
        headers=bearer(user_with_2fa["token"]),
    )
    assert r.status_code == 200
    assert _tipos(user_with_2fa["email"])[-1] == "PASSWORD_CHANGED"


def test_admin_repoe_o_2fa_e_fica_registado_quem_foi(client, admin):
    alvo = new_email()
    client.post("/api/auth/register", json={"name": "Alvo", "email": alvo, "password": PASSWORD})
    alvo_id = get_user(alvo).id
    r = client.post(f"/api/auth/users/{alvo_id}/2fa/reset", headers=bearer(admin["token"]))
    assert r.status_code == 204
    evento = _eventos(alvo)[-1]
    assert evento.event == "TWO_FA_RESET"
    assert evento.actor_id == get_user(admin["email"]).id  # quem fez: o admin


def test_guarda_o_codigo_do_pedido(client, registered):
    rid = "teste" + "0" * 27  # 32 caracteres, como os do Nginx
    _login(client, registered, WRONG, headers={"X-Request-ID": rid})
    assert _eventos(registered)[-1].request_id == rid


def test_nunca_guarda_a_password(client, registered):
    _login(client, registered, WRONG)
    for evento in _eventos(registered):
        assert WRONG not in str(evento.details)


# --------------------------------------------------------------------------- só de acrescentar
@pytest.mark.parametrize("sql", [
    "UPDATE security_events SET event = 'ALTERADO'",
    "DELETE FROM security_events",
    "TRUNCATE security_events",
])
def test_o_registo_nao_se_altera_nem_se_apaga(client, registered, sql):
    _login(client, registered, WRONG)  # garante pelo menos uma linha para o UPDATE e o DELETE
    with SessionLocal() as db:
        with pytest.raises(DBAPIError, match="só aceita INSERT"):
            db.execute(text(sql))
        db.rollback()


# --------------------------------------------------------------------------- a rota de consulta
def test_so_o_admin_consulta(client, user_with_2fa):
    r = client.get("/api/auth/auditoria", headers=bearer(user_with_2fa["token"]))
    assert r.status_code == 403


def test_admin_filtra_por_email(client, admin):
    # Um utilizador à parte: o admin já tem os eventos do próprio login
    outro = new_email()
    client.post("/api/auth/register", json={"name": "Outro", "email": outro, "password": PASSWORD})
    _login(client, outro, WRONG)
    r = client.get("/api/auth/auditoria", params={"email": outro}, headers=bearer(admin["token"]))
    assert r.status_code == 200
    eventos = r.json()
    assert [e["event"] for e in eventos] == ["LOGIN_FAILED", "REGISTER"]  # o mais recente primeiro
    assert r.headers["X-Total-Count"] == "2"
    assert all(e["user_email"] == outro for e in eventos)