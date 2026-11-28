"""Django Bolt API: сообщества, публичные сообщества, роли в группах и заявки на вступление."""
from __future__ import annotations

from typing import Any, Optional

import msgspec
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.community.models import Community, GroupRole, JoinRequest, SocialCommunity
from apps.core.auth import authenticate_request

communities_router = Router(prefix="/api/v1/communities", tags=["Communities"])
social_communities_router = Router(prefix="/api/v1/social-communities", tags=["Social Communities"])
group_roles_router = Router(prefix="/api/v1/group-roles", tags=["Group Roles"])
join_requests_router = Router(prefix="/api/v1/join-requests", tags=["Join Requests"])


class CreateCommunityRequest(msgspec.Struct):
    name: str
    description: Optional[str] = None
    require_approval: bool = False


class CreateSocialCommunityRequest(msgspec.Struct):
    name: str
    description: Optional[str] = None
    is_public: bool = True


class SetRoleRequest(msgspec.Struct):
    group_id: str
    user_id: str
    role: str = "member"


class CreateJoinRequest(msgspec.Struct):
    target_type: str
    target_id: str


@communities_router.get("")
async def list_communities(request: Request, page: int = 1, per_page: int = 30) -> list[dict[str, Any]]:
    await authenticate_request(request)
    offset = (max(1, page) - 1) * max(1, min(per_page, 100))
    return [
        {
            "id": str(c.id),
            "name": c.name,
            "description": c.description,
            "avatar_url": c.avatar_url,
            "invite_code": c.invite_code,
            "owner_id": str(c.owner_id),
            "require_approval": c.require_approval,
        }
        async for c in Community.objects.order_by("-created_at")[offset : offset + per_page]
    ]


@communities_router.post("")
async def create_community(request: Request, body: CreateCommunityRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    c = await Community.objects.acreate(
        name=body.name.strip(),
        description=body.description,
        owner=auth.user,
        require_approval=body.require_approval,
    )
    return {"id": str(c.id), "name": c.name, "invite_code": c.invite_code}


@social_communities_router.get("/my")
@social_communities_router.post("/my")
async def my_social_communities(request: Request) -> dict[str, Any]:
    auth = await authenticate_request(request)
    items = [
        {
            "id": str(c.id),
            "name": c.name,
            "description": c.description,
            "avatar_url": c.avatar_url,
            "cover_url": c.cover_url,
            "invite_code": c.invite_code,
            "is_public": c.is_public,
            "owner_id": str(c.owner_id),
        }
        async for c in SocialCommunity.objects.filter(owner=auth.user).order_by("-created_at")
    ]
    return {"communities": items}


@social_communities_router.get("")
async def list_social_communities(page: int = 1, per_page: int = 30) -> list[dict[str, Any]]:
    offset = (max(1, page) - 1) * max(1, min(per_page, 100))
    return [
        {
            "id": str(c.id),
            "name": c.name,
            "description": c.description,
            "avatar_url": c.avatar_url,
            "cover_url": c.cover_url,
            "is_public": c.is_public,
            "owner_id": str(c.owner_id),
        }
        async for c in SocialCommunity.objects.filter(is_public=True).order_by("-created_at")[offset : offset + per_page]
    ]


@social_communities_router.post("")
async def create_social_community(request: Request, body: CreateSocialCommunityRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    c = await SocialCommunity.objects.acreate(
        name=body.name.strip(),
        description=body.description,
        owner=auth.user,
        is_public=body.is_public,
    )
    return {"id": str(c.id), "name": c.name, "invite_code": c.invite_code}


@group_roles_router.post("")
async def set_group_role(request: Request, body: SetRoleRequest) -> dict[str, Any]:
    await authenticate_request(request)
    gr, _ = await GroupRole.objects.aupdate_or_create(
        group_id=body.group_id,
        user_id=body.user_id,
        defaults={"role": body.role},
    )
    return {"group_id": str(gr.group_id), "user_id": str(gr.user_id), "role": gr.role}


@join_requests_router.post("")
async def create_join_request(request: Request, body: CreateJoinRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    if body.target_type not in ("group", "channel", "community"):
        raise HTTPException(status_code=400, detail="Допустимые target_type: group, channel, community")
    jr = await JoinRequest.objects.acreate(
        target_type=body.target_type,
        target_id=body.target_id,
        user=auth.user,
        status="pending",
    )
    return {"id": str(jr.id), "status": jr.status}
