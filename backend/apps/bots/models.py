"""Модели ботов Vondic + персистентные вебхуки и начатые диалоги."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.fields import SafeJSONField


class Bot(models.Model):
    """Основная таблица ботов `bots`."""

    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    name = models.TextField(unique=True)
    description = models.TextField(null=True, blank=True)
    avatar_url = models.TextField(null=True, blank=True)
    is_active = models.IntegerField(default=1)
    is_verified = models.IntegerField(default=0)
    bot_token_hash = models.TextField(null=True, blank=True)
    bot_token_sha256 = models.TextField(null=True, blank=True, unique=True, db_index=True)
    owner_id = models.TextField(null=True, blank=True, db_index=True)
    required_scopes = models.TextField(default="username,send_messages")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "bots"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Бот"
        verbose_name_plural = "Боты"

    def __str__(self) -> str:
        return f"@{self.name} ({self.id})"

    def get_scopes(self) -> list[str]:
        raw = self.required_scopes or "username,send_messages"
        return [s.strip() for s in raw.split(",") if s.strip()]


class BotWebhook(models.Model):
    """Персистентная конфигурация вебхука бота (не пропадает при рестарте Redis)."""

    bot = models.OneToOneField(Bot, on_delete=models.CASCADE, primary_key=True, related_name="webhook")
    url = models.TextField()
    secret_token = models.TextField(blank=True, default="")
    max_connections = models.IntegerField(default=40)
    allowed_updates = SafeJSONField(default=list, blank=True)
    last_error_date = models.IntegerField(null=True, blank=True)
    last_error_message = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "bot_webhooks"
        managed = settings.VONDIC_MANAGED_TABLES


class BotChat(models.Model):
    """Персистентная связь: пользователь начал диалог с ботом."""

    id = models.BigAutoField(primary_key=True)
    bot = models.ForeignKey(Bot, on_delete=models.CASCADE, related_name="started_chats")
    chat_id = models.TextField(db_index=True)
    started_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "bot_chats"
        managed = settings.VONDIC_MANAGED_TABLES
        unique_together = (("bot", "chat_id"),)


class BotGame(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    bot = models.ForeignKey(Bot, on_delete=models.CASCADE, db_column="bot_id", related_name="games")
    created_by = models.TextField(db_index=True)
    title = models.TextField()
    description = models.TextField(null=True, blank=True)
    entry_path = models.TextField(default="index.html")
    storage_dir = models.TextField()
    scan_status = models.TextField(default="pending", db_index=True)
    scan_error = models.TextField(null=True, blank=True)
    scan_result = models.TextField(null=True, blank=True)
    is_published = models.IntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "bot_games"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Игра бота"
        verbose_name_plural = "Игры ботов"
