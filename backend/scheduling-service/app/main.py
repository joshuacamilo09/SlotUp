import logging  # noqa: F401  (os módulos do serviço usam o logging; o formato vem do configurar_logs)

from fastapi import FastAPI
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.request_id import configurar_logs, middleware_request_id
from app.routers import health, plan

# Logs com o código do pedido (req=...), o mesmo que o booking envia no X-Request-ID:
# um "Planear o meu dia" pode ser seguido do Nginx até ao CSP com um só código
configurar_logs()

# Serviço interno: só o booking-service lhe fala (não passa pelo Nginx).
app = FastAPI(
    title="SlotUp · scheduling-service (CSP)",
    description=(
        "Planeador do SlotUp: monta o plano do dia (`mode=plan`) ou sugere horários para uma "
        "atividade (`mode=suggest`). Interno: só o booking chama. Contrato completo no README.md do serviço."
    ),
    version="1.0.0",
)
app.include_router(health.router)
app.include_router(plan.router)

# O código do pedido, a linha de log de cada pedido e as métricas (app/request_id.py)
app.middleware("http")(middleware_request_id)


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Métricas para o Prometheus. Só o Prometheus, dentro do cluster, lhe chega."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)