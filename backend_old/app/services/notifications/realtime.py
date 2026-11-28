"""Доставка событий в реальном времени через WebRTC/Socket.IO-сервер (Go).

Внутренние эндпоинты Go (/internal/*) принимают только запросы с секретом
X-Vondic-Proxy-Secret — без него сервер отвечает 403, и событие теряется.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 3


def _internal_headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    secret = settings.VONDIC_PROXY_SECRET or settings.SECRET_KEY
    if secret:
        headers["X-Vondic-Proxy-Secret"] = secret
    return headers


def webrtc_request(method: str, path: str, payload: dict | None = None) -> dict | None:
    """Синхронный запрос к внутреннему API Go. Возвращает JSON-ответ или None при ошибке."""
    url = settings.WEBRTC_INTERNAL_URL.rstrip("/") + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=_internal_headers(), method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            body = resp.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        logger.warning("WebRTC %s %s → HTTP %s", method, path, e.code)
    except Exception as e:
        logger.warning("WebRTC %s %s failed: %s", method, path, e)
    return None


def emit(event: str, payload: Any, room: str | None = None) -> bool:
    """Событие пользователю (room = user_id), в комнату (group_/channel_/voice_…) или всем."""
    body: dict[str, Any] = {"event": event, "payload": payload}
    if room:
        body["room"] = room
    return webrtc_request("POST", "/internal/emit", body) is not None


def emit_to_user(user_id: str, event: str, payload: Any) -> bool:
    return emit(event, payload, room=str(user_id))


def broadcast_message(target_id: str, message: dict) -> bool:
    """Новое сообщение в чат (как будто пришло через сокет): target_id — пользователь/группа/канал."""
    return webrtc_request(
        "POST", "/internal/broadcast_message", {"target_id": str(target_id), "payload": message}
    ) is not None
