"""Модель файлов пользователей (`user_files`)."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class UserFile(models.Model):
    id = models.TextField(primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = models.TextField(db_index=True)
    name = models.TextField()
    url = models.TextField()
    size = models.BigIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "user_files"
        managed = settings.VONDIC_MANAGED_TABLES
        verbose_name = "Файл пользователя"
        verbose_name_plural = "Файлы пользователей"
