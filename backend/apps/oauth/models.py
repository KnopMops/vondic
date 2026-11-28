"""Модели OAuth 2.0 / OpenID Connect для Vondic."""
from __future__ import annotations

import json
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from werkzeug.security import check_password_hash, generate_password_hash

from apps.accounts.models import VondicUser


class OAuthClient(models.Model):
    """Зарегистрированное OAuth 2.0 приложение (`oauth_clients`)."""

    _META_PREFIX = "__VONDIC_OAUTH_META__:"

    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, db_column="user_id", related_name="oauth_clients")
    client_id = models.TextField(unique=True)
    client_secret_hash = models.TextField()
    client_secret_plain = models.TextField(null=True, blank=True)
    name = models.TextField()
    description = models.TextField(null=True, blank=True)
    redirect_uris = models.TextField()
    is_active = models.IntegerField(default=1)
    verified = models.IntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "oauth_clients"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "OAuth-приложение"
        verbose_name_plural = "OAuth-приложения"

    def __str__(self) -> str:
        return f"{self.name} ({self.client_id})"

    def set_client_secret(self, secret: str) -> None:
        self.client_secret_hash = generate_password_hash(secret)

    def check_client_secret(self, secret: str) -> bool:
        return check_password_hash(self.client_secret_hash, secret)

    def allowed_redirect_uris(self) -> list[str]:
        return [u.strip() for u in (self.redirect_uris or "").split(",") if u.strip()]

    def validate_redirect_uri(self, redirect_uri: str) -> bool:
        """Строгая проверка redirect_uri: пустой список запрещён (защита от open redirect)."""
        allowed = self.allowed_redirect_uris()
        if not allowed or not redirect_uri:
            return False
        return redirect_uri in allowed

    def get_public_description(self) -> str:
        raw = self.description or ""
        if raw.startswith(self._META_PREFIX):
            try:
                parsed = json.loads(raw[len(self._META_PREFIX):])
                if isinstance(parsed, dict):
                    return str(parsed.get("text") or "")
            except Exception:
                pass
        return raw


class OAuthGrant(models.Model):
    """Персистентная запись о выданном пользователем доступе стороннему приложению."""

    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    user = models.ForeignKey(VondicUser, on_delete=models.CASCADE, related_name="oauth_grants")
    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE, related_name="grants")
    scopes = models.TextField(default="openid profile")
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    last_used_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "oauth_grants"
        managed = settings.VONDIC_MANAGED_TABLES
        unique_together = (("user", "client"),)
        verbose_name = "Выданный OAuth-доступ"
        verbose_name_plural = "Выданные OAuth-доступы"
