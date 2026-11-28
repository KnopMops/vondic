"""Bot API в стиле Telegram: ``POST /api/public/v1/bot/{method}``.

Авторизация — токен бота: ``Authorization: Bot <token>`` или ``X-Bot-Token``.
Параметры — JSON, multipart/form-data (для файлов) или query-строка.
Ответ всегда ``{"ok": true, "result": ...}`` либо
``{"ok": false, "error_code": <код>, "description": "<текст>"}``.

Список методов — ``BOT_API_METHODS`` в конце файла; неизвестный метод → 404.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import mimetypes
import os
import re
import time
import uuid
from typing import Any, Awaitable, Callable, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile

from app.api.public.v1.bots import _get_bot_token
from app.models.bot import Bot
from app.models.user import User
from app.services.bots import bot_runtime as rt
from app.services.bots.bot_service import BotService

logger = logging.getLogger(__name__)

bot_api_router = APIRouter(prefix="/api/public/v1/bot", tags=["Bot API (Telegram-style)"])

MAX_TEXT_LENGTH = 4096
MAX_CAPTION_LENGTH = 1024
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
COMMAND_RE = re.compile(r"^[a-z0-9_]{1,32}$")
MEDIA_TYPES = ("photo", "video", "animation", "audio", "document", "voice", "video_note", "sticker")
CHAT_ACTIONS = {
    "typing", "upload_photo", "record_video", "upload_video", "record_voice", "upload_voice",
    "upload_document", "choose_sticker", "find_location", "record_video_note", "upload_video_note",
}


class BotApiError(Exception):
    def __init__(self, code: int, description: str):
        super().__init__(description)
        self.code = code
        self.description = description


def _bad(description: str) -> BotApiError:
    return BotApiError(400, f"Bad Request: {description}")


# ── Авторизация и параметры ───────────────────────────────────────

async def _current_bot(bot_token: Optional[str]) -> Bot:
    if not bot_token:
        raise BotApiError(401, "Unauthorized: нужен токен бота (Authorization: Bot <token>)")
    bot = BotService.find_bot_by_token(bot_token)
    if not bot:
        raise BotApiError(401, "Unauthorized: недействительный токен бота")
    return bot


async def _read_params(request: Request) -> dict[str, Any]:
    params: dict[str, Any] = dict(request.query_params)
    ctype = request.headers.get("content-type", "")
    if request.method == "POST":
        if ctype.startswith("application/json"):
            body = await request.json()
            if not isinstance(body, dict):
                raise _bad("тело запроса должно быть JSON-объектом")
            params.update(body)
        elif ctype.startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
            form = await request.form()
            for key, value in form.multi_items():
                params[key] = value
    # В form-data сложные поля приходят строкой JSON.
    for key in ("reply_markup", "media", "commands", "scope", "options", "allowed_updates", "message_ids"):
        value = params.get(key)
        if isinstance(value, str) and value[:1] in "[{":
            try:
                params[key] = json.loads(value)
            except json.JSONDecodeError:
                raise _bad(f"поле {key} должно быть корректным JSON")
    return params


def _require(params: dict, name: str) -> Any:
    value = params.get(name)
    if value is None or value == "":
        raise _bad(f"не указан обязательный параметр {name}")
    return value


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.lower() in ("1", "true", "yes")
    return bool(value)


def _chat_id(params: dict) -> str:
    return str(_require(params, "chat_id"))


def _check_text(text: Any, limit: int, name: str) -> Optional[str]:
    if text is None:
        return None
    text = str(text)
    if len(text) > limit:
        raise _bad(f"{name} длиннее {limit} символов")
    return text


def _ensure_can_write(bot: Bot, chat_id: str) -> None:
    """Как в Telegram: бот пишет только тем, кто начал с ним диалог (или нажал кнопку)."""
    if not rt.chat_started(str(bot.id), chat_id):
        raise BotApiError(403, "Forbidden: бот не может начать диалог с пользователем первым")


def _reply_markup(params: dict) -> Optional[dict]:
    markup = params.get("reply_markup")
    if markup is None:
        return None
    if not isinstance(markup, dict):
        raise _bad("reply_markup должен быть объектом")
    return markup


def _reply_to(params: dict) -> Optional[str]:
    reply = params.get("reply_parameters")
    if isinstance(reply, dict) and reply.get("message_id"):
        return rt.normalize_message_id(reply["message_id"])
    if params.get("reply_to_message_id"):
        return rt.normalize_message_id(params["reply_to_message_id"])
    return None


# ── Файлы ─────────────────────────────────────────────────────────

async def _upload(bot: Bot, upload: UploadFile) -> dict:
    data = await upload.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise BotApiError(413, "Request Entity Too Large: файл больше 50 МБ")
    from app.services.storage.s3_service import upload_file_to_s3

    filename = os.path.basename(upload.filename or "file")
    mime = upload.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    ext = os.path.splitext(filename)[1][:10]
    url = await upload_file_to_s3(data, f"bots/{bot.id}/{uuid.uuid4().hex}{ext}", mime)
    if not url:
        raise BotApiError(500, "Internal Server Error: не удалось сохранить файл")
    return {"url": url, "file_name": filename, "mime_type": mime, "file_size": len(data)}


async def _resolve_file(bot: Bot, value: Any, files: dict) -> dict:
    """Файл из multipart, ``attach://<имя>``, URL или file_id (у Вондика file_id = URL файла)."""
    if isinstance(value, UploadFile):
        info = await _upload(bot, value)
    elif isinstance(value, str) and value.startswith("attach://"):
        upload = files.get(value[len("attach://"):])
        if not isinstance(upload, UploadFile):
            raise _bad(f"файл {value} не передан в запросе")
        info = await _upload(bot, upload)
    elif isinstance(value, str) and value.startswith(("https://", "http://")):
        info = {"url": value}
    else:
        raise _bad("файл нужно передать загрузкой (multipart), ссылкой https:// или file_id")
    info["file_id"] = info["url"]
    info["file_unique_id"] = hashlib.sha1(info["url"].encode()).hexdigest()[:16]
    return info


def _media_object(media_type: str, info: dict, params: dict) -> Any:
    extra_fields = {
        "photo": ("width", "height"),
        "video": ("width", "height", "duration"),
        "animation": ("width", "height", "duration"),
        "audio": ("duration", "performer", "title"),
        "voice": ("duration",),
        "video_note": ("length", "duration"),
        "document": (),
        "sticker": ("emoji",),
    }[media_type]
    obj = {**info}
    for field in extra_fields:
        if params.get(field) is not None:
            obj[field] = params[field]
    # photo в Telegram — массив размеров; у нас один (оригинал).
    return [obj] if media_type == "photo" else obj


# ── Отправка ──────────────────────────────────────────────────────

def _deliver(bot: Bot, chat_id: str, content: dict) -> dict:
    item = rt.build_message(bot, chat_id, content)
    rt.store_message(str(bot.id), item)
    rt.deliver_to_chat(str(bot.id), chat_id, item)
    _broadcast(bot, chat_id, item)
    return _public(item)


def _broadcast(bot: Bot, chat_id: str, item: dict) -> None:
    """Событие в сокет — чтобы сообщение появилось сразу, без ожидания опроса очереди."""
    from app.services.notifications import realtime

    preview = item.get("text") or item.get("caption") or ""
    payload = {
        "id": item["message_id"],
        "sender_id": str(bot.id),
        "target_id": chat_id,
        "content": preview,
        "type": item.get("type", "text"),
        "reply_markup": item.get("reply_markup"),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(item["date"])),
        "is_read": 0,
        "bot_message": item,
    }

    async def _send() -> None:
        await asyncio.to_thread(realtime.broadcast_message, chat_id, payload)

    try:
        asyncio.get_running_loop().create_task(_send())
    except RuntimeError:
        pass


def _public(item: dict) -> dict:
    """Сообщение для ответа API — без служебных полей совместимости."""
    return {k: v for k, v in item.items() if k not in ("bot_id", "chat_id", "created_at")}


def _base_content(params: dict, msg_type: str) -> dict:
    return {
        "type": msg_type,
        "parse_mode": params.get("parse_mode"),
        "reply_markup": _reply_markup(params),
        "reply_to_message_id": _reply_to(params),
        "disable_notification": _as_bool(params.get("disable_notification")) or None,
        "protect_content": _as_bool(params.get("protect_content")) or None,
    }


async def send_message(bot: Bot, params: dict, files: dict) -> dict:
    chat_id = _chat_id(params)
    _ensure_can_write(bot, chat_id)
    text = _check_text(_require(params, "text"), MAX_TEXT_LENGTH, "text")
    return _deliver(bot, chat_id, {**_base_content(params, "text"), "text": text, "entities": params.get("entities")})


def _media_sender(media_type: str) -> Callable[[Bot, dict, dict], Awaitable[dict]]:
    async def handler(bot: Bot, params: dict, files: dict) -> dict:
        chat_id = _chat_id(params)
        _ensure_can_write(bot, chat_id)
        info = await _resolve_file(bot, _require(params, media_type), files)
        content = {
            **_base_content(params, media_type),
            media_type: _media_object(media_type, info, params),
            "caption": _check_text(params.get("caption"), MAX_CAPTION_LENGTH, "caption"),
            "has_spoiler": _as_bool(params.get("has_spoiler")) or None,
        }
        return _deliver(bot, chat_id, content)

    return handler


async def send_media_group(bot: Bot, params: dict, files: dict) -> list[dict]:
    chat_id = _chat_id(params)
    _ensure_can_write(bot, chat_id)
    media = _require(params, "media")
    if not isinstance(media, list) or not 2 <= len(media) <= 10:
        raise _bad("media — список из 2–10 элементов")
    group_id = uuid.uuid4().hex[:12]
    sent = []
    for entry in media:
        media_type = entry.get("type") if isinstance(entry, dict) else None
        if media_type not in ("photo", "video", "audio", "document"):
            raise _bad("в альбоме допустимы photo, video, audio, document")
        info = await _resolve_file(bot, entry.get("media"), files)
        content = {
            **_base_content(params, media_type),
            media_type: _media_object(media_type, info, entry),
            "caption": _check_text(entry.get("caption"), MAX_CAPTION_LENGTH, "caption"),
            "media_group_id": group_id,
        }
        sent.append(_deliver(bot, chat_id, content))
    return sent


async def send_location(bot: Bot, params: dict, files: dict) -> dict:
    chat_id = _chat_id(params)
    _ensure_can_write(bot, chat_id)
    location = {"latitude": float(_require(params, "latitude")), "longitude": float(_require(params, "longitude"))}
    return _deliver(bot, chat_id, {**_base_content(params, "location"), "location": location})


async def send_venue(bot: Bot, params: dict, files: dict) -> dict:
    chat_id = _chat_id(params)
    _ensure_can_write(bot, chat_id)
    location = {"latitude": float(_require(params, "latitude")), "longitude": float(_require(params, "longitude"))}
    venue = {"location": location, "title": str(_require(params, "title")), "address": str(_require(params, "address"))}
    return _deliver(bot, chat_id, {**_base_content(params, "venue"), "venue": venue, "location": location})


async def send_contact(bot: Bot, params: dict, files: dict) -> dict:
    chat_id = _chat_id(params)
    _ensure_can_write(bot, chat_id)
    contact = {
        "phone_number": str(_require(params, "phone_number")),
        "first_name": str(_require(params, "first_name")),
        "last_name": params.get("last_name"),
        "vcard": params.get("vcard"),
    }
    return _deliver(bot, chat_id, {**_base_content(params, "contact"), "contact": contact})


async def send_poll(bot: Bot, params: dict, files: dict) -> dict:
    chat_id = _chat_id(params)
    _ensure_can_write(bot, chat_id)
    options = _require(params, "options")
    if not isinstance(options, list) or not 2 <= len(options) <= 10:
        raise _bad("options — список из 2–10 вариантов")
    poll = {
        "id": uuid.uuid4().hex[:16],
        "question": _check_text(_require(params, "question"), 300, "question"),
        "options": [
            {"text": str(o.get("text") if isinstance(o, dict) else o), "voter_count": 0} for o in options
        ],
        "total_voter_count": 0,
        "is_closed": False,
        "is_anonymous": _as_bool(params.get("is_anonymous"), True),
        "type": params.get("type") or "regular",
        "allows_multiple_answers": _as_bool(params.get("allows_multiple_answers")),
    }
    return _deliver(bot, chat_id, {**_base_content(params, "poll"), "poll": poll})


async def send_dice(bot: Bot, params: dict, files: dict) -> dict:
    chat_id = _chat_id(params)
    _ensure_can_write(bot, chat_id)
    emoji = params.get("emoji") or "🎲"
    if emoji not in rt.DICE_RANGES:
        raise _bad(f"emoji должен быть одним из {' '.join(rt.DICE_RANGES)}")
    return _deliver(bot, chat_id, {**_base_content(params, "dice"), "dice": {"emoji": emoji, "value": rt.roll_dice(emoji)}})


async def send_chat_action(bot: Bot, params: dict, files: dict) -> bool:
    chat_id = _chat_id(params)
    _ensure_can_write(bot, chat_id)
    action = str(_require(params, "action"))
    if action not in CHAT_ACTIONS:
        raise _bad(f"неизвестное действие {action}")
    rt.deliver_to_chat(str(bot.id), chat_id, {"action": "chat_action", "chat_action": action, "date": int(time.time())})
    from app.services.notifications import realtime

    await asyncio.to_thread(realtime.emit_to_user, chat_id, "typing", {"sender_id": str(bot.id), "user_id": str(bot.id)})
    return True


# ── Редактирование и удаление ─────────────────────────────────────

def _own_message(bot: Bot, params: dict) -> tuple[str, dict]:
    if params.get("inline_message_id"):
        raise _bad("inline-сообщения не поддерживаются")
    chat_id = _chat_id(params)
    stored = rt.load_message(str(bot.id), _require(params, "message_id"))
    if not stored or stored.get("chat_id") != chat_id:
        raise _bad("сообщение не найдено (можно менять только свои сообщения за последние 7 дней)")
    return chat_id, stored


def _apply_edit(bot: Bot, chat_id: str, stored: dict, changes: dict) -> dict:
    stored.update(changes)
    stored["edit_date"] = int(time.time())
    rt.store_message(str(bot.id), stored)
    rt.deliver_to_chat(str(bot.id), chat_id, {
        "action": "edit",
        "message_id": stored["message_id"],
        "date": stored["edit_date"],
        **changes,
    })
    return _public(stored)


async def edit_message_text(bot: Bot, params: dict, files: dict) -> dict:
    chat_id, stored = _own_message(bot, params)
    if stored.get("type") != "text":
        raise _bad("у сообщения нет текста — используйте editMessageCaption")
    text = _check_text(_require(params, "text"), MAX_TEXT_LENGTH, "text")
    if text == stored.get("text") and params.get("reply_markup") is None:
        raise _bad("message is not modified: новый текст совпадает с текущим")
    changes = {"text": text, "parse_mode": params.get("parse_mode"), "reply_markup": _reply_markup(params)}
    return _apply_edit(bot, chat_id, stored, changes)


async def edit_message_caption(bot: Bot, params: dict, files: dict) -> dict:
    chat_id, stored = _own_message(bot, params)
    if stored.get("type") not in MEDIA_TYPES:
        raise _bad("подпись можно менять только у медиа-сообщений")
    changes = {
        "caption": _check_text(params.get("caption") or "", MAX_CAPTION_LENGTH, "caption"),
        "parse_mode": params.get("parse_mode"),
        "reply_markup": _reply_markup(params),
    }
    return _apply_edit(bot, chat_id, stored, changes)


async def edit_message_reply_markup(bot: Bot, params: dict, files: dict) -> dict:
    chat_id, stored = _own_message(bot, params)
    return _apply_edit(bot, chat_id, stored, {"reply_markup": _reply_markup(params) or {}})


async def delete_message(bot: Bot, params: dict, files: dict) -> bool:
    chat_id, stored = _own_message(bot, params)
    rt.forget_message(str(bot.id), stored["message_id"])
    rt.deliver_to_chat(str(bot.id), chat_id, {"action": "delete", "message_id": stored["message_id"], "date": int(time.time())})
    return True


async def delete_messages(bot: Bot, params: dict, files: dict) -> bool:
    ids = _require(params, "message_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
        raise _bad("message_ids — список из 1–100 идентификаторов")
    for message_id in ids:
        await delete_message(bot, {**params, "message_id": message_id}, files)
    return True


async def _copy(bot: Bot, params: dict, forward: bool) -> dict:
    chat_id = _chat_id(params)
    _ensure_can_write(bot, chat_id)
    from_chat_id = str(_require(params, "from_chat_id"))
    stored = rt.load_message(str(bot.id), _require(params, "message_id"))
    if not stored or stored.get("chat_id") != from_chat_id:
        raise _bad("исходное сообщение не найдено (бот может копировать только свои сообщения)")
    skip = {"message_id", "date", "chat", "from", "bot_id", "chat_id", "created_at", "edit_date"}
    content = {k: v for k, v in stored.items() if k not in skip}
    if not forward:
        if "caption" in params:
            content["caption"] = params.get("caption")
        if "reply_markup" in params:
            content["reply_markup"] = _reply_markup(params)
    else:
        content["forward_origin"] = {"type": "user", "sender_user": stored.get("from")}
        content.pop("reply_markup", None)
    return _deliver(bot, chat_id, content)


async def forward_message(bot: Bot, params: dict, files: dict) -> dict:
    return await _copy(bot, params, forward=True)


async def copy_message(bot: Bot, params: dict, files: dict) -> dict:
    item = await _copy(bot, params, forward=False)
    return {"message_id": item["message_id"]}


# ── Callback, команды, профиль бота ───────────────────────────────

async def answer_callback_query(bot: Bot, params: dict, files: dict) -> bool:
    callback_id = str(_require(params, "callback_query_id"))
    info = rt.resolve_callback(callback_id)
    if not info or info.get("bot_id") != str(bot.id):
        raise _bad("query is too old or query ID is invalid")
    answer = {
        "action": "callback_answer",
        "callback_query_id": callback_id,
        "text": _check_text(params.get("text"), 200, "text"),
        "show_alert": _as_bool(params.get("show_alert")),
        "url": params.get("url"),
        "date": int(time.time()),
    }
    rt.deliver_to_chat(str(bot.id), info["user_id"], {k: v for k, v in answer.items() if v is not None})
    return True


def _scope_key(params: dict) -> str:
    scope = params.get("scope") or {}
    key = scope.get("type", "default") if isinstance(scope, dict) else "default"
    lang = params.get("language_code")
    return f"{key}:{lang}" if lang else key


async def set_my_commands(bot: Bot, params: dict, files: dict) -> bool:
    commands = _require(params, "commands")
    if not isinstance(commands, list) or len(commands) > 100:
        raise _bad("commands — список до 100 команд")
    clean = []
    for c in commands:
        name = str((c or {}).get("command", "")).lstrip("/").lower()
        description = str((c or {}).get("description", ""))
        if not COMMAND_RE.match(name):
            raise _bad(f"команда «{name}»: 1–32 символа a-z, 0-9, _")
        if not 1 <= len(description) <= 256:
            raise _bad(f"описание команды «{name}»: 1–256 символов")
        clean.append({"command": name, "description": description})
    rt.set_commands(str(bot.id), clean, _scope_key(params))
    return True


async def get_my_commands(bot: Bot, params: dict, files: dict) -> list:
    return rt.get_commands(str(bot.id), _scope_key(params))


async def delete_my_commands(bot: Bot, params: dict, files: dict) -> bool:
    rt.delete_commands(str(bot.id), _scope_key(params))
    return True


async def get_me(bot: Bot, params: dict, files: dict) -> dict:
    return {
        **rt.bot_user(bot),
        "description": bot.description,
        "is_verified": bool(bot.is_verified),
        "can_join_groups": False,
        "can_read_all_group_messages": False,
        "supports_inline_queries": False,
    }


def _update_bot(bot: Bot, **fields: Any) -> None:
    from app.core.extensions import db

    for key, value in fields.items():
        setattr(bot, key, value)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise _bad("не удалось сохранить (имя уже занято?)")


async def set_my_name(bot: Bot, params: dict, files: dict) -> bool:
    name = str(params.get("name") or "").strip()
    if not 1 <= len(name) <= 64:
        raise _bad("name: 1–64 символа")
    _update_bot(bot, name=name)
    return True


async def set_my_description(bot: Bot, params: dict, files: dict) -> bool:
    _update_bot(bot, description=_check_text(params.get("description") or "", 512, "description"))
    return True


async def get_my_description(bot: Bot, params: dict, files: dict) -> dict:
    return {"description": bot.description or ""}


# ── Апдейты, вебхук, файлы, чаты ──────────────────────────────────

async def get_updates(bot: Bot, params: dict, files: dict) -> list:
    if rt.get_webhook(str(bot.id)):
        raise BotApiError(409, "Conflict: нельзя вызывать getUpdates, пока активен вебхук — вызовите deleteWebhook")
    limit = max(1, min(int(params.get("limit") or 100), 100))
    timeout = max(0, min(int(params.get("timeout") or 0), 25))
    return await asyncio.to_thread(rt.wait_for_updates, str(bot.id), limit, timeout)


async def set_webhook(bot: Bot, params: dict, files: dict) -> bool:
    url = str(params.get("url") or "")
    if not url:
        rt.delete_webhook(str(bot.id))
        return True
    secret = params.get("secret_token")
    if secret and not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", str(secret)):
        raise _bad("secret_token: 1–256 символов A-Z, a-z, 0-9, _ и -")
    try:
        rt.set_webhook(str(bot.id), url, secret, params.get("max_connections"), params.get("allowed_updates"))
    except ValueError as e:
        raise _bad(str(e))
    if _as_bool(params.get("drop_pending_updates")):
        rt.get_redis().delete(rt.updates_key(str(bot.id)))
    return True


async def delete_webhook(bot: Bot, params: dict, files: dict) -> bool:
    rt.delete_webhook(str(bot.id), _as_bool(params.get("drop_pending_updates")))
    return True


async def get_webhook_info(bot: Bot, params: dict, files: dict) -> dict:
    return rt.webhook_info(str(bot.id))


async def get_file(bot: Bot, params: dict, files: dict) -> dict:
    file_id = str(_require(params, "file_id"))
    if not file_id.startswith(("https://", "http://")):
        raise _bad("неверный file_id")
    return {
        "file_id": file_id,
        "file_unique_id": hashlib.sha1(file_id.encode()).hexdigest()[:16],
        "file_path": file_id,
    }


def _user_or_404(user_id: str) -> User:
    user = User.query.get(str(user_id))
    if not user:
        raise _bad("chat not found")
    return user


async def get_chat(bot: Bot, params: dict, files: dict) -> dict:
    user = _user_or_404(_chat_id(params))
    return {
        "id": str(user.id),
        "type": "private",
        "username": user.username,
        "first_name": getattr(user, "first_name", None) or user.username,
        "last_name": getattr(user, "last_name", None),
        "avatar_url": user.avatar_url,
        "bio": getattr(user, "description", None),
    }


async def get_chat_member(bot: Bot, params: dict, files: dict) -> dict:
    user = _user_or_404(_require(params, "user_id"))
    return {
        "status": "member",
        "user": {"id": str(user.id), "is_bot": False, "username": user.username, "first_name": user.username},
    }


async def get_user_profile_photos(bot: Bot, params: dict, files: dict) -> dict:
    user = _user_or_404(_require(params, "user_id"))
    photos = [[{"file_id": user.avatar_url, "file_unique_id": hashlib.sha1(user.avatar_url.encode()).hexdigest()[:16],
                "url": user.avatar_url, "width": 0, "height": 0}]] if user.avatar_url else []
    offset = int(params.get("offset") or 0)
    limit = int(params.get("limit") or 100)
    return {"total_count": len(photos), "photos": photos[offset:offset + limit]}


async def _noop(bot: Bot, params: dict, files: dict) -> bool:
    return True


BOT_API_METHODS: dict[str, Callable[[Bot, dict, dict], Awaitable[Any]]] = {
    "getMe": get_me,
    "logOut": _noop,
    "close": _noop,
    "getUpdates": get_updates,
    "setWebhook": set_webhook,
    "deleteWebhook": delete_webhook,
    "getWebhookInfo": get_webhook_info,
    "sendMessage": send_message,
    **{f"send{''.join(p.capitalize() for p in t.split('_'))}": _media_sender(t) for t in MEDIA_TYPES},
    "sendMediaGroup": send_media_group,
    "sendLocation": send_location,
    "sendVenue": send_venue,
    "sendContact": send_contact,
    "sendPoll": send_poll,
    "sendDice": send_dice,
    "sendChatAction": send_chat_action,
    "editMessageText": edit_message_text,
    "editMessageCaption": edit_message_caption,
    "editMessageReplyMarkup": edit_message_reply_markup,
    "deleteMessage": delete_message,
    "deleteMessages": delete_messages,
    "forwardMessage": forward_message,
    "copyMessage": copy_message,
    "answerCallbackQuery": answer_callback_query,
    "setMyCommands": set_my_commands,
    "getMyCommands": get_my_commands,
    "deleteMyCommands": delete_my_commands,
    "setMyName": set_my_name,
    "setMyDescription": set_my_description,
    "getMyDescription": get_my_description,
    "getFile": get_file,
    "getChat": get_chat,
    "getChatMember": get_chat_member,
    "getUserProfilePhotos": get_user_profile_photos,
}
# Telegram регистронезависим к имени метода.
_METHODS_CI = {name.lower(): fn for name, fn in BOT_API_METHODS.items()}


def _error(code: int, description: str) -> JSONResponse:
    return JSONResponse(status_code=code, content={"ok": False, "error_code": code, "description": description})


@bot_api_router.api_route("/{method}", methods=["GET", "POST"])
async def call_method(method: str, request: Request):
    handler = _METHODS_CI.get(method.lower())
    if handler is None:
        return _error(404, f"Not Found: метод {method} не поддерживается")
    try:
        bot = await _current_bot(_get_bot_token(request.headers.get("authorization"), request.headers.get("x-bot-token")))
        params = await _read_params(request)
        files = {k: v for k, v in params.items() if isinstance(v, UploadFile)}
        result = await handler(bot, params, files)
        return {"ok": True, "result": result}
    except BotApiError as e:
        return _error(e.code, e.description)
    except (ValueError, TypeError) as e:
        return _error(400, f"Bad Request: {e}")
    except Exception:
        logger.exception("Bot API %s failed", method)
        return _error(500, "Internal Server Error")


def bot_api_methods() -> list[str]:
    return sorted(BOT_API_METHODS)
