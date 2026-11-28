import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.core.deps import get_current_user
from app.services.mail.mail_api_service import get_mail_api_permissions, set_mail_api_permissions
from app.services.mail.mailbox_service import MailboxService

mail_router = APIRouter(prefix="/api/v1/mail", tags=["Mail"])


class MailboxCreateSchema(BaseModel):
    local_part: Optional[str] = None
    username: Optional[str] = None
    password: str
    display_name: Optional[str] = None
    quota_mb: Optional[int] = 1024


class MailSendSchema(BaseModel):
    to_address: Optional[str] = None
    to: Optional[str] = None
    cc: Optional[str] = None
    subject: str = ""
    body: Optional[str] = None
    body_text: Optional[str] = None
    body_html: Optional[str] = None
    is_html: Optional[bool] = False


class MailApiPermissionsSchema(BaseModel):
    send: Optional[bool] = None
    read: Optional[bool] = None
    delete: Optional[bool] = None


@mail_router.get("/mailbox/suggest")
async def suggest_mailbox_local_part(current_user=Depends(get_current_user)):
    return {"local_part": MailboxService.suggest_local_part(current_user)}


@mail_router.get("/mailbox")
async def get_mailbox(current_user=Depends(get_current_user)):
    box = MailboxService.get_for_user(current_user.id)
    if not box:
        return {"mailbox": None}
    return {"mailbox": MailboxService.mailbox_to_dict(box)}


@mail_router.post("/mailbox", status_code=status.HTTP_201_CREATED)
async def create_mailbox(
    payload: MailboxCreateSchema,
    current_user=Depends(get_current_user)
):
    local = payload.local_part or payload.username or ""
    box, error, coins_awarded = MailboxService.create_mailbox(
        current_user,
        local_part=local,
        password=payload.password,
        display_name=payload.display_name,
        quota_mb=payload.quota_mb or 1024,
    )
    if error or not box:
        raise HTTPException(status_code=400, detail=error or "Failed to create mailbox")
    return {
        "mailbox": MailboxService.mailbox_to_dict(box),
        "coins_awarded": coins_awarded,
        "balance": int(current_user.balance or 0),
    }


MAIL_FOLDERS = [
    {"id": "INBOX", "name": "Входящие"},
    {"id": "Sent", "name": "Отправленные"},
    {"id": "Drafts", "name": "Черновики"},
    {"id": "Junk", "name": "Спам"},
    {"id": "Trash", "name": "Корзина"},
]


@mail_router.get("/folders")
async def get_folders(current_user=Depends(get_current_user)):
    return {"folders": [{**f, "unread": 0} for f in MAIL_FOLDERS]}


# IMAP/SMTP — блокирующие сетевые вызовы, поэтому выполняются в отдельном потоке.

@mail_router.get("/messages")
async def fetch_messages(
    folder: str = Query("INBOX"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user=Depends(get_current_user),
):
    messages, total, err = await asyncio.to_thread(
        MailboxService.fetch_messages, current_user, folder, limit, offset
    )
    if err:
        raise HTTPException(status_code=400, detail=err)
    return {"messages": messages, "total": total, "folder": folder}


@mail_router.get("/messages/{msg_id}")
async def get_message(
    msg_id: str,
    folder: str = Query("INBOX"),
    current_user=Depends(get_current_user),
):
    message, err = await asyncio.to_thread(MailboxService.get_message, current_user, msg_id, folder)
    if err:
        raise HTTPException(status_code=404 if message is None and "не найдено" in err else 400, detail=err)
    return {"message": message}


@mail_router.post("/messages/{msg_id}/trash")
async def trash_message(
    msg_id: str,
    folder: str = Query("INBOX"),
    current_user=Depends(get_current_user),
):
    ok, err = await asyncio.to_thread(MailboxService.trash_message, current_user, msg_id, folder)
    if not ok:
        raise HTTPException(status_code=400, detail=err)
    return {"success": True}


@mail_router.post("/send")
async def send_mail(payload: MailSendSchema, current_user=Depends(get_current_user)):
    to_addr = payload.to_address or payload.to
    if not to_addr:
        raise HTTPException(status_code=422, detail="Укажите получателя: to или to_address")
    is_html = bool(payload.is_html or payload.body_html)
    body = payload.body_html if payload.body_html else (payload.body or payload.body_text or "")
    success, err = await asyncio.to_thread(
        MailboxService.send_message,
        current_user,
        to_addr,
        payload.subject,
        body,
        is_html,
        payload.cc,
    )
    if not success:
        raise HTTPException(status_code=400, detail=err or "Не удалось отправить письмо")
    return {"success": True, "message": "Письмо отправлено"}


@mail_router.get("/api-permissions")
async def get_api_permissions(current_user=Depends(get_current_user)):
    return {"permissions": get_mail_api_permissions(current_user)}


@mail_router.put("/api-permissions")
async def update_api_permissions(
    payload: MailApiPermissionsSchema,
    current_user=Depends(get_current_user),
):
    from app.core.extensions import db

    permissions = set_mail_api_permissions(current_user, payload.model_dump(exclude_none=True))
    db.session.commit()
    return {"permissions": permissions}
