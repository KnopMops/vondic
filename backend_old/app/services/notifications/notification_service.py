"""Единая точка отправки уведомлений пользователю.

notify() делает три вещи:
  1. сохраняет уведомление в таблицу notifications (колокольчик на сайте подтянет его,
     даже если пользователь был офлайн);
  2. сразу отправляет событие "notification" в сокет (если пользователь онлайн);
  3. если пользователь офлайн — ставит push в очередь push_queue (FCM + Web Push
     отправляет воркер workers/notification_worker.py).

Сетевые шаги выполняются в фоне, чтобы не задерживать HTTP-ответ.
"""
from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime

from app.core.extensions import db
from app.models.notification import Notification
from app.models.user import User
from app.services.notifications import realtime
from app.services.notifications.rabbitmq_publisher import publish_to_queue

logger = logging.getLogger(__name__)

PUSH_QUEUE = "push_queue"


def _deliver(user_id: str, payload: dict, push_wanted: bool) -> None:
    realtime.emit_to_user(user_id, "notification", payload)
    if push_wanted:
        publish_to_queue(PUSH_QUEUE, {
            "type": "notification",
            "user_id": user_id,
            "title": payload["title"],
            "body": payload["message"],
            "data": {**(payload.get("data") or {}), "notification_id": payload["id"], "type": payload["type"]},
        })


class NotificationService:
    @staticmethod
    def notify(
        user_id: str,
        title: str,
        message: str,
        type: str = "system",
        data: dict | None = None,
        *,
        push: bool = True,
    ) -> Notification | None:
        user_id = str(user_id)
        try:
            item = Notification(
                user_id=user_id,
                title=title,
                message=message or "",
                type=type,
                notification_hash=uuid.uuid4().hex,
                created_at=datetime.utcnow(),
            )
            db.session.add(item)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error("Не удалось сохранить уведомление для %s: %s", user_id, e)
            return None

        payload = {**item.to_dict(), "data": data or {}}
        user = User.query.get(user_id)
        push_wanted = push and (user is None or (user.status or "offline") != "online")
        threading.Thread(target=_deliver, args=(user_id, payload, push_wanted), daemon=True).start()
        return item

    @staticmethod
    def pull_unread(user_id: str, limit: int = 20) -> list[dict]:
        """Непрочитанные уведомления; сразу помечаются доставленными, чтобы не показываться повторно."""
        items = (
            Notification.query.filter(Notification.user_id == str(user_id), Notification.is_read == 0)
            .order_by(Notification.created_at.asc())
            .limit(limit)
            .all()
        )
        if items:
            for n in items:
                n.is_read = 1
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
        return [n.to_dict() for n in items]
