import os
import time
import uuid
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.public.deps import get_bot_or_api_key_user
from app.core.ssrf import validate_url_ssrf
from app.models.bot import Bot

v2_webhooks_router = APIRouter(prefix="/api/public/v2/bots", tags=["Webhooks v2"])


def _get_redis():
    import redis as redis_mod
    return redis_mod.Redis(
        host=os.environ.get("REDIS_HOST", "redis"),
        port=int(os.environ.get("REDIS_PORT", 6379)),
        db=0, decode_responses=True,
    )


async def require_bot_access(bot_id: str, auth: dict = Depends(get_bot_or_api_key_user)) -> str:
    """Вебхуками управляет сам бот (его токен) или владелец бота (API-ключ)."""
    if auth["auth_type"] == "bot":
        if auth["bot_id"] != str(bot_id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Токен принадлежит другому боту")
        return str(bot_id)
    bot = Bot.query.get(str(bot_id))
    if not bot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Бот не найден")
    if str(bot.owner_id) != auth["user_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Это не ваш бот")
    return str(bot_id)


class WebhookCreateSchema(BaseModel):
    url: str
    events: Optional[List[str]] = ["message"]
    secret: Optional[str] = ""


@v2_webhooks_router.get("/{bot_id}/webhooks")
async def list_webhooks(bot_id: str = Depends(require_bot_access)):
    r = _get_redis()
    webhook_ids = r.smembers(f"webhooks:{bot_id}") or set()
    webhooks = []
    for wid in webhook_ids:
        data = r.hgetall(f"webhook:{wid}")
        if data:
            data["id"] = wid
            data["events"] = data.get("events", "").split(",")
            data["has_secret"] = bool(data.pop("secret", ""))
            webhooks.append(data)
    return {"webhooks": webhooks}


@v2_webhooks_router.post("/{bot_id}/webhooks", status_code=status.HTTP_201_CREATED)
async def create_webhook(payload: WebhookCreateSchema, bot_id: str = Depends(require_bot_access)):
    safe, error_msg = validate_url_ssrf(payload.url)
    if not safe:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid webhook URL (SSRF protection): {error_msg}",
        )

    webhook_id = str(uuid.uuid4())[:12]
    r = _get_redis()

    r.hset(f"webhook:{webhook_id}", mapping={
        "id": webhook_id,
        "bot_id": bot_id,
        "url": payload.url,
        "events": ",".join(payload.events or ["message"]),
        "secret": payload.secret or "",
        "is_active": "1",
        "created_at": str(int(time.time())),
    })
    r.sadd(f"webhooks:{bot_id}", webhook_id)

    return {"ok": True, "webhook_id": webhook_id}


@v2_webhooks_router.delete("/{bot_id}/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: str, bot_id: str = Depends(require_bot_access)):
    r = _get_redis()
    if not r.sismember(f"webhooks:{bot_id}", webhook_id):
        raise HTTPException(status_code=404, detail="Webhook not found")

    r.delete(f"webhook:{webhook_id}")
    r.srem(f"webhooks:{bot_id}", webhook_id)
    return {"ok": True}
