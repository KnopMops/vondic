"""Единая точка подключения всех роутеров API.

/api/v1/*        — сервисный API (веб, мобильное и десктоп-приложения); сессия или API-ключ
/api/v2/*        — синоним /api/v1/* (см. app.middleware.aliases)
/api/public/*    — публичный API для разработчиков и ботов (API-ключ / токен бота)
/oauth/*         — OAuth 2.0 для сторонних приложений (+ /api/v1/oauth/*)
"""
from fastapi import APIRouter

# account
from app.api.v1.account.audit_log import audit_log_router
from app.api.v1.account.auth import auth_router
from app.api.v1.account.devices import devices_router
from app.api.v1.account.friends import friends_router
from app.api.v1.account.gifts import gifts_router, users_gift_router
from app.api.v1.account.subscriptions import subscriptions_router
from app.api.v1.account.users import users_router
import app.api.v1.account.users_extension  # noqa: F401  (добавляет маршруты в users_router)

# messaging
from app.api.v1.messaging.call_routing import call_routing_router
from app.api.v1.messaging.chat_folders import chat_folders_router
from app.api.v1.messaging.direct_messages import dm_router
from app.api.v1.messaging.mail import mail_router
from app.api.v1.messaging.messages import messages_router
from app.api.v1.messaging.polls import polls_router
from app.api.v1.messaging.scheduled_messages import scheduled_router

# community
from app.api.v1.community.channels import channels_router
from app.api.v1.community.communities import communities_router
from app.api.v1.community.group_roles import group_roles_router
from app.api.v1.community.groups import groups_router
from app.api.v1.community.join_requests import join_requests_router
from app.api.v1.community.social_communities import social_communities_router

# content & media
from app.api.v1.content.comments import comments_router
from app.api.v1.media.files import files_router
from app.api.v1.content.playlists import playlists_router
from app.api.v1.content.posts import posts_router
from app.api.v1.content.search import search_router
from app.api.v1.content.stickers import stickers_router
from app.api.v1.content.storis import storis_router
from app.api.v1.media.upload import upload_router
from app.api.v1.content.videos import videos_router

# bots & platform
from app.api.v1.bots.ai import ai_router
from app.api.v1.platform.app_downloads import app_downloads_router
from app.api.v1.bots.bot_games import bot_games_router
from app.api.v1.bots.bots import bots_router
from app.api.v1.platform.corporate import corporate_router
from app.api.v1.platform.support import support_router

from app.api.oauth.router import oauth_router
from app.api.public.router import public_router
from app.api.system import system_router

V1_ROUTERS = (
    # account
    auth_router, users_router, devices_router, friends_router, subscriptions_router,
    gifts_router, users_gift_router, audit_log_router,
    # messaging
    messages_router, dm_router, chat_folders_router, scheduled_router, polls_router,
    call_routing_router, mail_router,
    # community
    channels_router, groups_router, group_roles_router, communities_router,
    social_communities_router, join_requests_router,
    # content & media
    posts_router, comments_router, storis_router, videos_router, playlists_router,
    stickers_router, search_router, upload_router, files_router,
    # bots & platform
    bots_router, bot_games_router, ai_router,
    app_downloads_router, corporate_router,
    support_router,
)

api_router = APIRouter()
api_router.include_router(system_router)
for router in V1_ROUTERS:
    api_router.include_router(router)
api_router.include_router(oauth_router)
api_router.include_router(oauth_router, prefix="/api/v1")
api_router.include_router(public_router)
