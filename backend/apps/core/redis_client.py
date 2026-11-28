"""Общий клиент Redis (синхронный и асинхронный) из settings.REDIS_URL.

Единая точка доступа вместо хардкода host='redis' по всему проекту.
"""
from __future__ import annotations

from typing import Optional

import redis
import redis.asyncio as aioredis
from django.conf import settings

_SYNC_CLIENT: Optional[redis.Redis] = None
_ASYNC_CLIENT: Optional[aioredis.Redis] = None


def get_sync_redis() -> redis.Redis:
    global _SYNC_CLIENT
    if _SYNC_CLIENT is None:
        _SYNC_CLIENT = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    return _SYNC_CLIENT


def get_async_redis() -> aioredis.Redis:
    global _ASYNC_CLIENT
    if _ASYNC_CLIENT is None:
        _ASYNC_CLIENT = aioredis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    return _ASYNC_CLIENT
