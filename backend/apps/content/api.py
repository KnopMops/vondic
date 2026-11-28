"""Django Bolt API для контента: posts, comments, videos."""
from __future__ import annotations

from typing import Any, Optional

import msgspec
from django.utils import timezone
from django_bolt import Request, Router
from django_bolt.exceptions import HTTPException

from apps.content.models import Comment, Post, Video
from apps.core.auth import authenticate_request

posts_router = Router(prefix="/api/v1/posts", tags=["Posts"])
comments_router = Router(prefix="/api/v1/comments", tags=["Comments"])
videos_router = Router(prefix="/api/v1/videos", tags=["Videos"])


class CreatePostRequest(msgspec.Struct):
    content: Optional[str] = None
    attachments: Optional[Any] = None
    social_community_id: Optional[str] = None
    is_blog: bool = False


class CreateCommentRequest(msgspec.Struct):
    post_id: str
    content: str
    parent_id: Optional[str] = None


def _post_dict(p: Post, viewer_id: Optional[str] = None) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "content": p.content,
        "attachments": p.attachments,
        "likes": p.likes,
        "posted_by": str(p.author_id),
        "social_community_id": p.social_community_id,
        "is_blog": p.is_blog,
        "deleted": p.deleted,
        "is_owner": bool(viewer_id and str(p.author_id) == viewer_id),
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


@posts_router.get("")
async def list_posts(request: Request, page: int = 1, per_page: int = 20) -> list[dict[str, Any]]:
    page = max(1, page)
    per_page = max(1, min(per_page, 100))
    offset = (page - 1) * per_page
    qs = Post.objects.filter(deleted=False).order_by("-created_at")[offset : offset + per_page]
    return [_post_dict(p) async for p in qs]


@posts_router.post("")
async def create_post(request: Request, body: CreatePostRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    if not body.content and not body.attachments:
        raise HTTPException(status_code=400, detail="Пост не может быть пустым")
    post = await Post.objects.acreate(
        author=auth.user,
        content=body.content,
        attachments=body.attachments,
        social_community_id=body.social_community_id,
        is_blog=body.is_blog,
    )
    return _post_dict(post, viewer_id=str(auth.user.id))


@posts_router.get("/{post_id}/comments")
async def get_post_comments(post_id: str, page: int = 1, per_page: int = 50) -> dict[str, Any]:
    offset = (max(1, page) - 1) * max(1, min(per_page, 100))
    qs = Comment.objects.select_related("author").filter(post_id=post_id, deleted=False).order_by("created_at")[
        offset : offset + per_page
    ]
    items = [
        {
            "id": str(c.id),
            "content": c.content,
            "posted_by": str(c.author_id),
            "author_username": c.author.username if c.author else None,
            "author_avatar": c.author.avatar_url if c.author else None,
            "post_id": str(c.post_id),
            "parent_id": str(c.parent_id) if c.parent_id else None,
            "likes": c.likes,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        async for c in qs
    ]
    return {"comments": items, "total": len(items)}


class PostCommentBody(msgspec.Struct):
    content: str
    parent_id: Optional[str] = None


@posts_router.post("/{post_id}/comments")
async def create_post_comment(request: Request, post_id: str, body: PostCommentBody) -> dict[str, Any]:
    auth = await authenticate_request(request)
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="Комментарий не может быть пустым")
    if not await Post.objects.filter(id=post_id, deleted=False).aexists():
        raise HTTPException(status_code=404, detail="Пост не найден")
    c = await Comment.objects.acreate(
        author=auth.user,
        post_id=post_id,
        parent_id=body.parent_id,
        content=body.content.strip(),
    )
    return {
        "comment": {
            "id": str(c.id),
            "content": c.content,
            "posted_by": str(c.author_id),
            "author_username": auth.user.username,
            "author_avatar": auth.user.avatar_url,
            "post_id": str(c.post_id),
            "parent_id": str(c.parent_id) if c.parent_id else None,
            "likes": c.likes,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
    }


@posts_router.post("/{post_id}/like")
async def like_post(request: Request, post_id: str) -> dict[str, Any]:
    await authenticate_request(request)
    post = await Post.objects.filter(id=post_id, deleted=False).afirst()
    if not post:
        raise HTTPException(status_code=404, detail="Пост не найден")
    post.likes = (post.likes or 0) + 1
    await post.asave(update_fields=["likes"])
    return {"id": str(post.id), "likes": post.likes, "liked": True}


@posts_router.delete("/{post_id}")
async def delete_post(request: Request, post_id: str) -> dict[str, bool]:
    auth = await authenticate_request(request)
    post = await Post.objects.filter(id=post_id, deleted=False).afirst()
    if not post:
        raise HTTPException(status_code=404, detail="Пост не найден")
    if str(post.author_id) != str(auth.user.id) and not auth.user.is_admin:
        raise HTTPException(status_code=403, detail="Нет прав на удаление поста")
    post.deleted = True
    post.deleted_at = timezone.now()
    post.deleted_by = str(auth.user.id)
    await post.asave(update_fields=["deleted", "deleted_at", "deleted_by"])
    return {"deleted": True}


@comments_router.get("/{post_id}")
async def list_comments(post_id: str, page: int = 1, per_page: int = 50) -> list[dict[str, Any]]:
    offset = (max(1, page) - 1) * max(1, min(per_page, 100))
    qs = Comment.objects.filter(post_id=post_id, deleted=False).order_by("created_at")[offset : offset + per_page]
    return [
        {
            "id": str(c.id),
            "content": c.content,
            "posted_by": str(c.author_id),
            "post_id": str(c.post_id),
            "parent_id": str(c.parent_id) if c.parent_id else None,
            "likes": c.likes,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        async for c in qs
    ]


@comments_router.post("")
async def create_comment(request: Request, body: CreateCommentRequest) -> dict[str, Any]:
    auth = await authenticate_request(request)
    if not body.content.strip():
        raise HTTPException(status_code=400, detail="Комментарий не может быть пустым")
    if not await Post.objects.filter(id=body.post_id, deleted=False).aexists():
        raise HTTPException(status_code=404, detail="Пост не найден")
    c = await Comment.objects.acreate(
        author=auth.user,
        post_id=body.post_id,
        parent_id=body.parent_id,
        content=body.content.strip(),
    )
    return {
        "id": str(c.id),
        "content": c.content,
        "posted_by": str(c.author_id),
        "post_id": str(c.post_id),
        "parent_id": str(c.parent_id) if c.parent_id else None,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


@videos_router.get("")
async def list_videos(page: int = 1, per_page: int = 20) -> list[dict[str, Any]]:
    offset = (max(1, page) - 1) * max(1, min(per_page, 100))
    qs = Video.objects.filter(is_deleted=False, is_published=True).order_by("-created_at")[offset : offset + per_page]
    return [
        {
            "id": str(v.id),
            "author_id": str(v.author_id),
            "title": v.title,
            "description": v.description,
            "url": v.url,
            "poster": v.poster,
            "duration": v.duration,
            "views": v.views,
            "likes": v.likes,
            "created_at": v.created_at.isoformat() if v.created_at else None,
        }
        async for v in qs
    ]
