"""users.api_key_sha256 и bots.bot_token_sha256 — быстрый поиск по API-ключу и токену бота

Revision ID: k1e2y3f4p5r6
Revises: s5e6s7s8i9o0
Create Date: 2026-10-16
"""
from alembic import op

revision = 'k1e2y3f4p5r6'
down_revision = 's5e6s7s8i9o0'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        DO $$
        BEGIN
            IF to_regclass('public.users') IS NOT NULL THEN
                ALTER TABLE users ADD COLUMN IF NOT EXISTS api_key_sha256 TEXT;
                CREATE UNIQUE INDEX IF NOT EXISTS ix_users_api_key_sha256 ON users (api_key_sha256);
            END IF;
            IF to_regclass('public.bots') IS NOT NULL THEN
                ALTER TABLE bots ADD COLUMN IF NOT EXISTS bot_token_sha256 TEXT;
                CREATE UNIQUE INDEX IF NOT EXISTS ix_bots_bot_token_sha256 ON bots (bot_token_sha256);
            END IF;
        END $$;
    """)


def downgrade():
    op.execute("""
        DROP INDEX IF EXISTS ix_bots_bot_token_sha256;
        DROP INDEX IF EXISTS ix_users_api_key_sha256;
        ALTER TABLE IF EXISTS bots DROP COLUMN IF EXISTS bot_token_sha256;
        ALTER TABLE IF EXISTS users DROP COLUMN IF EXISTS api_key_sha256;
    """)
