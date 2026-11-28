import uuid
from datetime import datetime, timedelta

from sqlalchemy import Column, DateTime, ForeignKey, Text
from app.core.database import Base
from app.utils.user_agent import parse_user_agent


class UserSession(Base):
    """Одна запись = одно устройство/вход. Количество сессий на аккаунт не ограничено."""

    __tablename__ = "user_sessions"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(Text, ForeignKey("users.id"), nullable=False, index=True)
    device_type = Column(Text, nullable=False, default="web")
    device_name = Column(Text, nullable=True)
    user_agent = Column(Text, nullable=True)
    ip_address = Column(Text, nullable=True)
    access_token_lookup = Column(Text, unique=True, nullable=False, index=True)
    access_token_hash = Column(Text, nullable=False)
    # SHA-256 полного токена: ключ Redis `session:{sha256}` и быстрый поиск в БД без Argon2id.
    access_token_sha256 = Column(Text, unique=True, nullable=True, index=True)
    refresh_token_lookup = Column(Text, unique=True, nullable=False, index=True)
    refresh_token_hash = Column(Text, nullable=False)
    refresh_token_sha256 = Column(Text, unique=True, nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_active = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=True)

    # Скользящий срок жизни: продлевается при каждой активности.
    WEB_SESSION_TTL = timedelta(days=30)
    APP_SESSION_TTL = timedelta(days=180)

    @classmethod
    def ttl_for(cls, device_type: str | None) -> timedelta:
        return cls.WEB_SESSION_TTL if (device_type or "web") == "web" else cls.APP_SESSION_TTL

    def is_expired(self):
        if self.expires_at is None:
            return False
        return datetime.utcnow() > self.expires_at

    def to_dict(self, current_session_id: str | None = None):
        ua = parse_user_agent(self.user_agent)
        return {
            "id": self.id,
            "device_type": self.device_type,
            "device_name": self.device_name or ua["device_name"],
            "browser": ua["browser"],
            "os": ua["os"],
            "user_agent": self.user_agent,
            "ip_address": self.ip_address,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_active": self.last_active.isoformat() if self.last_active else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "is_current": bool(current_session_id and current_session_id == self.id),
        }
