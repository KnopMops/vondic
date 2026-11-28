"""Модели контента Vondic: посты, комментарии, видео (`posts`, `comments`, `videos`)."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.accounts.models import VondicUser
from apps.core.crypto import EncryptedTextField
from apps.core.fields import SafeJSONField


class Post(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    content = EncryptedTextField(null=True, blank=True)
    attachments = SafeJSONField(null=True, blank=True)
    likes = models.IntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.TextField(null=True, blank=True)
    reason_for_deletion = models.TextField(null=True, blank=True)
    deleted = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)
    reports = models.IntegerField(default=0)
    author = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="posted_by", related_name="posts")
    social_community_id = models.TextField(null=True, blank=True)
    is_blog = models.BooleanField(default=False)

    class Meta:
        db_table = "posts"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Пост"
        verbose_name_plural = "Посты"


class Comment(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    content = EncryptedTextField()
    author = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="posted_by", related_name="comments")
    post = models.ForeignKey(Post, on_delete=models.CASCADE, db_column="post_id", related_name="comments")
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, db_column="parent_id")
    deleted = models.BooleanField(default=False)
    deleted_by = models.TextField(null=True, blank=True)
    reason_for_deletion = models.TextField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    likes = models.IntegerField(default=0)

    class Meta:
        db_table = "comments"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Комментарий"
        verbose_name_plural = "Комментарии"


class Video(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    author = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="author_id", related_name="videos")
    title = EncryptedTextField()
    description = EncryptedTextField(null=True, blank=True)
    url = models.TextField()
    poster = models.TextField(null=True, blank=True)
    duration = models.IntegerField(null=True, blank=True)
    tags = models.TextField(null=True, blank=True)
    views = models.IntegerField(default=0)
    likes = models.IntegerField(default=0)
    is_deleted = models.BooleanField(default=False)
    allow_comments = models.BooleanField(default=True)
    is_nsfw = models.BooleanField(default=False)
    has_profanity = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "videos"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Видео"
        verbose_name_plural = "Видео"


class StickerPack(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    name = models.TextField()
    creator = models.ForeignKey(VondicUser, on_delete=models.SET_NULL, null=True, blank=True, db_column="creator_id")
    is_official = models.BooleanField(default=False)
    icon_url = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "sticker_packs"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Стикерпак"
        verbose_name_plural = "Стикерпаки"


class Sticker(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    pack = models.ForeignKey(StickerPack, on_delete=models.CASCADE, db_column="pack_id", related_name="stickers")
    image_url = models.TextField()
    emoji = models.TextField(null=True, blank=True)
    position = models.IntegerField(default=0)

    class Meta:
        db_table = "stickers"
        managed = settings.VONDIC_MANAGED_TABLES


class UserCustomSticker(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="user_id")
    url = models.TextField()
    name = models.TextField(null=True, blank=True)
    type = models.TextField(default="sticker")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "user_custom_stickers"
        managed = settings.VONDIC_MANAGED_TABLES


class Playlist(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    name = EncryptedTextField()
    description = EncryptedTextField(null=True, blank=True)
    cover_image = models.TextField(null=True, blank=True)
    owner = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="owner_id", related_name="playlists")
    is_public = models.BooleanField(default=True)
    is_pinned = models.BooleanField(default=False)
    tracks = SafeJSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "playlists"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Плейлист"
        verbose_name_plural = "Плейлисты"
