"""Метаданные текущего HTTP-запроса (IP, User-Agent) для сервисного слоя.

Заполняется middleware в main.py, читается в AuthService при создании/обновлении сессии,
чтобы любой способ входа (пароль, Яндекс, Telegram, passkey, QR) записывал устройство.
"""
from __future__ import annotations

from contextvars import ContextVar

from starlette.requests import Request

_client_ip: ContextVar[str | None] = ContextVar("client_ip", default=None)
_user_agent: ContextVar[str | None] = ContextVar("user_agent", default=None)


def extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    real_ip = request.headers.get("x-real-ip")
    if real_ip and real_ip.strip():
        return real_ip.strip()
    return request.client.host if request.client else ""


def bind_request(request: Request) -> None:
    _client_ip.set(extract_client_ip(request) or None)
    ua = (request.headers.get("user-agent") or "").strip()
    _user_agent.set(ua[:512] or None)


def current_client_ip() -> str | None:
    return _client_ip.get()


def current_user_agent() -> str | None:
    return _user_agent.get()
