"""Нажатие на inline-кнопку."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Optional

from botiksdk.types.base import VondicObject
from botiksdk.types.message import Message
from botiksdk.types.objects import User


@dataclass(kw_only=True)
class CallbackQuery(VondicObject):
    """Нажатие кнопки с ``callback_data``.

    На каждое нажатие стоит ответить :meth:`answer` — пользователь увидит
    всплывающее уведомление (или окно, если ``show_alert=True``)::

        @router.callback_query(F.data == "like")
        async def like(callback: CallbackQuery):
            await callback.answer("Спасибо!")
            await callback.message.edit_text("❤️ Вам понравилось")
    """

    __aliases__: ClassVar[dict[str, str]] = {"from_user": "from"}

    id: str
    from_user: Optional[User] = None
    message: Optional[Message] = None
    inline_message_id: Optional[str] = None
    chat_instance: Optional[str] = None
    data: Optional[str] = None
    game_short_name: Optional[str] = None

    @classmethod
    def model_validate(cls, data: Any, *, bot: Any = None) -> "CallbackQuery":
        if isinstance(data, dict):
            data = dict(data)
            if "from" not in data and "from_user" in data:
                data["from"] = data.pop("from_user")
            data.setdefault("data", "")
        return super().model_validate(data, bot=bot)

    async def answer(self, text: Optional[str] = None, show_alert: Optional[bool] = None,
                     url: Optional[str] = None, cache_time: Optional[int] = None, **kwargs: Any) -> bool:
        """Ответить на нажатие: всплывающий текст, окно-предупреждение или открыть ``url``."""
        return await self.bot.answer_callback_query(
            callback_query_id=self.id, text=text, show_alert=show_alert, url=url, cache_time=cache_time, **kwargs
        )
