"""HTTP middleware приложения. Порядок подключения — в register_middleware()."""
from fastapi import FastAPI

from app.middleware.aliases import path_alias_middleware
from app.middleware.security import csrf_guard_middleware, security_headers_middleware
from app.core.request_context import bind_request


async def request_context_middleware(request, call_next):
    """Сохраняет IP и User-Agent клиента для привязки сессий к устройствам."""
    bind_request(request)
    return await call_next(request)


def register_middleware(app: FastAPI) -> None:
    # Starlette выполняет middleware в порядке, обратном регистрации:
    # aliases → csrf → security headers → request context → обработчик.
    app.middleware("http")(request_context_middleware)
    app.middleware("http")(security_headers_middleware)
    app.middleware("http")(csrf_guard_middleware)
    app.middleware("http")(path_alias_middleware)
