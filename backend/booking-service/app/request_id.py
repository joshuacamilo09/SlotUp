"""O código de cada pedido (X-Request-ID): para encontrar nos logs tudo o que um pedido fez.

O Nginx cria o código e envia-o no cabeçalho X-Request-ID. Sem Nginx (ex.: nos testes),
criamos um aqui. O código:
  * aparece em TODAS as linhas de log feitas durante o pedido ("req=...");
  * volta ao navegador, no cabeçalho X-Request-ID e no corpo dos erros;
  * fica gravado no registo de auditoria (security_events.request_id).

Também regista uma linha por pedido (método, caminho, estado, duração) e apanha os erros
inesperados: em vez de um 500 sem explicação, o erro completo fica no log, com o código,
e o utilizador recebe o código para dar ao suporte.
"""
import contextvars
import logging
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse

# Uma "variável de contexto": cada pedido tem o seu valor, mesmo com vários pedidos ao
# mesmo tempo. É assim que um log, em qualquer parte do código, sabe de que pedido é.
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

log = logging.getLogger("pedidos")


class _RequestIdFilter(logging.Filter):
    """Acrescenta o código do pedido atual a cada linha de log."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def configurar_logs() -> None:
    """Formato dos logs do serviço: data, nível, origem, código do pedido e mensagem."""
    handler = logging.StreamHandler()
    handler.addFilter(_RequestIdFilter())
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s req=%(request_id)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)  # force: substitui o formato antigo


async def middleware_request_id(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex
    marcador = request_id_var.set(rid)
    inicio = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        # Um erro que nenhuma rota tratou: o traceback completo vai para o log, com o código
        log.exception("erro_inesperado metodo=%s caminho=%s", request.method, request.url.path)
        response = JSONResponse(
            status_code=500,
            content={"detail": "Ocorreu um erro inesperado. Se precisar de ajuda, indique o código.", "request_id": rid},
        )
    # Uma linha por pedido (menos as verificações de saúde, que chegam a cada poucos segundos)
    if not request.url.path.startswith("/health"):
        ms = round((time.perf_counter() - inicio) * 1000)
        nivel = logging.ERROR if response.status_code >= 500 else logging.WARNING if response.status_code >= 400 else logging.INFO
        log.log(nivel, "pedido metodo=%s caminho=%s estado=%s ms=%s",
                request.method, request.url.path, response.status_code, ms)
    response.headers["X-Request-ID"] = rid
    request_id_var.reset(marcador)  # o próximo pedido começa sem código
    return response