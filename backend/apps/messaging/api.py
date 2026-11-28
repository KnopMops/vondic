"""Django Bolt API для сообщений (`/api/v1/messages`)."""
from __future__ import annotations

from typing import Any, Optional

import msgspec
from django.db.models import Q
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.core.auth import authenticate_request
from apps.messaging.models import Message

messages_router = Router(prefix="/api/v1/messages", tags=["Messages"])


class SendMessageRequest(msgspec.Struct):
    content: str
    target_id: Optional[str] = None
    group_id: Optional[str] = None
    channel_id: Optional[str] = None
    attachments: Optional[Any] = None
    reply_to_id: Optional[str] = None
    type: str = "text"


class EditMessageRequest(msgspec.Struct):
    content: str


def _msg_dict(m: Message) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "content": "Сообщение удалено" if m.is_deleted else m.content,
        "attachments": [] if m.is_deleted else (m.attachments or []),
        "type": m.type,
        "sender_id": str(m.sender_id),
        "target_id": str(m.target_id) if m.target_id else None,
        "group_id": str(m.group_id) if m.group_id else None,
        "channel_id": str(m.channel_id) if m.channel_id else None,
        "is_edited": bool(m.is_edited),
        "is_deleted": bool(m.is_deleted),
        "pinned_by": m.pinned_by,
        "reactions": m.reactions or [],
        "reply_to_id": m.reply_to_id,
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "updated_at": m.updated_at.isoformat() if m.updated_at else None,
    }


@messages_router.get("")
async def list_messages(
    request: Request,
    target_id: Optional[str] = None,
    group_id: Optional[str] = None,
    channel_id: Optional[str] = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    auth = await authenticate_request(request)
    limit = max(1, min(limit, 100))
    if target_id:
        qs = Message.objects.filter(
            Q(sender=auth.user, target_id=target_id) | Q(sender_id=target_id, target=auth.user)
        )
    elif group_id:
        qs = Message.objects.filter(group_id=group_id)
    elif channel_id:
        qs = Message.objects.filter(channel_id=channel_id)
    else:
        raise HTTPException(status_code=400, detail="Укажите target_id, group_id или channel_id")

    return [_msg_dict(m) async for m in qs.order_by("-created_at")[:limit]]


@messages_router.post("")
async def send_message(request: Request, body: SendMessageRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    if not (body.target_id or body.group_id or body.channel_id):
        raise HTTPException(status_code=400, detail="Нужен получатель: target_id, group_id или channel_id")
    msg = await Message.objects.acreate(
        sender=auth.user,
        content=body.content,
        target_id=body.target_id,
        group_id=body.group_id,
        channel_id=body.channel_id,
        attachments=body.attachments,
        reply_to_id=body.reply_to_id,
        type=body.type,
    )
    return _msg_dict(msg)


@messages_router.patch("/{message_id}")
async def edit_message(request: Request, message_id: str, body: EditMessageRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    msg = await Message.objects.filter(id=message_id, sender=auth.user, is_deleted=False).afirst()
    if not msg:
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    msg.content = body.content
    msg.is_edited = True
    await msg.asave(update_fields=["content", "is_edited", "updated_at"])
    return _msg_dict(msg)


@messages_router.delete("/{message_id}")
async def delete_message(request: Request, message_id: str) -> dict[str, bool]:
    auth = await authenticate_request(request)
    msg = await Message.objects.filter(id=message_id, is_deleted=False).afirst()
    if not msg:
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    if str(msg.sender_id) != str(auth.user.id) and not auth.user.is_admin:
        raise HTTPException(status_code=403, detail="Нет прав на удаление сообщения")
    msg.is_deleted = True
    await msg.asave(update_fields=["is_deleted", "updated_at"])
    return {"deleted": True}
