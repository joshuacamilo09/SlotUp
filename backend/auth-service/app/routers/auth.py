import logging
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.config import Settings, get_settings
from app.database import get_db
from app.dependencies import current_user, pre_auth_user
from app.models import PasswordResetToken ,User
from app.schemas import (
    CodeIn,
    LoginIn,
    PasswordChangeIn,
    PasswordResetIn,
    PreAuthOut,
    RegisterIn,
    TokenOut,
    TotpSetupOut,
    UserOut,
)
from app.security import(
    burn_password_time,
    create_token,
    decrypt_totp_secret,
    encrypt_totp_secret,
    hash_password,
    hash_reset_token,
    match_totp_step,
    new_totp_secret,
    provisioning_uri,
    verify_password,
)
from app import audit
from app.audit import registar_evento

log = logging.getLogger("auth.security") 
router = APIRouter(prefix="/api/auth", tags=["auth"])

INVALID_CREDENTIALS = HTTPException(status.HTTP_401_UNAUTHORIZED, "Email ou password inválidos")
INVALID_CODE = HTTPException(status.HTTP_401_UNAUTHORIZED, "Código inválido")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_not_locked(user: User) -> None:
    """Conta bloqueada? Então 429, mesmo com a password ou o código certos."""
    if user.locked_until and user.locked_until > _now():
        retry = int((user.locked_until - _now()).total_seconds()) + 1
        minutes = -(-retry // 60)  # arredonda para cima: 61 s -> 2 min
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Conta bloqueada por demasiadas tentativas falhadas. Tente daqui a {minutes} min.",
            headers={"Retry-After": str(retry)},
        )


def _register_failure(db: Session, user: User, settings: Settings, request: Request, event: str, **details) -> None:
    """Conta uma tentativa falhada (password ou código), regista o evento e bloqueia a conta
    se passar o limite.

    O incremento é feito na própria base de dados (atómico), por isso funciona
    mesmo com várias réplicas do serviço a receber tentativas ao mesmo tempo.
    Os eventos ficam na mesma transação do contador: ou fica tudo, ou nada.
    """
    attempts = db.execute(
        update(User)
        .where(User.id == user.id)
        .values(failed_login_attempts=User.failed_login_attempts + 1)
        .returning(User.failed_login_attempts)
    ).scalar_one()
    registar_evento(db, request, event, user_id=user.id, user_email=user.email, tentativas=attempts, **details)
    if attempts >= settings.max_failed_attempts:
        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                locked_until=_now() + timedelta(minutes=settings.lock_minutes),
                failed_login_attempts=0,
            )
        )
        registar_evento(db, request, audit.ACCOUNT_LOCKED, user_id=user.id, user_email=user.email,
                        minutos=settings.lock_minutes)
        log.warning("conta_bloqueada user_id=%s minutos=%s", user.id, settings.lock_minutes)
    db.commit()


def _consume_totp(db: Session, user: User, code: str, settings: Settings, request: Request) -> None:
    """Valida o código TOTP e marca o passo como usado. Lança 401 se falhar.

    Em caso de sucesso NÃO faz commit: quem chama termina a transação.
    """
    _ensure_not_locked(user)
    secret = decrypt_totp_secret(settings, user.totp_secret_encrypted, user.id)
    step = match_totp_step(secret, code)
    accepted = False
    if step is not None:
        # Só aceita se o passo for mais recente que o último usado. O UPDATE
        # condicional é atómico: duas réplicas não aceitam o mesmo código duas vezes.
        result = db.execute(
            update(User)
            .where(
                User.id == user.id,
                or_(User.totp_last_used_step.is_(None), User.totp_last_used_step < step),
            )
            .values(totp_last_used_step=step)
        )
        accepted = result.rowcount == 1
    if not accepted:
        _register_failure(db, user, settings, request, audit.LOGIN_FAILED, motivo="codigo_2fa")
        raise INVALID_CODE


def _issue_access_token(db: Session, user: User, settings: Settings) -> TokenOut:
    db.execute(
        update(User).where(User.id == user.id).values(failed_login_attempts=0, locked_until=None)
    )
    db.commit()
    db.refresh(user)  # lê a session_version atual (pode ter acabado de subir)
    token = create_token(
        settings,
        subject=user.id,
        typ="access",
        minutes=settings.access_token_minutes,
        claims={"email": user.email, "role": user.role, "sv": user.session_version},
    )
    return TokenOut(access_token=token, expires_in=settings.access_token_minutes * 60)


# --------------------------------------------------------------------------- registo e login
@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(request: Request, body: RegisterIn, db: Session = Depends(get_db)) -> User:
    user = User(
        name=body.name.strip(),
        email=body.email.lower(),
        password_hash=hash_password(body.password),
    )
    db.add(user)
    try:
        db.flush()  # o INSERT vai já: o id fica conhecido, e um email repetido dá erro aqui
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Este email já está registado") from None
    registar_evento(db, request, audit.REGISTER, user_id=user.id, user_email=user.email)
    db.commit()
    return user


@router.post("/login", response_model=PreAuthOut)
def login(
    request: Request,
    body: LoginIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PreAuthOut:
    """Passo 1: email + password. Devolve um token temporário para o passo 2 (2FA)."""
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        burn_password_time(body.password)
        # Regista também o email que não existe: ajuda a ver erros de escrita e ataques
        registar_evento(db, request, audit.LOGIN_FAILED, user_email=email, motivo="email_desconhecido")
        db.commit()
        raise INVALID_CREDENTIALS
    try:
        _ensure_not_locked(user)
    except HTTPException:
        # O suporte vê que a pessoa tentou entrar com a conta bloqueada
        registar_evento(db, request, audit.LOGIN_REJECTED_LOCKED, user_id=user.id, user_email=user.email)
        db.commit()
        raise
    if not user.is_active or not verify_password(user.password_hash, body.password):
        motivo = "conta_inativa" if not user.is_active else "password"
        _register_failure(db, user, settings, request, audit.LOGIN_FAILED, motivo=motivo)
        raise INVALID_CREDENTIALS

    stage = "verify" if user.two_fa_enabled else "setup"
    token = create_token(
        settings,
        subject=user.id,
        typ="pre_auth",
        minutes=settings.pre_auth_token_minutes,
        claims={"stage": stage, "sv": user.session_version},
    )
    return PreAuthOut(
        status="MFA_REQUIRED" if user.two_fa_enabled else "MFA_SETUP_REQUIRED",
        pre_auth_token=token,
        expires_in=settings.pre_auth_token_minutes * 60,
    )


# --------------------------------------------------------------------------- 2FA
@router.post("/2fa/setup", response_model=TotpSetupOut)
def setup_2fa(
    user: User = Depends(pre_auth_user("setup")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TotpSetupOut:
    """Gera o segredo TOTP. O frontend mostra o QR code a partir do otpauth_uri."""
    if user.two_fa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "O 2FA já está ativo")
    if user.totp_secret_encrypted:
        # Já existe um segredo ainda não confirmado: reutiliza (ex.: o utilizador recarregou a página)
        secret = decrypt_totp_secret(settings, user.totp_secret_encrypted, user.id)
    else:
        secret = new_totp_secret()
        user.totp_secret_encrypted = encrypt_totp_secret(settings, secret, user.id)
        db.commit()
    return TotpSetupOut(secret=secret, otpauth_uri=provisioning_uri(secret, user.email, settings.totp_issuer))


@router.post("/2fa/enable", response_model=TokenOut)
def enable_2fa(
    request: Request,
    body: CodeIn,
    user: User = Depends(pre_auth_user("setup")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenOut:
    """Confirma o primeiro código, ativa o 2FA e conclui o login."""
    if user.two_fa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "O 2FA já está ativo")
    if not user.totp_secret_encrypted:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Chame primeiro /2fa/setup")
    _consume_totp(db, user, body.code, settings, request)
    db.execute(update(User).where(User.id == user.id).values(two_fa_enabled=True))
    registar_evento(db, request, audit.TWO_FA_ENABLED, user_id=user.id, user_email=user.email)
    registar_evento(db, request, audit.LOGIN_OK, user_id=user.id, user_email=user.email)
    log.info("2fa_ativado user_id=%s", user.id)
    return _issue_access_token(db, user, settings)  # faz o commit: a ativação e os eventos juntos


@router.post("/2fa/verify", response_model=TokenOut)
def verify_2fa(
    request: Request,
    body: CodeIn,
    user: User = Depends(pre_auth_user("verify")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenOut:
    """Passo 2 do login: valida o código da app Authenticator e devolve o token de acesso."""
    if not user.two_fa_enabled or not user.totp_secret_encrypted:
        raise HTTPException(status.HTTP_409_CONFLICT, "O 2FA não está ativo")
    _consume_totp(db, user, body.code, settings, request)
    registar_evento(db, request, audit.LOGIN_OK, user_id=user.id, user_email=user.email)
    return _issue_access_token(db, user, settings)


# --------------------------------------------------------------------------- perfil
@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user


# --------------------------------------------------------------------------- trocar a palavra-passe
WRONG_CURRENT_PASSWORD = HTTPException(status.HTTP_401_UNAUTHORIZED, "A palavra-passe atual está errada")


@router.post("/password/change", response_model=TokenOut)
def change_password(
    request: Request,
    body: PasswordChangeIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenOut:
    """Troca a palavra-passe de quem tem sessão iniciada.

    * Pede a palavra-passe atual: um token roubado não chega para a mudar. Errar conta
      para o limite de tentativas (5 erros bloqueiam a conta).
    * Termina as outras sessões no auth: a session_version sobe e os tokens antigos
      deixam de valer. No booking, que só valida a assinatura, um token antigo ainda
      vale até expirar (no máximo 30 min).
    * Devolve um token novo, para esta sessão continuar.
    """
    _ensure_not_locked(user)
    if not verify_password(user.password_hash, body.current_password):
        _register_failure(db, user, settings, request, audit.PASSWORD_CHANGE_FAILED)
        raise WRONG_CURRENT_PASSWORD
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A palavra-passe nova tem de ser diferente da atual")

    db.execute(
        update(User)
        .where(User.id == user.id)
        .values(password_hash=hash_password(body.new_password), session_version=User.session_version + 1)
    )
    registar_evento(db, request, audit.PASSWORD_CHANGED, user_id=user.id, user_email=user.email)
    log.info("password_trocada user_id=%s", user.id)
    return _issue_access_token(db, user, settings)  # faz o commit e zera o contador de falhas

# --------------------------------------------------------------------------- redefinir a palavra-passe
INVALID_RESET_TOKEN = HTTPException(status.HTTP_400_BAD_REQUEST, "Token inválido ou expirado")

@router.post("/password/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(request: Request, body: PasswordResetIn, db: Session = Depends(get_db)) -> None:
    """Rota pública: troca a palavra-passe com o token que o admin entregou.

    * Um só UPDATE atómico gasta o token: só passa se existir, não estiver usado e não tiver
      expirado. Com dois pedidos ao mesmo tempo (até em réplicas diferentes), só um consegue.
    * Token errado, já usado ou expirado: sempre a mesma resposta, para não dar pistas.
    * Desbloqueia a conta (contador de falhas a zero). O 2FA continua igual e obrigatório.
    * Termina as sessões abertas (session_version sobe).
    """
    user_id = db.scalar(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == hash_reset_token(body.token),
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > func.now(),
        )
        .values(used_at=func.now())
        .returning(PasswordResetToken.user_id)
    )
    if user_id is None:
        db.rollback()
        registar_evento(db, request, audit.PASSWORD_RESET_INVALID)
        db.commit()
        log.warning("password_reset_token_invalido")
        raise INVALID_RESET_TOKEN

    db.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            password_hash=hash_password(body.new_password),
            failed_login_attempts=0,
            locked_until=None,
            session_version=User.session_version + 1,  # termina as sessões abertas
        )
    )
    registar_evento(db, request, audit.PASSWORD_RESET_USED, user_id=user_id)
    db.commit()
    log.info("password_redefinida user_id=%s", user_id)