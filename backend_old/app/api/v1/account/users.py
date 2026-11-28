import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.deps import get_current_user, get_optional_current_user
from app.models.user import User

users_router = APIRouter(prefix="/api/v1/users", tags=["Users"])


@users_router.get("")
@users_router.get("/")
async def get_users(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    stmt = select(User).limit(100)
    res = await db.execute(stmt)
    users = res.scalars().all()
    return [u.to_dict(viewer_id=current_user.id) for u in users]


@users_router.get("/me")
async def get_me(
    current_user: User = Depends(get_current_user),
):
    return current_user.to_dict(viewer_id=current_user.id)


@users_router.put("/me")
@users_router.put("")
@users_router.put("/")
async def update_me(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    allowed_fields = {"username", "description", "avatar_url", "profile_bg_theme",
                      "profile_bg_gradient", "profile_bg_image", "privacy_settings"}
    for k, v in payload.items():
        if k in allowed_fields:
            setattr(current_user, k, v)
    await db.commit()
    return current_user.to_dict(viewer_id=current_user.id)


@users_router.post("/get")
async def get_user_detail(
    payload: Dict[str, Any],
    optional_user: Optional[User] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    user_id = payload.get("user_id")
    if not user_id:
        raise HTTPException(status_code=400, detail="Требуется user_id")

    stmt = select(User).where(User.id == str(user_id))
    res = await db.execute(stmt)
    user = res.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="USER_NOT_FOUND")

    viewer_id = optional_user.id if optional_user else None
    return user.to_dict(viewer_id=viewer_id)


@users_router.get("/by-email/{email}")
async def get_user_by_email(
    email: str,
    optional_user: Optional[User] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    stmt = select(User).where(User.email == email)
    res = await db.execute(stmt)
    user = res.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="USER_NOT_FOUND")

    viewer_id = optional_user.id if optional_user else None
    return user.to_dict(viewer_id=viewer_id)


@users_router.post("/search")
async def search_users(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    query = payload.get("query", "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="Требуется query")

    like_q = f"%{query}%"
    stmt = select(User).where(
        or_(
            User.username.ilike(like_q),
            User.email.ilike(like_q),
        )
    ).limit(50)
    res = await db.execute(stmt)
    users = res.scalars().all()
    return [u.to_dict(viewer_id=current_user.id) for u in users]


@users_router.get("/block-status")
@users_router.post("/block-status")
async def get_user_block_status(
    payload: Optional[Dict[str, Any]] = None,
    user_id: Optional[str] = Query(None),
    optional_user: Optional[User] = Depends(get_optional_current_user),
):
    target_id = user_id
    if not target_id and payload:
        target_id = payload.get("user_id") or payload.get("target_id")
    if not target_id and optional_user:
        target_id = optional_user.id

    return {
        "user_id": target_id,
        "is_blocked": False,
        "blocked_by_me": False,
        "blocked_me": False
    }


@users_router.post("/status")
async def set_user_status(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),

    db: AsyncSession = Depends(get_async_session),
):
    user_status = payload.get("status")
    if not user_status or user_status not in ["online", "offline"]:
        raise HTTPException(status_code=400, detail="Неверный статус")

    current_user.status = user_status
    current_user.last_seen = datetime.utcnow()
    if user_status == "offline":
        current_user.socket_id = None
    await db.commit()
    return {"success": True, "status": user_status}


@users_router.get("/storage-rules")
async def get_storage_rules(
    current_user: User = Depends(get_current_user),
):
    return {
        "rules": current_user.storage_rules or {"enabled": False, "rules": [], "default_target": "s3"},
        "yandex_disk_available": bool(current_user.yandex_token),
    }


@users_router.put("/storage-rules")
async def update_storage_rules(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    rules = payload.get("rules")
    if not isinstance(rules, dict):
        raise HTTPException(status_code=400, detail="rules must be an object")

    if rules.get("enabled") and not current_user.yandex_token:
        raise HTTPException(status_code=400, detail="Yandex Disk не подключён")

    current_user.storage_rules = rules
    await db.commit()
    return {"ok": True, "rules": rules}


@users_router.post("/internal/push-subscribe")
async def push_subscribe(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    # Подписка всегда на себя: user_id из тела запроса не принимается.
    user_id = str(current_user.id)
    endpoint = payload.get("endpoint")
    p256dh = payload.get("p256dh") or payload.get("keys", {}).get("p256dh")
    auth = payload.get("auth") or payload.get("keys", {}).get("auth")
    platform = payload.get("platform", "web")

    if not user_id or not endpoint:
        raise HTTPException(status_code=400, detail="Нужен endpoint подписки")

    try:
        await db.execute(text(
            "CREATE TABLE IF NOT EXISTS push_subscriptions ("
            "id SERIAL PRIMARY KEY, user_id TEXT NOT NULL, endpoint TEXT NOT NULL, "
            "p256dh TEXT NOT NULL, auth TEXT NOT NULL, platform TEXT DEFAULT 'web', "
            "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
            "CONSTRAINT uq_push_sub_user_ep UNIQUE (user_id, endpoint))"
        ))
        await db.execute(text(
            "INSERT INTO push_subscriptions (user_id, endpoint, p256dh, auth, platform) "
            "VALUES (:uid, :ep, :p256, :auth, :plat) "
            "ON CONFLICT (user_id, endpoint) DO UPDATE SET p256dh = :p256, auth = :auth, platform = :plat"
        ), {"uid": user_id, "ep": endpoint, "p256": p256dh or "", "auth": auth or "", "plat": platform})
        await db.commit()
        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@users_router.post("/internal/push-unsubscribe")
async def push_unsubscribe(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    user_id = str(current_user.id)
    endpoint = payload.get("endpoint")

    if not endpoint:
        raise HTTPException(status_code=400, detail="Нужен endpoint подписки")

    try:
        await db.execute(
            text("DELETE FROM push_subscriptions WHERE user_id = :uid AND endpoint = :ep"),
            {"uid": user_id, "ep": endpoint}
        )
        await db.commit()
        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@users_router.get("/avatars")
async def get_avatars(
    ids: str = Query(""),
    db: AsyncSession = Depends(get_async_session),
):
    if not ids:
        return {}
    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    if not id_list:
        return {}
    try:
        res = await db.execute(
            select(User.id, User.username, User.avatar_url).where(User.id.in_(id_list))
        )
        rows = res.all()
        return {r[0]: {"username": r[1], "avatar_url": r[2]} for r in rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@users_router.post("/buy-premium")
async def buy_premium(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    now = datetime.utcnow()
    # If already premium, extend from current expiry; otherwise from now
    if current_user.premium and current_user.premium_expired_at and current_user.premium_expired_at > now:
        current_user.premium_expired_at = current_user.premium_expired_at + timedelta(days=30)
    else:
        current_user.premium = 1
        current_user.premium_started_at = now
        current_user.premium_expired_at = now + timedelta(days=30)

    await db.commit()
    return {"ok": True, "user": current_user.to_dict()}


class GiftPremiumSchema(BaseModel):
    recipient_id: str


@users_router.post("/gift-premium")
async def gift_premium(
    payload: GiftPremiumSchema,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    res = await db.execute(select(User).where(User.id == payload.recipient_id))
    recipient = res.scalar_one_or_none()
    if not recipient:
        raise HTTPException(status_code=404, detail="Recipient not found")

    now = datetime.utcnow()
    if recipient.premium and recipient.premium_expired_at and recipient.premium_expired_at > now:
        recipient.premium_expired_at = recipient.premium_expired_at + timedelta(days=30)
    else:
        recipient.premium = 1
        recipient.premium_started_at = now
        recipient.premium_expired_at = now + timedelta(days=30)

    await db.commit()
    return {"ok": True, "recipient": recipient.to_dict()}


@users_router.delete("")
@users_router.delete("/")
@users_router.delete("/delete")
async def delete_account(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    from app.services.users.user_service import UserService
    UserService.delete_user_account(current_user.id)
    return {"message": "Account deleted successfully"}


@users_router.post("/block")
@users_router.post("/block-user")
async def block_user(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    target_id = payload.get("user_id") or payload.get("blocked_id") or payload.get("target_id")
    if not target_id:
        raise HTTPException(status_code=400, detail="user_id is required")
    from app.services.users.user_service import UserService
    block, err = UserService.block_user_by_user(current_user.id, str(target_id))
    if err:
        raise HTTPException(status_code=400, detail=err)
    return {"ok": True, "message": "User blocked"}


@users_router.post("/unblock")
@users_router.post("/unblock-user")
async def unblock_user(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    target_id = payload.get("user_id") or payload.get("blocked_id") or payload.get("target_id")
    if not target_id:
        raise HTTPException(status_code=400, detail="user_id is required")
    from app.services.users.user_service import UserService
    success, err = UserService.unblock_user_by_user(current_user.id, str(target_id))
    if err:
        raise HTTPException(status_code=400, detail=err)
    return {"ok": True, "message": "User unblocked"}


@users_router.post("/pinned-chats")
async def update_pinned_chats(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    chats = payload.get("pinned_chats") or payload.get("chats") or []
    current_user.pinned_chats = chats
    await db.commit()
    return {"ok": True, "pinned_chats": current_user.pinned_chats}


@users_router.post("/admin/generate-reset-link")
async def generate_reset_link(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    role = (getattr(current_user, "role", "") or "").lower()
    if role not in ("admin",):
        raise HTTPException(status_code=403, detail="Admin access required")
    user_id = payload.get("user_id")
    email = payload.get("email")
    if not user_id and not email:
        raise HTTPException(status_code=400, detail="user_id or email is required")

    stmt = select(User)
    if user_id:
        stmt = stmt.where(User.id == str(user_id))
    else:
        stmt = stmt.where(User.email == str(email))
    res = await db.execute(stmt)
    target = res.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    from app.services.mail.email_service import EmailService
    token = EmailService.generate_password_reset_token(target.email)
    from app.core.config import settings
    frontend_url = settings.FRONTEND_URL or "https://vondic.ru"
    reset_link = f"{frontend_url}/reset-verify?token={token}"
    return {"ok": True, "reset_link": reset_link, "token": token}

