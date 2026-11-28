import asyncio
import json as _json
import logging
import time
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status

from app.core.deps import get_current_user
from app.models.user import User
from app.services.bots.bot_service import BotService

public_bots_router = APIRouter(prefix="/api/public/v1/bots", tags=["Public Bots v1"])
logger = logging.getLogger(__name__)

# ── Очереди (общие для всех воркеров, в Redis) — см. app.services.bots.bot_runtime ──
from app.services.bots import bot_runtime as rt  # noqa: E402

_get_redis = rt.get_redis


def _q_push(key: str, item: dict):
    """Совместимость: служебные модули кладут сообщения системного бота прямо в очередь."""
    rt.q_push(key, item)


def _q_drain(key: str, limit: int = 100):
    return rt.q_drain(key, limit)


def _pub_notify(channel: str):
    rt.notify(channel)


# Kept for backward compatibility (v1/bots.py imports these symbol names)
UPDATE_QUEUES = None
OUTBOX_QUEUES = None
UPDATE_EVENTS = None

SYSTEM_BOT_ALIASES = ("botik", "default", "vondic_bot")
SYSTEM_BOT_FALLBACK_ID = "7e140ffc-5549-418a-8bad-525c02193812"


# ── Авторизация ───────────────────────────────────────────────────
#
# Бот (сторона разработчика):   Authorization: Bot <token>  или  X-Bot-Token: <token>
# Пользователь (сторона чата):  сессия или API-ключ (get_current_user)
#
# user_id всегда берётся из авторизации, а не из тела запроса — иначе можно было
# действовать от имени любого пользователя.

def _get_bot_token(authorization: Optional[str] = Header(None), x_bot_token: Optional[str] = Header(None)) -> Optional[str]:
    if authorization and authorization.startswith("Bot "):
        return authorization[len("Bot "):].strip() or None
    if x_bot_token and x_bot_token.strip():
        return x_bot_token.strip()
    return None


def _resolve_bot_id(bot_id: str) -> str:
    if not bot_id or bot_id in SYSTEM_BOT_ALIASES:
        bots = BotService.get_active_bots()
        if bots:
            return str(bots[0].id)
        return SYSTEM_BOT_FALLBACK_ID
    return bot_id


async def require_bot(bot_id: str, bot_token: Optional[str] = Depends(_get_bot_token)) -> str:
    """Запрос от самого бота: токен обязан принадлежать боту из пути. Возвращает bot_id."""
    if not bot_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Нужен токен бота: Authorization: Bot <token> или X-Bot-Token",
        )
    bot = BotService.find_bot_by_token(bot_token)
    if not bot:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Недействительный токен бота")
    resolved = _resolve_bot_id(bot_id)
    if str(bot.id) != str(resolved):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Токен принадлежит другому боту")
    return str(bot.id)


def _user_ref(user: User) -> dict:
    return {
        "id": str(user.id),
        "username": user.username or "user",
        "first_name": user.username or "user",
    }


# ── Публичная информация о ботах ─────────────────────────────────

@public_bots_router.get("")
@public_bots_router.get("/")
async def list_public_bots():
    bots = BotService.get_active_bots()
    return {"bots": [b.to_dict() if hasattr(b, "to_dict") else b for b in bots]}


@public_bots_router.get("/search")
@public_bots_router.post("/search")
async def search_public_bots(payload: Optional[dict] = None, q: Optional[str] = Query(None)):
    query_str = q or (payload.get("query") if payload else "") or (payload.get("q") if payload else "") or ""
    bots = BotService.search_active_bots(query_str) if query_str else BotService.get_active_bots()
    items = [b.to_dict() if hasattr(b, "to_dict") else b for b in bots]
    return {"bots": items, "items": items}


@public_bots_router.get("/by-name/{name}")
async def get_public_bot_by_name(name: str):
    bot = BotService.get_active_bot_by_name(name)
    if not bot:
        raise HTTPException(status_code=404, detail="Бот не найден")
    return {"bot": bot.to_dict() if hasattr(bot, "to_dict") else bot}


@public_bots_router.get("/{bot_id}")
async def get_public_bot(bot_id: str):
    bot = BotService.get_active_bot_by_id(_resolve_bot_id(bot_id))
    if not bot:
        raise HTTPException(status_code=404, detail="Бот не найден")
    return {"bot": bot.to_dict() if hasattr(bot, "to_dict") else bot}


@public_bots_router.get("/{bot_id}/commands")
async def get_public_bot_commands(bot_id: str):
    """Меню команд бота (задаётся ботом через setMyCommands) — для подсказок «/» в чате."""
    return {"commands": rt.get_commands(_resolve_bot_id(bot_id))}


@public_bots_router.get("/{bot_id}/games")
async def get_public_bot_games(bot_id: str, q: Optional[str] = Query(None)):
    bot_id = _resolve_bot_id(bot_id)
    from app.services.bots.bot_game_service import BotGameService
    bot = BotGameService.get_bot(bot_id)
    if not bot:
        return {"games": [], "bot_id": bot_id}
    games = BotGameService.list_games(bot_id, query=q, published_only=True)
    return {"games": [BotGameService.serialize(g) for g in games], "bot_id": bot_id}


# ── Сторона пользователя: сообщения и кнопки, адресованные боту ───

@public_bots_router.post("/{bot_id}/updates/push")
async def push_bot_update(bot_id: str, payload: dict, current_user: User = Depends(get_current_user)):
    bot_id = _resolve_bot_id(bot_id)
    if "message" in payload and "update_id" in payload:
        raw_update = payload
    elif "update" in payload:
        raw_update = payload["update"]
    elif "message" in payload:
        raw_update = {"update_id": int(time.time() * 1000), "message": payload["message"]}
    elif "text" in payload or "message_id" in payload:
        raw_update = {"update_id": int(time.time() * 1000), "message": payload}
    else:
        raw_update = payload
    if not isinstance(raw_update, dict):
        raise HTTPException(status_code=400, detail="Некорректный формат update")
    raw_update.setdefault("update_id", int(time.time() * 1000))

    user_id = str(current_user.id)
    chat_id = user_id
    msg = raw_update.get("message")
    if isinstance(msg, dict):
        # Отправитель — всегда авторизованный пользователь.
        msg["from"] = _user_ref(current_user)
        chat = msg.get("chat") if isinstance(msg.get("chat"), dict) else {}
        chat_id = str(chat.get("id") or user_id)
        msg["chat"] = {**chat, "id": chat_id, "type": chat.get("type") or "private"}
        msg.setdefault("message_id", rt.new_message_id())
        msg.setdefault("date", int(time.time()))

    rt.mark_chat_started(bot_id, user_id)
    rt.enqueue_update(bot_id, raw_update)

    # Ответы бота забираем только для личного чата самого пользователя.
    outbox = _q_drain(f"bot:outbox:{bot_id}:{user_id}") if chat_id == user_id else []
    return {"ok": True, "outbox": outbox, "items": outbox}


def _apply_join_decision(cb_data: str, user: User) -> None:
    """join_approve:<id> / join_decline:<id> — только владелец группы/канала/сообщества."""
    approve = cb_data.startswith("join_approve:")
    req_id = cb_data.split(":", 1)[1].strip()
    from app.core.extensions import db as sync_db
    from app.models.channel import Channel
    from app.models.community import Community
    from app.models.group import Group
    from app.models.join_request import JoinRequest

    req = JoinRequest.query.get(req_id)
    if not req or req.status not in (None, "pending"):
        return
    model = {"group": Group, "channel": Channel, "community": Community}.get(req.target_type)
    target = model.query.get(req.target_id) if model else None
    if not target or str(getattr(target, "owner_id", "")) != str(user.id):
        logger.warning("join decision rejected: user=%s is not owner of %s", user.id, req.target_id)
        return

    target_name = getattr(target, "name", None) or "Чат"
    if approve:
        req.status = "approved"
        member = User.query.get(req.user_id)
        members = getattr(target, "participants", None)
        if members is None:
            members = getattr(target, "members", None)
        if member is not None and members is not None and member not in members:
            members.append(member)
    else:
        req.status = "declined"
    sync_db.session.commit()
    from app.api.v1.community.join_requests import push_join_request_decision_message
    push_join_request_decision_message(req, target_name)
    logger.info("join_request %s via bot callback: req_id=%s", req.status, req_id)


@public_bots_router.post("/{bot_id}/callback")
@public_bots_router.post("/{bot_id}/callback_query")
@public_bots_router.post("/{bot_id}/callback-query")
async def handle_bot_callback(bot_id: str, payload: dict, current_user: User = Depends(get_current_user)):
    bot_id = _resolve_bot_id(bot_id)
    user_id = str(current_user.id)
    cb_data = str(payload.get("data") or payload.get("callback_data") or "")
    msg_id = str(payload.get("message_id") or "1")
    cb_id = f"cb_{uuid.uuid4().hex}"

    if cb_data.startswith(("join_approve:", "join_decline:")):
        try:
            _apply_join_decision(cb_data, current_user)
        except Exception as e:
            logger.warning("Error in join decision callback: %s", e)

    # Сообщение с кнопкой целиком (как в Telegram) — чтобы бот мог его отредактировать.
    stored = rt.load_message(bot_id, msg_id)
    if stored and stored.get("chat_id") == user_id:
        message = {k: v for k, v in stored.items() if k not in ("bot_id", "chat_id", "created_at")}
    else:
        message = {"message_id": rt.normalize_message_id(msg_id), "chat": {"id": user_id, "type": "private"}}
    rt.remember_callback(cb_id, bot_id, user_id)
    rt.mark_chat_started(bot_id, user_id)
    rt.enqueue_update(bot_id, {
        "update_id": rt.new_update_id(),
        "callback_query": {
            "id": cb_id,
            "from": _user_ref(current_user),
            "message": message,
            "chat_instance": f"{bot_id}:{user_id}",
            "data": cb_data,
        },
    })

    outbox = _q_drain(f"bot:outbox:{bot_id}:{user_id}")
    return {"ok": True, "callback_id": cb_id, "outbox": outbox, "items": outbox}


@public_bots_router.get("/{bot_id}/outbox")
async def get_bot_outbox(bot_id: str, chat_id: str = Query(...), current_user: User = Depends(get_current_user)):
    if str(chat_id) != str(current_user.id):
        raise HTTPException(status_code=403, detail="Можно читать только ответы бота в своём чате")
    items = _q_drain(f"bot:outbox:{_resolve_bot_id(bot_id)}:{chat_id}")
    return {"items": items, "outbox": items}


# ── Сторона бота: получение апдейтов и отправка сообщений ─────────

@public_bots_router.get("/{bot_id}/updates")
async def get_bot_updates(
    bot_id: str,
    offset: int = Query(0),
    limit: int = Query(100, ge=1, le=1000),
    timeout: int = Query(2),
    auth_bot_id: str = Depends(require_bot),
):
    max_wait = min(max(timeout, 0), 25)
    items = await asyncio.to_thread(rt.wait_for_updates, auth_bot_id, limit, max_wait)
    return {"items": items}


@public_bots_router.post("/{bot_id}/send")
@public_bots_router.post("/{bot_id}/sendMessage")
@public_bots_router.post("/{bot_id}/send_message")
@public_bots_router.post("/{bot_id}/send-message")
async def send_bot_message(bot_id: str, payload: dict, auth_bot_id: str = Depends(require_bot)):
    """Старый путь отправки (botiksdk < 1.0). Новый — POST /api/public/v1/bot/sendMessage."""
    from app.api.public.v1.bot_api import BotApiError, send_message as api_send_message
    from app.models.bot import Bot

    bot = Bot.query.get(auth_bot_id)
    game_raw = payload.get("game")
    try:
        if isinstance(game_raw, dict) and game_raw.get("id"):
            item = await _send_game(bot, payload, game_raw)
        else:
            item = await api_send_message(bot, payload, {})
    except BotApiError as e:
        raise HTTPException(status_code=e.code, detail=e.description)
    return {"ok": True, "result": item}


async def _send_game(bot, payload: dict, game_raw: dict) -> dict:
    from app.api.public.v1.bot_api import _base_content, _deliver, _ensure_can_write
    from app.services.bots.bot_game_service import BotGameService

    chat_id = str(payload.get("chat_id") or "")
    if not chat_id:
        raise HTTPException(status_code=400, detail="Нужен chat_id")
    _ensure_can_write(bot, chat_id)
    game_obj = BotGameService.get_game(str(bot.id), str(game_raw["id"]))
    if not game_obj:
        raise HTTPException(status_code=404, detail="Игра не найдена")
    game_meta = {
        "id": game_obj.id,
        "title": game_obj.title,
        "embed_url": f"/api/v1/bots/{bot.id}/games/{game_obj.id}/embed",
        "download_url": f"/api/v1/bots/{bot.id}/games/{game_obj.id}/download",
        "play_url": f"/feed/bot-game/{bot.id}/{game_obj.id}",
    }
    content = {**_base_content(payload, "game"), "text": payload.get("text") or game_obj.title, "game": game_meta}
    return _deliver(bot, chat_id, content)


@public_bots_router.post("/{bot_id}/answerCallbackQuery")
@public_bots_router.post("/{bot_id}/answer_callback_query")
@public_bots_router.post("/{bot_id}/answer-callback-query")
async def answer_bot_callback_query(bot_id: str, payload: dict, auth_bot_id: str = Depends(require_bot)):
    from app.api.public.v1.bot_api import BotApiError, answer_callback_query
    from app.models.bot import Bot

    try:
        await answer_callback_query(Bot.query.get(auth_bot_id), payload, {})
    except BotApiError:
        pass  # старые клиенты отвечали на callback без проверки — не ломаем их
    return {"ok": True, "result": True}


@public_bots_router.get("/{bot_id}/getUserProfilePhotos")
@public_bots_router.get("/{bot_id}/get_user_profile_photos")
async def get_user_profile_photos(
    bot_id: str,
    user_id: str = Query(...),
    offset: int = Query(0),
    limit: int = Query(1),
    auth_bot_id: str = Depends(require_bot),
):
    user = User.query.get(user_id)
    photos = [[{"file_id": user.avatar_url, "url": user.avatar_url}]] if user and user.avatar_url else []
    return {"ok": True, "total_count": len(photos), "photos": photos[offset:offset + limit]}


@public_bots_router.get("/{bot_id}/getFile")
@public_bots_router.get("/{bot_id}/get_file")
async def get_file(bot_id: str, file_id: str = Query(...), auth_bot_id: str = Depends(require_bot)):
    return {"ok": True, "file_id": file_id, "file_path": f"files/{file_id}"}


@public_bots_router.post("/{bot_id}/update")
async def bot_self_update(bot_id: str, payload: dict, auth_bot_id: str = Depends(require_bot)):
    """Бот меняет своё имя, описание, аватар и запрашиваемые права."""
    from app.core.extensions import db
    from app.models.bot import Bot

    bot = Bot.query.get(auth_bot_id)
    if not bot:
        raise HTTPException(status_code=404, detail="Бот не найден")
    if "name" in payload:
        bot.name = payload["name"]
    if "description" in payload:
        bot.description = payload["description"]
    if "avatar_url" in payload:
        bot.avatar_url = payload["avatar_url"]
    if isinstance(payload.get("required_scopes"), list):
        bot.set_scopes(payload["required_scopes"])
    db.session.commit()
    return {"ok": True, "bot_id": auth_bot_id}


# ── Токен бота (только владелец) ──────────────────────────────────

@public_bots_router.post("/{bot_id}/token")
async def generate_bot_token_public(bot_id: str, current_user: User = Depends(get_current_user)):
    from app.models.bot import Bot

    bot = Bot.query.get(_resolve_bot_id(bot_id))
    if not bot:
        raise HTTPException(status_code=404, detail="Бот не найден")
    if str(bot.owner_id) != str(current_user.id) and (current_user.role or "").lower() != "admin":
        raise HTTPException(status_code=403, detail="Это не ваш бот")
    token, error = BotService.generate_bot_token(str(bot.id))
    if error or not token:
        raise HTTPException(status_code=400, detail=error or "Не удалось выпустить токен")
    return {"ok": True, "bot_id": str(bot.id), "token": token}


# ── Права (consent) пользователя для бота ────────────────────────

def _get_permissions(bot_id: str, user_id: str) -> dict:
    from app.models.bot import Bot, BOT_SCOPES

    bot = Bot.query.get(bot_id)
    required = bot.get_scopes() if bot else ["basic_profile", "send_messages"]
    descriptions = {s: BOT_SCOPES.get(s, s) for s in required}

    consent_key = f"bot:consent:{bot_id}:{user_id}"
    r = _get_redis()
    granted_raw = r.get(consent_key)
    if granted_raw:
        try:
            return {
                "granted": True,
                "required_scopes": required,
                "granted_scopes": _json.loads(granted_raw),
                "scope_descriptions": descriptions,
            }
        except Exception:
            pass

    from app.services.bots.bot_permission_service import BotPermissionService
    try:
        db_scopes = BotPermissionService.get_user_scopes(bot_id, user_id)
        if db_scopes:
            granted_scopes = [s.strip() for s in db_scopes.split(",") if s.strip()]
            r.set(consent_key, _json.dumps(granted_scopes), ex=86400 * 365)
            return {
                "granted": True,
                "required_scopes": required,
                "granted_scopes": granted_scopes,
                "scope_descriptions": descriptions,
            }
    except Exception as e:
        logger.warning("Error checking BotPermissionService.get_user_scopes: %s", e)

    return {"granted": False, "required_scopes": required, "granted_scopes": [], "scope_descriptions": descriptions}


@public_bots_router.get("/{bot_id}/permissions")
async def get_bot_permissions_current(bot_id: str, current_user: User = Depends(get_current_user)):
    return _get_permissions(_resolve_bot_id(bot_id), str(current_user.id))


@public_bots_router.get("/{bot_id}/permissions/{user_id}")
async def get_bot_user_permissions(bot_id: str, user_id: str, auth_bot_id: str = Depends(require_bot)):
    """Бот проверяет, какие права ему выдал пользователь."""
    return _get_permissions(auth_bot_id, user_id)


@public_bots_router.post("/{bot_id}/permissions/grant")
async def grant_bot_permissions(bot_id: str, payload: dict, current_user: User = Depends(get_current_user)):
    bot_id = _resolve_bot_id(bot_id)
    user_id = str(current_user.id)
    scopes = payload.get("scopes") or ["basic_profile", "send_messages"]
    if isinstance(scopes, str):
        scopes_list = [s.strip() for s in scopes.split(",") if s.strip()]
    else:
        scopes_list = [str(s).strip() for s in scopes if str(s).strip()]

    from app.services.bots.bot_permission_service import BotPermissionService
    try:
        BotPermissionService.grant_scopes(bot_id, user_id, ",".join(scopes_list))
    except Exception as e:
        logger.warning("Error in BotPermissionService.grant_scopes: %s", e)

    _get_redis().set(f"bot:consent:{bot_id}:{user_id}", _json.dumps(scopes_list), ex=86400 * 365)
    return {"ok": True, "granted": True, "scopes": scopes_list}


@public_bots_router.post("/{bot_id}/permissions/revoke")
async def revoke_bot_permissions(bot_id: str, current_user: User = Depends(get_current_user)):
    bot_id = _resolve_bot_id(bot_id)
    user_id = str(current_user.id)
    _get_redis().delete(f"bot:consent:{bot_id}:{user_id}")
    from app.services.bots.bot_permission_service import BotPermissionService
    try:
        BotPermissionService.revoke_scopes(bot_id, user_id)
    except Exception as e:
        logger.warning("Error in BotPermissionService.revoke_scopes: %s", e)
    return {"ok": True, "revoked": True}
