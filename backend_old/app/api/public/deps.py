"""Авторизация публичного API (/api/public/v1, /api/public/v2).

Поддерживаются:
  1. API-ключ пользователя:  X-API-Key: <key>  или  Authorization: Bearer <key>
  2. Токен бота:             Authorization: Bot <token>  или  X-Bot-Token: <token>

API-ключ выпускается в настройках разработчика (/api/public/v1/account/api-key),
токен бота — через /api/public/v1/bots/{id}/token.
"""
from typing import Optional

from fastapi import Depends, Header, HTTPException, status

from app.models.user import User
from app.services.bots.bot_service import BotService
from app.services.users.user_service import UserService


def _extract_api_key(
    x_api_key: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
) -> Optional[str]:
    if x_api_key and x_api_key.strip():
        return x_api_key.strip()
    if authorization and authorization.startswith("Bearer "):
        return authorization[len("Bearer "):].strip() or None
    return None


def _extract_bot_token(
    authorization: Optional[str] = Header(None),
    x_bot_token: Optional[str] = Header(None),
) -> Optional[str]:
    if authorization and authorization.startswith("Bot "):
        return authorization[len("Bot "):].strip() or None
    if x_bot_token and x_bot_token.strip():
        return x_bot_token.strip()
    return None


def _ensure_active(user: User) -> User:
    if getattr(user, "is_blocked", 0) or getattr(user, "is_blocked_system", 0):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Аккаунт заблокирован")
    return user


async def get_api_key_user(api_key: Optional[str] = Depends(_extract_api_key)) -> User:
    """Пользователь — владелец API-ключа."""
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Нужен API-ключ: заголовок X-API-Key или Authorization: Bearer <key>",
        )
    user = UserService.get_user_by_api_key(api_key)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Недействительный API-ключ")
    return _ensure_active(user)


async def get_bot_or_api_key_user(
    bot_token: Optional[str] = Depends(_extract_bot_token),
    api_key: Optional[str] = Depends(_extract_api_key),
) -> dict:
    """Авторизация ботом или API-ключом.

    Возвращает {"auth_type": "bot"|"api_key", "bot_id", "user_id", "user"}.
    """
    if bot_token:
        bot = BotService.find_bot_by_token(bot_token)
        if bot:
            return {
                "auth_type": "bot",
                "bot_id": str(bot.id),
                "user_id": str(bot.owner_id) if bot.owner_id else str(bot.id),
                "user": None,
            }

    if api_key:
        user = UserService.get_user_by_api_key(api_key)
        if user:
            _ensure_active(user)
            return {"auth_type": "api_key", "bot_id": None, "user_id": str(user.id), "user": user}

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Нужна авторизация: X-API-Key, Authorization: Bearer <key> или Authorization: Bot <token>",
    )
