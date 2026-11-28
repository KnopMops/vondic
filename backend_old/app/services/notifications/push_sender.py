"""Доставка push-уведомления на все устройства пользователя.

* FCM — мобильное и десктоп-приложение (таблица devices);
* Web Push (VAPID) — браузеры и PWA (таблица push_subscriptions).

Недействительные токены и подписки удаляются, чтобы не слать в пустоту.
Вызывается из воркера (workers/notification_worker.py), не из HTTP-обработчиков:
сетевые вызовы к FCM/push-сервисам могут занимать секунды.
"""
from __future__ import annotations

import json
import logging

from sqlalchemy import text

from app.core.config import settings
from app.core.database import session_scope
from app.models.device import Device
from app.services.notifications import fcm_push

logger = logging.getLogger(__name__)

WEB_PUSH_TTL_SECONDS = 24 * 3600
CALL_PUSH_TTL_SECONDS = 30


def _web_push_configured() -> bool:
    return bool(settings.VAPID_PRIVATE_KEY)


def _send_web_push(session, user_id: str, payload: dict, ttl: int, urgency: str) -> int:
    from pywebpush import WebPushException, webpush

    rows = session.execute(
        text("SELECT endpoint, p256dh, auth FROM push_subscriptions WHERE user_id = :uid"),
        {"uid": user_id},
    ).fetchall()
    sent = 0
    body = json.dumps(payload, ensure_ascii=False)
    for endpoint, p256dh, auth in rows:
        try:
            webpush(
                subscription_info={"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}},
                data=body,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": settings.VAPID_SUBJECT},
                ttl=ttl,
                headers={"Urgency": urgency},
                timeout=10,
            )
            sent += 1
        except WebPushException as e:
            status = getattr(e.response, "status_code", None)
            if status in (404, 410):
                # Подписка отозвана браузером — удаляем.
                session.execute(
                    text("DELETE FROM push_subscriptions WHERE user_id = :uid AND endpoint = :ep"),
                    {"uid": user_id, "ep": endpoint},
                )
                session.commit()
            else:
                logger.warning("Web Push to %s… failed: %s", endpoint[:60], e)
        except Exception as e:
            logger.warning("Web Push error: %s", e)
    return sent


def _send_fcm(session, user_id: str, title: str, body: str, data: dict, is_call: bool) -> int:
    devices = session.query(Device).filter(Device.user_id == str(user_id)).all()
    sent = 0
    for dev in devices:
        if is_call:
            result = fcm_push.send_call_wake(dev.token, data)
        else:
            result = fcm_push.send_push_notification(dev.token, title, body, data)
        if result == "ok":
            sent += 1
        elif result == "invalid_token":
            session.delete(dev)
            session.commit()
    return sent


def send_to_user(user_id: str, title: str, body: str, data: dict | None = None, *, is_call: bool = False) -> int:
    """Отправляет push на все устройства пользователя. Возвращает число успешных доставок."""
    data = dict(data or {})
    if is_call:
        data.setdefault("type", "incoming_call")
    sent = 0
    with session_scope() as session:
        if fcm_push.is_configured():
            try:
                sent += _send_fcm(session, str(user_id), title, body, data, is_call)
            except Exception as e:
                session.rollback()
                logger.error("FCM delivery error for %s: %s", user_id, e)
        if _web_push_configured():
            try:
                payload = {"title": title, "body": body, "data": data, "type": data.get("type")}
                sent += _send_web_push(
                    session,
                    str(user_id),
                    payload,
                    ttl=CALL_PUSH_TTL_SECONDS if is_call else WEB_PUSH_TTL_SECONDS,
                    urgency="high" if is_call else "normal",
                )
            except Exception as e:
                session.rollback()
                logger.error("Web Push delivery error for %s: %s", user_id, e)
        else:
            logger.warning("Web Push отключён: не задан VAPID_PRIVATE_KEY")
    return sent
