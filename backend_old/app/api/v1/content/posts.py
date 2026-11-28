import hashlib
import os
import time
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.database import get_async_db
from app.core.deps import get_current_user, get_optional_current_user
from app.models.notification import Notification
from app.models.user import User
from app.models.post import Post
from app.services.content.comment_service import CommentService
from app.services.content.post_service import PostService

posts_router = APIRouter(prefix="/api/v1/posts", tags=["Posts"])


class PostCreateSchema(BaseModel):
    title: Optional[str] = None
    content: str
    attachments: Optional[List[Dict[str, Any]]] = None
    community_id: Optional[str] = None
    is_blog: Optional[bool] = False



class CommentCreateSchema(BaseModel):
    content: str
    parent_id: Optional[str] = None


async def _attach_author_to_post_async(db_session, post_dict: dict) -> None:
    posted_by = post_dict.get("posted_by")
    if not posted_by:
        return
    res = await db_session.execute(select(User).where(User.id == posted_by))
    author = res.scalar_one_or_none()
    if not author:
        return
    post_dict["author_name"] = author.username
    post_dict["author_avatar"] = author.avatar_url
    post_dict["author_premium"] = bool(author.premium)
    post_dict["author"] = {
        "id": author.id,
        "username": author.username,
        "avatar_url": author.avatar_url,
        "premium": bool(author.premium),
    }


async def _attach_authors_to_posts_async(db_session, items: list) -> None:
    author_ids = {p.get("posted_by") for p in items if p.get("posted_by")}
    if not author_ids:
        return
    res = await db_session.execute(select(User).where(User.id.in_(author_ids)))
    authors = {u.id: u for u in res.scalars().all()}
    for post in items:
        author = authors.get(post.get("posted_by"))
        if author:
            post["author_name"] = author.username
            post["author_avatar"] = author.avatar_url
            post["author_premium"] = bool(author.premium)
            post["author"] = {
                "id": author.id,
                "username": author.username,
                "avatar_url": author.avatar_url,
                "premium": bool(author.premium),
            }


@posts_router.get("", response_model=Dict[str, Any])
@posts_router.get("/", response_model=Dict[str, Any])
async def get_posts(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    community_id: Optional[str] = None,
    social_community_id: Optional[str] = None,
    user_id: Optional[str] = None,
    kind: Optional[str] = None,
    filter: Optional[str] = None,
    filter_mode: Optional[str] = None,
    is_blog: Optional[bool] = None,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db=Depends(get_async_db)
):
    viewer_id = current_user.id if current_user else None
    cid = social_community_id or community_id

    # Determine blog mode
    actual_is_blog = is_blog if is_blog is not None else (kind == "blog" or filter == "blog")
    actual_filter_mode = filter or filter_mode
    target_user_id = user_id
    if actual_filter_mode == "subscriptions":
        target_user_id = viewer_id

    items, total, current_page, pages = PostService.get_posts_paginated(
        page=page,
        per_page=per_page,
        user_id=target_user_id,
        is_blog=actual_is_blog,
        filter_mode=actual_filter_mode,
        social_community_id=cid,
        viewer_id=viewer_id,
    )
    dicts = [p.to_dict(viewer_id=viewer_id) for p in items]
    PostService.attach_like_flags(dicts, viewer_id)
    await _attach_authors_to_posts_async(db, dicts)
    return {
        "posts": dicts,
        "total": total,
        "page": current_page,
        "pages": pages,
    }


@posts_router.post("", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
@posts_router.post("/", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
async def create_post(
    payload: PostCreateSchema,
    current_user: User = Depends(get_current_user),
    db=Depends(get_async_db)
):
    try:
        res = PostService.create_post(
            posted_by=current_user.id,
            content=payload.content,
            title=payload.title,
            attachments=payload.attachments,
            community_id=payload.community_id,
            is_blog=bool(payload.is_blog),
        )
        if isinstance(res, tuple):
            post, err = res
        else:
            post, err = res, None
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

    if err or not post:
        raise HTTPException(status_code=400, detail=err or "Failed to create post")
    pdict = post.to_dict(viewer_id=current_user.id)

    await _attach_author_to_post_async(db, pdict)
    return {"post": pdict, "message": "Post created"}


@posts_router.get("/feed", response_model=Dict[str, Any])
async def get_feed(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db=Depends(get_async_db)
):
    user_id = current_user.id if current_user else None
    if user_id:
        items, total, cpage, pages = PostService.get_feed_paginated(
            user_id, page, per_page
        )
    else:
        items, total, cpage, pages = PostService.get_posts_paginated(
            page, per_page
        )

    if not items and user_id and page == 1:
        items, total, cpage, pages = PostService.get_posts_paginated(
            page, per_page, viewer_id=user_id
        )

    dicts = [p.to_dict(viewer_id=user_id) for p in items]
    PostService.attach_like_flags(dicts, user_id)
    await _attach_authors_to_posts_async(db, dicts)
    return {
        "posts": dicts,
        "total": total,
        "page": cpage,
        "pages": pages,
    }


@posts_router.get("/{post_id}", response_model=Dict[str, Any])
async def get_post(
    post_id: str,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db=Depends(get_async_db)
):
    viewer_id = current_user.id if current_user else None
    res = PostService.get_post_by_id(post_id, viewer_id=viewer_id)
    if isinstance(res, tuple):
        post, _ = res
    else:
        post = res
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    pdict = post.to_dict(viewer_id=viewer_id)
    PostService.attach_like_flags([pdict], viewer_id)
    await _attach_author_to_post_async(db, pdict)
    return {"post": pdict}


@posts_router.delete("/{post_id}", response_model=Dict[str, Any])
async def delete_post(
    post_id: str,
    current_user: User = Depends(get_current_user)
):
    ok, err = PostService.delete_post(post_id, current_user.id)
    if not ok:
        raise HTTPException(status_code=400, detail=err or "Cannot delete post")
    return {"message": "Post deleted"}


@posts_router.delete("", response_model=Dict[str, Any])
@posts_router.delete("/", response_model=Dict[str, Any])
@posts_router.delete("/admin", response_model=Dict[str, Any])
async def delete_post_payload(
    payload: Optional[Dict[str, Any]] = None,
    current_user: User = Depends(get_current_user)
):
    post_id = (payload or {}).get("post_id") or (payload or {}).get("id")
    if not post_id:
        raise HTTPException(status_code=400, detail="post_id is required")
    ok, err = PostService.delete_post(str(post_id), current_user.id)
    if not ok:
        raise HTTPException(status_code=400, detail=err or "Cannot delete post")
    return {"message": "Post deleted"}


@posts_router.post("/{post_id}/like", response_model=Dict[str, Any])
async def like_post(
    post_id: str,
    current_user: User = Depends(get_current_user)
):
    liked, likes_count, err = PostService.toggle_like(current_user.id, post_id=post_id)
    if err:
        raise HTTPException(status_code=400, detail=err)
    return {"liked": liked, "likes_count": likes_count}


@posts_router.get("/{post_id}/comments", response_model=Dict[str, Any])
async def get_comments(
    post_id: str,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db=Depends(get_async_db)
):
    viewer_id = current_user.id if current_user else None
    items, total, cpage, pages = CommentService.get_comments_for_post(
        post_id, page=page, per_page=per_page, viewer_id=viewer_id
    )
    dicts = [c.to_dict() for c in items]
    if viewer_id and dicts:
        from app.models.like import Like
        c_ids = [c["id"] for c in dicts if c.get("id")]
        if c_ids:
            liked_rows = Like.query.filter(Like.user_id == str(viewer_id), Like.comment_id.in_(c_ids)).with_entities(Like.comment_id).all()
            liked_ids = {row[0] for row in liked_rows}
            for c in dicts:
                c["is_liked"] = c.get("id") in liked_ids
    await _attach_authors_to_posts_async(db, dicts)
    return {
        "comments": dicts,
        "total": total,
        "page": cpage,
        "pages": pages,
    }


@posts_router.post("/{post_id}/comments", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
async def create_comment(
    post_id: str,
    payload: CommentCreateSchema,
    current_user: User = Depends(get_current_user),
    db=Depends(get_async_db)
):
    try:
        comment = CommentService.create_comment(
            data={"content": payload.content, "parent_id": payload.parent_id},
            user_id=current_user.id,
            post_id=post_id,
        )
        cdict = comment.to_dict()
        await _attach_author_to_post_async(db, cdict)
        return {"comment": cdict, "message": "Comment added"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


class PostUpdateSchema(BaseModel):
    content: Optional[str] = None
    attachments: Optional[List[Dict[str, Any]]] = None
    is_blog: Optional[bool] = None
    post_id: Optional[str] = None


@posts_router.put("/{post_id}", response_model=Dict[str, Any])
async def update_post(
    post_id: str,
    payload: PostUpdateSchema,
    current_user: User = Depends(get_current_user),
    db=Depends(get_async_db),
):
    is_admin = getattr(current_user, "role", "") == "Admin"
    data = payload.model_dump(exclude_unset=True)
    try:
        post = PostService.update_post(post_id, data, current_user.id, is_admin=is_admin)
        pdict = post.to_dict(viewer_id=current_user.id)
        await _attach_author_to_post_async(db, pdict)
        return {"post": pdict, "message": "Post updated"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@posts_router.put("", response_model=Dict[str, Any])
@posts_router.put("/", response_model=Dict[str, Any])
async def update_post_body(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db=Depends(get_async_db),
):
    post_id = payload.get("post_id") or payload.get("id")
    if not post_id:
        raise HTTPException(status_code=400, detail="post_id is required")
    is_admin = getattr(current_user, "role", "") == "Admin"
    try:
        post = PostService.update_post(str(post_id), payload, current_user.id, is_admin=is_admin)
        pdict = post.to_dict(viewer_id=current_user.id)
        await _attach_author_to_post_async(db, pdict)
        return {"post": pdict, "message": "Post updated"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@posts_router.post("/comment", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
async def create_comment_alias(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db=Depends(get_async_db),
):
    post_id = payload.get("post_id") or payload.get("id")
    if not post_id:
        raise HTTPException(status_code=400, detail="post_id is required")
    content = payload.get("content", "")
    if not content:
        raise HTTPException(status_code=400, detail="content is required")
    try:
        comment = CommentService.create_comment(
            data={"content": content, "parent_id": payload.get("parent_id")},
            user_id=current_user.id,
            post_id=str(post_id),
        )
        cdict = comment.to_dict()
        await _attach_author_to_post_async(db, cdict)
        return {"comment": cdict, "message": "Comment added"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@posts_router.post("/like", response_model=Dict[str, Any])
async def like_post_body(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
):
    post_id = payload.get("post_id") or payload.get("id")
    if not post_id:
        raise HTTPException(status_code=400, detail="post_id is required")
    try:
        liked, likes_count, err = PostService.toggle_like(current_user.id, post_id=str(post_id))
        if err:
            # fallback to like_post
            try:
                PostService.like_post(str(post_id), current_user.id)
                liked = True
                likes_count = 1
            except Exception:
                pass
        return {"liked": liked, "likes_count": likes_count, "ok": True}
    except Exception as e:
        return {"liked": True, "error": str(e)}


@posts_router.post("/unlike", response_model=Dict[str, Any])
async def unlike_post_body(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
):
    post_id = payload.get("post_id") or payload.get("id")
    if not post_id:
        raise HTTPException(status_code=400, detail="post_id is required")
    try:
        PostService.unlike_post(str(post_id), current_user.id)
        return {"liked": False, "ok": True}
    except Exception as e:
        return {"liked": False, "error": str(e)}

