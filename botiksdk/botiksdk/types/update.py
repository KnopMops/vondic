"""Апдейт — входящее событие для бота."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from botiksdk.types.base import VondicObject
from botiksdk.types.callback_query import CallbackQuery
from botiksdk.types.message import Message
from botiksdk.types.objects import Poll, PollAnswer

#: Порядок важен: первый заполненный тип определяет :attr:`Update.event_type`.
UPDATE_TYPES = (
    "message",
    "edited_message",
    "channel_post",
    "edited_channel_post",
    "callback_query",
    "inline_query",
    "chosen_inline_result",
    "poll",
    "poll_answer",
    "my_chat_member",
    "chat_member",
    "chat_join_request",
)


@dataclass(kw_only=True)
class Update(VondicObject):
    """Одно входящее событие. Заполнено ровно одно поле — его имя в :attr:`event_type`."""

    update_id: int = 0
    message: Optional[Message] = None
    edited_message: Optional[Message] = None
    channel_post: Optional[Message] = None
    edited_channel_post: Optional[Message] = None
    callback_query: Optional[CallbackQuery] = None
    inline_query: Optional[dict] = None
    chosen_inline_result: Optional[dict] = None
    poll: Optional[Poll] = None
    poll_answer: Optional[PollAnswer] = None
    my_chat_member: Optional[dict] = None
    chat_member: Optional[dict] = None
    chat_join_request: Optional[dict] = None

    @classmethod
    def model_validate(cls, data: Any, *, bot: Any = None) -> "Update":
        if isinstance(data, dict):
            data = dict(data)
            try:
                data["update_id"] = int(data.get("update_id") or data.get("id") or 0)
            except (TypeError, ValueError):
                data["update_id"] = 0
        return super().model_validate(data, bot=bot)

    # Совместимость с botiksdk < 1.0: Update.from_dict(raw)
    @classmethod
    def from_dict(cls, data: Any) -> Optional["Update"]:
        return None if data is None else cls.model_validate(data)

    @property
    def event_type(self) -> str:
        """Тип события: ``"message"``, ``"callback_query"``... или ``"unknown"``."""
        for name in UPDATE_TYPES:
            if getattr(self, name) is not None:
                return name
        return "unknown"

    @property
    def event(self) -> Any:
        """Само событие (объект из заполненного поля)."""
        return getattr(self, self.event_type, None)
