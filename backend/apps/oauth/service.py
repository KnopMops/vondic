"""Сервис OAuth 2.0 + OpenID Connect + PKCE (RFC 7636).

Ключевые улучшения:
- PKCE (S256 / plain) для SPA, мобильных и Tauri-приложений без client_secret.
- OIDC Discovery (`/.well-known/openid-configuration`) и генерация JWT `id_token`.
- Атомарный `GETDEL` в Redis для одноразовых кодов и refresh-токенов.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Optional

import jwt
from django.conf import settings

from apps.accounts.models import VondicUser
from apps.core.auth import OAUTH_ACCESS_TOKEN_PREFIX
from apps.core.redis_client import get_async_redis

OAUTH_CODE_PREFIX = "oauth:code:"
OAUTH_TOKEN_PREFIX = "oauth:token:"
OAUTH_REFRESH_PREFIX = "oauth:refresh:"

ACCESS_TOKEN_TTL = 3600
REFRESH_TOKEN_TTL = 86400 * 30
AUTH_CODE_TTL = 600


def verify_pkce(code_verifier: Optional[str], code_challenge: Optional[str], method: str = "S256") -> bool:
    """Проверка PKCE по RFC 7636."""
    if not code_challenge:
        return True
    if not code_verifier or not (43 <= len(code_verifier) <= 128):
        return False
    if method == "S256":
        digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
        expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return hmac.compare_digest(expected, code_challenge)
    if method == "plain":
        return hmac.compare_digest(code_verifier, code_challenge)
    return False


def build_oidc_discovery(base_url: Optional[str] = None) -> dict[str, Any]:
    issuer = (base_url or settings.PUBLIC_BASE_URL).rstrip("/")
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/oauth/authorize",
        "token_endpoint": f"{issuer}/oauth/token",
        "userinfo_endpoint": f"{issuer}/oauth/userinfo",
        "revocation_endpoint": f"{issuer}/oauth/revoke",
        "response_types_supported": ["code"],
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["HS256"],
        "scopes_supported": ["openid", "profile", "email", "offline_access"],
        "token_endpoint_auth_methods_supported": ["client_secret_post", "client_secret_basic", "none"],
        "code_challenge_methods_supported": ["S256", "plain"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
    }


def create_id_token(user: VondicUser, client_id: str, nonce: Optional[str] = None, ttl: int = ACCESS_TOKEN_TTL) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "iss": settings.PUBLIC_BASE_URL.rstrip("/"),
        "sub": str(user.id),
        "aud": client_id,
        "iat": now,
        "exp": now + ttl,
        "preferred_username": user.username,
    }
    if user.email:
        payload["email"] = user.email
    if user.avatar_url:
        payload["picture"] = user.avatar_url
    if nonce:
        payload["nonce"] = nonce
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


async def issue_auth_code(
    *,
    user_id: str,
    client_id: str,
    redirect_uri: str,
    scope: str,
    code_challenge: Optional[str] = None,
    code_challenge_method: str = "S256",
    nonce: Optional[str] = None,
) -> str:
    code = secrets.token_urlsafe(32)
    payload = {
        "user_id": user_id,
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": scope,
        "code_challenge": code_challenge,
        "code_challenge_method": code_challenge_method or "S256",
        "nonce": nonce,
    }
    r = get_async_redis()
    await r.setex(OAUTH_CODE_PREFIX + code, AUTH_CODE_TTL, json.dumps(payload))
    return code


async def pop_auth_code(code: str) -> Optional[dict[str, Any]]:
    """Атомарно извлекает и удаляет authorization code (защита от повторного использования)."""
    r = get_async_redis()
    raw = await r.getdel(OAUTH_CODE_PREFIX + code)
    return json.loads(raw) if raw else None


async def issue_tokens(
    *,
    user: VondicUser,
    client_id: str,
    scope: str,
    nonce: Optional[str] = None,
) -> dict[str, Any]:
    access_token = OAUTH_ACCESS_TOKEN_PREFIX + secrets.token_urlsafe(32)
    refresh_token = "vnd_or_" + secrets.token_urlsafe(32)

    token_data = {
        "user_id": str(user.id),
        "client_id": client_id,
        "scope": scope,
        "issued_at": int(time.time()),
    }
    r = get_async_redis()
    pipe = r.pipeline()
    pipe.setex(OAUTH_TOKEN_PREFIX + access_token, ACCESS_TOKEN_TTL, json.dumps(token_data))
    pipe.setex(OAUTH_REFRESH_PREFIX + refresh_token, REFRESH_TOKEN_TTL, json.dumps(token_data))
    await pipe.execute()

    result: dict[str, Any] = {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_TTL,
        "refresh_token": refresh_token,
        "scope": scope,
    }
    if "openid" in scope.split():
        result["id_token"] = create_id_token(user, client_id, nonce=nonce)
    return result


async def pop_refresh_token(refresh_token: str) -> Optional[dict[str, Any]]:
    r = get_async_redis()
    raw = await r.getdel(OAUTH_REFRESH_PREFIX + refresh_token)
    return json.loads(raw) if raw else None


async def revoke_token(token: str) -> None:
    r = get_async_redis()
    await r.delete(OAUTH_TOKEN_PREFIX + token, OAUTH_REFRESH_PREFIX + token)
