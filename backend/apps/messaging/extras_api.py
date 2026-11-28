"""Django Bolt API: опросы, папки чатов и отложенные сообщения."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

import msgspec
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.core.auth import authenticate_request
from apps.messaging.models import ChatFolder, ChatFolderItem, Poll, PollVote, ScheduledMessage

polls_router = Router(prefix="/api/v1/polls", tags=["Polls"])
chat_folders_router = Router(prefix="/api/v1/chat-folders", tags=["Chat Folders"])
scheduled_router = Router(prefix="/api/v1/scheduled-messages", tags=["Scheduled Messages"])


class CreatePollRequest(msgspec.Struct):
    question: str
    options: list[dict[str, Any]]
    is_anonymous: bool = True
    multiple_choice: bool = False
    message_id: Optional[str] = None


class VotePollRequest(msgspec.Struct):
    option_id: str


class CreateFolderRequest(msgspec.Struct):
    name: str
    icon: str = "📁"
    chats: list[dict[str, str]] = []


class CreateScheduledRequest(msgspec.Struct):
    content: str
    scheduled_at: str
    target_user_id: Optional[str] = None
    group_id: Optional[str] = None
    channel_id: Optional[str] = None
    type: str = "text"
    attachments: Optional[Any] = None


@polls_router.post("")
async def create_poll(request: Request, body: CreatePollRequest) -> dict[str, Any]:
    await authenticate_request(request)
    if len(body.options) < 2:
        raise HTTPException(status_code=400, detail="Опрос должен содержать минимум 2 варианта")
    poll = await Poll.objects.acreate(
        question=body.question.strip(),
        options=body.options,
        is_anonymous=body.is_anonymous,
        multiple_choice=body.multiple_choice,
        message_id=body.message_id,
    )
    return {"id": str(poll.id), "question": poll.question, "options": poll.options, "total_votes": 0}


@polls_router.post("/{poll_id}/vote")
async def vote_poll(request: Request, poll_id: str, body: VotePollRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    poll = await Poll.objects.filter(id=poll_id).afirst()
    if not poll:
        raise HTTPException(status_code=404, detail="Опрос не найден")
    if not poll.multiple_choice:
        await PollVote.objects.filter(poll=poll, user=auth.user).adelete()
    await PollVote.objects.acreate(poll=poll, user=auth.user, option_id=body.option_id)
    total = await PollVote.objects.filter(poll=poll).acount()
    return {"poll_id": str(poll.id), "option_id": body.option_id, "total_votes": total}


@chat_folders_router.get("")
async def list_chat_folders(request: Request) -> list[dict[str, Any]]:
    auth = await authenticate_request(request)
    result = []
    async for folder in ChatFolder.objects.filter(user=auth.user).order_by("position", "created_at"):
        items = [
            {"type": i.chat_type, "chat_id": i.chat_id}
            async for i in ChatFolderItem.objects.filter(folder=folder).order_by("id")
        ]
        result.append({
            "id": str(folder.id),
            "name": folder.name,
            "icon": folder.icon,
            "position": folder.position,
            "chats": items,
        })
    return result


@chat_folders_router.post("")
async def create_chat_folder(request: Request, body: CreateFolderRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    folder = await ChatFolder.objects.acreate(user=auth.user, name=body.name.strip(), icon=body.icon)
    for item in body.chats:
        if item.get("type") and item.get("chat_id"):
            await ChatFolderItem.objects.acreate(folder=folder, chat_type=item["type"], chat_id=item["chat_id"])
    return {"id": str(folder.id), "name": folder.name, "icon": folder.icon, "chats": body.chats}


@chat_folders_router.delete("/{folder_id}")
async def delete_chat_folder(request: Request, folder_id: str) -> dict[str, bool]:
    auth = await authenticate_request(request)
    deleted, _ = await ChatFolder.objects.filter(id=folder_id, user=auth.user).adelete()
    if not deleted:
        raise HTTPException(status_code=404, detail="Папка не найдена")
    return {"deleted": True}


@scheduled_router.get("")
async def list_scheduled_messages(request: Request) -> list[dict[str, Any]]:
    auth = await authenticate_request(request)
    return [
        {
            "id": str(m.id),
            "content": m.content,
            "target_user_id": m.target_user_id,
            "group_id": m.group_id,
            "channel_id": m.channel_id,
            "scheduled_at": m.scheduled_at.isoformat() if m.scheduled_at else None,
            "sent_at": m.sent_at.isoformat() if m.sent_at else None,
        }
        async for m in ScheduledMessage.objects.filter(sender=auth.user, sent_at__isnull=True).order_by("scheduled_at")
    ]


@scheduled_router.post("")
async def create_scheduled_message(request: Request, body: CreateScheduledRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    try:
        dt = datetime.fromisoformat(body.scheduled_at.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=400, detail="Некорректный формат scheduled_at (ISO 8601)")
    msg = await ScheduledMessage.objects.acreate(
        sender=auth.user,
        content=body.content,
        target_user_id=body.target_user_id,
        group_id=body.group_id,
        channel_id=body.channel_id,
        type=body.type,
        attachments=body.attachments,
        scheduled_at=dt,
    )
    return {"id": str(msg.id), "scheduled_at": msg.scheduled_at.isoformat()}
