"""Django Bolt API: подписки, подарки, блокировки и журнал аудита."""
from __future__ import annotations

from typing import Any, Optional

import msgspec
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.accounts.models import AuditLog, GiftCatalog, Subscription, VondicUser
from apps.core.auth import authenticate_request

subscriptions_router = Router(prefix="/api/v1/subscriptions", tags=["Subscriptions"])
gifts_router = Router(prefix="/api/v1/gifts", tags=["Gifts"])
audit_log_router = Router(prefix="/api/v1/audit-log", tags=["Audit Log"])


class TargetUserBody(msgspec.Struct):
    target_id: str


@subscriptions_router.post("/follow")
async def follow_user(request: Request, body: TargetUserBody) -> dict[str, Any]:
    auth = await authenticate_request(request)
    if str(auth.user.id) == body.target_id:
        raise HTTPException(status_code=400, detail="Нельзя подписаться на самого себя")
    if not await VondicUser.objects.filter(id=body.target_id).aexists():
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    sub, created = await Subscription.objects.aget_or_create(subscriber=auth.user, target_id=body.target_id)
    return {"id": str(sub.id), "following": True, "created": created}


@subscriptions_router.delete("/{target_id}")
async def unfollow_user(request: Request, target_id: str) -> dict[str, bool]:
    auth = await authenticate_request(request)
    await Subscription.objects.filter(subscriber=auth.user, target_id=target_id).adelete()
    return {"following": False}


@gifts_router.get("/catalog")
async def list_gift_catalog() -> list[dict[str, Any]]:
    return [
        {
            "id": g.id,
            "name": g.name,
            "price": g.price,
            "icon": g.icon,
            "desc": g.description,
            "imageUrl": g.image_url,
            "totalSupply": g.total_supply,
            "mintedCount": g.minted_count,
        }
        async for g in GiftCatalog.objects.order_by("price")
    ]


@audit_log_router.get("")
async def list_audit_log(
    request: Request,
    group_id: Optional[str] = None,
    channel_id: Optional[str] = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    await authenticate_request(request)
    qs = AuditLog.objects.all()
    if group_id:
        qs = qs.filter(group_id=group_id)
    if channel_id:
        qs = qs.filter(channel_id=channel_id)
    limit = max(1, min(limit, 100))
    return [
        {
            "id": a.id,
            "group_id": a.group_id,
            "channel_id": a.channel_id,
            "user_id": a.user_id,
            "action": a.action,
            "target_user_id": a.target_user_id,
            "details": a.details,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        async for a in qs.order_by("-created_at")[:limit]
    ]
