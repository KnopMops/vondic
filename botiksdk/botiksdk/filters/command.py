"""Фильтры команд: Command('start'), CommandStart()."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from botiksdk.filters.base import Filter, FilterResult


@dataclass
class CommandObject:
    prefix: str
    command: str
    args: Optional[str] = None


class Command(Filter):
    def __init__(self, *commands: str, prefix: str = "/") -> None:
        self.commands = tuple(c.lstrip(prefix).lower() for c in commands)
        self.prefix = prefix

    async def __call__(self, event: Any) -> FilterResult:
        text = getattr(event, "text", None) or getattr(event, "caption", None)
        if not isinstance(text, str) or not text.startswith(self.prefix):
            return False
        parts = text.split(maxsplit=1)
        cmd = parts[0][len(self.prefix):].split("@", 1)[0].lower()
        if self.commands and cmd not in self.commands:
            return False
        args = parts[1] if len(parts) > 1 else None
        return {"command": CommandObject(prefix=self.prefix, command=cmd, args=args)}


class CommandStart(Command):
    def __init__(self) -> None:
        super().__init__("start")
