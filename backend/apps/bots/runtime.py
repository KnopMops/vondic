"""Асинхронная среда выполнения ботов Vondic.

Улучшения по сравнению с legacy `bot_runtime.py`:
- `wait_for_updates` использует нативный `redis.asyncio.blpop` (без pubsub-утечек и 0.5s цикла).
- Доставка вебхуков через единый `httpx.AsyncClient` с семафором и экспоненциальными ретраями.
- Кэширование авторизации бота по `SHA-256` токена в Redis (`bot_token:{sha256}`).
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from typing import Any, Optional

import httpx
from django.core.cache import cache

from apps.bots.models import Bot
from apps.core.auth import sha256_hex
from apps.core.redis_client import get_async_redis
from apps.core.ssrf import validate_url_ssrf

logger = logging.getLogger(__name__)

WEBHOOK_TIMEOUT_SECONDS = 10.0
WEBHOOK_MAX_RETRIES = 3
_WEBHOOK_SEMAPHORE = asyncio.Semaphore(64)
_HTTP_CLIENT: Optional[httpx.AsyncClient] = None


def _get_http_client() -> httpx.AsyncClient:
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        _HTTP_CLIENT = httpx.AsyncClient(
            timeout=httpx.Timeout(WEBHOOK_TIMEOUT_SECONDS),
            follow_redirects=False,
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
        )
    return _HTTP_CLIENT


def updates_key(bot_id: str) -> str:
    return f"bot:updates:{bot_id}"


def webhook_cache_key(bot_id: str) -> str:
    return f"bot:webhook:{bot_id}"


def new_update_id() -> int:
    return int(time.time() * 1000) * 1000 + random.randint(0, 999)


async def authenticate_bot(bot_token: str) -> Optional[Bot]:
    """Поиск бота по токену с кэшированием в Redis на 5 минут."""
    token_hash = sha256_hex(bot_token)
    cache_key = f"bot_token:{token_hash}"
    cached_id = await cache.aget(cache_key)
    if cached_id:
        bot = await Bot.objects.filter(id=cached_id, is_active=1).afirst()
        if bot:
            return bot

    bot = await Bot.objects.filter(bot_token_sha256=token_hash, is_active=1).afirst()
    if bot:
        await cache.aset(cache_key, str(bot.id), timeout=300)
    return bot


async def wait_for_updates(bot_id: str, limit: int = 100, timeout: int = 0) -> list[dict[str, Any]]:
    """Асинхронный long-poll через Redis BLPOP без pubsub и polling-цикла."""
    r = get_async_redis()
    key = updates_key(bot_id)
    limit = max(1, min(limit, 100))

    items: list[dict[str, Any]] = []
    if timeout > 0:
        first = await r.blpop(key, timeout=min(timeout, 50))
        if first:
            items.append(json.loads(first[1]))
    else:
        raw = await r.lpop(key)
        if raw:
            items.append(json.loads(raw))

    if items and limit > 1:
        pipe = r.pipeline()
        for _ in range(limit - 1):
            pipe.lpop(key)
        for raw in await pipe.execute():
            if raw is None:
                break
            items.append(json.loads(raw))
    return items


async def get_webhook_config(bot_id: str) -> Optional[dict[str, Any]]:
    r = get_async_redis()
    raw = await r.get(webhook_cache_key(bot_id))
    return json.loads(raw) if raw else None


async def set_webhook_config(
    bot_id: str,
    url: str,
    secret_token: str = "",
    max_connections: int = 40,
    allowed_updates: Optional[list[str]] = None,
) -> None:
    safe, error = validate_url_ssrf(url)
    if not safe or not url.startswith("https://"):
        raise ValueError(f"Недопустимый URL вебхука: {error or 'нужен https://'}")
    payload = {
        "url": url,
        "secret_token": secret_token,
        "max_connections": max(1, min(int(max_connections), 100)),
        "allowed_updates": allowed_updates or [],
    }
    r = get_async_redis()
    await r.set(webhook_cache_key(bot_id), json.dumps(payload))


async def delete_webhook_config(bot_id: str, drop_pending_updates: bool = False) -> None:
    r = get_async_redis()
    await r.delete(webhook_cache_key(bot_id))
    if drop_pending_updates:
        await r.delete(updates_key(bot_id))


async def deliver_webhook(bot_id: str, webhook: dict[str, Any], update: dict[str, Any]) -> bool:
    """Асинхронная доставка вебхука с семафором и экспоненциальным backoff."""
    headers = {"Content-Type": "application/json"}
    if webhook.get("secret_token"):
        headers["X-Vondic-Bot-Api-Secret-Token"] = webhook["secret_token"]

    client = _get_http_client()
    last_error = ""
    async with _WEBHOOK_SEMAPHORE:
        for attempt in range(WEBHOOK_MAX_RETRIES):
            try:
                resp = await client.post(webhook["url"], json=update, headers=headers)
                if resp.status_code < 300:
                    return True
                last_error = f"HTTP {resp.status_code}"
            except Exception as exc:
                last_error = str(exc)[:200]
            if attempt < WEBHOOK_MAX_RETRIES - 1:
                await asyncio.sleep(0.5 * (2**attempt))

    # Не теряем апдейт — возвращаем в очередь getUpdates
    logger.warning("bot %s webhook failed after %d retries: %s", bot_id, WEBHOOK_MAX_RETRIES, last_error)
    r = get_async_redis()
    webhook.update(last_error_date=int(time.time()), last_error_message=last_error)
    await r.set(webhook_cache_key(bot_id), json.dumps(webhook))
    await r.rpush(updates_key(bot_id), json.dumps(update, ensure_ascii=False))
    return False
