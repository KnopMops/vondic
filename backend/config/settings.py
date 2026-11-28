"""Настройки Django + Django Bolt для платформы Vondic.

Поддерживает работу с PostgreSQL через PgBouncer (transaction mode),
Redis (django-redis), S3/MinIO, RabbitMQ и локальный SQLite-режим для тестов.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env.backend")

SECRET_KEY = os.environ.get("SECRET_KEY", "you-will-never-guess")
DEBUG = os.environ.get("DJANGO_DEBUG", "0").lower() in ("1", "true", "yes")
ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get(
        "DJANGO_ALLOWED_HOSTS",
        "localhost,127.0.0.1,backend,vondic.ru,api.vondic.ru,in.api.vondic.ru,*",
    ).split(",")
    if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_bolt",
    # Доменные приложения Vondic
    "apps.core",
    "apps.accounts",
    "apps.messaging",
    "apps.community",
    "apps.content",
    "apps.media",
    "apps.bots",
    "apps.platform",
    "apps.oauth",
    "apps.public_api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

ASGI_APPLICATION = "config.asgi.application"

# ── База данных (PostgreSQL + PgBouncer transaction mode) ─────────

def _build_databases() -> dict:
    if os.environ.get("DJANGO_USE_SQLITE", "0").lower() in ("1", "true", "yes"):
        return {
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": BASE_DIR / "db.sqlite3",
            }
        }

    raw_url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    if raw_url:
        # Убираем SQLAlchemy-драйвер из схемы (postgresql+asyncpg:// -> postgresql://)
        clean_url = raw_url.replace("+asyncpg", "").replace("+psycopg2", "").replace("+psycopg", "")
        parsed = urlparse(clean_url)
        return {
            "default": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": parsed.path.lstrip("/") or "vondic",
                "USER": parsed.username or "postgres",
                "PASSWORD": parsed.password or "",
                "HOST": parsed.hostname or "pgbouncer",
                "PORT": str(parsed.port or 6432),
                # Обязательно для PgBouncer в режиме transaction!
                "CONN_MAX_AGE": 0,
                "DISABLE_SERVER_SIDE_CURSORS": True,
            }
        }

    return {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("POSTGRES_DB", "vondic"),
            "USER": os.environ.get("POSTGRES_USER", "postgres"),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
            "HOST": os.environ.get("POSTGRES_HOST", "pgbouncer"),
            "PORT": os.environ.get("POSTGRES_PORT", "6432"),
            "CONN_MAX_AGE": 0,
            "DISABLE_SERVER_SIDE_CURSORS": True,
        }
    }


DATABASES = _build_databases()

# ── Redis / Cache ─────────────────────────────────────────────────

def _build_redis_url() -> str:
    explicit = os.environ.get("REDIS_URL")
    if explicit:
        return explicit
    host = os.environ.get("REDIS_HOST", "redis")
    port = os.environ.get("REDIS_PORT", "6379")
    db = os.environ.get("REDIS_DB", "0")
    password = os.environ.get("REDIS_PASSWORD")
    if password:
        return f"redis://:{quote_plus(password)}@{host}:{port}/{db}"
    return f"redis://{host}:{port}/{db}"


REDIS_URL = _build_redis_url()

if os.environ.get("DJANGO_USE_LOCMEM_CACHE", "0").lower() in ("1", "true", "yes"):
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
                "IGNORE_EXCEPTIONS": True,
            },
            # Без префикса, чтобы ключи `session:{sha256}` совпадали с webrtc и ботами
            "KEY_PREFIX": "",
        }
    }

# ── Интернационализация и статика ─────────────────────────────────

LANGUAGE_CODE = "ru-ru"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"] if (BASE_DIR / "static").exists() else []
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── Настройки Vondic & Безопасность ───────────────────────────────

FRONTEND_URL = os.environ.get("FRONTEND_URL", "https://vondic.ru")
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "https://api.vondic.ru")
VONDIC_PROXY_SECRET = os.environ.get("VONDIC_PROXY_SECRET", "")
SESSION_TTL_SECONDS = int(os.environ.get("SESSION_TTL_SECONDS", "2592000"))
WEBRTC_INTERNAL_URL = os.environ.get("WEBRTC_INTERNAL_URL", "http://webrtc:5000")
RABBITMQ_URL = os.environ.get("RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/%2F")

# S3 / MinIO
S3_ENDPOINT = os.environ.get("S3_ENDPOINT", "http://minio:9000")
S3_ACCESS_KEY = os.environ.get("S3_ACCESS_KEY", "vondic")
S3_SECRET_KEY = os.environ.get("S3_SECRET_KEY", "")
S3_REGION = os.environ.get("S3_REGION", "us-east-1")
S3_BUCKET = os.environ.get("S3_BUCKET", "uploads")
S3_PUBLIC_URL = os.environ.get("S3_PUBLIC_URL", "https://s3.vondic.ru")

# Доверенные источники (CORS & CSRF)
_BASE_TRUSTED_ORIGINS = [
    "https://vondic.ru",
    "https://www.vondic.ru",
    "https://api.vondic.ru",
    "https://webrtc.vondic.ru",
    "https://in.api.vondic.ru",
    "https://in.webrtc.vondic.ru",
    "https://vondic.knopusmedia.ru",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5000",
    "http://localhost:1420",
    "http://127.0.0.1:1420",
    "tauri://localhost",
]
if FRONTEND_URL and FRONTEND_URL not in _BASE_TRUSTED_ORIGINS:
    _BASE_TRUSTED_ORIGINS.append(FRONTEND_URL)

TRUSTED_ORIGINS = tuple(_BASE_TRUSTED_ORIGINS)
CSRF_TRUSTED_ORIGINS = list(_BASE_TRUSTED_ORIGINS)

# Django Bolt CORS (выполняется в Rust-слое)
CORS_ALLOWED_ORIGINS = list(_BASE_TRUSTED_ORIGINS)
CORS_ALLOW_CREDENTIALS = True

# Флаг управляемости существующих таблиц (False на время параллельной работы со старой БД)
VONDIC_MANAGED_TABLES = os.environ.get("VONDIC_MANAGED_TABLES", "0").lower() in ("1", "true", "yes")
