"""FCM HTTP v1: push на мобильное и десктоп-приложение (токены в таблице devices)."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

from app.core.config import settings

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/firebase.messaging"]
_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

_cached_token: str | None = None
_cached_token_expiry: datetime | None = None
_project_id: str | None = None


def _service_account_file() -> str:
    return settings.FCM_SERVICE_ACCOUNT_FILE or os.path.join(_BACKEND_DIR, "fcm-service-account.json")


def is_configured() -> bool:
    return os.path.isfile(_service_account_file())


def _get_project_id() -> str | None:
    global _project_id
    if _project_id is None:
        try:
            with open(_service_account_file(), encoding="utf-8") as f:
                _project_id = json.load(f).get("project_id")
        except Exception as e:
            logger.error("FCM: не удалось прочитать service account: %s", e)
    return _project_id


def _get_access_token() -> str | None:
    global _cached_token, _cached_token_expiry
    if _cached_token and _cached_token_expiry and datetime.utcnow() < _cached_token_expiry:
        return _cached_token
    try:
        creds = service_account.Credentials.from_service_account_file(_service_account_file(), scopes=SCOPES)
        creds.refresh(Request())
        _cached_token = creds.token
        _cached_token_expiry = datetime.utcnow() + timedelta(minutes=50)
        return _cached_token
    except Exception as e:
        logger.error("FCM: не удалось получить access token: %s", e)
        return None


def _stringify(data: dict | None) -> dict[str, str]:
    """FCM v1 принимает в data только строки — bool/числа/объекты приводим к строкам."""
    out: dict[str, str] = {}
    for key, value in (data or {}).items():
        if value is None:
            continue
        if isinstance(value, bool):
            out[key] = "true" if value else "false"
        elif isinstance(value, (dict, list)):
            out[key] = json.dumps(value, ensure_ascii=False)
        else:
            out[key] = str(value)
    return out


def _send(message: dict) -> str:
    """Отправляет сообщение FCM. Возвращает "ok", "invalid_token" или "error"."""
    access_token = _get_access_token()
    project_id = _get_project_id()
    if not access_token or not project_id:
        return "error"
    try:
        resp = requests.post(
            f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send",
            json={"message": message},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
        )
    except Exception as e:
        logger.error("FCM send error: %s", e)
        return "error"
    if resp.ok:
        return "ok"
    body = resp.text[:500]
    if resp.status_code == 404 or "UNREGISTERED" in body or "registration-token-not-registered" in body:
        return "invalid_token"
    logger.error("FCM send failed: %s %s", resp.status_code, body[:200])
    return "error"


def send_push_notification(device_token: str, title: str, body: str, data: dict | None = None) -> str:
    return _send({
        "token": device_token,
        "notification": {"title": title, "body": body},
        "data": _stringify(data),
        "android": {"priority": "high", "notification": {"sound": "message"}},
        "apns": {"payload": {"aps": {"sound": "message"}}},
    })


def send_call_wake(device_token: str, call_data: dict) -> str:
    """Data-only push высокого приоритета: приложение само показывает экран звонка."""
    return _send({
        "token": device_token,
        "data": _stringify({"type": "incoming_call", **(call_data or {})}),
        "android": {"priority": "high", "ttl": "30s"},
        "apns": {"headers": {"apns-priority": "10"}, "payload": {"aps": {"content-available": 1}}},
    })
