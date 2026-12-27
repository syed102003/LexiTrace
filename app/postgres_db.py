"""PostgreSQL drop-in connection adapter for Render + Neon/Supabase external persistence."""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse

from .firestore_db import DictRow

AUTOINC_TABLES = frozenset({
    "users",
    "user_llm_credentials",
    "lectures",
    "transcript_segments",
    "lecture_notes",
    "note_revisions",
    "lecture_diagrams",
})

_INSERT_RE = re.compile(r"^\s*INSERT\s+(?:OR\s+IGNORE\s+)?INTO\s+([A-Za-z_]\w*)\b", re.I)


def normalize_postgres_url(raw_url: str) -> str:
    url = str(raw_url or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    return url


def translate_sqlite_sql_to_postgres(sql: str) -> tuple[str, str | None, bool]:
    """Convert positional '?' placeholders and SQLite insert idioms to PostgreSQL SQL."""
    raw = str(sql or "").strip()
    if raw.endswith(";"):
        raw = raw[:-1].rstrip()

    ignore_conflict = bool(re.match(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", raw, re.I))
    if ignore_conflict:
        raw = re.sub(r"^(\s*)INSERT\s+OR\s+IGNORE\s+INTO\b", r"\1INSERT INTO", raw, count=1, flags=re.I)

    out_chars: list[str] = []
    in_single = False
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "'":
            out_chars.append(ch)
            if in_single and i + 1 < n and raw[i + 1] == "'":
                out_chars.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out_chars.append("%s")
        else:
            out_chars.append(ch)
        i += 1
    pg_sql = "".join(out_chars)

    if ignore_conflict and not re.search(r"\bON\s+CONFLICT\b", pg_sql, re.I):
        pg_sql = f"{pg_sql} ON CONFLICT DO NOTHING"

    insert_table: str | None = None
    wants_returning = False
    m = _INSERT_RE.match(pg_sql)
    if m:
        tbl = m.group(1)
        if tbl in AUTOINC_TABLES and not re.search(r"\bRETURNING\b", pg_sql, re.I):
            insert_table = tbl
            wants_returning = True
            pg_sql = f"{pg_sql} RETURNING id"
    return pg_sql, insert_table, wants_returning


def translate_schema_ddl_to_postgres(schema_sql: str) -> list[str]:
    """Translate SQLite DDL from schema.sql into idempotent PostgreSQL statements."""
    cleaned = re.sub(r"^\s*PRAGMA\s+[^;]+;\s*$", "", str(schema_sql or ""), flags=re.I | re.M)
    cleaned = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "BIGSERIAL PRIMARY KEY", cleaned, flags=re.I)
    cleaned = re.sub(r"\buser_id\s+INTEGER\b", "user_id BIGINT", cleaned, flags=re.I)
    cleaned = re.sub(r"\bREAL\b", "DOUBLE PRECISION", cleaned, flags=re.I)
    stmts = [s.strip() for s in cleaned.split(";") if s.strip()]
    return stmts


def ensure_postgres_schema(conn: "PostgresConnection", schema_path: Path, migration_columns: dict[str, tuple[tuple[str, str], ...]]) -> None:
    """Create tables/indexes and apply additive column migrations safely on PostgreSQL."""
    stmts = translate_schema_ddl_to_postgres(schema_path.read_text(encoding="utf-8"))
    for stmt in stmts:
        if not stmt.upper().startswith("CREATE INDEX"):
            conn.execute(stmt)
    for table, specs in migration_columns.items():
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = ?",
            (table,),
        ).fetchall()
        existing = {str(r["column_name"]) for r in rows}
        for col_name, col_def in specs:
            if col_name not in existing:
                pg_def = re.sub(r"\bREAL\b", "DOUBLE PRECISION", col_def, flags=re.I)
                if col_name == "user_id":
                    pg_def = "BIGINT"
                conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col_name} {pg_def}")
    for stmt in stmts:
        if stmt.upper().startswith("CREATE INDEX"):
            conn.execute(stmt)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_lectures_user ON lectures(user_id, id DESC)")
    conn.commit()


def build_postgres_raw_connection(database_url: str, *, connect_timeout: int = 15) -> Any:
    """Open a psycopg connection configured with dict_row (lazy import for lightweight non-PG setups)."""
    norm_url = normalize_postgres_url(database_url)
    if not norm_url:
        raise ValueError("DATABASE_URL / LEXITRACE_DATABASE_URL must be set for Postgres backend.")
    import psycopg  # type: ignore
    from psycopg.rows import dict_row  # type: ignore

    parsed = urlparse(norm_url)
    host = (parsed.hostname or "").lower()
    kwargs: dict[str, Any] = {"row_factory": dict_row, "connect_timeout": connect_timeout}
    if host not in {"localhost", "127.0.0.1", "::1"} and "sslmode=" not in norm_url:
        kwargs["sslmode"] = os.environ.get("LEXITRACE_PG_SSLMODE", "require")
    return psycopg.connect(norm_url, **kwargs)


class PostgresCursor:
    def __init__(self, rows: list[dict[str, Any]] | None = None, *, lastrowid: int | None = None, rowcount: int = 0) -> None:
        self._rows = list(rows or [])
        self._idx = 0
        self.lastrowid = lastrowid
        self.rowcount = rowcount

    def fetchone(self) -> dict[str, Any] | None:
        if self._idx >= len(self._rows):
            return None
        row = self._rows[self._idx]
        self._idx += 1
        return row

    def fetchall(self) -> list[dict[str, Any]]:
        rem = self._rows[self._idx :]
        self._idx = len(self._rows)
        return list(rem)


class PostgresConnection:
    """Drop-in sqlite3-like wrapper around a psycopg PostgreSQL connection."""

    def __init__(self, raw_conn: Any) -> None:
        self._conn = raw_conn

    def execute(self, sql: str, params: Any = ()) -> PostgresCursor:
        upper = str(sql or "").strip().upper()
        if upper.startswith("PRAGMA "):
            return PostgresCursor()

        pg_sql, _insert_tbl, wants_returning = translate_sqlite_sql_to_postgres(sql)
        param_tuple = tuple(params) if isinstance(params, (list, tuple)) else (params,) if params not in (None, ()) else ()
        cur = self._conn.cursor()
        try:
            cur.execute(pg_sql, param_tuple if param_tuple else None)
            lastrowid: int | None = None
            rows: list[dict[str, Any]] = []
            if wants_returning and getattr(cur, "description", None):
                ret = cur.fetchone()
                if isinstance(ret, dict) and "id" in ret and ret["id"] is not None:
                    lastrowid = int(ret["id"])
                elif isinstance(ret, (tuple, list)) and ret and ret[0] is not None:
                    lastrowid = int(ret[0])
            elif getattr(cur, "description", None):
                fetched = cur.fetchall()
                cols = [getattr(d, "name", d[0]) if hasattr(d, "name") or isinstance(d, (tuple, list)) else str(d) for d in cur.description]
                for item in fetched:
                    if isinstance(item, dict):
                        rows.append(DictRow(item))
                    else:
                        rows.append(DictRow({cols[idx]: item[idx] for idx in range(len(cols))}))
            rowcount = int(getattr(cur, "rowcount", -1) or 0)
            if rowcount < 0:
                rowcount = len(rows)
            return PostgresCursor(rows, lastrowid=lastrowid, rowcount=rowcount)
        finally:
            if hasattr(cur, "close"):
                cur.close()

    def executescript(self, script: str) -> None:
        for stmt in translate_schema_ddl_to_postgres(script):
            self.execute(stmt)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()
