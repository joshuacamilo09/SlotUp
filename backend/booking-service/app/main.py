import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.config import get_settings
from app.routers import availability, categories, health, planner, reservations, resources, session_check, waitlist
from app.scheduling_client import SchedulingIndisponivel

from app.request_id import configurar_logs, middleware_request_id, request_id_var  # noqa: E402

configurar_logs()
log = logging.getLogger("booking")

app = FastAPI(title="SlotUp · booking-service")
app.include_router(health.router)
app.include_router(categories.router)
app.include_router(resources.router)
app.include_router(availability.router)
app.include_router(reservations.router)
app.include_router(waitlist.router)
app.include_router(session_check.router)
app.include_router(planner.router)
@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Métricas para o Prometheus (formato de texto dele). Não passa pelo Nginx:
    só o Prometheus, dentro do cluster, lhe chega."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
# O código do pedido, a linha de log de cada pedido e os erros inesperados (app/request_id.py)
app.middleware("http")(middleware_request_id)

@app.middleware("http")
async def served_by_header(request: Request, call_next):
    """Cabeçalho X-Served-By em todas as respostas: mostra que réplica atendeu o pedido.

    Útil na demo das réplicas e do failover: no DevTools do browser (separador Rede)
    ou com curl -i vê-se cada pedido a cair no servidor 1 ou no servidor 2.
    """
    # Um middleware corre em TODOS os pedidos: o call_next passa o pedido à rota
    # e devolve a resposta, à qual acrescentamos o cabeçalho antes de a enviar.
    response = await call_next(request)
    response.headers["X-Served-By"] = get_settings().instance_name
    return response

@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
async def database_unavailable(_: Request, exc: Exception) -> JSONResponse:
    """BD em baixo ou a trocar de primário (failover): 503 em vez de 500.

    Um 503 diz ao cliente "tente outra vez daqui a pouco" e conta como falha
    temporária nas métricas, em vez de parecer um bug do serviço.
    """
    log.error("base_de_dados_indisponivel erro=%s", exc.__class__.__name__)
    return JSONResponse(
        status_code=503,
        content={"detail": "Base de dados temporariamente indisponível", "request_id": request_id_var.get()},
        headers={"Retry-After": "5"},
    )

@app.exception_handler(SchedulingIndisponivel)
async def scheduling_unavailable(_: Request, exc: SchedulingIndisponivel) -> JSONResponse:
    """Plano B: o planeador (scheduling) não respondeu. 503 em vez de 500.

    Só o "Planear o meu dia" depende do scheduling; reservar uma a uma continua a funcionar.
    """
    return JSONResponse(
        status_code=503,
        content={"detail": "O planeador está indisponível. Pode reservar as atividades uma a uma."},
        headers={"Retry-After": "5"},
    )