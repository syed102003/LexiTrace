"""SQLite connection management, schema initialization, and non-destructive migrations."""

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from flask import current_app, g

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

MIGRATION_COLUMNS: dict[str, tuple[tuple[str, str], ...]] = {
    "lectures": (
        ("intake_mode", "TEXT NOT NULL DEFAULT 'file_upload'"),
        ("source_url", "TEXT NOT NULL DEFAULT ''"),
        ("normalized_url", "TEXT NOT NULL DEFAULT ''"),
        ("source_platform", "TEXT NOT NULL DEFAULT 'local_upload'"),
        ("source_adapter_id", "TEXT NOT NULL DEFAULT 'local_file_upload'"),
        ("retrieval_status", "TEXT NOT NULL DEFAULT 'stored_local'"),
        ("retrieval_error", "TEXT NOT NULL DEFAULT ''"),
        ("normalized_audio_path", "TEXT NOT NULL DEFAULT ''"),
        ("stage_telemetry_json", "TEXT NOT NULL DEFAULT '{}'"),
    ),
    "processing_jobs": (
        ("current_stage_num", "INTEGER NOT NULL DEFAULT 1"),
        ("stage_log_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("remote_job_id", "TEXT NOT NULL DEFAULT ''"),
    ),
    "lecture_notes": (
        ("terminology_terms_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("translation_metrics_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("verification_state", "TEXT NOT NULL DEFAULT 'unreviewed_heuristic'"),
    ),
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect_sqlite(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _apply_safe_migrations(conn: sqlite3.Connection) -> None:
    for table, specs in MIGRATION_COLUMNS.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col_name, col_def in specs:
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_sqlite(db_path)) as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        _apply_safe_migrations(conn)
        conn.commit()


def get_db() -> sqlite3.Connection:
    if "lexitrace_db" not in g:
        cfg = current_app.config["LEXITRACE_CONFIG"]
        g.lexitrace_db = connect_sqlite(cfg.db_path)
    return g.lexitrace_db


def close_db(_exc=None) -> None:
    conn = g.pop("lexitrace_db", None)
    if conn is not None:
        conn.close()
