"""Database connection management (SQLite, PostgreSQL, or Cloud Firestore), schema init, and non-destructive migrations."""

from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any, Callable
from flask import current_app, g

from .firestore_db import FirestoreConnection, build_firestore_client
from .postgres_db import PostgresConnection, build_postgres_raw_connection, ensure_postgres_schema

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
_DB_REGISTRY_LOCK = threading.Lock()
_FIRESTORE_REGISTRY: dict[str, tuple[Any, str]] = {}
_FIRESTORE_BACKEND_PATHS: set[str] = set()
_POSTGRES_REGISTRY: dict[str, tuple[str, Callable[[], Any] | None]] = {}
_POSTGRES_BACKEND_PATHS: set[str] = set()


def is_integrity_error(exc: Exception) -> bool:
    """Detect SQLite or PostgreSQL integrity constraint errors cleanly without hard driver imports."""
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    return type(exc).__name__ in {"IntegrityError", "ForeignKeyViolation", "UniqueViolation"}

MIGRATION_COLUMNS: dict[str, tuple[tuple[str, str], ...]] = {
    "lectures": (
        ("user_id", "INTEGER"),
        ("intake_mode", "TEXT NOT NULL DEFAULT 'file_upload'"),
        ("source_url", "TEXT NOT NULL DEFAULT ''"),
        ("normalized_url", "TEXT NOT NULL DEFAULT ''"),
        ("source_platform", "TEXT NOT NULL DEFAULT 'local_upload'"),
        ("source_adapter_id", "TEXT NOT NULL DEFAULT 'local_file_upload'"),
        ("retrieval_status", "TEXT NOT NULL DEFAULT 'stored_local'"),
        ("retrieval_error", "TEXT NOT NULL DEFAULT ''"),
        ("normalized_audio_path", "TEXT NOT NULL DEFAULT ''"),
        ("stage_telemetry_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("selected_languages_json", "TEXT NOT NULL DEFAULT '[\"en\"]'"),
        ("primary_language", "TEXT NOT NULL DEFAULT 'en'"),
        ("note_template", "TEXT NOT NULL DEFAULT 'auto'"),
        ("target_note_count", "INTEGER NOT NULL DEFAULT 5"),
        ("processing_options_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("transcript_dirty", "INTEGER NOT NULL DEFAULT 0"),
        ("hardware_profile_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("document_title", "TEXT NOT NULL DEFAULT ''"),
        ("document_order_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("export_history_json", "TEXT NOT NULL DEFAULT '[]'"),
    ),
    "processing_jobs": (
        ("current_stage_num", "INTEGER NOT NULL DEFAULT 1"),
        ("stage_log_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("remote_job_id", "TEXT NOT NULL DEFAULT ''"),
    ),
    "transcript_segments": (
        ("orig_start_sec", "REAL NOT NULL DEFAULT 0.0"),
        ("orig_end_sec", "REAL NOT NULL DEFAULT 0.0"),
        ("user_edited", "INTEGER NOT NULL DEFAULT 0"),
    ),
    "lecture_notes": (
        ("sort_order", "INTEGER NOT NULL DEFAULT 0"),
        ("note_title", "TEXT NOT NULL DEFAULT ''"),
        ("section_type", "TEXT NOT NULL DEFAULT 'topic'"),
        ("content_html", "TEXT NOT NULL DEFAULT ''"),
        ("is_ai_suggested", "INTEGER NOT NULL DEFAULT 1"),
        ("needs_review", "INTEGER NOT NULL DEFAULT 0"),
        ("translations_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("preserved_terms_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("terminology_terms_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("translation_metrics_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("verification_state", "TEXT NOT NULL DEFAULT 'unreviewed_heuristic'"),
    ),
    "lecture_diagrams": (
        ("suggestion_status", "TEXT NOT NULL DEFAULT 'accepted'"),
        ("timestamp_sec", "REAL"),
        ("timestamp_label", "TEXT NOT NULL DEFAULT ''"),
    ),
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def configure_db_backend(
    cfg: Any,
    *,
    firestore_client: Any = None,
    postgres_connector: Callable[[], Any] | None = None,
) -> None:
    """Register the active DB backend (sqlite, postgres, or firestore) for a given AppConfig.db_path."""
    key = str(Path(cfg.db_path))
    backend = getattr(cfg, "db_backend", "sqlite")
    with _DB_REGISTRY_LOCK:
        if backend == "firestore":
            _POSTGRES_BACKEND_PATHS.discard(key)
            _POSTGRES_REGISTRY.pop(key, None)
            _FIRESTORE_BACKEND_PATHS.add(key)
            if firestore_client is not None:
                _FIRESTORE_REGISTRY[key] = (firestore_client, getattr(cfg, "firestore_prefix", ""))
            elif key not in _FIRESTORE_REGISTRY:
                _FIRESTORE_REGISTRY[key] = (
                    build_firestore_client(
                        getattr(cfg, "firestore_project", ""),
                        getattr(cfg, "firestore_database", ""),
                    ),
                    getattr(cfg, "firestore_prefix", ""),
                )
        elif backend == "postgres":
            _FIRESTORE_BACKEND_PATHS.discard(key)
            _FIRESTORE_REGISTRY.pop(key, None)
            _POSTGRES_BACKEND_PATHS.add(key)
            db_url = str(getattr(cfg, "database_url", "") or "").strip()
            existing_connector = (_POSTGRES_REGISTRY.get(key) or ("", None))[1]
            if postgres_connector is not None:
                _POSTGRES_REGISTRY[key] = (db_url, postgres_connector)
            elif existing_connector is None:
                _POSTGRES_REGISTRY[key] = (db_url, None)
        else:
            _FIRESTORE_BACKEND_PATHS.discard(key)
            _FIRESTORE_REGISTRY.pop(key, None)
            _POSTGRES_BACKEND_PATHS.discard(key)
            _POSTGRES_REGISTRY.pop(key, None)


def _is_firestore_path(db_path: Path) -> bool:
    key = str(Path(db_path))
    with _DB_REGISTRY_LOCK:
        if key in _FIRESTORE_BACKEND_PATHS:
            return True
    return os.environ.get("LEXITRACE_DB_BACKEND", "").strip().lower() == "firestore"


def _is_postgres_path(db_path: Path) -> bool:
    key = str(Path(db_path))
    with _DB_REGISTRY_LOCK:
        if key in _POSTGRES_BACKEND_PATHS:
            return True
    raw = os.environ.get("LEXITRACE_DB_BACKEND", "").strip().lower()
    if raw == "postgres":
        return True
    if raw == "auto" and not os.environ.get("K_SERVICE", "").strip():
        return bool(os.environ.get("LEXITRACE_DATABASE_URL", "").strip() or os.environ.get("DATABASE_URL", "").strip())
    return False


def connect_sqlite(db_path: Path) -> Any:
    if _is_firestore_path(db_path):
        key = str(Path(db_path))
        with _DB_REGISTRY_LOCK:
            pair = _FIRESTORE_REGISTRY.get(key)
        if pair is None:
            client = build_firestore_client(
                os.environ.get("LEXITRACE_FIRESTORE_PROJECT", "") or os.environ.get("GOOGLE_CLOUD_PROJECT", ""),
                os.environ.get("LEXITRACE_FIRESTORE_DATABASE", ""),
            )
            prefix = os.environ.get("LEXITRACE_FIRESTORE_PREFIX", "")
            with _DB_REGISTRY_LOCK:
                _FIRESTORE_REGISTRY[key] = (client, prefix)
                pair = (client, prefix)
        return FirestoreConnection(pair[0], prefix=pair[1])

    if _is_postgres_path(db_path):
        key = str(Path(db_path))
        with _DB_REGISTRY_LOCK:
            pg_entry = _POSTGRES_REGISTRY.get(key)
        if pg_entry is not None:
            db_url, connector = pg_entry
        else:
            db_url = (
                os.environ.get("LEXITRACE_DATABASE_URL", "").strip()
                or os.environ.get("DATABASE_URL", "").strip()
            )
            connector = None
        raw_conn = connector() if connector is not None else build_postgres_raw_connection(db_url)
        return PostgresConnection(raw_conn)

    conn = sqlite3.connect(str(db_path), detect_types=sqlite3.PARSE_DECLTYPES, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


def _apply_safe_migrations(conn: sqlite3.Connection) -> None:
    for table, specs in MIGRATION_COLUMNS.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col_name, col_def in specs:
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_lectures_user ON lectures(user_id, id DESC)")


def init_db(db_path: Path) -> None:
    if _is_firestore_path(db_path):
        return
    if _is_postgres_path(db_path):
        with closing(connect_sqlite(db_path)) as conn:
            ensure_postgres_schema(conn, SCHEMA_PATH, MIGRATION_COLUMNS)
        return
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_sqlite(db_path)) as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        _apply_safe_migrations(conn)
        conn.commit()


def recover_interrupted_jobs(db_path: Path) -> int:
    """Mark stale active jobs from an unclean shutdown as interrupted so the UI offers Retry."""
    now = utc_now_iso()
    with closing(connect_sqlite(db_path)) as conn:
        cur = conn.execute(
            """
            UPDATE processing_jobs
            SET status = 'interrupted',
                stage_message = 'Server restarted while processing; click Retry to run again.',
                error_message = CASE
                    WHEN COALESCE(error_message, '') = '' THEN 'Processing interrupted by application restart.'
                    ELSE error_message
                END,
                finished_at = COALESCE(finished_at, ?)
            WHERE status IN ('queued', 'running')
            """,
            (now,),
        )
        changed = int(cur.rowcount or 0)
        if changed:
            conn.commit()
        return changed


def get_db() -> sqlite3.Connection:
    if "lexitrace_db" not in g:
        cfg = current_app.config["LEXITRACE_CONFIG"]
        g.lexitrace_db = connect_sqlite(cfg.db_path)
    return g.lexitrace_db


def close_db(_exc=None) -> None:
    conn = g.pop("lexitrace_db", None)
    if conn is not None:
        conn.close()


_FORBIDDEN_PERSISTED_SETTING_KEYS = ("token", "secret", "password", "auth", "api_key", "apikey")


def get_app_setting(db_path: Path, key: str, default: str = "") -> str:
    """Read a non-secret application setting from SQLite."""
    with closing(connect_sqlite(db_path)) as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row is not None else default


def set_app_setting(db_path: Path, key: str, value: str) -> None:
    """Persist a non-secret setting (never tokens or secrets) in SQLite."""
    if any(tok in key.lower() for tok in _FORBIDDEN_PERSISTED_SETTING_KEYS):
        raise ValueError(f"Refusing to persist secret-like setting key {key!r} to SQLite.")
    now = utc_now_iso()
    with closing(connect_sqlite(db_path)) as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, now),
        )
        conn.commit()
