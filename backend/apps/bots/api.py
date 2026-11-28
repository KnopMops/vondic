"""Telegram-style Bot API на Django Bolt (`/api/public/v1/bot/{method}`)."""
from __future__ import annotations

from typing import Any, Optional

import msgspec
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.bots import runtime as rt
from apps.bots.models import Bot
from apps.core.auth import extract_bot_token

bot_api_router = Router(prefix="/api/public/v1/bot", tags=["Bot API"])


class BotOkResponse(msgspec.Struct):
    ok: bool
    result: Any


class GetUpdatesParams(msgspec.Struct):
    offset: Optional[int] = None
    limit: int = 100
    timeout: int = 0


class SetWebhookParams(msgspec.Struct):
    url: str
    secret_token: str = ""
    max_connections: int = 40
    allowed_updates: Optional[list[str]] = None


class DeleteWebhookParams(msgspec.Struct):
    drop_pending_updates: bool = False


async def _require_bot(request: Request) -> Bot:
    token = extract_bot_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Unauthorized: нужен токен бота (Authorization: Bot <token>)")
    bot = await rt.authenticate_bot(token)
    if not bot:
        raise HTTPException(status_code=401, detail="Unauthorized: недействительный токен бота")
    return bot


@bot_api_router.get("/getMe")
@bot_api_router.post("/getMe")
async def bot_get_me(request: Request) -> BotOkResponse:
    bot = await _require_bot(request)
    return BotOkResponse(
        ok=True,
        result={
            "id": str(bot.id),
            "is_bot": True,
            "first_name": bot.name,
            "username": bot.name,
            "can_join_groups": True,
            "supports_inline_queries": False,
        },
    )


@bot_api_router.post("/getUpdates")
async def bot_get_updates(request: Request, body: GetUpdatesParams) -> BotOkResponse:
    bot = await _require_bot(request)
    items = await rt.wait_for_updates(str(bot.id), limit=body.limit, timeout=body.timeout)
    if body.offset is not None:
        items = [u for u in items if int(u.get("update_id", 0)) >= body.offset]
    return BotOkResponse(ok=True, result=items)


@bot_api_router.post("/setWebhook")
async def bot_set_webhook(request: Request, body: SetWebhookParams) -> BotOkResponse:
    bot = await _require_bot(request)
    try:
        await rt.set_webhook_config(
            str(bot.id),
            url=body.url,
            secret_token=body.secret_token,
            max_connections=body.max_connections,
            allowed_updates=body.allowed_updates,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return BotOkResponse(ok=True, result=True)


@bot_api_router.post("/deleteWebhook")
async def bot_delete_webhook(request: Request, body: DeleteWebhookParams) -> BotOkResponse:
    bot = await _require_bot(request)
    await rt.delete_webhook_config(str(bot.id), drop_pending_updates=body.drop_pending_updates)
    return BotOkResponse(ok=True, result=True)


@bot_api_router.get("/getWebhookInfo")
@bot_api_router.post("/getWebhookInfo")
async def bot_get_webhook_info(request: Request) -> BotOkResponse:
    bot = await _require_bot(request)
    wh = await rt.get_webhook_config(str(bot.id)) or {}
    return BotOkResponse(
        ok=True,
        result={
            "url": wh.get("url", ""),
            "has_custom_certificate": False,
            "max_connections": wh.get("max_connections", 40),
            "allowed_updates": wh.get("allowed_updates", []),
            "last_error_date": wh.get("last_error_date"),
            "last_error_message": wh.get("last_error_message"),
        },
    )
