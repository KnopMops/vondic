"""Маршруты публичного API, одинаковые для /api/public/v1 и /api/public/v2.

Авторизация — API-ключ (X-API-Key / Authorization: Bearer <key>) или сессия.
Логика не дублируется: обработчики вызывают те же функции, что и /api/v1.
"""
from fastapi import APIRouter

from app.api.public.shared.mail import router as mail_router
from app.api.public.shared.social import router as social_router

shared_public_router = APIRouter()
shared_public_router.include_router(social_router)
shared_public_router.include_router(mail_router)
