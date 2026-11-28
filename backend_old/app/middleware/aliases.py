"""Синонимы путей API.

- /api/<x>          → /api/v1/<x>   (старые клиенты без версии)
- /api/v2/<x>       → /api/v1/<x>   (v2 сервисного API = те же эндпоинты, что и v1)
- /api/v1/stories   → /api/v1/storis
- /api/bots/<x>     → /api/public/v1/bots/<x>
"""
from starlette.requests import Request


def resolve_alias(path: str) -> str:
    if path == "/api/bots" or path.startswith("/api/bots/"):
        return "/api/public/v1/bots" + path[len("/api/bots"):]
    if path.startswith("/api/v2/"):
        path = "/api/v1/" + path[len("/api/v2/"):]
    elif (
        path.startswith("/api/")
        and not path.startswith("/api/v1/")
        and not path.startswith("/api/public/")
    ):
        path = "/api/v1/" + path[len("/api/"):]

    if path == "/api/v1/stories" or path.startswith("/api/v1/stories/"):
        path = "/api/v1/storis" + path[len("/api/v1/stories"):]
    return path


async def path_alias_middleware(request: Request, call_next):
    request.scope["path"] = resolve_alias(request.scope["path"])
    return await call_next(request)
