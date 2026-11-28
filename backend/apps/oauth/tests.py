"""Базовые тесты для OAuth 2.0 / OIDC / PKCE и сборки Django Bolt API."""
from __future__ import annotations

import base64
import hashlib

from django.test import SimpleTestCase

from apps.oauth.models import OAuthClient
from apps.oauth.service import build_oidc_discovery, verify_pkce
from config.api import api


class OAuthSecurityTests(SimpleTestCase):
    def test_pkce_s256_valid_and_invalid(self):
        verifier = "a" * 64
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")

        self.assertTrue(verify_pkce(verifier, challenge, "S256"))
        self.assertFalse(verify_pkce("wrong" * 10, challenge, "S256"))
        self.assertFalse(verify_pkce("short", challenge, "S256"))

    def test_redirect_uri_rejects_empty_allowlist(self):
        client = OAuthClient(name="Test", client_id="cid", client_secret_hash="h", redirect_uris="")
        self.assertFalse(client.validate_redirect_uri("https://evil.example/cb"))

        client.redirect_uris = "https://app.vondic.ru/cb, http://localhost:3000/cb"
        self.assertTrue(client.validate_redirect_uri("https://app.vondic.ru/cb"))
        self.assertFalse(client.validate_redirect_uri("https://evil.example/cb"))

    def test_oidc_discovery_document(self):
        doc = build_oidc_discovery("https://api.vondic.ru")
        self.assertEqual(doc["issuer"], "https://api.vondic.ru")
        self.assertEqual(doc["token_endpoint"], "https://api.vondic.ru/oauth/token")
        self.assertIn("S256", doc["code_challenge_methods_supported"])

    def test_bolt_api_has_registered_routes(self):
        self.assertIsNotNone(api)
        self.assertGreater(len(api._routes), 0)
