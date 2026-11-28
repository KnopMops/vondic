"""Публичный API для разработчиков и ботов: /api/public/v1 и /api/public/v2.

Авторизация: API-ключ (X-API-Key / Authorization: Bearer <key>) или токен бота
(Authorization: Bot <token> / X-Bot-Token).
"""
from fastapi import APIRouter

from app.api.public.shared import shared_public_router
from app.api.public.v1.account import public_account_router
from app.api.public.v1.bot_api import bot_api_router
from app.api.public.v1.bots import public_bots_router
from app.api.public.v2.calls import v2_calls_router
from app.api.public.v2.chat import v2_chat_router
from app.api.public.v2.marketplace import v2_marketplace_router
from app.api.public.v2.webhooks import v2_webhooks_router

public_router = APIRouter()

# Пользователи, посты, комментарии, сообщения, почта — одинаково в обеих версиях.
public_router.include_router(shared_public_router, prefix="/api/public/v1")
public_router.include_router(shared_public_router, prefix="/api/public/v2")

# v1: аккаунт разработчика и Bot API
public_router.include_router(public_account_router)
public_router.include_router(public_bots_router)
public_router.include_router(bot_api_router)  # Telegram-style: /api/public/v1/bot/{method}

# v2: чат, звонки, маркетплейс и вебхуки ботов
public_router.include_router(v2_chat_router)
public_router.include_router(v2_calls_router)
public_router.include_router(v2_marketplace_router)
public_router.include_router(v2_webhooks_router)
