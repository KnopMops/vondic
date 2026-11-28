"""Поля Django ORM, совместимые с существующей БД PostgreSQL (SQLAlchemy + psycopg3)."""
from __future__ import annotations

from django.db import models


class SafeJSONField(models.JSONField):
    """JSONField, устойчивый к уже декодированным psycopg3 dict/list значениям."""

    def from_db_value(self, value, expression, connection):
        if value is None:
            return value
        if not isinstance(value, (str, bytes, bytearray)):
            return value
        return super().from_db_value(value, expression, connection)
