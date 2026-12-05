"""Consulta do registo de auditoria. Só ADMIN.

GET /api/auth/auditoria?email=...&event=...&request_id=...&desde=...&ate=...

Para o suporte: "o que aconteceu a esta pessoa?" (filtro por email) ou "o que foi
este erro?" (filtro pelo código do pedido, que basta dar pelos primeiros caracteres).
O total vai no cabeçalho X-Total-Count, como nas listas do booking.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_admin
from app.models import SecurityEvent, User
from app.schemas import SecurityEventOut

router = APIRouter(prefix="/api/auth/auditoria", tags=["admin"])


@router.get("", response_model=list[SecurityEventOut])
def list_events(
    response: Response,
    email: str | None = Query(None, max_length=255, description="Email exato (não diferencia maiúsculas)"),
    event: str | None = Query(None, max_length=40, description="Tipo de evento, ex.: PASSWORD_CHANGED"),
    request_id: str | None = Query(None, max_length=64, description="Código do pedido, ou só o início (ex.: 8 caracteres)"),
    desde: datetime | None = Query(None, description="A partir desta data e hora"),
    ate: datetime | None = Query(None, description="Antes desta data e hora"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SecurityEvent]:
    query = select(SecurityEvent)
    if email:
        query = query.where(func.lower(SecurityEvent.user_email) == email.strip().lower())
    if event:
        query = query.where(SecurityEvent.event == event.strip().upper())
    if request_id:
        # startswith = LIKE 'abc%'. autoescape: um "%" escrito no filtro é só um carácter, e não um curinga
        query = query.where(SecurityEvent.request_id.startswith(request_id.strip().lower(), autoescape=True))
    if desde:
        query = query.where(SecurityEvent.created_at >= desde)
    if ate:
        query = query.where(SecurityEvent.created_at < ate)

    total = db.scalar(select(func.count()).select_from(query.subquery()))
    response.headers["X-Total-Count"] = str(total)
    # O mais recente primeiro; o id desempata eventos do mesmo instante
    query = query.order_by(SecurityEvent.created_at.desc(), SecurityEvent.id.desc()).limit(limit).offset(offset)
    return list(db.scalars(query))