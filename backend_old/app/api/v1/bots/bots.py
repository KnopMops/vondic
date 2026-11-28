from app.api.public.v1.bots import (
    push_bot_update,
    get_bot_updates,
    send_bot_message,
    get_bot_outbox,
    handle_bot_callback,
    answer_bot_callback_query,
    get_bot_permissions_current,
    get_bot_user_permissions,
    grant_bot_permissions,
)
import logging
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.deps import get_current_user
from app.models.bot import Bot
from app.models.user import User

logger = logging.getLogger(__name__)

bots_router = APIRouter(prefix="/api/v1/bots", tags=["Bots"])


@bots_router.get("")
@bots_router.get("/")
async def get_bots(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    stmt = select(Bot).where(Bot.is_active == 1)
    res = await db.execute(stmt)
    bots = res.scalars().all()
    return [{"id": b.id, "name": b.name, "description": b.description, "avatar_url": b.avatar_url, "is_verified": bool(b.is_verified)} for b in bots]


@bots_router.get("/search")
@bots_router.post("/search")
async def search_bots(
    payload: Optional[Dict[str, Any]] = None,
    query: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    query_str = (query or (payload.get("query") if payload else "") or "").strip()
    if not query_str:
        stmt = select(Bot).where(Bot.is_active == 1)
    else:
        stmt = select(Bot).where(Bot.name.ilike(f"%{query_str}%"), Bot.is_active == 1)
    res = await db.execute(stmt)
    bots = res.scalars().all()
    return [{"id": b.id, "name": b.name, "description": b.description, "avatar_url": b.avatar_url, "is_verified": bool(b.is_verified)} for b in bots]


@bots_router.post("", status_code=status.HTTP_201_CREATED)
@bots_router.post("/", status_code=status.HTTP_201_CREATED)
async def create_bot(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    name = payload.get("name")
    if not name:
        raise HTTPException(status_code=400, detail="Bot name is required")

    bot = Bot(
        name=name,
        description=payload.get("description"),
        avatar_url=payload.get("avatar_url"),
        owner_id=current_user.id,
    )
    db.add(bot)
    await db.commit()
    await db.refresh(bot)

    chat_url = f"/feed/messages?bot_id={bot.id}"
    return {
        "id": bot.id,
        "name": bot.name,
        "description": bot.description,
        "avatar_url": bot.avatar_url,
        "owner_id": bot.owner_id,
        "chat_url": chat_url,
    }


@bots_router.post("/{bot_id}/verify")
async def verify_bot(
    bot_id: str,
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    if (current_user.role or "").lower() not in ["admin"]:
        raise HTTPException(status_code=403, detail="Admin access required")

    stmt = select(Bot).where(Bot.id == bot_id)
    res = await db.execute(stmt)
    bot = res.scalars().first()

    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")

    is_verified = bool(payload.get("is_verified", True))
    bot.is_verified = 1 if is_verified else 0
    await db.commit()
    return {"ok": True, "is_verified": bot.is_verified}


@bots_router.put("/{bot_id}")
async def update_bot(
    bot_id: str,
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    stmt = select(Bot).where(Bot.id == bot_id)
    res = await db.execute(stmt)
    bot = res.scalars().first()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    if str(bot.owner_id) != str(current_user.id) and (current_user.role or "").lower() not in ("admin",):
        raise HTTPException(status_code=403, detail="Not your bot")

    if "name" in payload:
        bot.name = payload["name"]
    if "description" in payload:
        bot.description = payload["description"]
    if "avatar_url" in payload:
        bot.avatar_url = payload["avatar_url"]
    if "is_verified" in payload and (current_user.role or "").lower() in ("admin",):
        bot.is_verified = 1 if payload["is_verified"] else 0

    await db.commit()
    await db.refresh(bot)
    return bot.to_dict() if hasattr(bot, 'to_dict') else {"id": bot.id, "name": bot.name}


@bots_router.delete("/{bot_id}")
async def delete_bot(
    bot_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    stmt = select(Bot).where(Bot.id == bot_id)
    res = await db.execute(stmt)
    bot = res.scalars().first()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    if str(bot.owner_id) != str(current_user.id) and (current_user.role or "").lower() not in ("admin",):
        raise HTTPException(status_code=403, detail="Not your bot")

    bot.is_active = 0
    await db.commit()
    return {"ok": True, "message": "Bot deleted"}


@bots_router.post("/{bot_id}/generate-token")
async def generate_bot_token(
    bot_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    from app.services.bots.bot_service import BotService

    stmt = select(Bot).where(Bot.id == bot_id)
    res = await db.execute(stmt)
    bot = res.scalars().first()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    if str(bot.owner_id) != str(current_user.id) and (current_user.role or "").lower() not in ("admin",):
        raise HTTPException(status_code=403, detail="Not your bot")

    token, error = BotService.generate_bot_token(str(bot.id))
    if error or not token:
        raise HTTPException(status_code=400, detail=error or "Не удалось выпустить токен")
    return {"ok": True, "bot_id": bot_id, "token": token}


# Те же обработчики, что и в публичном API (/api/public/v1/bots), с той же авторизацией:
# сторона бота — по токену бота, сторона пользователя — по сессии/API-ключу.
_BOT_ALIASES = (
    ("/{bot_id}/updates/push", push_bot_update, ["POST"]),
    ("/{bot_id}/updates", get_bot_updates, ["GET"]),
    ("/{bot_id}/send", send_bot_message, ["POST"]),
    ("/{bot_id}/sendMessage", send_bot_message, ["POST"]),
    ("/{bot_id}/send_message", send_bot_message, ["POST"]),
    ("/{bot_id}/send-message", send_bot_message, ["POST"]),
    ("/{bot_id}/callback", handle_bot_callback, ["POST"]),
    ("/{bot_id}/callback_query", handle_bot_callback, ["POST"]),
    ("/{bot_id}/callback-query", handle_bot_callback, ["POST"]),
    ("/{bot_id}/answerCallbackQuery", answer_bot_callback_query, ["POST"]),
    ("/{bot_id}/answer_callback_query", answer_bot_callback_query, ["POST"]),
    ("/{bot_id}/answer-callback-query", answer_bot_callback_query, ["POST"]),
    ("/{bot_id}/permissions", get_bot_permissions_current, ["GET"]),
    ("/{bot_id}/permissions/{user_id}", get_bot_user_permissions, ["GET"]),
    ("/{bot_id}/permissions/grant", grant_bot_permissions, ["POST"]),
    ("/{bot_id}/outbox", get_bot_outbox, ["GET"]),
)
for _path, _endpoint, _methods in _BOT_ALIASES:
    bots_router.add_api_route(
        _path,
        _endpoint,
        methods=_methods,
        operation_id=f"v1_bots_{_endpoint.__name__}_{_path.strip('/').replace('/', '_').replace('{', '').replace('}', '').replace('-', '_')}",
    )
