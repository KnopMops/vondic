"""Корневая точка сборки Django Bolt API для Vondic."""
from __future__ import annotations

from django_bolt import BoltAPI, OpenAPIConfig

from apps.accounts.api import auth_router, devices_router, friends_router, users_router
from apps.accounts.extras_api import audit_log_router, gifts_router, subscriptions_router
from apps.bots.api import bot_api_router
from apps.bots.manage_api import bot_games_router, bots_manage_router
from apps.community.api import channels_router, groups_router
from apps.community.extras_api import (
    communities_router,
    group_roles_router,
    join_requests_router,
    social_communities_router,
)
from apps.content.api import comments_router, posts_router, videos_router
from apps.content.extras_api import playlists_router, search_router, stickers_router, storis_router
from apps.core.api import system_router
from apps.media.api import files_router
from apps.messaging.api import messages_router
from apps.messaging.extras_api import chat_folders_router, polls_router, scheduled_router
from apps.messaging.mail_api import mail_router, passkeys_router
from apps.oauth.api import oauth_router
from apps.platform.api import platform_router

api = BoltAPI(
    openapi_config=OpenAPIConfig(
        title="Vondic API (Django Bolt)",
        version="3.0.0",
        description="API платформы Vondic на Django + Django Bolt (Actix-Web / Rust)",
        path="/docs",
    ),
)

for router in (
    system_router,
    platform_router,
    # Accounts
    auth_router,
    passkeys_router,
    users_router,
    devices_router,
    friends_router,
    subscriptions_router,
    gifts_router,
    audit_log_router,
    # Content & Media
    posts_router,
    comments_router,
    videos_router,
    stickers_router,
    playlists_router,
    search_router,
    storis_router,
    files_router,
    # Community & Messaging
    channels_router,
    groups_router,
    group_roles_router,
    communities_router,
    social_communities_router,
    join_requests_router,
    messages_router,
    polls_router,
    chat_folders_router,
    scheduled_router,
    mail_router,
    # OAuth 2.0 / OIDC & Bots
    oauth_router,
    bots_manage_router,
    bot_games_router,
    bot_api_router,
):
    api.include_router(router)

# Django Admin монтируется автоматически самим django-bolt (/admin).
# Дополнительно монтируем HTML-экран согласия OAuth 2.0 (/oauth/authorize).
api.mount_django("/oauth/authorize")
