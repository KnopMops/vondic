"""Криптография Vondic: Argon2id пароли, SHA-256 токенов, Fernet/MTProto шифрование полей.

Полностью совместим с существующими хэшами и шифротекстами в PostgreSQL и Go webrtc.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
from typing import Optional

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from django.db import models

logger = logging.getLogger(__name__)

DEFAULT_ENCRYPTION_KEY = os.environ.get(
    "MESSAGE_ENCRYPTION_KEY",
    "mPuUjRV-t-5eeaSrEFhVh4yZud-L7rv31SjYdXx9uIU=",
)


def _derive_fernet_key(secret: str) -> bytes:
    if not secret:
        secret = DEFAULT_ENCRYPTION_KEY
    try:
        raw = base64.urlsafe_b64decode(secret.encode("ascii"))
        if len(raw) == 32:
            return secret.encode("ascii")
    except Exception:
        pass
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _derive_mtproto_key_iv(secret: str) -> tuple[bytes, bytes]:
    raw_key = secret.encode("ascii") if isinstance(secret, str) else secret
    try:
        decoded = base64.urlsafe_b64decode(raw_key)
        if len(decoded) >= 32:
            raw_key = decoded
    except Exception:
        pass
    return hashlib.sha256(raw_key + b"key").digest(), hashlib.sha256(raw_key + b"iv").digest()


_FERNET_CIPHER = Fernet(_derive_fernet_key(DEFAULT_ENCRYPTION_KEY))
_MT_KEY, _MT_IV = _derive_mtproto_key_iv(DEFAULT_ENCRYPTION_KEY)


def hash_password(password: str) -> str:
    """Хэширование пароля через Argon2id (RFC 9106)."""
    if not password:
        raise ValueError("Пароль не может быть пустым")
    salt = os.urandom(16)
    kdf = Argon2id(salt=salt, length=32, iterations=2, lanes=4, memory_cost=65536)
    derived = kdf.derive(password.encode("utf-8"))
    b64_salt = base64.urlsafe_b64encode(salt).decode("ascii")
    b64_hash = base64.urlsafe_b64encode(derived).decode("ascii")
    return f"$argon2id$v=19$m=65536,t=2,p=4${b64_salt}${b64_hash}"


def verify_password(password: str, hash_str: Optional[str]) -> bool:
    """Проверка пароля: Argon2id + обратная совместимость с werkzeug/bcrypt."""
    if not password or not hash_str:
        return False

    if hash_str.startswith("$argon2id$"):
        try:
            parts = hash_str.split("$")
            if len(parts) < 6:
                return False
            params = dict(item.split("=") for item in parts[3].split(","))
            salt = base64.urlsafe_b64decode(parts[4].encode("ascii"))
            expected = base64.urlsafe_b64decode(parts[5].encode("ascii"))
            kdf = Argon2id(
                salt=salt,
                length=len(expected),
                iterations=int(params.get("t", 2)),
                lanes=int(params.get("p", 4)),
                memory_cost=int(params.get("m", 65536)),
            )
            kdf.verify(password.encode("utf-8"), expected)
            return True
        except Exception:
            return False

    try:
        from werkzeug.security import check_password_hash
        if check_password_hash(hash_str, password):
            return True
    except Exception:
        pass

    try:
        import bcrypt
        if hash_str.startswith(("$2b$", "$2a$")):
            return bcrypt.checkpw(password.encode("utf-8"), hash_str.encode("utf-8"))
    except Exception:
        pass

    return False


def needs_rehash(hash_str: Optional[str]) -> bool:
    return not hash_str or not hash_str.startswith("$argon2id$")


def hash_token(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _mtproto_decrypt(ciphertext: str) -> Optional[str]:
    try:
        raw = base64.urlsafe_b64decode(ciphertext[3:].encode("ascii"))
        iv1, iv2 = _MT_IV[:16], _MT_IV[16:32]
        decryptor = Cipher(algorithms.AES(_MT_KEY), modes.ECB()).decryptor()
        prev_c, prev_p = iv1, iv2
        out = bytearray()
        for i in range(0, len(raw), 16):
            c_block = raw[i : i + 16]
            xored = bytes(a ^ b for a, b in zip(c_block, prev_p))
            dec = decryptor.update(xored)
            p_block = bytes(a ^ b for a, b in zip(dec, prev_c))
            out.extend(p_block)
            prev_c, prev_p = c_block, p_block
        if len(out) < 4:
            return None
        msg_len = int.from_bytes(out[:4], "big")
        return out[4 : 4 + msg_len].decode("utf-8")
    except Exception:
        return None


def encrypt_field(plaintext: Optional[str]) -> Optional[str]:
    if plaintext is None or plaintext == "":
        return plaintext
    if plaintext.startswith(("gAAAAA", "mt:", "e2e:")):
        return plaintext
    return _FERNET_CIPHER.encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_field(ciphertext: Optional[str]) -> Optional[str]:
    if ciphertext is None or ciphertext == "":
        return ciphertext
    if ciphertext.startswith("e2e:"):
        return ciphertext
    if ciphertext.startswith("mt:"):
        return _mtproto_decrypt(ciphertext) or ciphertext
    if ciphertext.startswith("gAAAAA"):
        try:
            return _FERNET_CIPHER.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except Exception:
            return ciphertext
    return ciphertext


class EncryptedTextField(models.TextField):
    """Django-поле с прозрачным шифрованием (замена SQLAlchemy EncryptedText)."""

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        return encrypt_field(value)

    def from_db_value(self, value, expression, connection):
        return decrypt_field(value)
