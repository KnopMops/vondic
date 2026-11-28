"""Django Bolt эндпоинты OAuth 2.0 / OpenID Connect."""
from __future__ import annotations

from typing import Any, Optional

import msgspec
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.accounts.models import VondicUser
from apps.core.auth import authenticate_request
from apps.oauth.models import OAuthClient
from apps.oauth.service import (
    build_oidc_discovery,
    issue_tokens,
    pop_auth_code,
    pop_refresh_token,
    revoke_token,
    verify_pkce,
)

oauth_router = Router(tags=["OAuth 2.0 / OIDC"])


class TokenRequest(msgspec.Struct):
    grant_type: str
    client_id: str
    client_secret: Optional[str] = None
    code: Optional[str] = None
    redirect_uri: Optional[str] = None
    code_verifier: Optional[str] = None
    refresh_token: Optional[str] = None


class RevokeRequest(msgspec.Struct):
    token: str


@oauth_router.get("/.well-known/openid-configuration")
async def openid_configuration() -> dict[str, Any]:
    return build_oidc_discovery()


@oauth_router.post("/oauth/token")
async def oauth_token(body: TokenRequest) -> dict[str, Any]:
    client = await OAuthClient.objects.filter(client_id=body.client_id, is_active=1).afirst()
    if not client:
        raise HTTPException(status_code=401, detail="invalid_client")

    if body.grant_type == "authorization_code":
        if not body.code:
            raise HTTPException(status_code=400, detail="invalid_request: code required")
        code_data = await pop_auth_code(body.code)
        if not code_data or code_data.get("client_id") != client.client_id:
            raise HTTPException(status_code=400, detail="invalid_grant")
        if body.redirect_uri and code_data.get("redirect_uri") != body.redirect_uri:
            raise HTTPException(status_code=400, detail="invalid_grant: redirect_uri mismatch")

        # Если использовался PKCE — проверяем verifier; иначе обязателен client_secret
        if code_data.get("code_challenge"):
            if not verify_pkce(
                body.code_verifier,
                code_data.get("code_challenge"),
                code_data.get("code_challenge_method", "S256"),
            ):
                raise HTTPException(status_code=400, detail="invalid_grant: PKCE verification failed")
        else:
            if not body.client_secret or not client.check_client_secret(body.client_secret):
                raise HTTPException(status_code=401, detail="invalid_client")

        user = await VondicUser.objects.filter(id=code_data["user_id"]).afirst()
        if not user or user.is_blocked or user.is_blocked_system:
            raise HTTPException(status_code=403, detail="access_denied")

        return await issue_tokens(
            user=user,
            client_id=client.client_id,
            scope=code_data.get("scope", "openid profile"),
            nonce=code_data.get("nonce"),
        )

    if body.grant_type == "refresh_token":
        if not body.refresh_token:
            raise HTTPException(status_code=400, detail="invalid_request: refresh_token required")
        if body.client_secret and not client.check_client_secret(body.client_secret):
            raise HTTPException(status_code=401, detail="invalid_client")
        ref_data = await pop_refresh_token(body.refresh_token)
        if not ref_data or ref_data.get("client_id") != client.client_id:
            raise HTTPException(status_code=400, detail="invalid_grant")
        user = await VondicUser.objects.filter(id=ref_data["user_id"]).afirst()
        if not user or user.is_blocked or user.is_blocked_system:
            raise HTTPException(status_code=403, detail="access_denied")
        return await issue_tokens(
            user=user,
            client_id=client.client_id,
            scope=ref_data.get("scope", "openid profile"),
        )

    raise HTTPException(status_code=400, detail="unsupported_grant_type")


@oauth_router.post("/oauth/revoke")
async def oauth_revoke(body: RevokeRequest) -> dict[str, bool]:
    await revoke_token(body.token)
    return {"revoked": True}


@oauth_router.get("/oauth/userinfo")
async def oauth_userinfo(request: Request) -> dict[str, Any]:
    auth = await authenticate_request(request)
    user = auth.user
    data: dict[str, Any] = {
        "sub": str(user.id),
        "preferred_username": user.username,
        "picture": user.avatar_url,
    }
    if not auth.scopes or "email" in auth.scopes or "all" in auth.scopes:
        data["email"] = user.email
    return data
