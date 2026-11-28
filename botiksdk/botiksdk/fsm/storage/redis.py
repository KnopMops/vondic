"""Хранение состояний в Redis — переживает перезапуск бота и работает с несколькими процессами.

Нужен пакет ``redis``: ``pip install "botiksdk[redis]"``.

::

    storage = RedisStorage.from_url("redis://localhost:6379/0", state_ttl=86400)
    dp = Dispatcher(storage=storage)
"""
from __future__ import annotations

import json
from typing import Any, Callable, Optional

from botiksdk.fsm.state import StateType, resolve_state
from botiksdk.fsm.storage.base import BaseStorage, StorageKey

try:
    from redis.asyncio import Redis
except ImportError as e:  # pragma: no cover
    raise ImportError('RedisStorage требует пакет redis: pip install "botiksdk[redis]"') from e


class KeyBuilder:
    """Формат ключей: ``fsm:{bot}:{chat}:{user}[:{thread}][:{destiny}]:{part}``."""

    def __init__(self, prefix: str = "fsm", with_destiny: bool = False) -> None:
        self.prefix = prefix
        self.with_destiny = with_destiny

    def build(self, key: StorageKey, part: str) -> str:
        parts = [self.prefix, key.bot_id, key.chat_id, key.user_id]
        if key.thread_id:
            parts.append(key.thread_id)
        if self.with_destiny or key.destiny != "default":
            parts.append(key.destiny)
        parts.append(part)
        return ":".join(parts)


class RedisStorage(BaseStorage):
    """Хранилище в Redis.

    :param redis: клиент ``redis.asyncio.Redis``
    :param state_ttl: через сколько секунд забыть состояние (``None`` — не забывать)
    :param data_ttl: то же для данных
    """

    def __init__(self, redis: Redis, *, key_builder: Optional[KeyBuilder] = None,
                 state_ttl: Optional[int] = None, data_ttl: Optional[int] = None,
                 json_dumps: Callable[..., str] = json.dumps, json_loads: Callable[..., Any] = json.loads) -> None:
        self.redis = redis
        self.key_builder = key_builder or KeyBuilder()
        self.state_ttl = state_ttl
        self.data_ttl = data_ttl
        self.json_dumps = json_dumps
        self.json_loads = json_loads

    @classmethod
    def from_url(cls, url: str, **kwargs: Any) -> "RedisStorage":
        return cls(Redis.from_url(url, decode_responses=True), **kwargs)

    async def close(self) -> None:
        await self.redis.aclose()

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        redis_key = self.key_builder.build(key, "state")
        value = resolve_state(state)
        if value is None:
            await self.redis.delete(redis_key)
        else:
            await self.redis.set(redis_key, value, ex=self.state_ttl)

    async def get_state(self, key: StorageKey) -> Optional[str]:
        value = await self.redis.get(self.key_builder.build(key, "state"))
        return value.decode() if isinstance(value, bytes) else value

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        redis_key = self.key_builder.build(key, "data")
        if not data:
            await self.redis.delete(redis_key)
        else:
            await self.redis.set(redis_key, self.json_dumps(data), ex=self.data_ttl)

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        value = await self.redis.get(self.key_builder.build(key, "data"))
        if value is None:
            return {}
        return self.json_loads(value.decode() if isinstance(value, bytes) else value)
