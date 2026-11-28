"""Django Bolt API: Passkeys (`/api/v1/auth/passkeys`) и Почта (`/api/v1/mail`)."""
from __future__ import annotations

from typing import Any

from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.accounts.models import Passkey
from apps.core.auth import authenticate_request
from apps.messaging.models import Mailbox

passkeys_router = Router(prefix="/api/v1/auth/passkeys", tags=["Passkeys"])
mail_router = Router(prefix="/api/v1/mail", tags=["Mail"])


@passkeys_router.get("")
async def list_passkeys(request: Request) -> list[dict[str, Any]]:
    auth = await authenticate_request(request)
    return [
        {
            "id": str(p.id),
            "credential_id": p.credential_id[:16] + "...",
            "device_name": p.device_name or "Passkey",
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "last_used_at": p.last_used_at.isoformat() if p.last_used_at else None,
        }
        async for p in Passkey.objects.filter(user=auth.user).order_by("-created_at")
    ]


@passkeys_router.delete("/{passkey_id}")
async def delete_passkey(request: Request, passkey_id: str) -> dict[str, bool]:
    auth = await authenticate_request(request)
    deleted, _ = await Passkey.objects.filter(id=passkey_id, user=auth.user).adelete()
    if not deleted:
        raise HTTPException(status_code=404, detail="Passkey не найден")
    return {"deleted": True}


@mail_router.get("/mailbox")
async def get_my_mailbox(request: Request) -> dict[str, Any]:
    auth = await authenticate_request(request)
    mb = await Mailbox.objects.filter(user=auth.user, is_active=1).afirst()
    if not mb:
        raise HTTPException(status_code=404, detail="Почтовый ящик не создан")
    return {
        "id": str(mb.id),
        "address": mb.address,
        "display_name": mb.display_name,
        "quota_mb": mb.quota_mb,
        "created_at": mb.created_at.isoformat() if mb.created_at else None,
    }
