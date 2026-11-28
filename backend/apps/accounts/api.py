"""API домена accounts на Django Bolt: auth, users, devices, friends."""
from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any, Optional

import msgspec
from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.accounts.models import Device, Friendship, UserSession, VondicUser
from apps.core.auth import authenticate_request, sha256_hex
from apps.core.crypto import hash_password, needs_rehash, verify_password

auth_router = Router(prefix="/api/v1/auth", tags=["Auth"])
users_router = Router(prefix="/api/v1/users", tags=["Users"])
devices_router = Router(prefix="/api/v1/devices", tags=["Devices"])
friends_router = Router(prefix="/api/v1/friends", tags=["Friends"])


# ── Схемы (msgspec) ───────────────────────────────────────────────

class LoginRequest(msgspec.Struct):
    password: str
    login: Optional[str] = None
    username: Optional[str] = None
    email: Optional[str] = None
    device_type: str = "web"
    device_name: Optional[str] = None


class RegisterRequest(msgspec.Struct):
    username: str
    email: str
    password: str


class RefreshRequest(msgspec.Struct):
    refresh_token: str


class RegisterDeviceRequest(msgspec.Struct):
    token: str
    platform: str = "android"
    device_type: str = "mobile"


class FriendRequestBody(msgspec.Struct):
    user_id: str


def _user_public_dict(user: VondicUser, is_self: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": str(user.id),
        "username": user.username,
        "avatar_url": user.avatar_url,
        "description": user.description,
        "role": user.role,
        "status": user.status,
        "is_verified": bool(user.is_verified),
        "premium": bool(user.premium),
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }
    if is_self:
        data.update({
            "email": user.email,
            "balance": user.balance,
            "bonus_balance": user.bonus_balance,
            "disk_usage": user.disk_usage,
            "storage_bonus": user.storage_bonus,
            "is_developer": bool(user.is_developer),
        })
    return data


async def _create_session(
    user: VondicUser,
    *,
    device_type: str = "web",
    device_name: Optional[str] = None,
    user_agent: str = "",
    ip_address: str = "",
) -> tuple[str, str, UserSession]:
    access_token = secrets.token_urlsafe(48)
    refresh_token = secrets.token_urlsafe(48)
    access_sha = sha256_hex(access_token)
    refresh_sha = sha256_hex(refresh_token)
    ttl = timedelta(days=30 if device_type == "web" else 180)
    now = timezone.now()

    session = await UserSession.objects.acreate(
        user=user,
        device_type=device_type,
        device_name=device_name,
        user_agent=user_agent[:512] if user_agent else None,
        ip_address=ip_address[:64] if ip_address else None,
        access_token_lookup=access_token[:16],
        access_token_hash=access_sha,
        access_token_sha256=access_sha,
        refresh_token_lookup=refresh_token[:16],
        refresh_token_hash=refresh_sha,
        refresh_token_sha256=refresh_sha,
        created_at=now,
        last_active=now,
        expires_at=now + ttl,
    )
    await cache.aset(f"session:{access_sha}", str(user.id), timeout=300)
    return access_token, refresh_token, session


# ── Auth endpoints ────────────────────────────────────────────────

@auth_router.post("/register")
async def register(request: Request, body: RegisterRequest) -> dict[str, Any]:
    username = body.username.strip()
    email = body.email.strip().lower()
    if len(username) < 3 or len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Слишком короткое имя пользователя или пароль")

    exists = await VondicUser.objects.filter(Q(username__iexact=username) | Q(email__iexact=email)).aexists()
    if exists:
        raise HTTPException(status_code=409, detail="Пользователь с таким именем или email уже существует")

    user = await VondicUser.objects.acreate(
        username=username,
        email=email,
        password_hash=hash_password(body.password),
    )
    access_token, refresh_token, _ = await _create_session(
        user,
        user_agent=request.headers.get("user-agent", ""),
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "user": _user_public_dict(user, is_self=True),
    }


@auth_router.post("/login")
async def login(request: Request, body: LoginRequest) -> dict[str, Any]:
    ident = (body.login or body.username or body.email or "").strip()
    if not ident:
        raise HTTPException(status_code=400, detail="Укажите логин или email")
    user = await VondicUser.objects.filter(Q(username__iexact=ident) | Q(email__iexact=ident)).afirst()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверный логин или пароль")
    if user.is_blocked or user.is_blocked_system:
        raise HTTPException(status_code=403, detail="Аккаунт заблокирован")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
        await user.asave(update_fields=["password_hash"])

    access_token, refresh_token, session = await _create_session(
        user,
        device_type=body.device_type,
        device_name=body.device_name,
        user_agent=request.headers.get("user-agent", ""),
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "session_id": str(session.id),
        "token_type": "Bearer",
        "user": _user_public_dict(user, is_self=True),
    }


@auth_router.post("/refresh")
async def refresh_session(request: Request) -> dict[str, Any]:
    import json as _json
    from apps.core.auth import _header

    raw_token = ""
    raw_body = getattr(request, "body", None)
    if raw_body:
        try:
            body_data = _json.loads(raw_body.decode("utf-8") if isinstance(raw_body, (bytes, bytearray)) else raw_body)
            if isinstance(body_data, dict) and body_data.get("refresh_token"):
                raw_token = str(body_data["refresh_token"]).strip()
        except Exception:
            pass

    if not raw_token:
        auth_hdr = _header(request, "authorization")
        if auth_hdr.startswith("Bearer "):
            raw_token = auth_hdr[7:].strip()

    if not raw_token:
        cookies = getattr(request, "cookies", None) or {}
        raw_token = str(cookies.get("refresh_token") or "").strip()

    if not raw_token:
        raise HTTPException(status_code=401, detail="Не передан refresh_token")

    ref_sha = sha256_hex(raw_token)
    session = await UserSession.objects.select_related("user").filter(refresh_token_sha256=ref_sha).afirst()
    if not session:
        # Fallback для старых сессий без refresh_token_sha256
        legacy = await UserSession.objects.select_related("user").filter(refresh_token_lookup=raw_token[:16]).afirst()
        if legacy and (legacy.refresh_token_hash == ref_sha or verify_password(raw_token, legacy.refresh_token_hash)):
            session = legacy

    if not session or session.is_expired():
        raise HTTPException(status_code=401, detail="Недействительный или истёкший refresh_token")

    old_access_sha = session.access_token_sha256
    new_access = secrets.token_urlsafe(48)
    new_refresh = secrets.token_urlsafe(48)
    new_access_sha = sha256_hex(new_access)
    new_refresh_sha = sha256_hex(new_refresh)

    session.access_token_lookup = new_access[:16]
    session.access_token_hash = new_access_sha
    session.access_token_sha256 = new_access_sha
    session.refresh_token_lookup = new_refresh[:16]
    session.refresh_token_hash = new_refresh_sha
    session.refresh_token_sha256 = new_refresh_sha
    session.last_active = timezone.now()
    await session.asave()

    if old_access_sha:
        await cache.adelete(f"session:{old_access_sha}")
    await cache.aset(f"session:{new_access_sha}", str(session.user_id), timeout=300)

    return {
        "access_token": new_access,
        "refresh_token": new_refresh,
        "token_type": "Bearer",
        "user": _user_public_dict(session.user, is_self=True),
    }


@auth_router.post("/logout")
async def logout(request: Request) -> dict[str, bool]:
    from apps.core.auth import extract_bearer_or_cookie
    token = extract_bearer_or_cookie(request)
    if token:
        token_sha = sha256_hex(token)
        await cache.adelete(f"session:{token_sha}")
        await UserSession.objects.filter(access_token_sha256=token_sha).adelete()
    return {"logged_out": True}


@auth_router.get("/yandex/login")
@auth_router.post("/yandex/login")
async def yandex_login(login_hint: Optional[str] = None, state: Optional[str] = None) -> dict[str, str]:
    import os
    from urllib.parse import urlencode

    client_id = os.environ.get("YANDEX_CLIENT_ID")
    redirect_uri = os.environ.get("YANDEX_REDIRECT_URI")
    if not client_id:
        raise HTTPException(status_code=500, detail="Yandex OAuth не настроен")
    params: dict[str, str] = {"response_type": "code", "client_id": client_id}
    if redirect_uri:
        params["redirect_uri"] = redirect_uri
    if login_hint:
        params["login_hint"] = login_hint
    if state:
        params["state"] = state
    return {"auth_url": f"https://oauth.yandex.ru/authorize?{urlencode(params)}"}


@auth_router.get("/me")
@auth_router.post("/me")
async def auth_me(request: Request) -> dict[str, Any]:
    auth = await authenticate_request(request)
    u = _user_public_dict(auth.user, is_self=True)
    return {"user": u, **u}


@auth_router.get("/device-sessions")
@auth_router.get("/sessions")
async def list_sessions(request: Request) -> dict[str, Any]:
    auth = await authenticate_request(request)
    items = []
    async for s in UserSession.objects.filter(user=auth.user).order_by("-last_active"):
        items.append({
            "id": str(s.id),
            "device_type": s.device_type,
            "device_name": s.device_name,
            "ip_address": s.ip_address,
            "last_active": s.last_active.isoformat() if s.last_active else None,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "expires_at": s.expires_at.isoformat() if s.expires_at else None,
        })
    return {"sessions": items, "total": len(items)}


@auth_router.delete("/device-sessions/{session_id}")
@auth_router.delete("/sessions/{session_id}")
async def revoke_session(request: Request, session_id: str) -> dict[str, bool]:
    auth = await authenticate_request(request)
    session = await UserSession.objects.filter(id=session_id, user=auth.user).afirst()
    if not session:
        raise HTTPException(status_code=404, detail="Сессия не найдена")
    if session.access_token_sha256:
        await cache.adelete(f"session:{session.access_token_sha256}")
    await session.adelete()
    return {"ok": True, "revoked": True}


# ── Users endpoints ───────────────────────────────────────────────

class PushSubscribeRequest(msgspec.Struct):
    endpoint: str
    p256dh: str = ""
    auth: str = ""
    platform: str = "web"


@users_router.post("/internal/push-subscribe")
async def push_subscribe(request: Request, body: PushSubscribeRequest) -> dict[str, Any]:
    import json as _json

    auth = await authenticate_request(request)
    token_payload = _json.dumps(
        {"endpoint": body.endpoint, "keys": {"p256dh": body.p256dh, "auth": body.auth}},
        ensure_ascii=False,
    )
    device, _ = await Device.objects.aupdate_or_create(
        token=token_payload,
        defaults={"user": auth.user, "platform": body.platform, "device_type": "web"},
    )
    return {"ok": True, "id": str(device.id)}


@users_router.get("/me")
async def users_me(request: Request) -> dict[str, Any]:
    auth = await authenticate_request(request)
    return _user_public_dict(auth.user, is_self=True)


@users_router.get("/{user_id}")
async def get_user_profile(request: Request, user_id: str) -> dict[str, Any]:
    auth = await authenticate_request(request)
    user = await VondicUser.objects.filter(id=user_id).afirst()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    return _user_public_dict(user, is_self=(str(user.id) == str(auth.user.id)))


# ── Devices endpoints ─────────────────────────────────────────────

@devices_router.post("/register")
async def register_device(request: Request, body: RegisterDeviceRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    device, _ = await Device.objects.aupdate_or_create(
        token=body.token.strip(),
        defaults={
            "user": auth.user,
            "platform": body.platform,
            "device_type": body.device_type,
        },
    )
    return {"id": str(device.id), "platform": device.platform, "device_type": device.device_type}


# ── Friends endpoints ─────────────────────────────────────────────

async def _get_user_friends(user: VondicUser) -> list[dict[str, Any]]:
    qs = Friendship.objects.select_related("requester", "addressee").filter(
        Q(requester=user) | Q(addressee=user),
        status="accepted",
    )
    friends = []
    async for fr in qs:
        other = fr.addressee if str(fr.requester_id) == str(user.id) else fr.requester
        friends.append(_user_public_dict(other))
    return friends


@friends_router.get("")
async def list_friends(request: Request) -> list[dict[str, Any]]:
    auth = await authenticate_request(request)
    return await _get_user_friends(auth.user)


@friends_router.get("/list")
@friends_router.post("/list")
async def list_friends_wrapped(request: Request) -> dict[str, Any]:
    auth = await authenticate_request(request)
    friends = await _get_user_friends(auth.user)
    return {"friends": friends, "total": len(friends)}


@friends_router.get("/requests")
@friends_router.post("/requests")
async def list_friend_requests(request: Request) -> dict[str, Any]:
    auth = await authenticate_request(request)
    incoming = []
    async for fr in Friendship.objects.select_related("requester").filter(addressee=auth.user, status="pending"):
        incoming.append({
            "id": str(fr.id),
            "requester_id": str(fr.requester_id),
            "user": _user_public_dict(fr.requester),
            "status": fr.status,
            "created_at": fr.created_at.isoformat() if fr.created_at else None,
        })
    outgoing = []
    async for fr in Friendship.objects.select_related("addressee").filter(requester=auth.user, status="pending"):
        outgoing.append({
            "id": str(fr.id),
            "addressee_id": str(fr.addressee_id),
            "user": _user_public_dict(fr.addressee),
            "status": fr.status,
            "created_at": fr.created_at.isoformat() if fr.created_at else None,
        })
    return {"incoming": incoming, "outgoing": outgoing, "requests": incoming}


@friends_router.post("/request")
@friends_router.post("/add")
async def send_friend_request(request: Request, body: FriendRequestBody) -> dict[str, Any]:
    auth = await authenticate_request(request)
    if str(auth.user.id) == body.user_id:
        raise HTTPException(status_code=400, detail="Нельзя добавить себя в друзья")
    target = await VondicUser.objects.filter(id=body.user_id).afirst()
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    fr, created = await Friendship.objects.aget_or_create(
        requester=auth.user,
        addressee=target,
        defaults={"status": "pending"},
    )
    return {"id": str(fr.id), "status": fr.status, "created": created}


@friends_router.post("/{friendship_id}/accept")
async def accept_friend_request(request: Request, friendship_id: str) -> dict[str, Any]:
    auth = await authenticate_request(request)
    fr = await Friendship.objects.filter(id=friendship_id, addressee=auth.user, status="pending").afirst()
    if not fr:
        raise HTTPException(status_code=404, detail="Заявка в друзья не найдена")
    fr.status = "accepted"
    await fr.asave(update_fields=["status", "updated_at"])
    return {"id": str(fr.id), "status": fr.status}
