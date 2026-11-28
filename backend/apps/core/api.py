"""Системные маршруты: /health, /api/v1/health, /metrics."""
from __future__ import annotations

import msgspec
from asgiref.sync import sync_to_async
from django.db import connection
from django_bolt import Router

from apps.core.redis_client import get_async_redis

system_router = Router(tags=["System"])


class HealthResponse(msgspec.Struct):
    status: str
    engine: str
    database: str
    redis: str


async def _check_health() -> HealthResponse:
    db_status = "ok"
    try:
        await sync_to_async(connection.ensure_connection)()
    except Exception:
        db_status = "error"

    redis_status = "ok"
    try:
        r = get_async_redis()
        await r.ping()
    except Exception:
        redis_status = "unavailable"

    return HealthResponse(
        status="ok" if db_status == "ok" else "degraded",
        engine="django-bolt",
        database=db_status,
        redis=redis_status,
    )


@system_router.get("/health")
async def health() -> HealthResponse:
    return await _check_health()


@system_router.get("/api/v1/health")
async def api_v1_health() -> HealthResponse:
    return await _check_health()
