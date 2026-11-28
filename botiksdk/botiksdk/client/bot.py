"""Класс :class:`Bot` — все методы Bot API Вондика.

Методы называются как в aiogram (``send_message``, ``edit_message_text``...) и
возвращают типизированные объекты. Пример::

    async with Bot(token="...") as bot:
        me = await bot.get_me()
        await bot.send_message(chat_id, f"Я {me.username}", parse_mode=ParseMode.HTML)
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Optional, Union

from botiksdk.client.session import DEFAULT_API_URL, AiohttpSession
from botiksdk.exceptions import UnsupportedFeatureError
from botiksdk.types import (
    BotCommand,
    BotCommandScope,
    BotDescription,
    Chat,
    ChatMember,
    File,
    InputFile,
    Message,
    MessageId,
    Update,
    User,
    UserProfilePhotos,
    WebhookInfo,
)
from botiksdk.types.input_media import MediaUnion
from botiksdk.types.objects import InlineKeyboardMarkup, ReplyMarkup, ReplyParameters

FileArg = Union[InputFile, str]


@dataclass
class DefaultBotProperties:
    """Значения по умолчанию для всех запросов бота.

    ``Bot(token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))`` — и
    ``parse_mode`` не нужно передавать в каждый ``send_message``.
    """

    parse_mode: Optional[str] = None
    disable_notification: Optional[bool] = None
    protect_content: Optional[bool] = None


class Bot:
    """Бот платформы Вондик.

    :param token: токен бота (выдаётся в @Botik или в настройках бота)
    :param base_url: адрес API, по умолчанию ``https://api.vondic.ru``
        (внутри docker-сети платформы — ``http://backend:5050``)
    :param default: значения по умолчанию (:class:`DefaultBotProperties`)
    :param session: своя :class:`AiohttpSession` (прокси, таймауты)
    :param bot_id: id бота; не обязателен — определяется через :meth:`get_me`
    :param api_key: API-ключ владельца — для методов публичного API
    """

    def __init__(
        self,
        token: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        default: Optional[DefaultBotProperties] = None,
        session: Optional[AiohttpSession] = None,
        bot_id: Optional[str] = None,
        api_key: Optional[str] = None,
        required_scopes: Optional[list[str]] = None,
    ) -> None:
        self.token = token
        self.session = session or AiohttpSession(base_url or os.getenv("VONDIC_API_URL") or DEFAULT_API_URL)
        self.default = default or DefaultBotProperties()
        self.bot_id = bot_id
        self.api_key = api_key
        self.required_scopes = required_scopes or ["username", "send_messages"]
        self._me: Optional[User] = None

    # ── Жизненный цикл ───────────────────────────────────────────
    async def __aenter__(self) -> "Bot":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.session.close()

    async def close_session(self) -> None:
        """Закрыть HTTP-сессию (вызывается автоматически при остановке polling)."""
        await self.session.close()

    @property
    def id(self) -> str:
        """id бота. Известен после :meth:`get_me` (или если передан ``bot_id``)."""
        if self._me is not None:
            return self._me.id
        if self.bot_id:
            return self.bot_id
        raise RuntimeError("id бота ещё неизвестен — вызовите await bot.me()")

    async def me(self) -> User:
        """Профиль бота (кэшируется после первого вызова)."""
        if self._me is None:
            self._me = await self.get_me()
            self.bot_id = self._me.id
        return self._me

    def __repr__(self) -> str:
        return f"Bot(id={self.bot_id!r})"

    # ── Базовый вызов ────────────────────────────────────────────
    async def call_method(self, method: str, *, request_timeout: Optional[float] = None, **params: Any) -> Any:
        """Вызвать любой метод Bot API по имени: ``await bot.call_method("getMe")``.

        :param request_timeout: таймаут HTTP-запроса (не путать с параметром ``timeout`` getUpdates)
        """
        if not self.token:
            raise ValueError("Не задан токен бота: Bot(token=...)")
        return await self.session.make_request(self, method, params, timeout=request_timeout)

    async def __call__(self, method: str, **params: Any) -> Any:
        return await self.call_method(method, **params)

    def _defaults(self, params: dict[str, Any], *names: str) -> dict[str, Any]:
        for name in names:
            if params.get(name) is None:
                params[name] = getattr(self.default, name, None)
        return params

    async def _send(self, method: str, **params: Any) -> Message:
        self._defaults(params, "parse_mode", "disable_notification", "protect_content")
        _normalize_reply(params)
        result = await self.call_method(method, **params)
        return Message.model_validate(result, bot=self)

    # ── Бот и апдейты ────────────────────────────────────────────
    async def get_me(self) -> User:
        """Информация о боте."""
        return User.model_validate(await self.call_method("getMe"), bot=self)

    async def get_updates(self, offset: Optional[int] = None, limit: Optional[int] = None,
                          timeout: Optional[int] = None, allowed_updates: Optional[list[str]] = None) -> list[Update]:
        """Получить новые апдейты (long polling). ``timeout`` — сколько секунд ждать, если апдейтов нет."""
        result = await self.call_method("getUpdates", request_timeout=(timeout or 0) + self.session.timeout,
                                        offset=offset, limit=limit, timeout=timeout,
                                        allowed_updates=allowed_updates)
        return [Update.model_validate(u, bot=self) for u in (result or [])]

    async def log_out(self) -> bool:
        return bool(await self.call_method("logOut"))

    async def close(self) -> bool:
        return bool(await self.call_method("close"))

    # ── Вебхук ───────────────────────────────────────────────────
    async def set_webhook(self, url: str, secret_token: Optional[str] = None, max_connections: Optional[int] = None,
                          allowed_updates: Optional[list[str]] = None,
                          drop_pending_updates: Optional[bool] = None) -> bool:
        """Получать апдейты POST-запросами на ``url`` (только https://).

        Сервер добавляет заголовок ``X-Vondic-Bot-Api-Secret-Token`` со значением ``secret_token``.
        Пока вебхук задан, :meth:`get_updates` возвращает ошибку 409.
        """
        return bool(await self.call_method("setWebhook", url=url, secret_token=secret_token,
                                           max_connections=max_connections, allowed_updates=allowed_updates,
                                           drop_pending_updates=drop_pending_updates))

    async def delete_webhook(self, drop_pending_updates: Optional[bool] = None) -> bool:
        return bool(await self.call_method("deleteWebhook", drop_pending_updates=drop_pending_updates))

    async def get_webhook_info(self) -> WebhookInfo:
        return WebhookInfo.model_validate(await self.call_method("getWebhookInfo"), bot=self)

    # ── Отправка сообщений ───────────────────────────────────────
    async def send_message(self, chat_id: str, text: str, parse_mode: Optional[str] = None,
                           reply_markup: Optional[ReplyMarkup] = None, *, game: Optional[dict] = None,
                           reply_to_message_id: Optional[str] = None,
                           reply_parameters: Optional[ReplyParameters] = None,
                           disable_notification: Optional[bool] = None, protect_content: Optional[bool] = None,
                           entities: Optional[list] = None, **kwargs: Any) -> Message:
        """Отправить текст (до 4096 символов).

        :param chat_id: id чата (в личке — id пользователя, ``message.chat.id``)
        :param parse_mode: ``"HTML"`` или ``"MarkdownV2"`` (см. :mod:`botiksdk.utils.formatting`)
        :param reply_markup: клавиатура: inline-кнопки, клавиатура ввода или словарь
        :param game: (устар.) ``{"id": game_id}`` — используйте :meth:`send_game`
        """
        if game and game.get("id"):
            return await self.send_game(chat_id, str(game["id"]), text=text, reply_markup=reply_markup)
        return await self._send("sendMessage", chat_id=str(chat_id), text=text, parse_mode=parse_mode,
                                reply_markup=reply_markup, reply_to_message_id=reply_to_message_id,
                                reply_parameters=reply_parameters, disable_notification=disable_notification,
                                protect_content=protect_content, entities=entities, **kwargs)

    async def send_photo(self, chat_id: str, photo: FileArg, caption: Optional[str] = None,
                         parse_mode: Optional[str] = None, reply_markup: Optional[ReplyMarkup] = None,
                         *, has_spoiler: Optional[bool] = None, reply_to_message_id: Optional[str] = None,
                         reply_to: Optional[str] = None, **kwargs: Any) -> Message:
        """Отправить фото: :class:`FSInputFile`, :class:`BufferedInputFile`, ссылку или file_id."""
        return await self._send("sendPhoto", chat_id=str(chat_id), photo=photo, caption=caption,
                                parse_mode=parse_mode, reply_markup=reply_markup, has_spoiler=has_spoiler,
                                reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_video(self, chat_id: str, video: FileArg, caption: Optional[str] = None,
                         parse_mode: Optional[str] = None, reply_markup: Optional[ReplyMarkup] = None,
                         *, duration: Optional[int] = None, width: Optional[int] = None, height: Optional[int] = None,
                         reply_to_message_id: Optional[str] = None, reply_to: Optional[str] = None,
                         **kwargs: Any) -> Message:
        return await self._send("sendVideo", chat_id=str(chat_id), video=video, caption=caption,
                                parse_mode=parse_mode, reply_markup=reply_markup, duration=duration, width=width,
                                height=height, reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_animation(self, chat_id: str, animation: FileArg, caption: Optional[str] = None,
                             parse_mode: Optional[str] = None, reply_markup: Optional[ReplyMarkup] = None,
                             *, reply_to_message_id: Optional[str] = None, reply_to: Optional[str] = None,
                             **kwargs: Any) -> Message:
        """GIF или видео без звука."""
        return await self._send("sendAnimation", chat_id=str(chat_id), animation=animation, caption=caption,
                                parse_mode=parse_mode, reply_markup=reply_markup,
                                reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_audio(self, chat_id: str, audio: FileArg, caption: Optional[str] = None,
                         parse_mode: Optional[str] = None, reply_markup: Optional[ReplyMarkup] = None,
                         *, performer: Optional[str] = None, title: Optional[str] = None,
                         duration: Optional[int] = None, reply_to_message_id: Optional[str] = None,
                         reply_to: Optional[str] = None, **kwargs: Any) -> Message:
        """Музыкальный трек (плеер с названием и исполнителем)."""
        return await self._send("sendAudio", chat_id=str(chat_id), audio=audio, caption=caption,
                                parse_mode=parse_mode, reply_markup=reply_markup, performer=performer, title=title,
                                duration=duration, reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_document(self, chat_id: str, document: FileArg, caption: Optional[str] = None,
                            parse_mode: Optional[str] = None, reply_markup: Optional[ReplyMarkup] = None,
                            *, reply_to_message_id: Optional[str] = None, reply_to: Optional[str] = None,
                            **kwargs: Any) -> Message:
        """Любой файл до 50 МБ."""
        return await self._send("sendDocument", chat_id=str(chat_id), document=document, caption=caption,
                                parse_mode=parse_mode, reply_markup=reply_markup,
                                reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_voice(self, chat_id: str, voice: FileArg, caption: Optional[str] = None,
                         parse_mode: Optional[str] = None, reply_markup: Optional[ReplyMarkup] = None,
                         *, duration: Optional[int] = None, reply_to_message_id: Optional[str] = None,
                         reply_to: Optional[str] = None, **kwargs: Any) -> Message:
        """Голосовое сообщение (ogg/opus, mp3, m4a)."""
        return await self._send("sendVoice", chat_id=str(chat_id), voice=voice, caption=caption,
                                parse_mode=parse_mode, reply_markup=reply_markup, duration=duration,
                                reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_video_note(self, chat_id: str, video_note: FileArg, reply_markup: Optional[ReplyMarkup] = None,
                              *, duration: Optional[int] = None, length: Optional[int] = None,
                              reply_to_message_id: Optional[str] = None, reply_to: Optional[str] = None,
                              **kwargs: Any) -> Message:
        """Видеокружок."""
        return await self._send("sendVideoNote", chat_id=str(chat_id), video_note=video_note,
                                reply_markup=reply_markup, duration=duration, length=length,
                                reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_sticker(self, chat_id: str, sticker: FileArg, reply_markup: Optional[ReplyMarkup] = None,
                           *, emoji: Optional[str] = None, reply_to_message_id: Optional[str] = None,
                           reply_to: Optional[str] = None, **kwargs: Any) -> Message:
        """Стикер (png/webp/webm)."""
        return await self._send("sendSticker", chat_id=str(chat_id), sticker=sticker, reply_markup=reply_markup,
                                emoji=emoji, reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_media_group(self, chat_id: str, media: list[MediaUnion],
                               *, reply_to_message_id: Optional[str] = None, **kwargs: Any) -> list[Message]:
        """Альбом из 2–10 фото/видео/документов/аудио (:class:`InputMediaPhoto` и др.)."""
        _normalize_reply(kwargs)
        self._defaults(kwargs, "disable_notification", "protect_content")
        result = await self.call_method("sendMediaGroup", chat_id=str(chat_id), media=media,
                                        reply_to_message_id=reply_to_message_id, **kwargs)
        return [Message.model_validate(m, bot=self) for m in (result or [])]

    async def send_location(self, chat_id: str, latitude: float, longitude: float,
                            reply_markup: Optional[ReplyMarkup] = None, *, reply_to_message_id: Optional[str] = None,
                            reply_to: Optional[str] = None, **kwargs: Any) -> Message:
        return await self._send("sendLocation", chat_id=str(chat_id), latitude=latitude, longitude=longitude,
                                reply_markup=reply_markup, reply_to_message_id=reply_to_message_id or reply_to,
                                **kwargs)

    async def send_venue(self, chat_id: str, latitude: float, longitude: float, title: str, address: str,
                         reply_markup: Optional[ReplyMarkup] = None, *, reply_to_message_id: Optional[str] = None,
                         reply_to: Optional[str] = None, **kwargs: Any) -> Message:
        """Место на карте с названием и адресом."""
        return await self._send("sendVenue", chat_id=str(chat_id), latitude=latitude, longitude=longitude,
                                title=title, address=address, reply_markup=reply_markup,
                                reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_contact(self, chat_id: str, phone_number: str, first_name: str, last_name: Optional[str] = None,
                           reply_markup: Optional[ReplyMarkup] = None, *, vcard: Optional[str] = None,
                           reply_to_message_id: Optional[str] = None, reply_to: Optional[str] = None,
                           **kwargs: Any) -> Message:
        return await self._send("sendContact", chat_id=str(chat_id), phone_number=phone_number,
                                first_name=first_name, last_name=last_name, vcard=vcard, reply_markup=reply_markup,
                                reply_to_message_id=reply_to_message_id or reply_to, **kwargs)

    async def send_poll(self, chat_id: str, question: str, options: list[str], is_anonymous: Optional[bool] = None,
                        type: Optional[str] = None, allows_multiple_answers: Optional[bool] = None,
                        reply_markup: Optional[ReplyMarkup] = None, **kwargs: Any) -> Message:
        """Опрос из 2–10 вариантов."""
        return await self._send("sendPoll", chat_id=str(chat_id), question=question, options=list(options),
                                is_anonymous=is_anonymous, type=type,
                                allows_multiple_answers=allows_multiple_answers, reply_markup=reply_markup, **kwargs)

    async def send_dice(self, chat_id: str, emoji: str = "🎲", reply_markup: Optional[ReplyMarkup] = None,
                        **kwargs: Any) -> Message:
        """Случайное значение: 🎲 🎯 🎳 (1–6), 🏀 ⚽ (1–5), 🎰 (1–64). Результат — ``message.dice.value``."""
        return await self._send("sendDice", chat_id=str(chat_id), emoji=emoji, reply_markup=reply_markup, **kwargs)

    async def send_chat_action(self, chat_id: str, action: str = "typing", **kwargs: Any) -> bool:
        """Показать статус («печатает…», «отправляет фото…»). Для долгих задач — :class:`ChatActionSender`."""
        return bool(await self.call_method("sendChatAction", chat_id=str(chat_id), action=str(action), **kwargs))

    # ── Изменение и удаление ─────────────────────────────────────
    async def edit_message_text(self, text: str, chat_id: Optional[str] = None, message_id: Optional[str] = None,
                                parse_mode: Optional[str] = None,
                                reply_markup: Optional[InlineKeyboardMarkup] = None, **kwargs: Any) -> Message:
        """Изменить текст сообщения бота (за последние 7 дней)."""
        result = await self.call_method("editMessageText", text=text, chat_id=_str(chat_id),
                                        message_id=_str(message_id),
                                        parse_mode=parse_mode or self.default.parse_mode,
                                        reply_markup=reply_markup, **kwargs)
        return Message.model_validate(result, bot=self)

    async def edit_message_caption(self, chat_id: Optional[str] = None, message_id: Optional[str] = None,
                                   caption: Optional[str] = None, parse_mode: Optional[str] = None,
                                   reply_markup: Optional[InlineKeyboardMarkup] = None, **kwargs: Any) -> Message:
        result = await self.call_method("editMessageCaption", chat_id=_str(chat_id), message_id=_str(message_id),
                                        caption=caption, parse_mode=parse_mode or self.default.parse_mode,
                                        reply_markup=reply_markup, **kwargs)
        return Message.model_validate(result, bot=self)

    async def edit_message_reply_markup(self, chat_id: Optional[str] = None, message_id: Optional[str] = None,
                                        reply_markup: Optional[InlineKeyboardMarkup] = None,
                                        **kwargs: Any) -> Message:
        """Заменить кнопки. ``reply_markup=None`` — убрать кнопки."""
        result = await self.call_method("editMessageReplyMarkup", chat_id=_str(chat_id),
                                        message_id=_str(message_id), reply_markup=reply_markup or {}, **kwargs)
        return Message.model_validate(result, bot=self)

    async def delete_message(self, chat_id: str, message_id: str) -> bool:
        """Удалить сообщение бота."""
        return bool(await self.call_method("deleteMessage", chat_id=str(chat_id), message_id=str(message_id)))

    async def delete_messages(self, chat_id: str, message_ids: list[str]) -> bool:
        return bool(await self.call_method("deleteMessages", chat_id=str(chat_id),
                                           message_ids=[str(m) for m in message_ids]))

    async def forward_message(self, chat_id: str, from_chat_id: str, message_id: str, **kwargs: Any) -> Message:
        """Переслать своё сообщение в другой чат (с пометкой «переслано»)."""
        result = await self.call_method("forwardMessage", chat_id=str(chat_id), from_chat_id=str(from_chat_id),
                                        message_id=str(message_id), **kwargs)
        return Message.model_validate(result, bot=self)

    async def copy_message(self, chat_id: str, from_chat_id: str, message_id: str, caption: Optional[str] = None,
                           reply_markup: Optional[ReplyMarkup] = None, **kwargs: Any) -> MessageId:
        """Скопировать своё сообщение в другой чат (без пометки «переслано»)."""
        result = await self.call_method("copyMessage", chat_id=str(chat_id), from_chat_id=str(from_chat_id),
                                        message_id=str(message_id), caption=caption, reply_markup=reply_markup,
                                        **kwargs)
        return MessageId.model_validate(result, bot=self)

    # ── Кнопки ───────────────────────────────────────────────────
    async def answer_callback_query(self, callback_query_id: str, text: Optional[str] = None,
                                    show_alert: Optional[bool] = None, url: Optional[str] = None,
                                    cache_time: Optional[int] = None, **kwargs: Any) -> bool:
        """Ответить на нажатие кнопки: всплывающий текст (``show_alert`` — окно) или открыть ``url``."""
        return bool(await self.call_method("answerCallbackQuery", callback_query_id=callback_query_id, text=text,
                                           show_alert=show_alert, url=url, cache_time=cache_time, **kwargs))

    # ── Профиль и команды бота ───────────────────────────────────
    async def set_my_commands(self, commands: list[BotCommand], scope: Optional[BotCommandScope] = None,
                              language_code: Optional[str] = None) -> bool:
        """Меню «/» в чате с ботом: ``[BotCommand(command="start", description="Начать")]``."""
        return bool(await self.call_method("setMyCommands", commands=list(commands), scope=scope,
                                           language_code=language_code))

    async def get_my_commands(self, scope: Optional[BotCommandScope] = None,
                              language_code: Optional[str] = None) -> list[BotCommand]:
        result = await self.call_method("getMyCommands", scope=scope, language_code=language_code)
        return BotCommand.model_validate_list(result, bot=self)

    async def delete_my_commands(self, scope: Optional[BotCommandScope] = None,
                                 language_code: Optional[str] = None) -> bool:
        return bool(await self.call_method("deleteMyCommands", scope=scope, language_code=language_code))

    async def set_my_name(self, name: str) -> bool:
        return bool(await self.call_method("setMyName", name=name))

    async def set_my_description(self, description: str) -> bool:
        return bool(await self.call_method("setMyDescription", description=description))

    async def get_my_description(self) -> BotDescription:
        return BotDescription.model_validate(await self.call_method("getMyDescription"), bot=self)

    # ── Файлы, пользователи, чаты ────────────────────────────────
    async def get_file(self, file_id: str) -> File:
        """Информация о файле; ``file.file_path`` — ссылка для скачивания."""
        return File.model_validate(await self.call_method("getFile", file_id=file_id), bot=self)

    async def download_file(self, file_path: str, destination: Union[str, Path, BinaryIO, None] = None) -> bytes:
        """Скачать файл по ``file_path``/``url``. Если указан ``destination`` — сохранить туда."""
        data = await self.session.download(file_path)
        if isinstance(destination, (str, Path)):
            Path(destination).write_bytes(data)
        elif destination is not None:
            destination.write(data)
        return data

    async def download(self, file: Union[str, Any], destination: Union[str, Path, BinaryIO, None] = None) -> bytes:
        """Скачать файл из сообщения: ``await bot.download(message.photo[-1], "photo.jpg")``."""
        url = file if isinstance(file, str) else (getattr(file, "url", None) or getattr(file, "file_id", None))
        if not url:
            raise ValueError("У объекта нет ссылки на файл")
        return await self.download_file(url, destination)

    async def get_chat(self, chat_id: str) -> Chat:
        return Chat.model_validate(await self.call_method("getChat", chat_id=str(chat_id)), bot=self)

    async def get_chat_member(self, chat_id: str, user_id: str) -> ChatMember:
        result = await self.call_method("getChatMember", chat_id=str(chat_id), user_id=str(user_id))
        return ChatMember.model_validate(result, bot=self)

    async def get_user_profile_photos(self, user_id: str, offset: Optional[int] = None,
                                      limit: Optional[int] = None) -> UserProfilePhotos:
        result = await self.call_method("getUserProfilePhotos", user_id=str(user_id), offset=offset, limit=limit)
        return UserProfilePhotos.model_validate(result, bot=self)

    # ── Возможности платформы Вондик ─────────────────────────────
    async def send_game(self, chat_id: str, game_id: str, *, text: Optional[str] = None,
                        reply_markup: Optional[ReplyMarkup] = None) -> Message:
        """Отправить HTML5-игру бота (загруженную через @Botik)."""
        bot_id = (await self.me()).id
        result = await self.session.request(
            "POST", f"/api/public/v1/bots/{bot_id}/send", token=self.token,
            json_body=_clean({"chat_id": str(chat_id), "text": text or "", "game": {"id": game_id},
                              "reply_markup": _dump_markup(reply_markup)}),
        )
        return Message.model_validate((result or {}).get("result") or {}, bot=self)

    async def list_games(self, query: Optional[str] = None) -> dict[str, Any]:
        """Опубликованные игры бота: ``{"games": [...], "bot_id": ...}``."""
        bot_id = (await self.me()).id
        return await self.session.request("GET", f"/api/public/v1/bots/{bot_id}/games", token=self.token,
                                          params={"q": query} if query else None)

    async def get_user_permissions(self, user_id: str) -> dict[str, Any]:
        """Какие права (scopes) пользователь выдал боту: ``{"granted": bool, "granted_scopes": [...]}``."""
        bot_id = (await self.me()).id
        return await self.session.request("GET", f"/api/public/v1/bots/{bot_id}/permissions/{user_id}",
                                          token=self.token)

    #: Совместимость с botiksdk < 1.0
    check_permissions = get_user_permissions

    async def _v2(self, http_method: str, path: str, **body: Any) -> dict[str, Any]:
        return await self.session.request(http_method, f"/api/public/v2{path}", token=self.token,
                                          json_body=_clean(body) if http_method != "GET" else None)

    async def join_voice_channel(self, channel_id: str) -> dict[str, Any]:
        """Войти в голосовой канал (бот появится среди участников)."""
        return await self._v2("POST", "/calls/voice-channels/join", channel_id=channel_id)

    async def leave_voice_channel(self, channel_id: str) -> dict[str, Any]:
        return await self._v2("POST", "/calls/voice-channels/leave", channel_id=channel_id)

    async def get_voice_channel_participants(self, channel_id: str) -> dict[str, Any]:
        return await self._v2("GET", f"/calls/voice-channels/{channel_id}/participants")

    async def list_active_voice_channels(self) -> dict[str, Any]:
        return await self._v2("GET", "/calls/voice-channels/active")

    async def play_audio_in_channel(self, channel_id: str, audio_url: str, *, filename: Optional[str] = None,
                                    duration: Optional[int] = None) -> dict[str, Any]:
        """Проиграть аудио в голосовом канале (бот должен быть в канале, ссылка — публичная)."""
        return await self._v2("POST", "/calls/voice-channels/send-audio", channel_id=channel_id,
                              audio_url=audio_url, filename=filename, duration=duration)

    async def initiate_call(self, target_user_id: str, *, is_video: bool = False) -> dict[str, Any]:
        return await self._v2("POST", "/calls/initiate", target_user_id=target_user_id, is_video=is_video)

    async def initiate_group_call(self, group_id: str, *, is_video: bool = False) -> dict[str, Any]:
        return await self._v2("POST", "/calls/group/initiate", group_id=group_id, is_video=is_video)

    async def answer_call(self, call_id: str) -> dict[str, Any]:
        return await self._v2("POST", "/calls/answer", call_id=call_id, action="answer")

    async def reject_call(self, call_id: str) -> dict[str, Any]:
        return await self._v2("POST", "/calls/reject", call_id=call_id, action="reject")

    async def end_call(self, call_id: str) -> dict[str, Any]:
        return await self._v2("POST", "/calls/end", call_id=call_id, action="end")

    async def list_active_calls(self) -> dict[str, Any]:
        return await self._v2("GET", "/calls/active")

    # ── Методы Telegram, которых нет в Вондике ───────────────────
    def _unsupported(self, name: str) -> Any:
        raise UnsupportedFeatureError(
            f"{name}: в Вондике боты работают только в личных чатах — "
            "модерация групп, инлайн-режим и платежи через Bot API пока недоступны"
        )

    async def ban_chat_member(self, *args: Any, **kwargs: Any) -> bool:
        return self._unsupported("ban_chat_member")

    async def unban_chat_member(self, *args: Any, **kwargs: Any) -> bool:
        return self._unsupported("unban_chat_member")

    async def restrict_chat_member(self, *args: Any, **kwargs: Any) -> bool:
        return self._unsupported("restrict_chat_member")

    async def promote_chat_member(self, *args: Any, **kwargs: Any) -> bool:
        return self._unsupported("promote_chat_member")

    async def pin_chat_message(self, *args: Any, **kwargs: Any) -> bool:
        return self._unsupported("pin_chat_message")

    async def answer_inline_query(self, *args: Any, **kwargs: Any) -> bool:
        return self._unsupported("answer_inline_query")

    async def send_invoice(self, *args: Any, **kwargs: Any) -> Message:
        return self._unsupported("send_invoice")


def _str(value: Any) -> Optional[str]:
    return None if value is None else str(value)


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in data.items() if v is not None}


def _dump_markup(markup: Any) -> Any:
    if markup is None or isinstance(markup, dict):
        return markup
    if hasattr(markup, "as_markup"):
        markup = markup.as_markup()
    return markup.model_dump() if hasattr(markup, "model_dump") else markup


def _normalize_reply(params: dict[str, Any]) -> None:
    """``reply_parameters=ReplyParameters(...)`` или ``reply_to_message_id`` → единый формат."""
    reply = params.pop("reply_parameters", None)
    if reply is not None and not params.get("reply_to_message_id"):
        message_id = reply.message_id if isinstance(reply, ReplyParameters) else (reply or {}).get("message_id")
        params["reply_to_message_id"] = _str(message_id)
    if params.get("reply_to_message_id") is not None:
        params["reply_to_message_id"] = str(params["reply_to_message_id"])
