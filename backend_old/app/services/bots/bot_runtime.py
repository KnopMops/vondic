"""Среда выполнения ботов: очереди апдейтов, исходящие сообщения, вебхуки.

Модель повторяет Telegram Bot API:

* апдейты для бота (сообщения пользователей, нажатия кнопок) копятся в очереди
  ``bot:updates:{bot_id}`` и забираются через getUpdates — или сразу отправляются
  на вебхук бота, если он задан через setWebhook;
* всё, что бот отправляет в чат, попадает в очередь ``bot:outbox:{bot_id}:{chat_id}``,
  которую забирает веб-клиент. Элемент очереди — сообщение в формате Telegram
  (``message_id``, ``date``, ``chat``, ``from``, ``text``/``photo``/…) либо служебное
  действие с полем ``action``: ``edit``, ``delete``, ``callback_answer``, ``chat_action``;
* отправленные сообщения хранятся ``bot:msg:{bot_id}:{message_id}`` (7 дней), чтобы
  их можно было редактировать/удалять и подставлять в ``callback_query.message``.
"""
from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
import uuid
from typing import Any, Optional

import redis as redis_mod
import requests

from app.core.ssrf import validate_url_ssrf

logger = logging.getLogger(__name__)

MESSAGE_TTL_SECONDS = 7 * 24 * 3600
CALLBACK_TTL_SECONDS = 3600
OUTBOX_TTL_SECONDS = 24 * 3600
WEBHOOK_TIMEOUT_SECONDS = 10

# Значения «кубиков» — как в Telegram: эмодзи → максимальное значение.
DICE_RANGES = {"🎲": 6, "🎯": 6, "🎳": 6, "🏀": 5, "⚽": 5, "🎰": 64}

_REDIS: Optional[redis_mod.Redis] = None


def get_redis() -> redis_mod.Redis:
    global _REDIS
    if _REDIS is None:
        url = os.environ.get("REDIS_URL")
        if url:
            _REDIS = redis_mod.Redis.from_url(url, decode_responses=True)
        else:
            _REDIS = redis_mod.Redis(
                host=os.environ.get("REDIS_HOST", "redis"),
                port=int(os.environ.get("REDIS_PORT", 6379)),
                password=os.environ.get("REDIS_PASSWORD") or None,
                db=0,
                decode_responses=True,
            )
    return _REDIS


# ── Очереди ───────────────────────────────────────────────────────

def q_push(key: str, item: dict, ttl: Optional[int] = None) -> None:
    r = get_redis()
    r.rpush(key, json.dumps(item, ensure_ascii=False))
    if ttl:
        r.expire(key, ttl)


def q_drain(key: str, limit: int = 100) -> list[dict]:
    pipe = get_redis().pipeline()
    for _ in range(limit):
        pipe.lpop(key)
    items = []
    for raw in pipe.execute():
        if raw is None:
            break
        items.append(json.loads(raw))
    return items


def notify(channel: str) -> None:
    try:
        get_redis().publish(channel, "1")
    except Exception:
        logger.debug("Redis publish failed for %s", channel)


def wait_for_updates(bot_id: str, limit: int, max_wait: float) -> list[dict]:
    """Long-poll очереди апдейтов (блокирующий — вызывать через asyncio.to_thread)."""
    key = updates_key(bot_id)
    items = q_drain(key, limit)
    if items or max_wait <= 0:
        return items
    deadline = time.time() + max_wait
    pubsub = get_redis().pubsub()
    try:
        pubsub.subscribe(key)
        while time.time() < deadline:
            msg = pubsub.get_message(timeout=min(deadline - time.time(), 0.5))
            items = q_drain(key, limit)
            if items or (msg and msg.get("type") == "message"):
                break
    finally:
        try:
            pubsub.unsubscribe()
            pubsub.close()
        except Exception:
            pass
    return items or q_drain(key, limit)


def updates_key(bot_id: str) -> str:
    return f"bot:updates:{bot_id}"


def outbox_key(bot_id: str, chat_id: str) -> str:
    return f"bot:outbox:{bot_id}:{chat_id}"


# ── Апдейты для бота (с доставкой на вебхук) ──────────────────────

def mark_chat_started(bot_id: str, chat_id: str) -> None:
    """Пользователь написал боту или нажал кнопку — теперь бот может ему отвечать."""
    get_redis().sadd(f"bot:chats:{bot_id}", str(chat_id))


def chat_started(bot_id: str, chat_id: str) -> bool:
    return bool(get_redis().sismember(f"bot:chats:{bot_id}", str(chat_id)))


def new_update_id() -> int:
    return int(time.time() * 1000) * 1000 + random.randint(0, 999)


def enqueue_update(bot_id: str, update: dict) -> None:
    """Апдейт для бота: на вебхук (если задан) или в очередь getUpdates."""
    update.setdefault("update_id", new_update_id())
    webhook = get_webhook(bot_id)
    if webhook:
        threading.Thread(target=_deliver_webhook, args=(bot_id, webhook, update), daemon=True).start()
        return
    q_push(updates_key(bot_id), update)
    notify(updates_key(bot_id))


def _deliver_webhook(bot_id: str, webhook: dict, update: dict) -> None:
    headers = {"Content-Type": "application/json"}
    if webhook.get("secret_token"):
        headers["X-Vondic-Bot-Api-Secret-Token"] = webhook["secret_token"]
    try:
        resp = requests.post(
            webhook["url"], json=update, headers=headers, timeout=WEBHOOK_TIMEOUT_SECONDS, allow_redirects=False
        )
        if resp.status_code < 300:
            return
        error = f"HTTP {resp.status_code}"
    except Exception as e:
        error = str(e)[:200]
    # Вебхук недоступен — апдейт не теряем: кладём в очередь, бот заберёт его позже.
    logger.warning("bot %s webhook delivery failed: %s", bot_id, error)
    webhook.update(last_error_date=int(time.time()), last_error_message=error)
    get_redis().set(f"bot:webhook:{bot_id}", json.dumps(webhook))
    q_push(updates_key(bot_id), update)


def get_webhook(bot_id: str) -> Optional[dict]:
    raw = get_redis().get(f"bot:webhook:{bot_id}")
    return json.loads(raw) if raw else None


def set_webhook(bot_id: str, url: str, secret_token: Optional[str], max_connections: Optional[int],
                allowed_updates: Optional[list]) -> None:
    safe, error = validate_url_ssrf(url)
    if not safe or not url.startswith("https://"):
        raise ValueError(f"Недопустимый URL вебхука: {error or 'нужен https://'}")
    get_redis().set(f"bot:webhook:{bot_id}", json.dumps({
        "url": url,
        "secret_token": secret_token or "",
        "max_connections": max_connections or 40,
        "allowed_updates": allowed_updates or [],
    }))


def delete_webhook(bot_id: str, drop_pending_updates: bool = False) -> None:
    r = get_redis()
    r.delete(f"bot:webhook:{bot_id}")
    if drop_pending_updates:
        r.delete(updates_key(bot_id))


def webhook_info(bot_id: str) -> dict:
    webhook = get_webhook(bot_id) or {}
    info: dict[str, Any] = {
        "url": webhook.get("url", ""),
        "has_custom_certificate": False,
        "pending_update_count": get_redis().llen(updates_key(bot_id)),
        "max_connections": webhook.get("max_connections", 40),
        "allowed_updates": webhook.get("allowed_updates", []),
    }
    if webhook.get("last_error_date"):
        info["last_error_date"] = webhook["last_error_date"]
        info["last_error_message"] = webhook.get("last_error_message", "")
    return info


# ── Сообщения бота ────────────────────────────────────────────────

def new_message_id() -> str:
    return uuid.uuid4().hex[:16]


def bot_user(bot) -> dict:
    return {
        "id": str(bot.id),
        "is_bot": True,
        "username": bot.name,
        "first_name": bot.name,
        "avatar_url": bot.avatar_url,
    }


def normalize_message_id(raw: Any) -> str:
    """Веб-клиент хранит id как «bot_id:message_id:date» — достаём исходный message_id."""
    value = str(raw or "")
    parts = value.split(":")
    return parts[1] if len(parts) == 3 else value


def store_message(bot_id: str, item: dict) -> None:
    get_redis().set(f"bot:msg:{bot_id}:{item['message_id']}", json.dumps(item, ensure_ascii=False),
                    ex=MESSAGE_TTL_SECONDS)


def load_message(bot_id: str, message_id: Any) -> Optional[dict]:
    raw = get_redis().get(f"bot:msg:{bot_id}:{normalize_message_id(message_id)}")
    return json.loads(raw) if raw else None


def forget_message(bot_id: str, message_id: str) -> None:
    get_redis().delete(f"bot:msg:{bot_id}:{message_id}")


def deliver_to_chat(bot_id: str, chat_id: str, item: dict) -> None:
    q_push(outbox_key(bot_id, chat_id), item, ttl=OUTBOX_TTL_SECONDS)


def build_message(bot, chat_id: str, content: dict) -> dict:
    """Сообщение бота в формате Telegram + поля совместимости (bot_id, chat_id, created_at)."""
    now = time.time()
    item = {
        "message_id": new_message_id(),
        "date": int(now),
        "chat": {"id": str(chat_id), "type": "private"},
        "from": bot_user(bot),
        "bot_id": str(bot.id),
        "chat_id": str(chat_id),
        "created_at": now,
    }
    item.update({k: v for k, v in content.items() if v is not None})
    return item


def roll_dice(emoji: str) -> int:
    return random.randint(1, DICE_RANGES.get(emoji, 6))


# ── Callback query ────────────────────────────────────────────────

def remember_callback(callback_id: str, bot_id: str, user_id: str) -> None:
    get_redis().set(f"bot:cb:{callback_id}", json.dumps({"bot_id": bot_id, "user_id": user_id}),
                    ex=CALLBACK_TTL_SECONDS)


def resolve_callback(callback_id: str) -> Optional[dict]:
    raw = get_redis().get(f"bot:cb:{callback_id}")
    return json.loads(raw) if raw else None


# ── Команды бота (меню «/») ───────────────────────────────────────

def set_commands(bot_id: str, commands: list[dict], scope_key: str = "default") -> None:
    get_redis().hset(f"bot:commands:{bot_id}", scope_key, json.dumps(commands, ensure_ascii=False))


def get_commands(bot_id: str, scope_key: str = "default") -> list[dict]:
    raw = get_redis().hget(f"bot:commands:{bot_id}", scope_key)
    return json.loads(raw) if raw else []


def delete_commands(bot_id: str, scope_key: str = "default") -> None:
    get_redis().hdel(f"bot:commands:{bot_id}", scope_key)
