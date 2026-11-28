"""Хранение состояний в памяти процесса (теряются при перезапуске)."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Optional

from botiksdk.fsm.state import StateType, resolve_state
from botiksdk.fsm.storage.base import BaseStorage, StorageKey


@dataclass
class _Record:
    state: Optional[str] = None
    data: dict[str, Any] = field(default_factory=dict)


class MemoryStorage(BaseStorage):
    """Хранилище по умолчанию. Для продакшена используйте :class:`RedisStorage`."""

    def __init__(self) -> None:
        self.storage: defaultdict[StorageKey, _Record] = defaultdict(_Record)

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        self.storage[key].state = resolve_state(state)

    async def get_state(self, key: StorageKey) -> Optional[str]:
        return self.storage[key].state if key in self.storage else None

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        self.storage[key].data = deepcopy(data)

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        return deepcopy(self.storage[key].data) if key in self.storage else {}
