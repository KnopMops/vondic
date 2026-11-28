"""Django Bolt API: стикеры, плейлисты и поиск."""
from __future__ import annotations

from typing import Any, Optional

import msgspec
from django.db.models import Q
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.accounts.models import VondicUser
from apps.content.models import Playlist, Sticker, StickerPack
from apps.core.auth import authenticate_request

stickers_router = Router(prefix="/api/v1/stickers", tags=["Stickers"])
playlists_router = Router(prefix="/api/v1/playlists", tags=["Playlists"])
search_router = Router(prefix="/api/v1/search", tags=["Search"])


class CreatePlaylistRequest(msgspec.Struct):
    name: str
    description: Optional[str] = None
    cover_image: Optional[str] = None
    is_public: bool = True
    tracks: list[Any] = []


@stickers_router.get("/packs")
async def list_sticker_packs() -> list[dict[str, Any]]:
    packs = []
    async for pack in StickerPack.objects.order_by("-is_official", "-created_at"):
        stickers = [
            {"id": str(s.id), "image_url": s.image_url, "emoji": s.emoji, "position": s.position}
            async for s in Sticker.objects.filter(pack=pack).order_by("position")
        ]
        packs.append({
            "id": str(pack.id),
            "name": pack.name,
            "is_official": pack.is_official,
            "icon_url": pack.icon_url,
            "stickers": stickers,
        })
    return packs


@playlists_router.get("")
async def list_playlists(request: Request) -> list[dict[str, Any]]:
    auth = await authenticate_request(request)
    qs = Playlist.objects.filter(Q(owner=auth.user) | Q(is_public=True)).order_by("-is_pinned", "-created_at")[:50]
    return [
        {
            "id": str(p.id),
            "name": p.name,
            "description": p.description,
            "cover_image": p.cover_image,
            "owner_id": str(p.owner_id),
            "is_public": p.is_public,
            "is_pinned": p.is_pinned,
            "tracks": p.tracks or [],
            "track_count": len(p.tracks or []),
        }
        async for p in qs
    ]


@playlists_router.post("")
async def create_playlist(request: Request, body: CreatePlaylistRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    p = await Playlist.objects.acreate(
        owner=auth.user,
        name=body.name.strip(),
        description=body.description,
        cover_image=body.cover_image,
        is_public=body.is_public,
        tracks=body.tracks,
    )
    return {"id": str(p.id), "name": p.name, "track_count": len(p.tracks or [])}


@search_router.get("")
async def search_users(request: Request, q: str = "", limit: int = 20) -> dict[str, Any]:
    await authenticate_request(request)
    query = q.strip()
    if not query:
        return {"users": []}
    limit = max(1, min(limit, 50))
    users = [
        {
            "id": str(u.id),
            "username": u.username,
            "avatar_url": u.avatar_url,
            "is_verified": bool(u.is_verified),
        }
        async for u in VondicUser.objects.filter(username__icontains=query, is_blocked=0)[:limit]
    ]
    return {"users": users}
