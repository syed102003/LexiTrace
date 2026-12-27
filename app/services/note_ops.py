"""Serialization and note/diagram manipulation helpers keeping Flask routes concise."""

from __future__ import annotations

import json
from typing import Any

from ..config import ALL_TRANSLATION_LANGUAGES, SUPPORTED_LANGUAGES
from ..db import utc_now_iso
from .guards import assess_note_risks, extract_math_terms, extract_preserved_terms
from .stub_providers import fmt_timestamp


def parse_json_field(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def serialize_lecture(row) -> dict[str, Any]:
    d = dict(row)
    d["has_video_track"] = bool(d.get("has_video_track", 0))
    d["is_sample_demo"] = bool(d.get("is_sample_demo", 0))
    d["stage_telemetry"] = parse_json_field(d.pop("stage_telemetry_json", "{}"), {})
    d["selected_languages"] = parse_json_field(d.pop("selected_languages_json", '["en"]'), ["en"])
    d["primary_language"] = str(d.get("primary_language") or "en")
    d["note_template"] = str(d.get("note_template") or "auto")
    raw_tc = d.get("target_note_count")
    d["target_note_count"] = 5 if raw_tc is None else int(raw_tc)
    d["processing_options"] = parse_json_field(d.pop("processing_options_json", "{}"), {})
    d["transcript_dirty"] = bool(d.get("transcript_dirty", 0))
    d["hardware_profile"] = parse_json_field(d.pop("hardware_profile_json", "{}"), {})
    d["document_order"] = parse_json_field(d.pop("document_order_json", "[]"), [])
    d["export_history"] = parse_json_field(d.pop("export_history_json", "[]"), [])
    d["document_title"] = d.get("document_title") or d.get("title", "")
    return d


def serialize_job(row) -> dict[str, Any]:
    d = dict(row)
    d["stage_log"] = parse_json_field(d.pop("stage_log_json", "[]"), [])
    return d


def serialize_segment(row) -> dict[str, Any]:
    d = dict(row)
    d["needs_audio_check"] = bool(d.get("needs_audio_check", 0))
    d["user_edited"] = bool(d.get("user_edited", 0)) or (d.get("edited_text") != d.get("asr_text"))
    d["orig_start_sec"] = float(d.get("orig_start_sec") or d.get("start_sec") or 0.0)
    d["orig_end_sec"] = float(d.get("orig_end_sec") or d.get("end_sec") or 0.0)
    return d


def normalize_note_translations(row_dict: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Unify legacy hi/ur columns with 6-language translations_json cleanly."""
    tr_map = parse_json_field(row_dict.get("translations_json"), {})
    if not isinstance(tr_map, dict):
        tr_map = {}

    def _sync_legacy(lk: str, text_col: str, stale_col: str, edit_col: str) -> None:
        entry = dict(tr_map.get(lk) or {})
        legacy_txt = str(row_dict.get(text_col) or "")
        if not entry.get("text") and legacy_txt:
            entry["text"] = legacy_txt
        if entry.get("text") or legacy_txt:
            entry.setdefault("nllb_code", SUPPORTED_LANGUAGES[lk]["nllb_code"])
            entry["stale"] = bool(row_dict.get(stale_col, entry.get("stale", False)))
            entry["user_edited"] = bool(row_dict.get(edit_col, entry.get("user_edited", False)))
            tr_map[lk] = entry

    _sync_legacy("hi", "hindi_translation", "translation_stale_hi", "user_edited_hi")
    _sync_legacy("ur", "urdu_translation", "translation_stale_ur", "user_edited_ur")
    return tr_map


def serialize_note(row) -> dict[str, Any]:
    d = dict(row)
    d["risk_flags"] = parse_json_field(d.pop("risk_flags_json", "[]"), [])
    d["terminology_terms"] = parse_json_field(d.pop("terminology_terms_json", "[]"), [])
    preserved = parse_json_field(d.pop("preserved_terms_json", "[]"), [])
    if not preserved:
        preserved = extract_preserved_terms(f"{d.get('source_asr_excerpt', '')}\n{d.get('english_note', '')}")
    d["preserved_terms"] = preserved
    d["translation_metrics"] = parse_json_field(d.pop("translation_metrics_json", "{}"), {})
    d["translations"] = normalize_note_translations(d)
    d.pop("translations_json", None)
    d["note_title"] = d.get("note_title") or f"Section {int(d.get('chunk_index', 0)) + 1}"
    d["section_type"] = str(d.get("section_type") or "topic")
    raw_html = str(d.get("content_html") or "").strip()
    if not raw_html:
        from .study_notes import markdown_to_study_html

        raw_html = markdown_to_study_html(d.get("english_note") or "")
    d["content_html"] = raw_html
    d["is_ai_suggested"] = bool(d.get("is_ai_suggested", 1))
    d["needs_review"] = bool(d.get("needs_review", 0))
    d["sort_order"] = int(d.get("sort_order", d.get("chunk_index", 0)))
    for k in (
        "is_selected",
        "user_edited_en",
        "user_edited_hi",
        "user_edited_ur",
        "translation_stale_hi",
        "translation_stale_ur",
    ):
        d[k] = bool(d.get(k, 0))
    return d


def serialize_diagram(row) -> dict[str, Any]:
    d = dict(row)
    d["objects"] = parse_json_field(d.pop("objects_json", "[]"), [])
    d["is_selected"] = bool(d.get("is_selected", 1))
    d["suggestion_status"] = str(d.get("suggestion_status") or "accepted")
    raw_ts = d.get("timestamp_sec")
    d["timestamp_sec"] = float(raw_ts) if raw_ts is not None else None
    lbl = str(d.get("timestamp_label") or "").strip()
    if not lbl and d["timestamp_sec"] is not None:
        sec_i = max(0, int(round(d["timestamp_sec"])))
        hrs, rem = divmod(sec_i, 3600)
        mins, rem_s = divmod(rem, 60)
        lbl = f"{hrs:02d}:{mins:02d}:{rem_s:02d}" if hrs > 0 else f"{mins:02d}:{rem_s:02d}"
    d["timestamp_label"] = lbl
    return d


def build_sample_note_translations_json(note: dict[str, Any], now: str) -> dict[str, dict[str, Any]]:
    col_map = {
        "hi": "hindi_translation",
        "ur": "urdu_translation",
        "kn": "kannada_translation",
        "ta": "tamil_translation",
        "ml": "malayalam_translation",
    }
    tr_json: dict[str, dict[str, Any]] = {}
    for lk in ALL_TRANSLATION_LANGUAGES:
        txt = str(note.get(col_map[lk]) or "").strip()
        if txt:
            tr_json[lk] = {
                "text": txt,
                "nllb_code": SUPPORTED_LANGUAGES[lk]["nllb_code"],
                "stale": False,
                "user_edited": False,
                "model_info": "SYNTHETIC_SAMPLE_TEST_DATA",
                "updated_at": now,
            }
    return tr_json


def recompute_note_risks_and_sync_cols(
    source_excerpt: str,
    english_note: str,
    tr_map: dict[str, dict[str, Any]],
    *,
    asr_uncertainty_flag: str = "Clean",
    has_video_track: bool = False,
) -> tuple[list[dict], str, dict]:
    hi_entry = tr_map.get("hi") or {}
    ur_entry = tr_map.get("ur") or {}
    extra = {
        lk: {
            "text": entry.get("text", ""),
            "hit_max_new_tokens": bool(entry.get("hit_max_new_tokens", False)),
            "natural_eos": bool(entry.get("natural_eos", True)),
        }
        for lk, entry in tr_map.items()
        if lk not in {"hi", "ur"} and entry.get("text") is not None
    }
    return assess_note_risks(
        source_excerpt,
        english_note,
        hi_entry.get("text") if hi_entry.get("text") is not None else None,
        ur_entry.get("text") if ur_entry.get("text") is not None else None,
        asr_uncertainty_flag=asr_uncertainty_flag,
        has_video_track=has_video_track,
        hi_hit_cap=bool(hi_entry.get("hit_max_new_tokens", False)),
        hi_natural_eos=bool(hi_entry.get("natural_eos", True)),
        ur_hit_cap=bool(ur_entry.get("hit_max_new_tokens", False)),
        ur_natural_eos=bool(ur_entry.get("natural_eos", True)),
        extra_translations=extra,
    )


def merge_note_rows(db, lecture_id: int, note_ids: list[int], has_video: bool) -> dict[str, Any]:
    """Combine multiple active notes into a single consolidated note preserving provenance and timestamps."""
    if len(note_ids) < 2:
        raise ValueError("Select at least 2 notes to combine.")
    placeholders = ",".join("?" for _ in note_ids)
    rows = db.execute(
        f"SELECT * FROM lecture_notes WHERE lecture_id = ? AND id IN ({placeholders}) AND note_status = 'active' ORDER BY sort_order, chunk_index, id",
        [lecture_id, *note_ids],
    ).fetchall()
    if len(rows) < 2:
        raise ValueError("At least 2 active notes from this lecture are required to combine.")

    first = rows[0]
    seg_ids: list[str] = []
    seen_segs: set[str] = set()
    excerpts: list[str] = []
    en_parts: list[str] = []
    merged_tr: dict[str, dict[str, Any]] = {}
    now = utc_now_iso()

    for r in rows:
        for sid in str(r["source_segment_ids"] or "").split(","):
            s_clean = sid.strip()
            if s_clean and s_clean not in seen_segs:
                seen_segs.add(s_clean)
                seg_ids.append(s_clean)
        if r["source_asr_excerpt"]:
            excerpts.append(str(r["source_asr_excerpt"]).strip())
        if r["english_note"]:
            en_parts.append(str(r["english_note"]).strip())
        r_tr = normalize_note_translations(dict(r))
        for lk, entry in r_tr.items():
            txt = str(entry.get("text") or "").strip()
            if not txt:
                continue
            cur = merged_tr.setdefault(
                lk,
                {
                    "text": "",
                    "nllb_code": SUPPORTED_LANGUAGES[lk]["nllb_code"],
                    "stale": False,
                    "user_edited": False,
                    "updated_at": now,
                },
            )
            cur["text"] = f"{cur['text']}\n{txt}".strip()
            cur["stale"] = bool(cur["stale"] or entry.get("stale"))
            cur["user_edited"] = bool(cur["user_edited"] or entry.get("user_edited"))

    start_sec = min(float(r["start_sec"]) for r in rows)
    end_sec = max(float(r["end_sec"]) for r in rows)
    combined_src = "\n".join(excerpts)
    combined_en = "\n".join(en_parts)
    combined_title = " + ".join(str(r["note_title"] or f"Note {int(r['chunk_index']) + 1}") for r in rows[:2])
    if len(rows) > 2:
        combined_title += f" (+{len(rows) - 2})"

    risks, auto_prov, tr_metrics = recompute_note_risks_and_sync_cols(
        combined_src, combined_en, merged_tr, has_video_track=has_video
    )
    hi_entry = merged_tr.get("hi") or {}
    ur_entry = merged_tr.get("ur") or {}

    db.execute(
        """
        UPDATE lecture_notes
        SET note_title = ?, source_segment_ids = ?, start_sec = ?, end_sec = ?, timestamp_range = ?,
            source_asr_excerpt = ?, english_note = ?, hindi_translation = ?, urdu_translation = ?,
            translations_json = ?, terminology_terms_json = ?, preserved_terms_json = ?,
            translation_metrics_json = ?, user_edited_en = 1,
            user_edited_hi = ?, user_edited_ur = ?, translation_stale_hi = ?, translation_stale_ur = ?,
            risk_flags_json = ?, error_provenance = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            combined_title,
            ",".join(seg_ids),
            start_sec,
            end_sec,
            f"{fmt_timestamp(start_sec)}-{fmt_timestamp(end_sec)}",
            combined_src,
            combined_en,
            hi_entry.get("text", ""),
            ur_entry.get("text", ""),
            json.dumps(merged_tr, ensure_ascii=False),
            json.dumps(extract_math_terms(combined_src), ensure_ascii=False),
            json.dumps(extract_preserved_terms(f"{combined_src}\n{combined_en}"), ensure_ascii=False),
            json.dumps(tr_metrics, ensure_ascii=False),
            1 if hi_entry.get("user_edited") else 0,
            1 if ur_entry.get("user_edited") else 0,
            1 if hi_entry.get("stale") else 0,
            1 if ur_entry.get("stale") else 0,
            json.dumps(risks, ensure_ascii=False),
            auto_prov,
            now,
            first["id"],
        ),
    )
    other_ids = [r["id"] for r in rows[1:]]
    other_ph = ",".join("?" for _ in other_ids)
    db.execute(f"UPDATE lecture_diagrams SET attached_note_id = ? WHERE attached_note_id IN ({other_ph})", [first["id"], *other_ids])
    db.execute(f"UPDATE lecture_notes SET note_status = 'deleted', is_selected = 0, updated_at = ? WHERE id IN ({other_ph})", [now, *other_ids])
    db.commit()
    return serialize_note(db.execute("SELECT * FROM lecture_notes WHERE id = ?", (first["id"],)).fetchone())
