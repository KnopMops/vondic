"""Контекст FSM, который получает обработчик в параметре ``state``."""
from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from botiksdk.fsm.state import StateType
from botiksdk.fsm.storage.base import BaseStorage, StorageKey


class FSMStrategy(str, Enum):
    """Чьё состояние хранится.

    * ``USER_IN_CHAT`` — у каждого пользователя в каждом чате своё (по умолчанию);
    * ``CHAT`` — одно на весь чат;
    * ``GLOBAL_USER`` — одно на пользователя во всех чатах.
    """

    USER_IN_CHAT = "user_in_chat"
    CHAT = "chat"
    GLOBAL_USER = "global_user"


def apply_strategy(strategy: FSMStrategy, chat_id: str, user_id: str) -> tuple[str, str]:
    if strategy == FSMStrategy.CHAT:
        return chat_id, chat_id
    if strategy == FSMStrategy.GLOBAL_USER:
        return user_id, user_id
    return chat_id, user_id


class FSMContext:
    """Состояние и данные диалога.

    ::

        await state.set_state(Form.name)
        await state.update_data(name="Аня")
        data = await state.get_data()      # {"name": "Аня"}
        await state.clear()                # сброс состояния и данных
    """

    def __init__(self, storage: BaseStorage, key: StorageKey) -> None:
        self.storage = storage
        self.key = key

    async def set_state(self, state: StateType = None) -> None:
        await self.storage.set_state(self.key, state)

    async def get_state(self) -> Optional[str]:
        return await self.storage.get_state(self.key)

    async def set_data(self, data: dict[str, Any]) -> None:
        await self.storage.set_data(self.key, data)

    async def get_data(self) -> dict[str, Any]:
        return await self.storage.get_data(self.key)

    async def get_value(self, key: str, default: Any = None) -> Any:
        return (await self.get_data()).get(key, default)

    async def update_data(self, data: Optional[dict[str, Any]] = None, **kwargs: Any) -> dict[str, Any]:
        """Дополнить данные: ``await state.update_data(age=20)``. Возвращает все данные."""
        merged = dict(data or {})
        merged.update(kwargs)
        return await self.storage.update_data(self.key, merged)

    async def clear(self) -> None:
        """Сбросить состояние и данные."""
        await self.set_state(None)
        await self.set_data({})

    # Совместимость с botiksdk < 1.0 — там FSMContext создавался по (user_id, chat_id).
    @property
    def _user_id(self) -> str:
        return self.key.user_id

    @property
    def _chat_id(self) -> str:
        return self.key.chat_id
