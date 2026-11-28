"""Заголовки безопасности и CSRF-защита.

CSP и SSRF — про разное, нужны оба:
  * SSRF-фильтр (app.core.ssrf) защищает СЕРВЕР: бэкенд не ходит по ссылкам пользователя
    во внутреннюю сеть (вебхуки, превью ссылок).
  * CSP защищает БРАУЗЕР: страница не выполнит внедрённый чужой скрипт (XSS).
    Для HTML-сайта CSP задаёт Next.js (frontend/src/proxy.ts). Бэкенд отдаёт JSON,
    поэтому ему достаточно строгой политики «ничего не загружать и не встраиваться».

CSRF возможен только там, где браузер сам подставляет учётные данные — то есть
при авторизации cookie. Запросы с Authorization / X-API-Key / X-Bot-Token браузер
сам не отправляет, поэтому их Origin не проверяется (иначе ломается API для
серверных интеграций и ботов).
"""
from fastapi import status
from fastapi.responses import JSONResponse
from starlette.requests import Request

from app.core.config import settings

TRUSTED_ORIGINS = (
    "https://vondic.ru",
    "https://www.vondic.ru",
    "https://api.vondic.ru",
    "https://webrtc.vondic.ru",
    "https://in.api.vondic.ru",
    "https://in.webrtc.vondic.ru",
    "https://vondic.knopusmedia.ru",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5000",
    "http://localhost:1420",
    "http://127.0.0.1:1420",
    "tauri://localhost",
)

API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
# Swagger UI / ReDoc грузят скрипты и стили с CDN — для них политика мягче.
DOCS_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.redoc.ly; "
    "worker-src 'self' blob:; frame-ancestors 'none'"
)
# HTML-страницы бэкенда (экран согласия OAuth): инлайн-стили/скрипты, шрифты Google,
# iframe со страницей входа; после submit — редирект на redirect_uri приложения.
PAGE_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: https:; "
    "connect-src 'self'; "
    "frame-src 'self' https://vondic.ru; "
    "form-action 'self' https: http://localhost:* http://127.0.0.1:*; "
    "frame-ancestors 'none'; base-uri 'self'"
)
DOCS_PATHS = ("/docs", "/redoc")
UNSAFE_METHODS = ("POST", "PUT", "PATCH", "DELETE")


def trusted_origins() -> tuple[str, ...]:
    extra = settings.FRONTEND_URL
    if extra and extra not in TRUSTED_ORIGINS:
        return TRUSTED_ORIGINS + (extra,)
    return TRUSTED_ORIGINS


def _origin_of(value: str) -> str:
    """https://vondic.ru/some/page → https://vondic.ru"""
    parts = value.split("/", 3)
    return "/".join(parts[:3]) if len(parts) >= 3 else value


def _uses_cookie_auth(request: Request) -> bool:
    headers = request.headers
    if headers.get("authorization") or headers.get("x-api-key") or headers.get("x-bot-token"):
        return False
    return bool(request.cookies.get("access_token") or request.cookies.get("refresh_token"))


def _has_valid_proxy_secret(request: Request) -> bool:
    secret = request.headers.get("x-vondic-proxy-secret") or request.headers.get("x-vondic-secret")
    configured = {s for s in (settings.SECRET_KEY, settings.VONDIC_PROXY_SECRET) if s}
    return bool(secret and secret in configured)


async def csrf_guard_middleware(request: Request, call_next):
    if request.method in UNSAFE_METHODS and _uses_cookie_auth(request):
        source = request.headers.get("origin") or request.headers.get("referer") or ""
        if source and _origin_of(source) not in trusted_origins() and not _has_valid_proxy_secret(request):
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "CSRF: запрос с недоверенного источника отклонён"},
            )
    return await call_next(request)


async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    path = request.scope.get("path", "")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if path.startswith("/static/"):
        return response
    if path.startswith(DOCS_PATHS):
        csp = DOCS_CSP
    elif response.headers.get("content-type", "").startswith("text/html"):
        csp = PAGE_CSP
    else:
        csp = API_CSP
    response.headers["Content-Security-Policy"] = csp
    return response
