"""Служебные эндпоинты: healthcheck, онлайн-счётчик, совместимые пути push-подписки."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.account.users import push_subscribe
from app.core.database import get_async_db
from app.models.user import User

system_router = APIRouter()


@system_router.get("/healthz", tags=["Health"])
@system_router.get("/api/v1/healthz", tags=["Health"])
async def healthz():
    return {"status": "ok", "service": "vondic-backend"}


@system_router.get("/api/v1/online-users", tags=["Users"])
async def get_online_users(db: AsyncSession = Depends(get_async_db)):
    res = await db.execute(select(User).where(User.status == "online"))
    users = res.scalars().all()
    return {"count": len(users), "users": [u.to_dict() for u in users]}


# Старый путь подписки на push (/api/push/subscribe → /api/v1/push/subscribe через alias).
system_router.add_api_route(
    "/api/v1/push/subscribe",
    push_subscribe,
    methods=["POST"],
    tags=["Users"],
    operation_id="push_subscribe_legacy",
)
