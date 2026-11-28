"""Идемпотентные DDL при старте приложения (для таблиц, которых нет в Alembic)."""
import logging

from sqlalchemy import text

logger = logging.getLogger(__name__)

STARTUP_DDL = (
    "ALTER TABLE channels ADD COLUMN IF NOT EXISTS require_approval BOOLEAN DEFAULT FALSE",
    "ALTER TABLE communities ADD COLUMN IF NOT EXISTS require_approval BOOLEAN DEFAULT FALSE",
    "ALTER TABLE groups ADD COLUMN IF NOT EXISTS require_approval BOOLEAN DEFAULT FALSE",
    "CREATE TABLE IF NOT EXISTS join_requests ("
    "id TEXT PRIMARY KEY, target_type TEXT NOT NULL, target_id TEXT NOT NULL, user_id TEXT NOT NULL, "
    "status TEXT DEFAULT 'pending', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
    "updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)",
    "CREATE TABLE IF NOT EXISTS corporate_instances ("
    "id TEXT PRIMARY KEY, instance_uuid TEXT UNIQUE NOT NULL, secret_key_hash TEXT NOT NULL, "
    "api_key TEXT UNIQUE NOT NULL, domain TEXT, company_name TEXT, is_active BOOLEAN DEFAULT TRUE, "
    "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
    "metadata_json TEXT)",
    "CREATE INDEX IF NOT EXISTS idx_corporate_instances_uuid ON corporate_instances(instance_uuid)",
    "CREATE INDEX IF NOT EXISTS idx_corporate_instances_api_key ON corporate_instances(api_key)",
)


async def run_startup_ddl() -> None:
    try:
        from app.core.database import engine

        async with engine.begin() as conn:
            for statement in STARTUP_DDL:
                await conn.execute(text(statement))
    except Exception as e:
        logger.warning(f"Startup DB migration warning: {e}")
