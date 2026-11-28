"""user_sessions: sha256-отпечатки токенов и user_agent (безлимитные мульти-девайс сессии)

Revision ID: s5e6s7s8i9o0
Revises: p1a2s3s4k5e6
Create Date: 2026-10-16
"""
from alembic import op

revision = 's5e6s7s8i9o0'
down_revision = 'p1a2s3s4k5e6'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        DO $$
        BEGIN
            IF to_regclass('public.user_sessions') IS NOT NULL THEN
                ALTER TABLE user_sessions ADD COLUMN IF NOT EXISTS user_agent TEXT;
                ALTER TABLE user_sessions ADD COLUMN IF NOT EXISTS access_token_sha256 TEXT;
                ALTER TABLE user_sessions ADD COLUMN IF NOT EXISTS refresh_token_sha256 TEXT;
                CREATE UNIQUE INDEX IF NOT EXISTS ix_user_sessions_access_token_sha256
                    ON user_sessions (access_token_sha256);
                CREATE UNIQUE INDEX IF NOT EXISTS ix_user_sessions_refresh_token_sha256
                    ON user_sessions (refresh_token_sha256);
                CREATE INDEX IF NOT EXISTS ix_user_sessions_user_last_active
                    ON user_sessions (user_id, last_active DESC);
            END IF;
        END $$;
    """)


def downgrade():
    op.execute("""
        DROP INDEX IF EXISTS ix_user_sessions_user_last_active;
        DROP INDEX IF EXISTS ix_user_sessions_refresh_token_sha256;
        DROP INDEX IF EXISTS ix_user_sessions_access_token_sha256;
        ALTER TABLE IF EXISTS user_sessions DROP COLUMN IF EXISTS refresh_token_sha256;
        ALTER TABLE IF EXISTS user_sessions DROP COLUMN IF EXISTS access_token_sha256;
        ALTER TABLE IF EXISTS user_sessions DROP COLUMN IF EXISTS user_agent;
    """)
