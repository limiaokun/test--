"""Encrypt/decrypt platform secrets (API keys) with Fernet."""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken


def resolve_config_secret(*, session_secret: str, env: dict[str, str] | None = None) -> str:
    source = os.environ if env is None else env
    explicit = (source.get("ISSUE_FIX_BOT_CONFIG_SECRET") or "").strip()
    if explicit:
        return explicit
    return session_secret


def fernet_from_secret(secret: str) -> Fernet:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str, *, secret: str) -> str:
    token = fernet_from_secret(secret).encrypt(plaintext.encode("utf-8"))
    return token.decode("ascii")


def decrypt_secret(ciphertext: str, *, secret: str) -> str | None:
    if not ciphertext:
        return None
    try:
        return fernet_from_secret(secret).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None


def mask_api_key(plaintext: str | None) -> str | None:
    if not plaintext:
        return None
    value = plaintext.strip()
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:3]}…{value[-4:]}"
