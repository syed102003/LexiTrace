"""Authenticated encryption (AES-256-GCM) for per-user BYOK API credentials."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class CredentialEncryptionError(RuntimeError):
    """Raised when server-side credential encryption key is missing/invalid or ciphertext fails verification."""


def _derive_aead_key(raw_secret: str) -> bytes:
    """Derive a 256-bit key from LEXITRACE_CREDENTIALS_ENCRYPTION_KEY via HKDF-SHA256 (extract+expand)."""
    secret = str(raw_secret or "").strip()
    if not secret:
        raise CredentialEncryptionError(
            "Server encryption secret LEXITRACE_CREDENTIALS_ENCRYPTION_KEY is not configured."
        )
    if len(secret) < 16:
        raise CredentialEncryptionError(
            "Server encryption secret LEXITRACE_CREDENTIALS_ENCRYPTION_KEY must be at least 16 characters."
        )
    salt = b"lexitrace-byok-aead-salt-v1"
    prk = hmac.new(salt, secret.encode("utf-8"), hashlib.sha256).digest()
    info = b"lexitrace-aes256gcm-key-v1"
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()


def _build_aad(user_id: int, provider: str) -> bytes:
    return f"lexitrace:v1:user:{int(user_id)}:provider:{str(provider).strip().lower()}".encode("utf-8")


def encrypt_user_secret(
    plaintext: str,
    *,
    user_id: int,
    provider: str,
    encryption_secret: str,
) -> str:
    """Encrypt an API key using AES-256-GCM bound to (user_id, provider) via AEAD associated data."""
    secret_text = str(plaintext or "").strip()
    if not secret_text:
        raise ValueError("API key must not be empty.")
    key = _derive_aead_key(encryption_secret)
    nonce = os.urandom(12)
    aad = _build_aad(user_id, provider)
    ct = AESGCM(key).encrypt(nonce, secret_text.encode("utf-8"), aad)
    token = base64.urlsafe_b64encode(nonce + ct).decode("ascii")
    return f"v1:{token}"


def decrypt_user_secret(
    stored_ciphertext: str,
    *,
    user_id: int,
    provider: str,
    encryption_secret: str,
) -> str:
    """Decrypt and authenticate an AES-256-GCM stored API key for the exact (user_id, provider)."""
    raw = str(stored_ciphertext or "").strip()
    if not raw.startswith("v1:"):
        raise CredentialEncryptionError("Unsupported encrypted credential envelope format.")
    key = _derive_aead_key(encryption_secret)
    try:
        blob = base64.urlsafe_b64decode(raw[3:].encode("ascii"))
    except Exception as exc:
        raise CredentialEncryptionError("Corrupted encrypted credential encoding.") from exc
    if len(blob) <= 12:
        raise CredentialEncryptionError("Truncated encrypted credential payload.")
    nonce, ct = blob[:12], blob[12:]
    aad = _build_aad(user_id, provider)
    try:
        pt = AESGCM(key).decrypt(nonce, ct, aad)
    except Exception as exc:
        raise CredentialEncryptionError("Credential authentication failed (key mismatch or cross-user tampering).") from exc
    return pt.decode("utf-8")
