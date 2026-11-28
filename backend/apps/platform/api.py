"""Django Bolt API для платформы: app-downloads и support escalations."""
from __future__ import annotations

from typing import Any

import msgspec
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.core.auth import authenticate_request
from apps.platform.models import APP_DOWNLOADS_KEY, AppSetting, Escalation

platform_router = Router(tags=["Platform"])


class CreateEscalationRequest(msgspec.Struct):
    question: str


@platform_router.get("/api/v1/app-downloads")
async def get_app_downloads() -> dict[str, Any]:
    setting = await AppSetting.objects.filter(key=APP_DOWNLOADS_KEY).afirst()
    return setting.value_json if setting and isinstance(setting.value_json, dict) else {}


@platform_router.get("/api/v1/support/notifications/updates")
async def support_notifications_updates(request: Request) -> dict[str, Any]:
    await authenticate_request(request)
    return {"updates": [], "unread_count": 0}


@platform_router.get("/api/v1/support/escalations")
async def list_escalations(request: Request) -> list[dict[str, Any]]:
    auth = await authenticate_request(request)
    qs = (
        Escalation.objects.all()
        if auth.user.is_admin
        else Escalation.objects.filter(user_id=str(auth.user.id))
    )
    return [
        {
            "id": e.id,
            "user_id": e.user_id,
            "question": e.question,
            "status": e.status,
            "created_at": e.created_at.isoformat() if e.created_at else None,
            "answered_at": e.answered_at.isoformat() if e.answered_at else None,
        }
        async for e in qs.order_by("-created_at")[:100]
    ]


@platform_router.post("/api/v1/support/escalations")
async def create_escalation(request: Request, body: CreateEscalationRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    text = body.question.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Текст обращения не может быть пустым")
    esc = await Escalation.objects.acreate(user_id=str(auth.user.id), question=text, status="open")
    return {
        "id": esc.id,
        "user_id": esc.user_id,
        "question": esc.question,
        "status": esc.status,
        "created_at": esc.created_at.isoformat() if esc.created_at else None,
    }
