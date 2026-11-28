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
storis_router = Router(prefix="/api/v1/storis", tags=["Stories"])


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


@storis_router.get("/user")
@storis_router.post("/user")
async def get_my_storis(request: Request) -> dict[str, Any]:
    auth = await authenticate_request(request)
    items = auth.user.storis if isinstance(auth.user.storis, list) else []
    return {"storis": items, "stories": items, "user_id": str(auth.user.id)}


@storis_router.get("/user/{user_id}")
@storis_router.post("/user/{user_id}")
async def get_user_storis(request: Request, user_id: str) -> dict[str, Any]:
    await authenticate_request(request)
    user = await VondicUser.objects.filter(id=user_id).afirst()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    items = user.storis if isinstance(user.storis, list) else []
    return {"storis": items, "stories": items, "user_id": str(user.id)}


@storis_router.get("/friends")
@storis_router.post("/friends")
@storis_router.get("/feed")
@storis_router.post("/feed")
async def get_friends_storis(request: Request) -> dict[str, Any]:
    from apps.accounts.models import Friendship

    auth = await authenticate_request(request)
    qs = Friendship.objects.select_related("requester", "addressee").filter(
        Q(requester=auth.user) | Q(addressee=auth.user),
        status="accepted",
    )
    feed = []
    async for fr in qs:
        other = fr.addressee if str(fr.requester_id) == str(auth.user.id) else fr.requester
        items = other.storis if isinstance(other.storis, list) else []
        if items:
            feed.append({
                "user_id": str(other.id),
                "username": other.username,
                "avatar_url": other.avatar_url,
                "storis": items,
                "stories": items,
            })
    return {"storis": feed, "stories": feed, "friends": feed}
