"""Авторизация для Django Bolt: сессии, X-API-Key, OAuth 2.0 токены, Bot токены.

Особенности:
- Быстрый поиск сессии по SHA-256 токена (с кэшированием в Redis по ключу `session:{sha256}`).
- Ограничение API-ключей и OAuth-токенов через `API_KEY_FORBIDDEN_PREFIXES`.
- Кэширование авторизации ботов (`bot_token:{sha256} -> bot_id`).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Optional

from django.core.cache import cache
from django_bolt import Request
from django_bolt.exceptions import HTTPException

from apps.accounts.models import UserSession, VondicUser

OAUTH_ACCESS_TOKEN_PREFIX = "vnd_oa_"

API_KEY_FORBIDDEN_PREFIXES = (
    "/api/v1/auth/",
    "/api/v1/users/buy-premium",
    "/api/v1/users/gift-premium",
    "/api/v1/users/delete",
    "/api/v1/users/admin",
    "/api/public/v1/account/api-key",
    "/api/public/v1/account/developer",
)
API_KEY_ALLOWED_EXCEPTIONS = ("/api/v1/auth/me",)


@dataclass
class AuthResult:
    user: VondicUser
    method: str  # "session" | "oauth" | "api_key"
    scopes: tuple[str, ...] = ()


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def extract_bearer_or_cookie(request: Request) -> Optional[str]:
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
        if token:
            return token
    token = request.query_params.get("access_token")
    if token:
        return token.strip()
    token = request.cookies.get("access_token")
    if token:
        return token.strip()
    return None


def extract_bot_token(request: Request) -> Optional[str]:
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bot "):
        return auth[4:].strip()
    header = request.headers.get("x-bot-token", "")
    if header:
        return header.strip()
    return None


def _is_api_key_forbidden(path: str, method: str) -> bool:
    if path in API_KEY_ALLOWED_EXCEPTIONS:
        return False
    if method.upper() == "DELETE" and path.rstrip("/") == "/api/v1/users":
        return True
    return any(path.startswith(p) for p in API_KEY_FORBIDDEN_PREFIXES)


def _check_user_state(user: VondicUser) -> VondicUser:
    if user.is_blocked:
        raise HTTPException(status_code=403, detail="Аккаунт заблокирован администратором")
    if user.is_blocked_system:
        raise HTTPException(status_code=403, detail="Аккаунт временно заблокирован системой безопасности")
    return user


async def authenticate_request(request: Request) -> AuthResult:
    """Единая точка проверки авторизации для эндпоинтов Django Bolt."""
    token = extract_bearer_or_cookie(request)
    api_key = request.headers.get("x-api-key", "").strip()
    path = request.path

    if not token and not api_key:
        raise HTTPException(
            status_code=401,
            detail="Требуется авторизация: токен сессии или заголовок X-API-Key",
        )

    # 1. OAuth 2.0 access token (хранится в Redis по ключу `oauth:token:{token}`)
    if token and token.startswith(OAUTH_ACCESS_TOKEN_PREFIX):
        raw = cache.get(f"oauth:token:{token}")
        if raw:
            data = json.loads(raw) if isinstance(raw, str) else raw
            user = await VondicUser.objects.filter(id=data["user_id"]).afirst()
            if user:
                if _is_api_key_forbidden(path, request.method):
                    raise HTTPException(
                        status_code=403,
                        detail="Это действие недоступно стороннему приложению",
                    )
                scopes = tuple(s for s in (data.get("scope") or "").split() if s)
                return AuthResult(user=_check_user_state(user), method="oauth", scopes=scopes)

    # 2. Сессионный токен пользователя (Redis cache -> PostgreSQL `user_sessions`)
    if token:
        token_hash = sha256_hex(token)
        cached_uid = cache.get(f"session:{token_hash}")
        if cached_uid:
            user = await VondicUser.objects.filter(id=cached_uid).afirst()
            if user:
                return AuthResult(user=_check_user_state(user), method="session")

        session = (
            await UserSession.objects.select_related("user")
            .filter(access_token_sha256=token_hash)
            .afirst()
        )
        if session and not session.is_expired():
            cache.set(f"session:{token_hash}", session.user_id, timeout=300)
            return AuthResult(user=_check_user_state(session.user), method="session")

    # 3. API-ключ разработчика (`X-API-Key` или `Authorization: Bearer <api_key>`)
    candidate_key = api_key or token
    if candidate_key:
        key_hash = sha256_hex(candidate_key)
        user = await VondicUser.objects.filter(api_key_sha256=key_hash).afirst()
        if user:
            if _is_api_key_forbidden(path, request.method):
                raise HTTPException(
                    status_code=403,
                    detail="Это действие недоступно по API-ключу — выполните его из приложения",
                )
            return AuthResult(user=_check_user_state(user), method="api_key")

    raise HTTPException(status_code=401, detail="Недействительный или истёкший токен / API-ключ")
