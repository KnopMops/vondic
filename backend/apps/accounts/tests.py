"""Тесты для криптографии (Argon2id, Fernet) и роутеров accounts."""
from __future__ import annotations

from django.test import SimpleTestCase

from apps.core.crypto import decrypt_field, encrypt_field, hash_password, needs_rehash, verify_password
from config.api import api


class AccountsCryptoAndRoutingTests(SimpleTestCase):
    def test_argon2id_password_roundtrip(self):
        hashed = hash_password("SuperSecret123!")
        self.assertTrue(hashed.startswith("$argon2id$"))
        self.assertFalse(needs_rehash(hashed))
        self.assertTrue(verify_password("SuperSecret123!", hashed))
        self.assertFalse(verify_password("WrongPassword", hashed))

    def test_fernet_field_encryption_roundtrip(self):
        plain = "Привет, Вондик!"
        enc = encrypt_field(plain)
        self.assertNotEqual(enc, plain)
        self.assertTrue(enc.startswith("gAAAAA"))
        self.assertEqual(decrypt_field(enc), plain)
        # Повторное шифрование не должно шифровать дважды
        self.assertEqual(encrypt_field(enc), enc)

    def test_accounts_routes_registered_in_bolt(self):
        paths = {route[1] for route in api._routes}
        for expected in (
            "/health",
            "/api/v1/health",
            "/api/v1/auth/login",
            "/api/v1/auth/register",
            "/api/v1/auth/me",
            "/api/v1/users/me",
            "/api/v1/friends",
            "/api/v1/posts",
            "/api/v1/comments",
            "/api/v1/videos",
            "/api/v1/files",
            "/api/v1/channels",
            "/api/v1/groups",
            "/api/v1/messages",
            "/api/v1/polls",
            "/api/v1/chat-folders",
            "/api/v1/scheduled-messages",
            "/api/v1/stickers/packs",
            "/api/v1/playlists",
            "/api/v1/search",
            "/api/v1/subscriptions/follow",
            "/api/v1/gifts/catalog",
            "/api/v1/audit-log",
            "/api/v1/app-downloads",
            "/api/v1/support/escalations",
            "/api/v1/auth/passkeys",
            "/api/v1/mail/mailbox",
            "/api/v1/communities",
            "/api/v1/social-communities",
            "/api/v1/group-roles",
            "/api/v1/join-requests",
            "/api/v1/bots",
            "/api/v1/bot-games",
            "/.well-known/openid-configuration",
            "/oauth/token",
            "/api/public/v1/bot/getMe",
            "/api/public/v1/bot/getUpdates",
        ):
            self.assertIn(expected, paths)
