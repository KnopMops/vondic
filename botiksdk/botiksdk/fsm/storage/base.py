"""Хранилище состояний FSM: интерфейс и ключ."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

from botiksdk.fsm.state import StateType

DEFAULT_DESTINY = "default"


@dataclass(frozen=True)
class StorageKey:
    """Чьё это состояние: бот + чат + пользователь (+ «назначение» для нескольких FSM)."""

    bot_id: str
    chat_id: str
    user_id: str
    thread_id: Optional[str] = None
    destiny: str = DEFAULT_DESTINY


class BaseStorage(ABC):
    """Интерфейс хранилища. Свою реализацию (БД, Mongo…) делают наследованием."""

    @abstractmethod
    async def set_state(self, key: StorageKey, state: StateType = None) -> None: ...

    @abstractmethod
    async def get_state(self, key: StorageKey) -> Optional[str]: ...

    @abstractmethod
    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None: ...

    @abstractmethod
    async def get_data(self, key: StorageKey) -> dict[str, Any]: ...

    async def update_data(self, key: StorageKey, data: dict[str, Any]) -> dict[str, Any]:
        current = await self.get_data(key)
        current.update(data)
        await self.set_data(key, current)
        return dict(current)

    async def close(self) -> None:
        """Закрыть соединения (вызывается при остановке диспетчера)."""
