"""Per-user encrypted AI provider credential persistence (BYOK)."""

from __future__ import annotations

from contextlib import closing
from typing import Any

from ..db import connect_sqlite, utc_now_iso
from .crypto import CredentialEncryptionError, decrypt_user_secret, encrypt_user_secret
from .llm_providers import DEFAULT_LLM_MODELS, VALID_LLM_PROVIDERS


def _resolve_encryption_secret(cfg: Any) -> str:
    return str(getattr(cfg, "credentials_encryption_key", "") or "").strip()


def encryption_key_configured(cfg: Any) -> bool:
    sec = _resolve_encryption_secret(cfg)
    return len(sec) >= 16


def get_user_ai_provider_status(
    cfg: Any,
    user_id: int,
    *,
    provider: str = "gemini",
) -> dict[str, Any]:
    """Return safe, secret-free configuration status for an authenticated user's AI provider."""
    prov = str(provider or "gemini").strip().lower() or "gemini"
    with closing(connect_sqlite(cfg.db_path)) as conn:
        row = conn.execute(
            "SELECT id, provider, model, encrypted_api_key, created_at, updated_at "
            "FROM user_llm_credentials WHERE user_id = ? AND provider = ?",
            (int(user_id), prov),
        ).fetchone()
    if row is None:
        return {
            "provider": prov,
            "model": DEFAULT_LLM_MODELS.get(prov, "gemini-2.5-flash"),
            "configured": False,
            "encryption_ready": encryption_key_configured(cfg),
            "updated_at": None,
        }
    return {
        "provider": str(row["provider"]),
        "model": str(row["model"] or DEFAULT_LLM_MODELS.get(prov, "gemini-2.5-flash")),
        "configured": bool(str(row["encrypted_api_key"] or "").strip()),
        "encryption_ready": encryption_key_configured(cfg),
        "updated_at": row["updated_at"],
    }


def save_user_ai_credential(
    cfg: Any,
    user_id: int,
    *,
    provider: str = "gemini",
    model: str = "",
    api_key: str | None = None,
) -> dict[str, Any]:
    """Encrypt and upsert an authenticated user's AI provider API key (never writes plaintext)."""
    prov = str(provider or "gemini").strip().lower()
    if prov not in VALID_LLM_PROVIDERS or prov == "none":
        raise ValueError(f"Unsupported AI provider for BYOK credential storage: {prov!r}")
    chosen_model = str(model or "").strip() or DEFAULT_LLM_MODELS.get(prov, "gemini-2.5-flash")
    now = utc_now_iso()

    with closing(connect_sqlite(cfg.db_path)) as conn:
        existing = conn.execute(
            "SELECT id, encrypted_api_key FROM user_llm_credentials WHERE user_id = ? AND provider = ?",
            (int(user_id), prov),
        ).fetchone()
        if api_key is not None and str(api_key).strip():
            sec = _resolve_encryption_secret(cfg)
            enc = encrypt_user_secret(
                str(api_key).strip(),
                user_id=int(user_id),
                provider=prov,
                encryption_secret=sec,
            )
        elif existing is not None:
            enc = str(existing["encrypted_api_key"])
        else:
            raise ValueError("API key is required to configure this provider.")

        if existing is not None:
            conn.execute(
                "UPDATE user_llm_credentials SET model = ?, encrypted_api_key = ?, updated_at = ? WHERE id = ?",
                (chosen_model, enc, now, int(existing["id"])),
            )
        else:
            conn.execute(
                """
                INSERT INTO user_llm_credentials (user_id, provider, model, encrypted_api_key, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (int(user_id), prov, chosen_model, enc, now, now),
            )
        conn.commit()
    return get_user_ai_provider_status(cfg, int(user_id), provider=prov)


def delete_user_ai_credential(cfg: Any, user_id: int, *, provider: str = "gemini") -> bool:
    """Remove the authenticated user's stored credential from the database."""
    prov = str(provider or "gemini").strip().lower()
    with closing(connect_sqlite(cfg.db_path)) as conn:
        cur = conn.execute(
            "DELETE FROM user_llm_credentials WHERE user_id = ? AND provider = ?",
            (int(user_id), prov),
        )
        conn.commit()
        return int(cur.rowcount or 0) > 0


def resolve_user_ai_credentials(
    cfg: Any,
    user_id: int,
    *,
    provider: str = "gemini",
) -> tuple[str, str]:
    """Return (decrypted_api_key, model) strictly for user_id, or ('', default_model) if unconfigured."""
    prov = str(provider or "gemini").strip().lower()
    with closing(connect_sqlite(cfg.db_path)) as conn:
        row = conn.execute(
            "SELECT model, encrypted_api_key FROM user_llm_credentials WHERE user_id = ? AND provider = ?",
            (int(user_id), prov),
        ).fetchone()
    if row is None or not str(row["encrypted_api_key"] or "").strip():
        return "", DEFAULT_LLM_MODELS.get(prov, "gemini-2.5-flash")
    sec = _resolve_encryption_secret(cfg)
    plaintext_key = decrypt_user_secret(
        str(row["encrypted_api_key"]),
        user_id=int(user_id),
        provider=prov,
        encryption_secret=sec,
    )
    return plaintext_key, str(row["model"] or DEFAULT_LLM_MODELS.get(prov, "gemini-2.5-flash"))
