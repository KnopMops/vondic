from app.core.crypto import hash_password, verify_password, needs_rehash
from sqlalchemy.exc import IntegrityError
import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime

from app.core.config import Config
from app.core.extensions import cache, db
from app.models.block import Block
from app.models.channel import Channel
from app.models.comment import Comment
from app.models.community import Community
from app.models.community_channel import CommunityChannel
from app.models.friendship import Friendship
from app.models.group import Group
from app.models.like import Like
from app.models.message import Message
from app.models.notification import Notification
from app.models.post import Post
from app.models.post_report import PostReport
from app.models.subscription import Subscription
from app.models.support_chat_message import SupportChatMessage
from app.models.escalation import Escalation
from app.models.user import User
from sqlalchemy import or_
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class UserService:
    @staticmethod
    def get_all_users():
        return User.query.all()

    @staticmethod
    @cache.memoize(timeout=30)
    def get_user_by_id(user_id):
        return User.query.get(user_id)

    @staticmethod
    def get_user_by_email(email):
        from app.utils.email_utils import find_user_by_email

        return find_user_by_email(email)

    @staticmethod
    def search_users(query_str):
        if not query_str:
            return []

        search = f"%{query_str}%"
        return (
            User.query.filter(
                or_(User.username.ilike(search), User.email.ilike(search))
            )
            .all()
        )

    @staticmethod
    def create_user(data):
        try:
            new_user = User(
                username=data.get("username"),
                email=data.get("email"),
                password_hash=data.get("password_hash"),
                role=data.get("role", "User"),
            )
            db.session.add(new_user)
            db.session.commit()
            return new_user
        except IntegrityError:
            db.session.rollback()
            return None

    @staticmethod
    def update_user(user_id, data, current_user):
        user = User.query.get(user_id)
        if not user:
            return None, "Пользователь не найден"

        if user.id != current_user.id and current_user.role != "Admin":
            return None, "Неавторизовано"

        if "username" in data:
            user.username = data["username"]
        if "avatar_url" in data:
            user.avatar_url = data["avatar_url"]
        if "description" in data:
            user.description = data.get("description")
        if "profile_bg_theme" in data:
            user.profile_bg_theme = data.get("profile_bg_theme")
            if user.profile_bg_theme:
                user.profile_bg_gradient = None
                user.profile_bg_image = None
        if "profile_bg_gradient" in data and current_user.premium:
            user.profile_bg_gradient = data.get("profile_bg_gradient")
            if user.profile_bg_gradient:
                user.profile_bg_theme = None
                user.profile_bg_image = None
        if "profile_bg_image" in data and current_user.premium:
            user.profile_bg_image = data.get("profile_bg_image")
            if user.profile_bg_image:
                user.profile_bg_theme = None
                user.profile_bg_gradient = None

        if "status" in data:
            raw_status = str(data.get("status") or "").strip().lower()
            status_map = {
                "online": "Online",
                "offline": "Offline",
                "в сети": "Online",
                "не в сети": "Offline",
            }
            if raw_status in status_map:
                user.status = status_map[raw_status]
            else:
                return None, "Неверный статус"

        if "privacy_settings" in data:
            user.privacy_settings = data["privacy_settings"]

        if current_user.role == "Admin":
            if "role" in data:
                user.role = data["role"]
            if "premium" in data:
                user.premium = int(data["premium"])

        try:
            db.session.commit()
            return user, None
        except IntegrityError:
            db.session.rollback()
            return None, "Username already taken"
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def set_developer(user_id, enabled: bool):
        user = User.query.get(user_id)
        if not user:
            return None, "User not found"
        user.is_developer = 1 if enabled else 0
        if not enabled:
            user.api_key_hash = None
            user.api_key = None
        try:
            db.session.commit()
            return user, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def generate_api_key(user_id, rotate: bool = False):
        user = User.query.get(user_id)
        if not user:
            return None, "User not found"
        if user.api_key and not rotate:
            return user.api_key, None
        token = secrets.token_urlsafe(32)
        if user.api_key_sha256:
            cache.delete(f"apikey:{user.api_key_sha256}")
        user.api_key_hash = hash_password(token)
        user.api_key = token
        user.api_key_sha256 = hashlib.sha256(token.encode("utf-8")).hexdigest()
        user.is_developer = 1
        try:
            db.session.commit()
            return token, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def get_api_key(user_id):
        user = User.query.get(user_id)
        if not user:
            return None, "User not found"
        return user.api_key, None

    @staticmethod
    def get_user_by_api_key(api_key):
        """Владелец API-ключа: Redis → индекс по SHA-256 → (однократно) старые ключи без отпечатка."""
        api_key = (api_key or "").strip()
        if not api_key or len(api_key) > 256:
            return None
        fp = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
        cache_key = f"apikey:{fp}"
        try:
            cached_uid = cache.get(cache_key)
            if cached_uid:
                user = User.query.get(str(cached_uid))
                if user and user.api_key_sha256 == fp:
                    return user
                cache.delete(cache_key)
            user = User.query.filter_by(api_key_sha256=fp).first()
            if not user:
                # Ключи, выпущенные до появления api_key_sha256: точное совпадение + backfill.
                cand = User.query.filter(User.api_key == api_key).first()
                if cand and cand.api_key and hmac.compare_digest(cand.api_key, api_key):
                    cand.api_key_sha256 = fp
                    db.session.commit()
                    user = cand
            if user:
                cache.set(cache_key, str(user.id), timeout=600)
            return user
        except Exception:
            db.session.rollback()
            return None

    @staticmethod
    def set_or_reset_cloud_password(user, new_password):
        if not user or not new_password:
            return "Invalid arguments"
        now = datetime.utcnow()
        month_key = now.year * 100 + now.month
        if not user.cloud_password_hash:
            user.cloud_password_hash = hash_password(new_password)
            if user.cloud_password_reset_month is None:
                user.cloud_password_reset_month = month_key
                user.cloud_password_reset_count = 0
            return None
        if user.cloud_password_reset_month != month_key:
            user.cloud_password_reset_month = month_key
            user.cloud_password_reset_count = 0
        if user.cloud_password_reset_count is None:
            user.cloud_password_reset_count = 0
        if user.cloud_password_reset_count >= 3:
            return "Cloud password reset limit reached"
        user.cloud_password_hash = hash_password(new_password)
        user.cloud_password_reset_count += 1
        return None

    @staticmethod
    def block_user(user_id, admin_user):
        if not admin_user or admin_user.role != "Admin":
            return None, "Неавторизовано"

        user = User.query.get(user_id)
        if not user:
            return None, "Пользователь не найден"

        user.is_blocked = 1
        user.is_blocked_at = datetime.utcnow()
        user.blocked_by_admin = admin_user.username
        try:
            db.session.commit()
            return user, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def unblock_user(user_id, admin_user):
        if not admin_user or admin_user.role != "Admin":
            return None, "Неавторизовано"

        user = User.query.get(user_id)
        if not user:
            return None, "Пользователь не найден"

        user.is_blocked = 0
        user.is_blocked_at = None
        user.blocked_by_admin = None
        try:
            db.session.commit()
            return user, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def block_user_by_user(blocker_id: str, blocked_id: str):
        if blocker_id == blocked_id:
            return None, "Нельзя заблокировать самого себя"
        existing = Block.query.filter_by(
            blocker_id=blocker_id, blocked_id=blocked_id
        ).first()
        if existing:
            return None, "Пользователь уже заблокирован"
        block = Block(blocker_id=blocker_id, blocked_id=blocked_id)
        db.session.add(block)

        Friendship.query.filter(
            or_(
                (Friendship.requester_id == blocker_id) & (
                    Friendship.addressee_id == blocked_id),
                (Friendship.requester_id == blocked_id) & (
                    Friendship.addressee_id == blocker_id),
            )).delete(
            synchronize_session=False)
        try:
            db.session.commit()
            return block, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def unblock_user_by_user(blocker_id: str, blocked_id: str):
        block = Block.query.filter_by(
            blocker_id=blocker_id, blocked_id=blocked_id
        ).first()
        if not block:
            return None, "Пользователь не найден в списке заблокированных"
        db.session.delete(block)
        try:
            db.session.commit()
            return True, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def is_blocked(blocker_id: str, blocked_id: str) -> bool:
        if not blocker_id or not blocked_id:
            return False
        return (
            Block.query.filter_by(
                blocker_id=blocker_id,
                blocked_id=blocked_id).first() is not None)

    @staticmethod
    def get_block_status(viewer_id: str, target_id: str):
        """Returns dict with is_blocked_by_me and has_blocked_me"""
        return {
            "is_blocked_by_me": UserService.is_blocked(viewer_id, target_id),
            "has_blocked_me": UserService.is_blocked(target_id, viewer_id),
        }

    @staticmethod
    def delete_user_account(user_id: str):
        user = User.query.get(user_id)
        if not user:
            return None, "User not found"

        try:

            def delete_local_file(url: str | None):
                if not url or not isinstance(url, str):
                    return
                if url.startswith("http://") or url.startswith("https://"):
                    return
                abs_path = os.path.join(BASE_DIR, url.lstrip("/"))
                if os.path.exists(abs_path):
                    try:
                        os.remove(abs_path)
                    except Exception:
                        pass

            if user.avatar_url:
                delete_local_file(user.avatar_url)
            if user.profile_bg_image:
                delete_local_file(user.profile_bg_image)

            storis = user.storis or []
            if isinstance(storis, list):
                for item in storis:
                    if isinstance(item, dict):
                        delete_local_file(item.get("url"))

            messages_for_cleanup = Message.query.filter(
                or_(Message.sender_id == user_id, Message.target_id == user_id)
            ).all()
            for msg in messages_for_cleanup:
                attachments = msg.attachments or []
                if isinstance(attachments, list):
                    for a in attachments:
                        if isinstance(a, dict):
                            delete_local_file(a.get("url"))

            shared_db_path = os.path.join(Config.BASE_DIR, "database.db")
            report_rows = PostReport.query.filter_by(reporter_id=user_id).all()
            for row in report_rows:
                try:
                    payload = row.attachments if row else None
                    attachments = json.loads(payload) if payload else []
                    if isinstance(attachments, list):
                        for a in attachments:
                            if isinstance(a, dict):
                                delete_local_file(a.get("url"))
                except Exception:
                    continue

            esc_ids = [
                row.id
                for row in Escalation.query.filter_by(user_id=user_id).all()
                if row.id is not None
            ]
            if esc_ids:
                SupportChatMessage.query.filter(
                    SupportChatMessage.escalation_id.in_(esc_ids)
                ).delete(synchronize_session=False)

            Escalation.query.filter_by(
                user_id=user_id).delete(
                synchronize_session=False)
            Notification.query.filter_by(
                user_id=user_id).delete(
                synchronize_session=False)
            PostReport.query.filter_by(
                reporter_id=user_id).delete(
                synchronize_session=False)
            db.session.commit()

            for grp in Group.query.filter(
                Group.participants.any(
                    id=user_id)).all():
                grp.participants = [
                    p for p in grp.participants if str(
                        p.id) != str(user_id)]
            for comm in Community.query.filter(
                    Community.members.any(id=user_id)).all():
                comm.members = [
                    m for m in comm.members if str(
                        m.id) != str(user_id)]
            for ch in Channel.query.filter(
                Channel.participants.any(
                    id=user_id)).all():
                ch.participants = [
                    p for p in ch.participants if str(
                        p.id) != str(user_id)]

            Friendship.query.filter(
                or_(
                    Friendship.requester_id == user_id,
                    Friendship.addressee_id == user_id,
                )
            ).delete(synchronize_session=False)

            Subscription.query.filter(
                or_(
                    Subscription.subscriber_id == user_id,
                    Subscription.target_id == user_id,
                )
            ).delete(synchronize_session=False)

            Like.query.filter(Like.user_id == user_id).delete(
                synchronize_session=False)

            Comment.query.filter(Comment.posted_by == user_id).delete(
                synchronize_session=False
            )

            Message.query.filter(
                or_(Message.sender_id == user_id, Message.target_id == user_id)
            ).delete(synchronize_session=False)

            posts = Post.query.filter(Post.posted_by == user_id).all()
            for post in posts:
                Comment.query.filter(Comment.post_id == post.id).delete(
                    synchronize_session=False
                )
                Like.query.filter(Like.post_id == post.id).delete(
                    synchronize_session=False
                )
                attachments = post.attachments or []
                for a in attachments:
                    try:
                        url = a.get("url")
                        if url and isinstance(url, str):
                            abs_path = os.path.join(
                                BASE_DIR, url.lstrip("/")
                            )
                            if os.path.exists(abs_path):
                                try:
                                    os.remove(abs_path)
                                except Exception:
                                    pass
                    except Exception:
                        continue
                db.session.delete(post)

            groups = Group.query.filter(Group.owner_id == user_id).all()
            for group in groups:
                group_messages = Message.query.filter(
                    Message.group_id == group.id
                ).all()
                for msg in group_messages:
                    attachments = msg.attachments or []
                    if isinstance(attachments, list):
                        for a in attachments:
                            if isinstance(a, dict):
                                delete_local_file(a.get("url"))
                Message.query.filter(Message.group_id == group.id).delete(
                    synchronize_session=False
                )
                group.participants = []
                db.session.delete(group)

            communities = Community.query.filter(
                Community.owner_id == user_id).all()
            for community in communities:
                CommunityChannel.query.filter(
                    CommunityChannel.community_id == community.id
                ).delete(synchronize_session=False)
                community.members = []
                db.session.delete(community)

            channels = Channel.query.filter(Channel.owner_id == user_id).all()
            for channel in channels:
                channel.participants = []
                db.session.delete(channel)

            from app.models.user_session import UserSession
            from app.services.auth.auth_service import AuthService
            for user_session in UserSession.query.filter_by(user_id=user_id).all():
                AuthService._drop_session_cache(user_session)
            UserSession.query.filter_by(user_id=user_id).delete(synchronize_session=False)

            db.session.delete(user)
            db.session.commit()
            return True, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)
