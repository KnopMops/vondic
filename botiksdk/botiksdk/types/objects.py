"""Простые объекты Bot API: пользователь, чат, файлы, опросы, клавиатуры, команды.

Поля и названия совпадают с Telegram Bot API. Особенности Вондика:

* идентификаторы (``User.id``, ``Chat.id``, ``message_id``) — строки (UUID), а не числа;
* ``file_id`` — постоянная ссылка на файл; у медиа есть поле ``url`` для скачивания;
* у кнопок есть поля ``modal`` и ``web_modal`` (окна внутри Вондика).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Union

from botiksdk.types.base import VondicObject


# ── Пользователь и чат ────────────────────────────────────────────

@dataclass(kw_only=True)
class User(VondicObject):
    """Пользователь или бот."""

    id: str
    is_bot: bool = False
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    username: Optional[str] = None
    language_code: Optional[str] = None
    avatar_url: Optional[str] = None
    is_premium: Optional[bool] = None

    @property
    def full_name(self) -> str:
        """Имя и фамилия (или username, если имени нет)."""
        name = " ".join(p for p in (self.first_name, self.last_name) if p)
        return name or self.username or self.id

    @property
    def mention_html(self) -> str:
        from botiksdk.utils.formatting import hlink

        return hlink(self.full_name, f"https://vondic.ru/feed/profile/{self.id}")


@dataclass(kw_only=True)
class Chat(VondicObject):
    """Чат. Боты Вондика общаются в личных чатах (``type == "private"``), ``id`` чата = id пользователя."""

    id: str
    type: str = "private"
    title: Optional[str] = None
    username: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    description: Optional[str] = None
    bio: Optional[str] = None
    avatar_url: Optional[str] = None

    @property
    def full_name(self) -> str:
        if self.title:
            return self.title
        name = " ".join(p for p in (self.first_name, self.last_name) if p)
        return name or self.username or self.id

    async def do(self, action: str, **kwargs: Any) -> bool:
        """Показать статус («печатает…»): ``await chat.do("typing")``."""
        return await self.bot.send_chat_action(chat_id=self.id, action=action, **kwargs)


#: Совместимость с botiksdk < 1.0
ChatFull = Chat


@dataclass(kw_only=True)
class ChatPermissions(VondicObject):
    can_send_messages: Optional[bool] = None
    can_send_audios: Optional[bool] = None
    can_send_documents: Optional[bool] = None
    can_send_photos: Optional[bool] = None
    can_send_videos: Optional[bool] = None
    can_send_video_notes: Optional[bool] = None
    can_send_voice_notes: Optional[bool] = None
    can_send_polls: Optional[bool] = None
    can_send_other_messages: Optional[bool] = None
    can_add_web_page_previews: Optional[bool] = None
    can_change_info: Optional[bool] = None
    can_invite_users: Optional[bool] = None
    can_pin_messages: Optional[bool] = None

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


@dataclass(kw_only=True)
class ChatMember(VondicObject):
    """Участник чата. ``status``: creator, administrator, member, restricted, left, kicked."""

    status: str
    user: User
    until_date: Optional[int] = None


@dataclass(kw_only=True)
class ChatInviteLink(VondicObject):
    invite_link: str
    creator: Optional[User] = None
    name: Optional[str] = None
    expire_date: Optional[int] = None
    member_limit: Optional[int] = None
    is_primary: bool = False
    is_revoked: bool = False


#: Совместимость с botiksdk < 1.0
InviteLink = ChatInviteLink


# ── Файлы ─────────────────────────────────────────────────────────

@dataclass(kw_only=True)
class _FileBase(VondicObject):
    file_id: str
    file_unique_id: str = ""
    file_size: Optional[int] = None
    #: Прямая ссылка на файл (особенность Вондика: качать можно без getFile).
    url: Optional[str] = None

    @property
    def file_url(self) -> Optional[str]:
        """Синоним ``url`` (имя из botiksdk < 1.0)."""
        return self.url or self.file_id


@dataclass(kw_only=True)
class PhotoSize(_FileBase):
    width: int = 0
    height: int = 0


@dataclass(kw_only=True)
class Video(_FileBase):
    width: int = 0
    height: int = 0
    duration: int = 0
    thumbnail: Optional[PhotoSize] = None
    file_name: Optional[str] = None
    mime_type: Optional[str] = None


@dataclass(kw_only=True)
class Animation(Video):
    pass


@dataclass(kw_only=True)
class Audio(_FileBase):
    duration: int = 0
    performer: Optional[str] = None
    title: Optional[str] = None
    file_name: Optional[str] = None
    mime_type: Optional[str] = None
    thumbnail: Optional[PhotoSize] = None


@dataclass(kw_only=True)
class Document(_FileBase):
    file_name: Optional[str] = None
    mime_type: Optional[str] = None
    thumbnail: Optional[PhotoSize] = None


@dataclass(kw_only=True)
class Voice(_FileBase):
    duration: int = 0
    mime_type: Optional[str] = None


@dataclass(kw_only=True)
class VideoNote(_FileBase):
    length: int = 0
    duration: int = 0
    thumbnail: Optional[PhotoSize] = None


@dataclass(kw_only=True)
class Sticker(_FileBase):
    type: str = "regular"
    width: int = 0
    height: int = 0
    is_animated: bool = False
    is_video: bool = False
    emoji: Optional[str] = None
    set_name: Optional[str] = None


@dataclass(kw_only=True)
class File(_FileBase):
    """Результат :meth:`Bot.get_file`. ``file_path`` — ссылка для скачивания."""

    file_path: Optional[str] = None


@dataclass(kw_only=True)
class UserProfilePhotos(VondicObject):
    total_count: int = 0
    photos: list[list[PhotoSize]] = field(default_factory=list)


# ── Геопозиция, контакты, опросы ──────────────────────────────────

@dataclass(kw_only=True)
class Location(VondicObject):
    latitude: float = 0.0
    longitude: float = 0.0
    horizontal_accuracy: Optional[float] = None


@dataclass(kw_only=True)
class Venue(VondicObject):
    location: Optional[Location] = None
    title: str = ""
    address: str = ""
    foursquare_id: Optional[str] = None
    foursquare_type: Optional[str] = None


@dataclass(kw_only=True)
class Contact(VondicObject):
    phone_number: str = ""
    first_name: str = ""
    last_name: Optional[str] = None
    user_id: Optional[str] = None
    vcard: Optional[str] = None


@dataclass(kw_only=True)
class Dice(VondicObject):
    emoji: str = "🎲"
    value: int = 0


@dataclass(kw_only=True)
class PollOption(VondicObject):
    text: str = ""
    voter_count: int = 0


@dataclass(kw_only=True)
class Poll(VondicObject):
    id: str = ""
    question: str = ""
    options: list[PollOption] = field(default_factory=list)
    total_voter_count: int = 0
    is_closed: bool = False
    is_anonymous: bool = True
    type: str = "regular"
    allows_multiple_answers: bool = False
    correct_option_id: Optional[int] = None
    explanation: Optional[str] = None


@dataclass(kw_only=True)
class PollAnswer(VondicObject):
    poll_id: str = ""
    user: Optional[User] = None
    option_ids: list[int] = field(default_factory=list)


@dataclass(kw_only=True)
class MessageEntity(VondicObject):
    """Фрагмент разметки текста: ``bold``, ``italic``, ``code``, ``text_link``, ``mention``..."""

    type: str
    offset: int = 0
    length: int = 0
    url: Optional[str] = None
    user: Optional[User] = None
    language: Optional[str] = None

    def extract_from(self, text: str) -> str:
        return text[self.offset:self.offset + self.length]


@dataclass(kw_only=True)
class Game(VondicObject):
    """HTML5-игра бота (платформа Вондик)."""

    id: str = ""
    title: str = ""
    embed_url: Optional[str] = None
    download_url: Optional[str] = None
    play_url: Optional[str] = None


# ── Клавиатуры ────────────────────────────────────────────────────

@dataclass(kw_only=True)
class WebAppInfo(VondicObject):
    url: str


@dataclass(kw_only=True)
class InlineKeyboardButton(VondicObject):
    """Кнопка под сообщением.

    Нужно указать ровно одно действие: ``callback_data``, ``url``, ``web_app``,
    ``modal`` (окно Вондика, например ``"upload_game"``) или ``web_modal``
    (сайт по https:// в защищённом окне).
    """

    text: str
    callback_data: Optional[str] = None
    url: Optional[str] = None
    web_app: Optional[WebAppInfo] = None
    modal: Optional[str] = None
    web_modal: Optional[str] = None
    switch_inline_query: Optional[str] = None

    def __init__(
        self,
        text: str,
        callback_data: Optional[str] = None,
        url: Optional[str] = None,
        modal: Optional[str] = None,
        web_modal: Optional[str] = None,
        *,
        web_app: Optional[WebAppInfo] = None,
        switch_inline_query: Optional[str] = None,
    ) -> None:
        # Позиционные аргументы оставлены как в botiksdk < 1.0: (text, callback_data, url, modal, web_modal).
        self.text = text
        self.callback_data = callback_data
        self.url = url
        self.web_app = web_app
        self.modal = modal
        self.web_modal = web_modal
        self.switch_inline_query = switch_inline_query

    def model_dump(self, *, exclude_none: bool = True) -> dict[str, Any]:
        data = super().model_dump(exclude_none=exclude_none)
        # Веб-клиент Вондика открывает modal/web_modal по callback_data с префиксом.
        if self.web_modal and not self.callback_data:
            data["callback_data"] = f"web:{self.web_modal}"
        if self.modal and not self.callback_data:
            data["callback_data"] = f"ui:{self.modal}"
        return data

    def to_dict(self) -> dict[str, Any]:
        """Совместимость с botiksdk < 1.0."""
        return self.model_dump()


@dataclass(kw_only=True)
class InlineKeyboardMarkup(VondicObject):
    inline_keyboard: list[list[InlineKeyboardButton]] = field(default_factory=list)


@dataclass(kw_only=True)
class KeyboardButtonPollType(VondicObject):
    type: Optional[str] = None


@dataclass(kw_only=True)
class KeyboardButton(VondicObject):
    """Кнопка клавиатуры под полем ввода. Нажатие отправляет ``text`` как сообщение."""

    text: str
    request_contact: Optional[bool] = None
    request_location: Optional[bool] = None
    request_poll: Optional[KeyboardButtonPollType] = None
    web_app: Optional[WebAppInfo] = None
    url: Optional[str] = None
    web_modal: Optional[str] = None
    css_class: Optional[str] = None

    def __init__(
        self,
        text: str,
        url: Optional[str] = None,
        web_modal: Optional[str] = None,
        request_location: Optional[bool] = None,
        request_contact: Optional[bool] = None,
        request_poll: Union[KeyboardButtonPollType, bool, None] = None,
        css_class: Optional[str] = None,
        *,
        web_app: Optional[WebAppInfo] = None,
    ) -> None:
        self.text = text
        self.url = url
        self.web_modal = web_modal
        self.request_location = request_location or None
        self.request_contact = request_contact or None
        self.request_poll = KeyboardButtonPollType() if request_poll is True else (request_poll or None)
        self.css_class = css_class
        self.web_app = web_app

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


@dataclass(kw_only=True)
class ReplyKeyboardMarkup(VondicObject):
    keyboard: list[list[KeyboardButton]] = field(default_factory=list)
    is_persistent: Optional[bool] = None
    resize_keyboard: Optional[bool] = None
    one_time_keyboard: Optional[bool] = None
    input_field_placeholder: Optional[str] = None
    selective: Optional[bool] = None

    def model_dump(self, *, exclude_none: bool = True) -> dict[str, Any]:
        data = super().model_dump(exclude_none=exclude_none)
        data["is_keyboard"] = True  # признак для старых версий веб-клиента
        return data


@dataclass(kw_only=True)
class ReplyKeyboardRemove(VondicObject):
    """Убрать клавиатуру под полем ввода."""

    remove_keyboard: bool = True
    selective: Optional[bool] = None

    def as_markup(self) -> "ReplyKeyboardRemove":
        """Совместимость с botiksdk < 1.0 (``ReplyKeyboardRemove().as_markup()``)."""
        return self

    def model_dump(self, *, exclude_none: bool = True) -> dict[str, Any]:
        data = super().model_dump(exclude_none=exclude_none)
        data["is_keyboard"] = True
        return data


@dataclass(kw_only=True)
class ForceReply(VondicObject):
    force_reply: bool = True
    input_field_placeholder: Optional[str] = None
    selective: Optional[bool] = None


ReplyMarkup = Union[InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove, ForceReply, dict]


# ── Команды и прочее ──────────────────────────────────────────────

@dataclass(kw_only=True)
class BotCommand(VondicObject):
    """Команда в меню «/» чата с ботом. ``command`` — без слэша, 1–32 символа a-z0-9_."""

    command: str
    description: str


@dataclass(kw_only=True)
class BotCommandScope(VondicObject):
    """Для кого действует набор команд. В Вондике значимы ``default`` и ``all_private_chats``."""

    type: str = "default"
    chat_id: Optional[str] = None
    user_id: Optional[str] = None


@dataclass(kw_only=True)
class BotCommandScopeDefault(BotCommandScope):
    type: str = "default"


@dataclass(kw_only=True)
class BotCommandScopeAllPrivateChats(BotCommandScope):
    type: str = "all_private_chats"


@dataclass(kw_only=True)
class BotDescription(VondicObject):
    description: str = ""


@dataclass(kw_only=True)
class WebhookInfo(VondicObject):
    url: str = ""
    has_custom_certificate: bool = False
    pending_update_count: int = 0
    max_connections: Optional[int] = None
    allowed_updates: Optional[list[str]] = None
    last_error_date: Optional[int] = None
    last_error_message: Optional[str] = None


@dataclass(kw_only=True)
class ReplyParameters(VondicObject):
    """Ответ на сообщение: ``ReplyParameters(message_id=...)``."""

    message_id: str
    chat_id: Optional[str] = None
    allow_sending_without_reply: Optional[bool] = None


@dataclass(kw_only=True)
class MessageId(VondicObject):
    message_id: str


@dataclass(kw_only=True)
class LinkPreviewOptions(VondicObject):
    is_disabled: Optional[bool] = None
    url: Optional[str] = None
