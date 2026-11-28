"""Публичный Mail API: ящик @vondic.ru по API-ключу.

Права ключа (send / read / delete) пользователь включает в настройках —
/api/v1/mail/api-permissions. Без нужного права запрос получает 403.
"""
import asyncio
from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.core.deps import get_current_user
from app.models.user import User
from app.services.mail.mail_api_service import get_mail_api_permissions, user_has_mail_permission
from app.services.mail.mailbox_service import MailboxService

router = APIRouter(prefix="/mail", tags=["Public API — Mail"])

PERMISSION_LABELS = {"send": "отправку писем", "read": "чтение писем", "delete": "удаление писем"}


def require_mail_permission(permission: str):
    async def dependency(current_user: User = Depends(get_current_user)) -> User:
        if not user_has_mail_permission(current_user, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"У API-ключа нет права на {PERMISSION_LABELS[permission]}. "
                    "Включите его в настройках: Почта → Права API"
                ),
            )
        return current_user

    return dependency


class PublicMailSend(BaseModel):
    to: Union[str, List[str]]
    subject: str = ""
    body_text: Optional[str] = None
    body_html: Optional[str] = None
    cc: Optional[Union[str, List[str]]] = None


@router.get("/permissions")
async def mail_permissions(current_user: User = Depends(get_current_user)):
    box = MailboxService.get_for_user(current_user.id)
    return {
        "permissions": get_mail_api_permissions(current_user),
        "mailbox": MailboxService.mailbox_to_dict(box) if box else None,
    }


@router.post("/send")
async def send_mail(payload: PublicMailSend, current_user: User = Depends(require_mail_permission("send"))):
    if not payload.body_text and not payload.body_html:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Нужен body_text или body_html")
    ok, err = await asyncio.to_thread(
        MailboxService.send_message,
        current_user,
        payload.to,
        payload.subject,
        payload.body_html or payload.body_text,
        bool(payload.body_html),
        payload.cc,
    )
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err or "Не удалось отправить письмо")
    return {"success": True}


@router.get("/messages")
async def list_messages(
    folder: str = Query("INBOX"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_mail_permission("read")),
):
    items, total, err = await asyncio.to_thread(MailboxService.fetch_messages, current_user, folder, limit, offset)
    if err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err)
    return {"messages": items, "total": total, "folder": folder}


@router.get("/messages/{uid}")
async def get_message(
    uid: str,
    folder: str = Query("INBOX"),
    current_user: User = Depends(require_mail_permission("read")),
):
    message, err = await asyncio.to_thread(MailboxService.get_message, current_user, uid, folder)
    if not message:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=err or "Письмо не найдено")
    return {"message": message}


@router.post("/messages/{uid}/trash")
async def trash_message(
    uid: str,
    folder: str = Query("INBOX"),
    current_user: User = Depends(require_mail_permission("delete")),
):
    ok, err = await asyncio.to_thread(MailboxService.trash_message, current_user, uid, folder)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err)
    return {"success": True}
