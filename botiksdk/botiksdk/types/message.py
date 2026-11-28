"""Сообщение и его сокращения (``message.answer()``, ``message.edit_text()``...)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, ClassVar, Optional, Union

from botiksdk.enums import ContentType
from botiksdk.types.base import VondicObject
from botiksdk.types.input_file import InputFile
from botiksdk.types.objects import (
    Animation,
    Audio,
    Chat,
    Contact,
    Dice,
    Document,
    Game,
    InlineKeyboardMarkup,
    Location,
    MessageEntity,
    PhotoSize,
    Poll,
    PollAnswer,
    ReplyMarkup,
    Sticker,
    User,
    Venue,
    Video,
    VideoNote,
    Voice,
)

if TYPE_CHECKING:
    from botiksdk.types.callback_query import CallbackQuery
    from botiksdk.types.input_media import MediaUnion

_CONTENT_FIELDS = (
    "text", "animation", "photo", "video", "audio", "document", "voice", "video_note", "sticker",
    "venue", "location", "contact", "poll", "dice", "game",
)


@dataclass(kw_only=True)
class Message(VondicObject):
    """Сообщение в чате.

    Тип содержимого — :attr:`content_type` (``"text"``, ``"photo"``...). Сокращения
    отправляют ответ в тот же чат::

        await message.answer("Привет")              # просто в чат
        await message.reply("Ответ на сообщение")   # с цитатой
        await message.answer_photo(FSInputFile("cat.jpg"), caption="Кот")

    Свои сообщения бот может изменить или удалить::

        sent = await message.answer("Загрузка…")
        await sent.edit_text("Готово ✅")
        await sent.delete()
    """

    __aliases__: ClassVar[dict[str, str]] = {"from_user": "from"}

    message_id: str
    date: Optional[datetime] = None
    chat: Optional[Chat] = None
    from_user: Optional[User] = None
    edit_date: Optional[int] = None
    media_group_id: Optional[str] = None
    reply_to_message: Optional["Message"] = None
    forward_origin: Optional[dict] = None
    forward_from: Optional[User] = None
    forward_from_chat: Optional[Chat] = None

    text: Optional[str] = None
    entities: Optional[list[MessageEntity]] = None
    caption: Optional[str] = None
    caption_entities: Optional[list[MessageEntity]] = None
    has_spoiler: Optional[bool] = None

    animation: Optional[Animation] = None
    photo: Optional[list[PhotoSize]] = None
    video: Optional[Video] = None
    audio: Optional[Audio] = None
    document: Optional[Document] = None
    voice: Optional[Voice] = None
    video_note: Optional[VideoNote] = None
    sticker: Optional[Sticker] = None
    location: Optional[Location] = None
    venue: Optional[Venue] = None
    contact: Optional[Contact] = None
    poll: Optional[Poll] = None
    poll_answer: Optional[PollAnswer] = None
    dice: Optional[Dice] = None
    game: Optional[Game] = None

    reply_markup: Optional[InlineKeyboardMarkup] = None

    @classmethod
    def model_validate(cls, data: Any, *, bot: Any = None) -> "Message":
        if isinstance(data, dict):
            data = dict(data)
            date = data.get("date")
            if isinstance(date, (int, float)):
                data["date"] = datetime.fromtimestamp(date, tz=timezone.utc)
            elif isinstance(date, str):
                try:
                    data["date"] = datetime.fromisoformat(date.replace("Z", "+00:00"))
                except ValueError:
                    data["date"] = None
            data.setdefault("message_id", data.get("id") or "")
            if "from" not in data and "from_user" in data:
                data["from"] = data.pop("from_user")
            if not isinstance(data.get("reply_markup"), dict) or "inline_keyboard" not in data.get("reply_markup", {}):
                data.pop("reply_markup", None)
        return super().model_validate(data, bot=bot)

    # ── Свойства ─────────────────────────────────────────────────
    @property
    def content_type(self) -> str:
        """Тип содержимого: значение :class:`~botiksdk.enums.ContentType`."""
        if self.poll_answer is not None:
            return "poll_answer"  # совместимость с botiksdk < 1.0
        for name in _CONTENT_FIELDS:
            if getattr(self, name) not in (None, [], ""):
                return name
        return ContentType.UNKNOWN.value

    @property
    def chat_id(self) -> str:
        return self.chat.id if self.chat else (self.from_user.id if self.from_user else "")

    @property
    def html_text(self) -> str:
        """Текст или подпись (Вондик хранит разметку в самом тексте)."""
        return self.text or self.caption or ""

    @property
    def content(self) -> Any:
        """Основное содержимое по :attr:`content_type` (совместимость с botiksdk < 1.0)."""
        return getattr(self, self.content_type, None)

    @property
    def media_file_id(self) -> Optional[str]:
        """file_id основного вложения (для фото — самый большой размер)."""
        if self.photo:
            return self.photo[-1].file_id
        for media in (self.video, self.animation, self.document, self.audio, self.voice, self.video_note, self.sticker):
            if media is not None:
                return media.file_id
        return None

    @property
    def file_url(self) -> Optional[str]:
        """Ссылка на основное вложение (совместимость с botiksdk < 1.0)."""
        if self.photo:
            return self.photo[-1].file_url
        for media in (self.video, self.animation, self.document, self.audio, self.voice, self.video_note, self.sticker):
            if media is not None:
                return media.file_url
        return None

    @property
    def raw(self) -> dict[str, Any]:
        """Исходный JSON сообщения (совместимость с botiksdk < 1.0)."""
        return self.model_dump()

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()

    def get_url(self) -> Optional[str]:
        return None

    # ── Отправка в этот чат ──────────────────────────────────────
    def _send_kwargs(self, kwargs: dict[str, Any], reply: bool) -> dict[str, Any]:
        kwargs.setdefault("chat_id", self.chat_id)
        if reply:
            kwargs.setdefault("reply_to_message_id", self.message_id)
        return kwargs

    async def answer(self, text: str, parse_mode: Optional[str] = None,
                     reply_markup: Optional[ReplyMarkup] = None, **kwargs: Any) -> "Message":
        """Отправить текст в этот чат."""
        return await self.bot.send_message(text=text, parse_mode=parse_mode, reply_markup=reply_markup,
                                           **self._send_kwargs(kwargs, False))

    async def reply(self, text: str, parse_mode: Optional[str] = None,
                    reply_markup: Optional[ReplyMarkup] = None, **kwargs: Any) -> "Message":
        """Ответить на это сообщение (с цитатой)."""
        return await self.bot.send_message(text=text, parse_mode=parse_mode, reply_markup=reply_markup,
                                           **self._send_kwargs(kwargs, True))

    async def answer_photo(self, photo: Union[InputFile, str], caption: Optional[str] = None, **kwargs: Any) -> "Message":
        return await self.bot.send_photo(photo=photo, caption=caption, **self._send_kwargs(kwargs, False))

    async def reply_photo(self, photo: Union[InputFile, str], caption: Optional[str] = None, **kwargs: Any) -> "Message":
        return await self.bot.send_photo(photo=photo, caption=caption, **self._send_kwargs(kwargs, True))

    async def answer_video(self, video: Union[InputFile, str], caption: Optional[str] = None, **kwargs: Any) -> "Message":
        return await self.bot.send_video(video=video, caption=caption, **self._send_kwargs(kwargs, False))

    async def reply_video(self, video: Union[InputFile, str], caption: Optional[str] = None, **kwargs: Any) -> "Message":
        return await self.bot.send_video(video=video, caption=caption, **self._send_kwargs(kwargs, True))

    async def answer_animation(self, animation: Union[InputFile, str], caption: Optional[str] = None,
                               **kwargs: Any) -> "Message":
        return await self.bot.send_animation(animation=animation, caption=caption, **self._send_kwargs(kwargs, False))

    async def answer_audio(self, audio: Union[InputFile, str], caption: Optional[str] = None, **kwargs: Any) -> "Message":
        return await self.bot.send_audio(audio=audio, caption=caption, **self._send_kwargs(kwargs, False))

    async def answer_document(self, document: Union[InputFile, str], caption: Optional[str] = None,
                              **kwargs: Any) -> "Message":
        return await self.bot.send_document(document=document, caption=caption, **self._send_kwargs(kwargs, False))

    async def reply_document(self, document: Union[InputFile, str], caption: Optional[str] = None,
                             **kwargs: Any) -> "Message":
        return await self.bot.send_document(document=document, caption=caption, **self._send_kwargs(kwargs, True))

    async def answer_voice(self, voice: Union[InputFile, str], caption: Optional[str] = None, **kwargs: Any) -> "Message":
        return await self.bot.send_voice(voice=voice, caption=caption, **self._send_kwargs(kwargs, False))

    async def answer_video_note(self, video_note: Union[InputFile, str], **kwargs: Any) -> "Message":
        return await self.bot.send_video_note(video_note=video_note, **self._send_kwargs(kwargs, False))

    async def answer_sticker(self, sticker: Union[InputFile, str], **kwargs: Any) -> "Message":
        return await self.bot.send_sticker(sticker=sticker, **self._send_kwargs(kwargs, False))

    async def answer_media_group(self, media: list["MediaUnion"], **kwargs: Any) -> list["Message"]:
        return await self.bot.send_media_group(media=media, **self._send_kwargs(kwargs, False))

    async def answer_location(self, latitude: float, longitude: float, **kwargs: Any) -> "Message":
        return await self.bot.send_location(latitude=latitude, longitude=longitude, **self._send_kwargs(kwargs, False))

    async def answer_venue(self, latitude: float, longitude: float, title: str, address: str,
                           **kwargs: Any) -> "Message":
        return await self.bot.send_venue(latitude=latitude, longitude=longitude, title=title, address=address,
                                         **self._send_kwargs(kwargs, False))

    async def answer_contact(self, phone_number: str, first_name: str, **kwargs: Any) -> "Message":
        return await self.bot.send_contact(phone_number=phone_number, first_name=first_name,
                                           **self._send_kwargs(kwargs, False))

    async def answer_poll(self, question: str, options: list[str], **kwargs: Any) -> "Message":
        return await self.bot.send_poll(question=question, options=options, **self._send_kwargs(kwargs, False))

    async def answer_dice(self, emoji: str = "🎲", **kwargs: Any) -> "Message":
        return await self.bot.send_dice(emoji=emoji, **self._send_kwargs(kwargs, False))

    async def answer_chat_action(self, action: str = "typing") -> bool:
        return await self.bot.send_chat_action(chat_id=self.chat_id, action=action)

    # ── Изменение собственного сообщения бота ────────────────────
    async def edit_text(self, text: str, parse_mode: Optional[str] = None,
                        reply_markup: Optional[InlineKeyboardMarkup] = None, **kwargs: Any) -> "Message":
        """Изменить текст (только сообщения этого бота)."""
        return await self.bot.edit_message_text(text=text, chat_id=self.chat_id, message_id=self.message_id,
                                                parse_mode=parse_mode, reply_markup=reply_markup, **kwargs)

    async def edit_caption(self, caption: str, parse_mode: Optional[str] = None,
                           reply_markup: Optional[InlineKeyboardMarkup] = None, **kwargs: Any) -> "Message":
        return await self.bot.edit_message_caption(chat_id=self.chat_id, message_id=self.message_id, caption=caption,
                                                   parse_mode=parse_mode, reply_markup=reply_markup, **kwargs)

    async def edit_reply_markup(self, reply_markup: Optional[InlineKeyboardMarkup] = None) -> "Message":
        """Заменить (или убрать, если ``None``) кнопки под сообщением."""
        return await self.bot.edit_message_reply_markup(chat_id=self.chat_id, message_id=self.message_id,
                                                        reply_markup=reply_markup)

    async def delete_reply_markup(self) -> "Message":
        return await self.edit_reply_markup(None)

    async def delete(self) -> bool:
        """Удалить сообщение (только сообщения этого бота)."""
        return await self.bot.delete_message(chat_id=self.chat_id, message_id=self.message_id)

    async def copy_to(self, chat_id: str, **kwargs: Any) -> Any:
        """Скопировать сообщение в другой чат (без пометки «переслано»)."""
        return await self.bot.copy_message(chat_id=chat_id, from_chat_id=self.chat_id,
                                           message_id=self.message_id, **kwargs)

    async def forward(self, chat_id: str, **kwargs: Any) -> "Message":
        """Переслать сообщение в другой чат."""
        return await self.bot.forward_message(chat_id=chat_id, from_chat_id=self.chat_id,
                                              message_id=self.message_id, **kwargs)

    async def send_copy(self, chat_id: str, reply_markup: Optional[ReplyMarkup] = None, **kwargs: Any) -> "Message":
        """Отправить в другой чат такое же сообщение заново (работает и для входящих сообщений)."""
        ct = self.content_type
        if ct == "text":
            return await self.bot.send_message(chat_id=chat_id, text=self.text or "", reply_markup=reply_markup, **kwargs)
        sender = {
            "photo": ("send_photo", lambda: self.photo[-1].file_id),  # type: ignore[index]
            "video": ("send_video", lambda: self.video.file_id),  # type: ignore[union-attr]
            "animation": ("send_animation", lambda: self.animation.file_id),  # type: ignore[union-attr]
            "audio": ("send_audio", lambda: self.audio.file_id),  # type: ignore[union-attr]
            "document": ("send_document", lambda: self.document.file_id),  # type: ignore[union-attr]
            "voice": ("send_voice", lambda: self.voice.file_id),  # type: ignore[union-attr]
            "sticker": ("send_sticker", lambda: self.sticker.file_id),  # type: ignore[union-attr]
        }.get(ct)
        if sender:
            method, get_file = sender
            extra = {"caption": self.caption} if self.caption and ct not in ("sticker",) else {}
            return await getattr(self.bot, method)(chat_id, get_file(), reply_markup=reply_markup, **extra, **kwargs)
        if ct == "location" and self.location:
            return await self.bot.send_location(chat_id=chat_id, latitude=self.location.latitude,
                                                longitude=self.location.longitude, reply_markup=reply_markup, **kwargs)
        if ct == "contact" and self.contact:
            return await self.bot.send_contact(chat_id=chat_id, phone_number=self.contact.phone_number,
                                               first_name=self.contact.first_name, last_name=self.contact.last_name,
                                               reply_markup=reply_markup, **kwargs)
        raise TypeError(f"send_copy не поддерживает сообщения типа {ct}")
