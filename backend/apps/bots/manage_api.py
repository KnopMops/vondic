"""Django Bolt API: управление ботами (`/api/v1/bots`) и играми ботов (`/api/v1/bot-games`)."""
from __future__ import annotations

import secrets
from typing import Any, Optional

import msgspec
from django.core.cache import cache
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.bots.models import Bot, BotGame
from apps.core.auth import authenticate_request, sha256_hex

bots_manage_router = Router(prefix="/api/v1/bots", tags=["Bots Management"])
bot_games_router = Router(prefix="/api/v1/bot-games", tags=["Bot Games"])


class CreateBotRequest(msgspec.Struct):
    name: str
    description: Optional[str] = None
    required_scopes: str = "username,send_messages"


@bots_manage_router.get("")
async def list_my_bots(request: Request) -> list[dict[str, Any]]:
    auth = await authenticate_request(request)
    return [
        {
            "id": str(b.id),
            "name": b.name,
            "description": b.description,
            "avatar_url": b.avatar_url,
            "is_active": bool(b.is_active),
            "is_verified": bool(b.is_verified),
            "required_scopes": b.get_scopes(),
        }
        async for b in Bot.objects.filter(owner_id=str(auth.user.id)).order_by("-created_at")
    ]


@bots_manage_router.post("")
async def create_bot(request: Request, body: CreateBotRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    name = body.name.strip()
    if len(name) < 3:
        raise HTTPException(status_code=400, detail="Имя бота должно быть не короче 3 символов")
    if await Bot.objects.filter(name__iexact=name).aexists():
        raise HTTPException(status_code=409, detail="Бот с таким именем уже существует")

    raw_token = f"vbot_{secrets.token_urlsafe(32)}"
    token_sha = sha256_hex(raw_token)
    bot = await Bot.objects.acreate(
        name=name,
        description=body.description,
        owner_id=str(auth.user.id),
        bot_token_hash=token_sha,
        bot_token_sha256=token_sha,
        required_scopes=body.required_scopes,
    )
    return {"id": str(bot.id), "name": bot.name, "token": raw_token}


@bots_manage_router.post("/{bot_id}/rotate-token")
async def rotate_bot_token(request: Request, bot_id: str) -> dict[str, Any]:
    auth = await authenticate_request(request)
    bot = await Bot.objects.filter(id=bot_id, owner_id=str(auth.user.id)).afirst()
    if not bot:
        raise HTTPException(status_code=404, detail="Бот не найден")
    if bot.bot_token_sha256:
        await cache.adelete(f"bot_token:{bot.bot_token_sha256}")
    new_token = f"vbot_{secrets.token_urlsafe(32)}"
    new_sha = sha256_hex(new_token)
    bot.bot_token_hash = new_sha
    bot.bot_token_sha256 = new_sha
    await bot.asave(update_fields=["bot_token_hash", "bot_token_sha256", "updated_at"])
    return {"id": str(bot.id), "token": new_token}


@bot_games_router.get("")
async def list_bot_games(bot_id: Optional[str] = None) -> list[dict[str, Any]]:
    qs = BotGame.objects.filter(is_published=1)
    if bot_id:
        qs = qs.filter(bot_id=bot_id)
    return [
        {
            "id": str(g.id),
            "bot_id": str(g.bot_id),
            "title": g.title,
            "description": g.description,
            "entry_path": g.entry_path,
            "scan_status": g.scan_status,
        }
        async for g in qs.order_by("-created_at")[:50]
    ]
