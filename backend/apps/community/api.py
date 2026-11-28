"""Django Bolt API для каналов и групп (`/api/v1/channels`, `/api/v1/groups`)."""
from __future__ import annotations

from typing import Any, Optional

import msgspec
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.community.models import Channel, Group
from apps.core.auth import authenticate_request

channels_router = Router(prefix="/api/v1/channels", tags=["Channels"])
groups_router = Router(prefix="/api/v1/groups", tags=["Groups"])


class CreateChannelRequest(msgspec.Struct):
    name: str
    description: Optional[str] = None
    type: str = "text"
    require_approval: bool = False


class CreateGroupRequest(msgspec.Struct):
    name: str
    description: Optional[str] = None
    require_approval: bool = False


def _channel_dict(c: Channel) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "name": c.name,
        "description": c.description,
        "avatar_url": c.avatar_url,
        "invite_code": c.invite_code,
        "owner_id": str(c.owner_id),
        "type": c.type,
        "require_approval": bool(c.require_approval),
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def _group_dict(g: Group) -> dict[str, Any]:
    return {
        "id": str(g.id),
        "name": g.name,
        "description": g.description,
        "avatar_url": g.avatar_url,
        "invite_code": g.invite_code,
        "owner_id": str(g.owner_id),
        "require_approval": bool(g.require_approval),
        "created_at": g.created_at.isoformat() if g.created_at else None,
    }


@channels_router.get("")
async def list_channels(request: Request, page: int = 1, per_page: int = 30) -> list[dict[str, Any]]:
    await authenticate_request(request)
    offset = (max(1, page) - 1) * max(1, min(per_page, 100))
    return [_channel_dict(c) async for c in Channel.objects.order_by("-created_at")[offset : offset + per_page]]


@channels_router.post("")
async def create_channel(request: Request, body: CreateChannelRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    if body.type not in ("text", "voice", "broadcast"):
        raise HTTPException(status_code=400, detail="Допустимые типы канала: text, voice, broadcast")
    ch = await Channel.objects.acreate(
        name=body.name.strip(),
        description=body.description,
        owner=auth.user,
        type=body.type,
        require_approval=body.require_approval,
    )
    return _channel_dict(ch)


@groups_router.get("")
async def list_groups(request: Request, page: int = 1, per_page: int = 30) -> list[dict[str, Any]]:
    await authenticate_request(request)
    offset = (max(1, page) - 1) * max(1, min(per_page, 100))
    return [_group_dict(g) async for g in Group.objects.order_by("-created_at")[offset : offset + per_page]]


@groups_router.post("")
async def create_group(request: Request, body: CreateGroupRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    grp = await Group.objects.acreate(
        name=body.name.strip(),
        description=body.description,
        owner=auth.user,
        require_approval=body.require_approval,
    )
    return _group_dict(grp)
