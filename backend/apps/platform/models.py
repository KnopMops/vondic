"""Модели платформы: настройки приложения и обращения в поддержку."""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.fields import SafeJSONField

APP_DOWNLOADS_KEY = "app_downloads"


class AppSetting(models.Model):
    key = models.TextField(primary_key=True)
    value_json = SafeJSONField(default=dict)

    class Meta:
        db_table = "app_settings"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Настройка приложения"
        verbose_name_plural = "Настройки приложения"

    def __str__(self) -> str:
        return self.key


class Escalation(models.Model):
    id = models.AutoField(primary_key=True)
    user_id = models.TextField()
    question = models.TextField()
    status = models.TextField(default="open")
    created_at = models.DateTimeField(default=timezone.now)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "escalations"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Обращение в поддержку"
        verbose_name_plural = "Обращения в поддержку"
