"""Django Bolt API для файлов пользователя (`/api/v1/files`)."""
from __future__ import annotations

from typing import Any

from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.core.auth import authenticate_request
from apps.media.models import UserFile

files_router = Router(prefix="/api/v1/files", tags=["Files"])


@files_router.get("")
async def list_user_files(request: Request) -> list[dict[str, Any]]:
    auth = await authenticate_request(request)
    qs = UserFile.objects.filter(user_id=str(auth.user.id)).order_by("-created_at")
    return [
        {
            "id": str(f.id),
            "name": f.name,
            "url": f.url,
            "size": int(f.size or 0),
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        async for f in qs
    ]


@files_router.delete("/{file_id}")
async def delete_user_file(request: Request, file_id: str) -> dict[str, bool]:
    auth = await authenticate_request(request)
    f = await UserFile.objects.filter(id=file_id, user_id=str(auth.user.id)).afirst()
    if not f:
        raise HTTPException(status_code=404, detail="Файл не найден")
    await f.adelete()
    return {"deleted": True}
