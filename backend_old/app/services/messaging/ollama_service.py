import logging
import threading
import time
from datetime import datetime

import requests
from app.core.config import Config
from app.core.extensions import db
from app.models.message import Message
from app.models.user import User

AI_USERNAME = "Vondic AI"
AI_EMAIL = "ai@vondic.com"
logger = logging.getLogger(__name__)


class OllamaService:
    @staticmethod
    def get_ai_user():
        user = User.query.filter_by(username=AI_USERNAME).first()
        if not user:
            old_user = User.query.filter_by(username="vondic_ai").first()
            if old_user:
                old_user.username = AI_USERNAME
                db.session.commit()
                return old_user

            user = User(
                username=AI_USERNAME,
                email=AI_EMAIL,
                role="Bot",
                is_verified=1,
                status="online",
                avatar_url="/static/vondic_ai.jpg",
            )
            user.set_password("ai_secret_password_very_long")
            db.session.add(user)
            db.session.commit()
        if user.avatar_url != "/static/vondic_ai.jpg":
            user.avatar_url = "/static/vondic_ai.jpg"
            db.session.commit()
        return user

    @staticmethod
    def ensure_chat_with_ai(user_id):
        pass

    @staticmethod
    def process_message_async(
            message_id,
            is_dm=True,
            content=None,
            sender_id=None):
        # AI assistant features decommissioned
        return
