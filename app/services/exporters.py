"""Export lecture transcripts, multilingual notes, and visual diagrams to PDF, MD, JSON, and TXT (Stage 10)."""

import json
from pathlib import Path
from typing import Any

from ..config import SUPPORTED_LANGUAGES
from .pdf_exporter import export_lecture_pdf


def export_lecture_bundle(
    lecture: dict,
    segments: list[dict],
    notes: list[dict],
    fmt: str,
    selected_only: bool = True,
    diagrams: list[dict[str, Any]] | None = None,
    languages: list[str] | None = None,
    language: str | None = None,
    images_dir: Path | None = None,
    storage: Any = None,
) -> tuple[str | bytes, str, str]:
    """Return (content, mimetype, file_extension) for 'pdf', 'md', 'json', or 'txt' exports."""
    diagrams = diagrams or []
    filtered_notes = [n for n in notes if n["note_status"] == "active" and (not selected_only or n["is_selected"])]
    filtered_diags = [d for d in diagrams if not selected_only or d.get("is_selected", True)]
    fmt_clean = fmt.lower().strip()

    if fmt_clean == "pdf":
        pdf_bytes = export_lecture_pdf(
            lecture,
            segments,
            notes,
            diagrams=diagrams,
            selected_only=selected_only,
            languages=languages,
            language=language,
            images_dir=images_dir,
            storage=storage,
        )
        return pdf_bytes, "application/pdf", "pdf"

    active_langs = languages or lecture.get("selected_languages") or ["en", "hi", "ur"]
    active_langs = [l for l in active_langs if l in SUPPORTED_LANGUAGES]
    if "en" not in active_langs:
        active_langs = ["en", *active_langs]

    if fmt_clean == "json":
        payload = {
            "lecture": lecture,
            "export_scope": "selected_active_notes" if selected_only else "all_active_notes",
            "selected_languages": active_langs,
            "note_count": len(filtered_notes),
            "diagram_count": len(filtered_diags),
            "transcript_segments": segments,
            "notes": filtered_notes,
            "diagrams": filtered_diags,
        }
        return json.dumps(payload, indent=2, ensure_ascii=False), "application/json; charset=utf-8", "json"

    src_meta = lecture.get("normalized_url") or lecture.get("source_filename", "")
    doc_title = lecture.get("document_title") or lecture["title"]

    def _note_lang_text(n: dict, lk: str) -> tuple[str, bool, bool]:
        tr = (n.get("translations") or {}).get(lk)
        if isinstance(tr, dict):
            return str(tr.get("text") or ""), bool(tr.get("stale")), bool(tr.get("user_edited"))
        if lk == "hi":
            return str(n.get("hindi_translation") or ""), bool(n.get("translation_stale_hi")), bool(n.get("user_edited_hi"))
        if lk == "ur":
            return str(n.get("urdu_translation") or ""), bool(n.get("translation_stale_ur")), bool(n.get("user_edited_ur"))
        return "", False, False

    if fmt_clean == "txt":
        lines = [
            f"LEXITRACE EXPORT — {doc_title} ({lecture['course_tag']})",
            f"Intake: {lecture.get('intake_mode', 'file_upload')} | Platform: {lecture.get('source_platform', 'local_upload')} | Source: {src_meta}",
            f"Backend mode: {lecture['backend_mode']} | Sample demo: {bool(lecture['is_sample_demo'])}",
            f"Languages: {', '.join(active_langs)}",
            f"Notice: {lecture['notes_disclaimer']}" if lecture.get("notes_disclaimer") else "",
            f"Notes included: {len(filtered_notes)} | Diagrams included: {len(filtered_diags)} ({'Selected only' if selected_only else 'All active'})",
            "=" * 72,
            "",
        ]
        for n in filtered_notes:
            note_hdr = n.get("note_title") or f"Chunk {n['chunk_index']:02d}"
            lines.extend([
                f"[{note_hdr} | {n['timestamp_range']}] Provenance: {n['error_provenance']} | Verification: {n.get('verification_state', 'unreviewed_heuristic')}",
                f"Source ASR: {n['source_asr_excerpt']}",
                "English Notes:",
                n["english_note"],
            ])
            for lk in active_langs:
                if lk == "en":
                    continue
                txt, is_stale, is_edited = _note_lang_text(n, lk)
                if txt:
                    meta = SUPPORTED_LANGUAGES[lk]
                    lines.append(f"{meta['name']} ({meta['nllb_code']}){' [STALE]' if is_stale else ''}{' [EDITED]' if is_edited else ''}:")
                    lines.append(txt)
            lines.extend(["-" * 60, ""])
        for d in filtered_diags:
            lines.extend([
                f"[DIAGRAM: {d.get('title', 'Diagram')} | {d.get('diagram_type', 'concept_map')}]",
                *(f"  - {o.get('type')}: {o.get('text')}" for o in (d.get("objects") or []) if o.get("text")),
                "-" * 60,
                "",
            ])
        return "\n".join(lines), "text/plain; charset=utf-8", "txt"

    if fmt_clean == "md":
        lines = [
            f"# {doc_title}",
            "",
            f"- **Course:** `{lecture['course_tag']}`",
            f"- **Intake / Platform:** `{lecture.get('intake_mode', 'file_upload')}` (`{lecture.get('source_platform', 'local_upload')}`)",
            f"- **Source Reference:** `{src_meta}`",
            f"- **Backend Mode:** `{lecture['backend_mode']}` (`is_sample_demo={bool(lecture['is_sample_demo'])}`)",
            f"- **Languages:** `{', '.join(active_langs)}`",
            f"- **Export Scope:** `{'Selected active notes' if selected_only else 'All active notes'}` ({len(filtered_notes)} notes, {len(filtered_diags)} diagrams)",
            "",
        ]
        if lecture.get("notes_disclaimer"):
            lines.extend([f"> **System Notice:** {lecture['notes_disclaimer']}", ""])
        for n in filtered_notes:
            flags = [f["code"] for f in n.get("risk_flags", [])]
            raw_hdr = str(n.get("note_title") or "").strip()
            note_hdr = raw_hdr if raw_hdr.startswith("Note ") else f"Note {n['chunk_index'] + 1}" + (f": {raw_hdr}" if raw_hdr else "")
            lines.extend([
                f"## {note_hdr} (`{n['timestamp_range']}`)",
                "",
                f"- **Verification State:** `{n.get('verification_state', 'unreviewed_heuristic')}` | **Error Provenance:** `{n['error_provenance']}`"
                + (f" | **Heuristic Warnings:** `{', '.join(flags)}`" if flags else ""),
                f"- **Source ASR Excerpt:** {n['source_asr_excerpt']}",
                "",
                "### English Notes",
                n["english_note"],
                "",
            ])
            for lk in active_langs:
                if lk == "en":
                    continue
                txt, is_stale, _ = _note_lang_text(n, lk)
                if not txt:
                    continue
                meta = SUPPORTED_LANGUAGES[lk]
                lines.append(f"### {meta['name']} Translation (`{meta['nllb_code']}`){' — STALE' if is_stale else ''}")
                if meta["dir"] == "rtl":
                    lines.append(f"<div dir=\"rtl\" lang=\"{lk}\">\n\n{txt}\n\n</div>")
                else:
                    lines.append(txt)
                lines.append("")
            lines.extend(["---", ""])
        for d in filtered_diags:
            lines.extend([
                f"## Visual Diagram: {d.get('title', 'Diagram')} (`{d.get('diagram_type', 'concept_map')}`)",
                "",
                d.get("svg_snapshot") or "",
                "",
                "---",
                "",
            ])
        return "\n".join(lines), "text/markdown; charset=utf-8", "md"

    raise ValueError(f"Unsupported export format: {fmt!r}")
