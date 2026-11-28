"""Модели пользователей и сессий Vondic (совместимы с существующей БД PostgreSQL)."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.fields import SafeJSONField


class VondicUser(models.Model):
    """Основная таблица пользователей `users`."""

    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    username = models.TextField(unique=True)
    email = models.TextField(unique=True)
    password_hash = models.TextField()
    avatar_url = models.TextField(null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    is_verified = models.IntegerField(default=0)
    is_blocked = models.IntegerField(default=0)
    is_blocked_system = models.IntegerField(default=0)
    is_blocked_at = models.DateTimeField(null=True, blank=True)
    blocked_by_admin = models.TextField(null=True, blank=True)
    role = models.TextField(default="User")
    status = models.TextField(default="offline")
    last_seen = models.DateTimeField(null=True, blank=True)
    balance = models.FloatField(default=0.0)
    bonus_balance = models.FloatField(default=0.0)
    premium = models.IntegerField(default=0)
    premium_started_at = models.DateTimeField(null=True, blank=True)
    premium_expired_at = models.DateTimeField(null=True, blank=True)
    disk_usage = models.BigIntegerField(default=0)
    storage_bonus = models.BigIntegerField(default=0)
    is_developer = models.IntegerField(default=0)
    api_key_hash = models.TextField(null=True, blank=True)
    api_key_sha256 = models.TextField(null=True, blank=True, unique=True, db_index=True)
    privacy_settings = SafeJSONField(default=dict, blank=True)
    storis = SafeJSONField(default=list, blank=True)
    gifts = SafeJSONField(default=list, blank=True)
    pinned_chats = SafeJSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "users"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Пользователь Vondic"
        verbose_name_plural = "Пользователи Vondic"

    def __str__(self) -> str:
        return f"{self.username} ({self.id})"

    @property
    def is_admin(self) -> bool:
        return (self.role or "").lower() in ("admin", "superadmin", "owner", "support")


class UserSession(models.Model):
    """Сессии устройств `user_sessions`."""

    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="user_id", related_name="sessions")
    device_type = models.TextField(default="web")
    device_name = models.TextField(null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    ip_address = models.TextField(null=True, blank=True)
    access_token_lookup = models.TextField(unique=True, db_index=True)
    access_token_hash = models.TextField()
    access_token_sha256 = models.TextField(unique=True, null=True, blank=True, db_index=True)
    refresh_token_lookup = models.TextField(unique=True, db_index=True)
    refresh_token_hash = models.TextField()
    refresh_token_sha256 = models.TextField(unique=True, null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(default=timezone.now)
    last_active = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "user_sessions"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Сессия устройства"
        verbose_name_plural = "Сессии устройств"

    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        now = timezone.now()
        exp = self.expires_at
        if timezone.is_naive(exp):
            exp = timezone.make_aware(exp, timezone.get_current_timezone())
        return now > exp


class Device(models.Model):
    """Устройства для push-уведомлений (`devices`)."""

    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="user_id", related_name="devices")
    token = models.TextField(unique=True, db_index=True)
    platform = models.TextField(default="android")
    device_type = models.TextField(default="mobile")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "devices"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Устройство (Push)"
        verbose_name_plural = "Устройства (Push)"


class Friendship(models.Model):
    """Заявки в друзья и дружеские связи (`friendships`)."""

    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    requester = models.ForeignKey(
        VondicUser, on_delete=models.CASCADE, db_column="requester_id", related_name="sent_friend_requests"
    )
    addressee = models.ForeignKey(
        VondicUser, on_delete=models.CASCADE, db_column="addressee_id", related_name="received_friend_requests"
    )
    status = models.TextField(default="pending")  # pending | accepted | declined
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "friendships"
        managed = settings.VONDIC_MANAGED_TABLES
        unique_together = (("requester", "addressee"),)
        verbose_name = "Дружба"
        verbose_name_plural = "Друзья"


class Block(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    blocker = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="blocker_id", related_name="blocks_made")
    blocked = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="blocked_id", related_name="blocks_received")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "blocks"
        managed = settings.VONDIC_MANAGED_TABLES
        unique_together = (("blocker", "blocked"),)


class Subscription(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    subscriber = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="subscriber_id", related_name="following")
    target = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="target_id", related_name="followers")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "subscriptions"
        managed = settings.VONDIC_MANAGED_TABLES
        unique_together = (("subscriber", "target"),)


class GiftCatalog(models.Model):
    id = models.TextField(primary_key=True)
    name = models.TextField()
    price = models.IntegerField(default=0)
    icon = models.TextField(null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    image_url = models.TextField(null=True, blank=True)
    total_supply = models.IntegerField(null=True, blank=True)
    minted_count = models.IntegerField(default=0)

    class Meta:
        db_table = "gifts_catalog"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Подарок (каталог)"
        verbose_name_plural = "Каталог подарков"


class AuditLog(models.Model):
    id = models.AutoField(primary_key=True)
    group_id = models.TextField(null=True, blank=True, db_index=True)
    channel_id = models.TextField(null=True, blank=True, db_index=True)
    user_id = models.TextField()
    action = models.TextField()
    target_user_id = models.TextField(null=True, blank=True)
    details = SafeJSONField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "audit_log"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Запись аудита"
        verbose_name_plural = "Журнал аудита"


class Passkey(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="user_id", related_name="passkeys")
    credential_id = models.TextField(unique=True, db_index=True)
    public_key = models.TextField()
    sign_count = models.IntegerField(default=0)
    device_name = models.TextField(null=True, blank=True)
    transports = SafeJSONField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "passkeys"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Passkey"
        verbose_name_plural = "Passkeys"

