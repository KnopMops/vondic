"""Модели сообществ: каналы и группы (`channels`, `groups`, участники)."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.accounts.models import VondicUser
from apps.core.crypto import EncryptedTextField


class Channel(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    name = EncryptedTextField()
    description = EncryptedTextField(null=True, blank=True)
    avatar_url = models.TextField(null=True, blank=True)
    invite_code = models.TextField(unique=True, default=lambda: str(uuid.uuid4())[:8])
    owner = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="owner_id", related_name="owned_channels")
    type = models.TextField(default="text")  # text | voice | broadcast
    require_approval = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "channels"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Канал"
        verbose_name_plural = "Каналы"


class Group(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    name = EncryptedTextField()
    description = EncryptedTextField(null=True, blank=True)
    avatar_url = models.TextField(null=True, blank=True)
    invite_code = models.TextField(unique=True, default=lambda: str(uuid.uuid4())[:8])
    owner = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="owner_id", related_name="owned_groups")
    require_approval = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "groups"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Группа"
        verbose_name_plural = "Группы"


class Community(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    name = models.TextField()
    description = models.TextField(null=True, blank=True)
    avatar_url = models.TextField(null=True, blank=True)
    invite_code = models.TextField(unique=True, default=lambda: str(uuid.uuid4())[:8])
    owner = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="owner_id", related_name="owned_communities")
    require_approval = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "communities"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Сообщество (сервер)"
        verbose_name_plural = "Сообщества (серверы)"


class SocialCommunity(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    name = EncryptedTextField()
    description = EncryptedTextField(null=True, blank=True)
    avatar_url = models.TextField(null=True, blank=True)
    cover_url = models.TextField(null=True, blank=True)
    invite_code = models.TextField(unique=True, default=lambda: str(uuid.uuid4())[:8])
    is_public = models.BooleanField(default=True)
    owner = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="owner_id", related_name="owned_social_communities")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "social_communities"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Публичное сообщество"
        verbose_name_plural = "Публичные сообщества"


class GroupRole(models.Model):
    id = models.AutoField(primary_key=True)
    group = models.ForeignKey(Group, on_delete=models.CASCADE, db_column="group_id", related_name="roles")
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="user_id")
    role = models.TextField(default="member")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "group_roles"
        managed = settings.VONDIC_MANAGED_TABLES
        unique_together = (("group", "user"),)


class JoinRequest(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    target_type = models.TextField()  # group | channel | community
    target_id = models.TextField()
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="user_id")
    status = models.TextField(default="pending")  # pending | approved | declined
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "join_requests"
        managed = settings.VONDIC_MANAGED_TABLES
