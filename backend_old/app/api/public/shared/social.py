"""Публичный API: пользователи, посты, комментарии, сообщения."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.account import subscriptions as v1_subscriptions
from app.api.v1.account import users as v1_users
from app.api.v1.content import comments as v1_comments
from app.api.v1.content import posts as v1_posts
from app.api.v1.messaging import direct_messages as v1_dm
from app.api.v1.messaging import messages as v1_messages
from app.core.database import get_async_session
from app.core.deps import get_current_user, get_optional_current_user
from app.models.user import User

router = APIRouter()


# ── Пользователи ─────────────────────────────────────────────────

@router.get("/users", tags=["Public API — Users"])
async def list_users(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    viewer_id = current_user.id if current_user else None
    res = await db.execute(
        select(User)
        .where(or_(User.is_blocked == 0, User.is_blocked.is_(None)))
        .order_by(User.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    users = [u.to_dict(viewer_id=viewer_id) for u in res.scalars().all()]
    return {"users": users, "page": page, "limit": limit}


@router.get("/users/me", tags=["Public API — Users"])
async def get_me(current_user: User = Depends(get_current_user)):
    return await v1_users.get_me(current_user=current_user)


@router.put("/users/me", tags=["Public API — Users"])
async def update_me(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    return await v1_users.update_me(payload=payload, current_user=current_user, db=db)


@router.get("/users/{user_id}", tags=["Public API — Users"])
async def get_user(
    user_id: str,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_async_session),
):
    user = await db.get(User, user_id)
    if not user or user.is_blocked:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Пользователь не найден")
    return user.to_dict(viewer_id=current_user.id if current_user else None)


@router.post("/users/{user_id}/follow", tags=["Public API — Users"])
async def follow_user(user_id: str, current_user: User = Depends(get_current_user)):
    payload = v1_subscriptions.SubscriptionActionSchema(target_id=user_id)
    return await v1_subscriptions.subscribe(payload=payload, current_user=current_user)


@router.post("/users/{user_id}/unfollow", tags=["Public API — Users"])
async def unfollow_user(user_id: str, current_user: User = Depends(get_current_user)):
    payload = v1_subscriptions.SubscriptionActionSchema(target_id=user_id)
    return await v1_subscriptions.unsubscribe(payload=payload, current_user=current_user)


# ── Посты ────────────────────────────────────────────────────────

@router.get("/posts", tags=["Public API — Posts"])
async def list_posts(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    user_id: Optional[str] = None,
    community_id: Optional[str] = None,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db=Depends(get_async_session),
):
    return await v1_posts.get_posts(
        page=page,
        per_page=limit,
        community_id=community_id,
        social_community_id=None,
        user_id=user_id,
        kind=None,
        filter=None,
        filter_mode=None,
        is_blog=None,
        current_user=current_user,
        db=db,
    )


@router.post("/posts", status_code=status.HTTP_201_CREATED, tags=["Public API — Posts"])
async def create_post(
    payload: v1_posts.PostCreateSchema,
    current_user: User = Depends(get_current_user),
    db=Depends(get_async_session),
):
    return await v1_posts.create_post(payload=payload, current_user=current_user, db=db)


@router.get("/posts/{post_id}", tags=["Public API — Posts"])
async def get_post(
    post_id: str,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db=Depends(get_async_session),
):
    return await v1_posts.get_post(post_id=post_id, current_user=current_user, db=db)


@router.put("/posts/{post_id}", tags=["Public API — Posts"])
async def update_post(
    post_id: str,
    payload: v1_posts.PostUpdateSchema,
    current_user: User = Depends(get_current_user),
    db=Depends(get_async_session),
):
    return await v1_posts.update_post(post_id=post_id, payload=payload, current_user=current_user, db=db)


@router.delete("/posts/{post_id}", tags=["Public API — Posts"])
async def delete_post(post_id: str, current_user: User = Depends(get_current_user)):
    return await v1_posts.delete_post(post_id=post_id, current_user=current_user)


@router.post("/posts/{post_id}/like", tags=["Public API — Posts"])
async def like_post(post_id: str, current_user: User = Depends(get_current_user)):
    return await v1_posts.like_post(post_id=post_id, current_user=current_user)


@router.post("/posts/{post_id}/unlike", tags=["Public API — Posts"])
async def unlike_post(post_id: str, current_user: User = Depends(get_current_user)):
    return await v1_posts.unlike_post_body(payload={"post_id": post_id}, current_user=current_user)


# ── Комментарии ──────────────────────────────────────────────────

class CommentCreate(BaseModel):
    post_id: str
    content: str
    parent_id: Optional[str] = None


class CommentEdit(BaseModel):
    content: str


@router.get("/comments/post/{post_id}", tags=["Public API — Comments"])
async def list_comments(
    post_id: str,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db=Depends(get_async_session),
):
    return await v1_posts.get_comments(
        post_id=post_id, page=page, per_page=limit, current_user=current_user, db=db
    )


@router.post("/comments", status_code=status.HTTP_201_CREATED, tags=["Public API — Comments"])
async def create_comment(
    payload: CommentCreate,
    current_user: User = Depends(get_current_user),
    db=Depends(get_async_session),
):
    return await v1_posts.create_comment(
        post_id=payload.post_id,
        payload=v1_posts.CommentCreateSchema(content=payload.content, parent_id=payload.parent_id),
        current_user=current_user,
        db=db,
    )


@router.put("/comments/{comment_id}", tags=["Public API — Comments"])
async def update_comment(comment_id: str, payload: CommentEdit, current_user: User = Depends(get_current_user)):
    return await v1_comments.update_comment(
        payload=v1_comments.CommentUpdateSchema(comment_id=comment_id, content=payload.content),
        current_user=current_user,
    )


@router.delete("/comments/{comment_id}", tags=["Public API — Comments"])
async def delete_comment(comment_id: str, current_user: User = Depends(get_current_user)):
    return await v1_comments.delete_comment_by_path(comment_id=comment_id, current_user=current_user)


@router.post("/comments/{comment_id}/like", tags=["Public API — Comments"])
async def like_comment(comment_id: str, current_user: User = Depends(get_current_user)):
    return await v1_comments.like_comment(comment_id=comment_id, payload=None, current_user=current_user)


@router.post("/comments/{comment_id}/unlike", tags=["Public API — Comments"])
async def unlike_comment(comment_id: str, current_user: User = Depends(get_current_user)):
    return await v1_comments.unlike_comment(comment_id=comment_id, payload=None, current_user=current_user)


# ── Личные сообщения ─────────────────────────────────────────────

@router.get("/messages/threads", tags=["Public API — Messages"])
async def list_threads(
    limit: int = Query(30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
):
    return await v1_dm.get_recent_contacts(limit=limit, current_user=current_user)


@router.get("/messages", tags=["Public API — Messages"])
async def list_messages(
    user_id: Optional[str] = Query(None, description="ID собеседника"),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
):
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Укажите собеседника: ?user_id= или /messages/{user_id}",
        )
    return await v1_dm.get_direct_messages(target_id=user_id, limit=limit, current_user=current_user)


@router.get("/messages/{user_id}", tags=["Public API — Messages"])
async def list_messages_with(
    user_id: str,
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
):
    return await v1_dm.get_direct_messages(target_id=user_id, limit=limit, current_user=current_user)


@router.post("/messages", status_code=status.HTTP_201_CREATED, tags=["Public API — Messages"])
async def send_message(
    payload: v1_messages.MessageSendSchema,
    current_user: User = Depends(get_current_user),
):
    return await v1_messages.send_message(payload=payload, current_user=current_user)
