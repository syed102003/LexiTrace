"""SQLite-compatible Cloud Firestore database adapter for stateless Cloud Run hosting."""

from __future__ import annotations

import os
import re
from typing import Any


TABLE_DEFAULTS: dict[str, dict[str, Any]] = {
    "users": {
        "display_name": "",
    },
    "user_llm_credentials": {
        "model": "",
    },
    "lectures": {
        "user_id": None,
        "course_tag": "General",
        "intake_mode": "file_upload",
        "source_url": "",
        "normalized_url": "",
        "source_platform": "local_upload",
        "source_adapter_id": "local_file_upload",
        "retrieval_status": "stored_local",
        "retrieval_error": "",
        "stored_media_path": "",
        "normalized_audio_path": "",
        "media_type": "audio",
        "has_video_track": 0,
        "file_size_bytes": 0,
        "duration_sec": None,
        "is_sample_demo": 0,
        "backend_mode": "sample_stub",
        "notes_disclaimer": "",
        "stage_telemetry_json": "{}",
        "selected_languages_json": '["en"]',
        "primary_language": "en",
        "note_template": "auto",
        "target_note_count": 5,
        "processing_options_json": "{}",
        "transcript_dirty": 0,
        "hardware_profile_json": "{}",
        "document_title": "",
        "document_order_json": "[]",
        "export_history_json": "[]",
    },
    "processing_jobs": {
        "current_stage_num": 1,
        "progress_pct": 0,
        "stage_message": "",
        "stage_log_json": "[]",
        "backend_mode": "sample_stub",
        "remote_job_id": "",
        "error_message": "",
        "started_at": None,
        "finished_at": None,
    },
    "transcript_segments": {
        "orig_start_sec": 0.0,
        "orig_end_sec": 0.0,
        "user_edited": 0,
        "asr_uncertainty_flag": "Clean",
        "uncertainty_detail": "",
        "needs_audio_check": 0,
    },
    "lecture_notes": {
        "sort_order": 0,
        "note_title": "",
        "section_type": "topic",
        "content_html": "",
        "is_ai_suggested": 1,
        "needs_review": 0,
        "source_segment_ids": "",
        "start_sec": 0.0,
        "end_sec": 0.0,
        "timestamp_range": "",
        "source_asr_excerpt": "",
        "hindi_translation": "",
        "urdu_translation": "",
        "translations_json": "{}",
        "terminology_terms_json": "[]",
        "preserved_terms_json": "[]",
        "translation_metrics_json": "{}",
        "verification_state": "unreviewed_heuristic",
        "is_selected": 1,
        "note_status": "active",
        "user_edited_en": 0,
        "user_edited_hi": 0,
        "user_edited_ur": 0,
        "translation_stale_hi": 0,
        "translation_stale_ur": 0,
        "risk_flags_json": "[]",
        "error_provenance": "None_Flagged",
        "pipeline_model_info": "",
    },
    "note_revisions": {},
    "lecture_diagrams": {
        "attached_note_id": None,
        "title": "Untitled Diagram",
        "diagram_type": "concept_map",
        "placement_mode": "standalone",
        "suggestion_status": "accepted",
        "sort_order": 0,
        "is_selected": 1,
        "timestamp_sec": None,
        "timestamp_label": "",
        "width": 920,
        "height": 480,
        "objects_json": "[]",
        "svg_snapshot": "",
    },
    "app_settings": {},
}

AUTOINC_TABLES = {"users", "user_llm_credentials", "lectures", "transcript_segments", "lecture_notes", "note_revisions", "lecture_diagrams"}


class DictRow(dict):
    """Dictionary row supporting sqlite3.Row indexing by column name or integer index."""

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)

    def keys(self):  # pragma: no cover - standard dict behavior
        return super().keys()


def _split_top_level_csv(text: str) -> list[str]:
    items: list[str] = []
    cur: list[str] = []
    depth = 0
    in_sq = False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "'" and (i == 0 or text[i - 1] != "\\"):
            if in_sq and i + 1 < len(text) and text[i + 1] == "'":
                cur.append("''")
                i += 2
                continue
            in_sq = not in_sq
            cur.append(ch)
        elif not in_sq:
            if ch == "(":
                depth += 1
                cur.append(ch)
            elif ch == ")":
                depth = max(0, depth - 1)
                cur.append(ch)
            elif ch == "," and depth == 0:
                items.append("".join(cur).strip())
                cur = []
                i += 1
                continue
            else:
                cur.append(ch)
        else:
            cur.append(ch)
        i += 1
    if cur:
        items.append("".join(cur).strip())
    return items


def _eval_token(token: str, params_iter: Any) -> Any:
    t = token.strip()
    if t == "?":
        return next(params_iter)
    if t.upper() == "NULL":
        return None
    if t.startswith("'") and t.endswith("'"):
        return t[1:-1].replace("''", "'")
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    if re.fullmatch(r"-?\d+\.\d+", t):
        return float(t)
    return t


def _match_where(row: dict[str, Any], where_sql: str, params_iter: Any) -> bool:
    if not where_sql.strip():
        return True
    parts = re.split(r"\s+AND\s+", where_sql.strip(), flags=re.I)
    for part in parts:
        p = part.strip()
        m_in = re.match(r"^(\w+)\s+IN\s*\((.+)\)$", p, flags=re.I | re.S)
        if m_in:
            col = m_in.group(1)
            vals = [_eval_token(x, params_iter) for x in _split_top_level_csv(m_in.group(2))]
            if row.get(col) not in vals:
                return False
            continue
        m_op = re.match(r"^(\w+)\s*(=|>=|<=|>|<|!=)\s*(.+)$", p, flags=re.I)
        if m_op:
            col, op, raw_rhs = m_op.group(1), m_op.group(2), m_op.group(3).strip()
            rhs = row.get(raw_rhs) if re.fullmatch(r"[A-Za-z_]\w*", raw_rhs) and raw_rhs.upper() != "NULL" else _eval_token(raw_rhs, params_iter)
            lhs = row.get(col)
            if op == "=":
                if lhs != rhs:
                    return False
            elif op == "!=":
                if lhs == rhs:
                    return False
            else:
                if lhs is None or rhs is None:
                    return False
                if op == ">" and not (lhs > rhs):
                    return False
                if op == "<" and not (lhs < rhs):
                    return False
                if op == ">=" and not (lhs >= rhs):
                    return False
                if op == "<=" and not (lhs <= rhs):
                    return False
            continue
        raise ValueError(f"Unsupported Firestore WHERE clause fragment: {p!r}")
    return True


def _consume_where_params(where_sql: str, params_iter: Any) -> list[tuple[str, str, Any]]:
    """Consume parameters in exact SQL order once so per-row evaluation can reuse them."""
    conds: list[tuple[str, str, Any]] = []
    if not where_sql.strip():
        return conds
    for part in re.split(r"\s+AND\s+", where_sql.strip(), flags=re.I):
        p = part.strip()
        m_in = re.match(r"^(\w+)\s+IN\s*\((.+)\)$", p, flags=re.I | re.S)
        if m_in:
            vals = [_eval_token(x, params_iter) for x in _split_top_level_csv(m_in.group(2))]
            conds.append((m_in.group(1), "IN", vals))
            continue
        m_op = re.match(r"^(\w+)\s*(=|>=|<=|>|<|!=)\s*(.+)$", p, flags=re.I)
        if m_op:
            col, op, raw_rhs = m_op.group(1), m_op.group(2), m_op.group(3).strip()
            if re.fullmatch(r"[A-Za-z_]\w*", raw_rhs) and raw_rhs.upper() != "NULL":
                conds.append((col, f"COL:{op}", raw_rhs))
            else:
                conds.append((col, op, _eval_token(raw_rhs, params_iter)))
            continue
        raise ValueError(f"Unsupported Firestore WHERE clause: {p!r}")
    return conds


def _row_matches(row: dict[str, Any], conds: list[tuple[str, str, Any]]) -> bool:
    for col, op, rhs in conds:
        lhs = row.get(col)
        if op == "IN":
            if lhs not in rhs:
                return False
        elif op.startswith("COL:"):
            sub_op = op[4:]
            other = row.get(rhs)
            if sub_op == "=" and lhs != other:
                return False
        elif op == "=":
            if lhs != rhs:
                return False
        elif op == "!=":
            if lhs == rhs:
                return False
        elif lhs is None or rhs is None:
            return False
        elif op == ">" and not (lhs > rhs):
            return False
        elif op == "<" and not (lhs < rhs):
            return False
        elif op == ">=" and not (lhs >= rhs):
            return False
        elif op == "<=" and not (lhs <= rhs):
            return False
    return True


def _sort_rows(rows: list[dict[str, Any]], order_sql: str) -> list[dict[str, Any]]:
    if not order_sql.strip():
        return rows
    specs = []
    for part in _split_top_level_csv(order_sql):
        toks = part.strip().split()
        col = toks[0]
        desc = len(toks) > 1 and toks[1].upper() == "DESC"
        specs.append((col, desc))
    out = list(rows)
    for col, desc in reversed(specs):
        out.sort(key=lambda r: (r.get(col) is None, r.get(col) if r.get(col) is not None else ""), reverse=desc)
    return out


class FirestoreCursor:
    def __init__(self, conn: "FirestoreConnection") -> None:
        self.conn = conn
        self._rows: list[DictRow] = []
        self.lastrowid: int | None = None
        self.rowcount: int = 0

    def fetchone(self) -> DictRow | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[DictRow]:
        return list(self._rows)


class FirestoreConnection:
    """Drop-in sqlite3-like interface persisted to Google Cloud Firestore Native collections."""

    def __init__(self, client: Any, *, prefix: str = "") -> None:
        self.client = client
        self.prefix = prefix.strip()

    def _col_name(self, table: str) -> str:
        return f"{self.prefix}{table}" if self.prefix else table

    def _next_id(self, table: str) -> int:
        counter_ref = self.client.collection(self._col_name("_counters")).document(table)
        try:
            from google.cloud import firestore as _fs  # type: ignore

            txn = self.client.transaction()

            @_fs.transactional
            def _inc(transaction, ref):
                snap = ref.get(transaction=transaction)
                cur = int((snap.to_dict() or {}).get("seq", 0)) if snap.exists else 0
                nxt = cur + 1
                transaction.set(ref, {"seq": nxt})
                return nxt

            return int(_inc(txn, counter_ref))
        except ImportError:
            snap = counter_ref.get()
            cur = int((snap.to_dict() or {}).get("seq", 0)) if snap.exists else 0
            nxt = cur + 1
            counter_ref.set({"seq": nxt})
            return nxt

    def _load_all(self, table: str) -> list[dict[str, Any]]:
        snaps = self.client.collection(self._col_name(table)).stream()
        return self._decode_snaps(table, snaps)

    def _decode_snaps(self, table: str, snaps: Any) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for s in snaps:
            if hasattr(s, "exists") and not s.exists:
                continue
            d = dict(s.to_dict() or {})
            if table in AUTOINC_TABLES and "id" in d and d["id"] is not None:
                d["id"] = int(d["id"])
            rows.append(d)
        return rows

    def _query_rows(self, table: str, conds: list[tuple[str, str, Any]]) -> list[dict[str, Any]]:
        """Minimize Firestore read operations using direct doc lookups and equality filters when available."""
        col_ref = self.client.collection(self._col_name(table))
        # Direct primary-key document read (1 read instead of full collection scan)
        for col, op, rhs in conds:
            if op == "=" and ((col == "id" and rhs is not None) or (table == "app_settings" and col == "key" and rhs)):
                doc_id = str(rhs).replace("/", "_") if table == "app_settings" else str(rhs)
                snap = col_ref.document(doc_id).get()
                rows = self._decode_snaps(table, [snap])
                return [r for r in rows if _row_matches(r, conds)]

        # Server-side equality filter when supported by client (e.g., lecture_id / note_id)
        for filter_col in ("lecture_id", "note_id", "attached_note_id", "status", "user_id", "email", "provider"):
            for col, op, rhs in conds:
                if col == filter_col and op == "=" and hasattr(col_ref, "where"):
                    try:
                        snaps = col_ref.where(filter_col, "==", rhs).stream()
                        rows = self._decode_snaps(table, snaps)
                        return [r for r in rows if _row_matches(r, conds)]
                    except Exception:
                        break

        return [r for r in self._load_all(table) if _row_matches(r, conds)]

    def _doc_id_for_row(self, table: str, row: dict[str, Any]) -> str:
        if table == "app_settings":
            return str(row["key"]).replace("/", "_")
        return str(row["id"])

    def _save_row(self, table: str, row: dict[str, Any]) -> None:
        doc_id = self._doc_id_for_row(table, row)
        self.client.collection(self._col_name(table)).document(doc_id).set(dict(row))

    def _delete_row(self, table: str, row: dict[str, Any]) -> None:
        doc_id = self._doc_id_for_row(table, row)
        self.client.collection(self._col_name(table)).document(doc_id).delete()

    def execute(self, sql: str, params: Any = ()) -> FirestoreCursor:
        cur = FirestoreCursor(self)
        norm_sql = " ".join(sql.strip().split())
        if not norm_sql:
            return cur
        upper = norm_sql.upper()
        if upper.startswith("PRAGMA "):
            return cur

        p_iter = iter(params or ())

        # Special query in api_list_lectures with scalar counts
        if "ACTIVE_NOTE_COUNT" in upper and "FROM LECTURES" in upper:
            where_uid = None
            m_uid = re.search(r"WHERE\s+l\.user_id\s*=\s*\?", norm_sql, flags=re.I)
            if m_uid:
                where_uid = next(p_iter)
                lecs = _sort_rows(self._query_rows("lectures", [("user_id", "=", where_uid)]), "id DESC")
            else:
                lecs = _sort_rows(self._load_all("lectures"), "id DESC")
            notes = self._load_all("lecture_notes")
            diags = self._load_all("lecture_diagrams")
            out: list[DictRow] = []
            for l in lecs:
                lid = l["id"]
                active_cnt = sum(1 for n in notes if n.get("lecture_id") == lid and n.get("note_status") == "active")
                sel_cnt = sum(1 for n in notes if n.get("lecture_id") == lid and n.get("note_status") == "active" and n.get("is_selected") == 1)
                diag_cnt = sum(1 for d in diags if d.get("lecture_id") == lid)
                row = DictRow(l)
                row["active_note_count"] = active_cnt
                row["selected_note_count"] = sel_cnt
                row["diagram_count"] = diag_cnt
                out.append(row)
            cur._rows = out
            return cur

        # SELECT
        if upper.startswith("SELECT "):
            m = re.match(
                r"^SELECT\s+(.*?)\s+FROM\s+(\w+)(?:\s+WHERE\s+(.*?))?(?:\s+ORDER\s+BY\s+(.*?))?(?:\s+LIMIT\s+(\d+))?$",
                norm_sql,
                flags=re.I,
            )
            if not m:
                raise ValueError(f"Unsupported Firestore SELECT query: {norm_sql}")
            cols_sql, table, where_sql, order_sql, limit_sql = m.groups()
            conds = _consume_where_params(where_sql or "", p_iter)
            rows = self._query_rows(table, conds)
            if "COUNT(*)" in cols_sql.upper():
                cur._rows = [DictRow({"COUNT(*)": len(rows)})]
                return cur
            m_max = re.match(r"^COALESCE\(MAX\(sort_order\),\s*-1\)\s+AS\s+ms,\s*COALESCE\(MAX\(chunk_index\),\s*-1\)\s+AS\s+mc$", cols_sql.strip(), flags=re.I)
            if m_max:
                ms = max([int(r.get("sort_order", -1)) for r in rows], default=-1)
                mc = max([int(r.get("chunk_index", -1)) for r in rows], default=-1)
                cur._rows = [DictRow({"ms": ms, "mc": mc})]
                return cur
            if order_sql:
                rows = _sort_rows(rows, order_sql)
            if limit_sql:
                rows = rows[: int(limit_sql)]
            if cols_sql.strip() == "*":
                cur._rows = [DictRow(r) for r in rows]
            elif cols_sql.strip() == "1":
                cur._rows = [DictRow({"1": 1}) for _ in rows]
            else:
                cols = [c.strip().split()[-1] for c in _split_top_level_csv(cols_sql)]
                cur._rows = [DictRow({c: r.get(c) for c in cols}) for r in rows]
            return cur

        # INSERT
        if upper.startswith("INSERT INTO "):
            m = re.match(
                r"^INSERT\s+INTO\s+(\w+)\s*\((.*?)\)\s+VALUES\s*\((.*?)\)(?:\s+ON\s+CONFLICT\((\w+)\)\s+DO\s+UPDATE\s+SET\s+(.*))?$",
                norm_sql,
                flags=re.I,
            )
            if not m:
                raise ValueError(f"Unsupported Firestore INSERT query: {norm_sql}")
            table, cols_sql, vals_sql, conflict_col, _ = m.groups()
            cols = [c.strip() for c in _split_top_level_csv(cols_sql)]
            vals = [_eval_token(v, p_iter) for v in _split_top_level_csv(vals_sql)]
            row = dict(TABLE_DEFAULTS.get(table, {}))
            for c, v in zip(cols, vals):
                row[c] = v
            if table in AUTOINC_TABLES and "id" not in row:
                nid = self._next_id(table)
                row["id"] = nid
                cur.lastrowid = nid
            elif "id" in row:
                cur.lastrowid = row["id"]
            if conflict_col and table == "app_settings":
                self._save_row(table, row)
            else:
                self._save_row(table, row)
            cur.rowcount = 1
            return cur

        # UPDATE
        if upper.startswith("UPDATE "):
            m = re.match(
                r"^UPDATE\s+(\w+)\s+SET\s+(.*?)(?:\s+WHERE\s+(.*))?$",
                norm_sql,
                flags=re.I,
            )
            if not m:
                raise ValueError(f"Unsupported Firestore UPDATE query: {norm_sql}")
            table, set_sql, where_sql = m.groups()
            assigns: list[tuple[str, str, Any]] = []
            for item in _split_top_level_csv(set_sql):
                col, rhs = [x.strip() for x in item.split("=", 1)]
                m_inc = re.match(r"^(\w+)\s*\+\s*1$", rhs)
                if m_inc:
                    assigns.append((col, "INC", m_inc.group(1)))
                elif re.match(r"^CASE\s+WHEN\s+COALESCE\(error_message", rhs, flags=re.I):
                    assigns.append((col, "ERR_CASE", None))
                elif re.match(r"^COALESCE\(finished_at,\s*\?\)$", rhs, flags=re.I):
                    assigns.append((col, "COALESCE_PARAM", next(p_iter)))
                elif re.fullmatch(r"[A-Za-z_]\w*", rhs) and rhs.upper() != "NULL":
                    assigns.append((col, "COPY_COL", rhs))
                else:
                    assigns.append((col, "VAL", _eval_token(rhs, p_iter)))
            conds = _consume_where_params(where_sql or "", p_iter)
            rows = self._query_rows(table, conds)
            for r in rows:
                for col, kind, val in assigns:
                    if kind == "VAL":
                        r[col] = val
                    elif kind == "COPY_COL":
                        r[col] = r.get(val)
                    elif kind == "INC":
                        r[col] = int(r.get(val) or 0) + 1
                    elif kind == "COALESCE_PARAM":
                        r[col] = r.get(col) or val
                    elif kind == "ERR_CASE":
                        r[col] = r.get("error_message") or "Processing interrupted by application restart."
                self._save_row(table, r)
            cur.rowcount = len(rows)
            return cur

        # DELETE
        if upper.startswith("DELETE FROM "):
            m = re.match(r"^DELETE\s+FROM\s+(\w+)(?:\s+WHERE\s+(.*))?$", norm_sql, flags=re.I)
            if not m:
                raise ValueError(f"Unsupported Firestore DELETE query: {norm_sql}")
            table, where_sql = m.groups()
            conds = _consume_where_params(where_sql or "", p_iter)
            rows = self._query_rows(table, conds)
            for r in rows:
                self._delete_row(table, r)
                # Replicate SQLite ON DELETE CASCADE / SET NULL
                if table == "lectures":
                    lid = r.get("id")
                    for child_tbl in ("processing_jobs", "transcript_segments", "lecture_diagrams"):
                        for ch in self._query_rows(child_tbl, [("lecture_id", "=", lid)]):
                            self._delete_row(child_tbl, ch)
                    notes = self._query_rows("lecture_notes", [("lecture_id", "=", lid)])
                    note_ids = [n.get("id") for n in notes if n.get("id") is not None]
                    for n in notes:
                        self._delete_row("lecture_notes", n)
                    for nid in note_ids:
                        for rev in self._query_rows("note_revisions", [("note_id", "=", nid)]):
                            self._delete_row("note_revisions", rev)
                elif table == "lecture_notes":
                    nid = r.get("id")
                    for rev in self._query_rows("note_revisions", [("note_id", "=", nid)]):
                        self._delete_row("note_revisions", rev)
                    for d in self._query_rows("lecture_diagrams", [("attached_note_id", "=", nid)]):
                        d["attached_note_id"] = None
                        self._save_row("lecture_diagrams", d)
            cur.rowcount = len(rows)
            return cur

        raise ValueError(f"Unsupported Firestore SQL operation: {norm_sql}")

    def executescript(self, _script: str) -> None:
        return None

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None

    def close(self) -> None:
        return None

    def __enter__(self) -> "FirestoreConnection":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


def build_firestore_client(project_id: str = "", database_id: str = "") -> Any:
    from google.cloud import firestore  # type: ignore

    kwargs: dict[str, Any] = {}
    if project_id.strip():
        kwargs["project"] = project_id.strip()
    if database_id.strip():
        kwargs["database"] = database_id.strip()
    return firestore.Client(**kwargs)
