"""Export lecture transcripts and multilingual notes to Markdown, JSON, and TXT (Stage 10)."""

import json


def export_lecture_bundle(
    lecture: dict,
    segments: list[dict],
    notes: list[dict],
    fmt: str,
    selected_only: bool = True,
) -> tuple[str, str, str]:
    """Return (content, mimetype, file_extension) for 'md', 'json', or 'txt' exports."""
    filtered_notes = [n for n in notes if n["note_status"] == "active" and (not selected_only or n["is_selected"])]
    fmt_clean = fmt.lower().strip()

    if fmt_clean == "json":
        payload = {
            "lecture": lecture,
            "export_scope": "selected_active_notes" if selected_only else "all_active_notes",
            "note_count": len(filtered_notes),
            "transcript_segments": segments,
            "notes": filtered_notes,
        }
        return json.dumps(payload, indent=2, ensure_ascii=False), "application/json; charset=utf-8", "json"

    src_meta = lecture.get("normalized_url") or lecture.get("source_filename", "")

    if fmt_clean == "txt":
        lines = [
            f"LEXITRACE EXPORT — {lecture['title']} ({lecture['course_tag']})",
            f"Intake: {lecture.get('intake_mode', 'file_upload')} | Platform: {lecture.get('source_platform', 'local_upload')} | Source: {src_meta}",
            f"Backend mode: {lecture['backend_mode']} | Sample demo: {bool(lecture['is_sample_demo'])}",
            f"Notice: {lecture['notes_disclaimer']}" if lecture.get("notes_disclaimer") else "",
            f"Notes included: {len(filtered_notes)} ({'Selected only' if selected_only else 'All active'})",
            "=" * 72,
            "",
        ]
        for n in filtered_notes:
            lines.extend([
                f"[Chunk {n['chunk_index']:02d} | {n['timestamp_range']}] Provenance: {n['error_provenance']} | Verification: {n.get('verification_state', 'unreviewed_heuristic')}",
                f"Source ASR: {n['source_asr_excerpt']}",
                "English Notes:",
                n["english_note"],
                f"Hindi Translation{' [STALE]' if n['translation_stale_hi'] else ''}:",
                n["hindi_translation"],
                f"Urdu Translation{' [STALE]' if n['translation_stale_ur'] else ''}:",
                n["urdu_translation"],
                "-" * 60,
                "",
            ])
        return "\n".join(lines), "text/plain; charset=utf-8", "txt"

    if fmt_clean == "md":
        lines = [
            f"# {lecture['title']}",
            "",
            f"- **Course:** `{lecture['course_tag']}`",
            f"- **Intake / Platform:** `{lecture.get('intake_mode', 'file_upload')}` (`{lecture.get('source_platform', 'local_upload')}`)",
            f"- **Source Reference:** `{src_meta}`",
            f"- **Backend Mode:** `{lecture['backend_mode']}` (`is_sample_demo={bool(lecture['is_sample_demo'])}`)",
            f"- **Export Scope:** `{'Selected active notes' if selected_only else 'All active notes'}` ({len(filtered_notes)} notes)",
            "",
        ]
        if lecture.get("notes_disclaimer"):
            lines.extend([f"> **System Notice:** {lecture['notes_disclaimer']}", ""])
        for n in filtered_notes:
            flags = [f["code"] for f in n.get("risk_flags", [])]
            lines.extend([
                f"## Note {n['chunk_index'] + 1} (`{n['timestamp_range']}`)",
                "",
                f"- **Verification State:** `{n.get('verification_state', 'unreviewed_heuristic')}` | **Error Provenance:** `{n['error_provenance']}`"
                + (f" | **Heuristic Warnings:** `{', '.join(flags)}`" if flags else ""),
                f"- **Source ASR Excerpt:** {n['source_asr_excerpt']}",
                "",
                "### English Notes",
                n["english_note"],
                "",
                f"### Hindi Translation (`hin_Deva`){' — STALE' if n['translation_stale_hi'] else ''}",
                n["hindi_translation"],
                "",
                f"### Urdu Translation (`urd_Arab`, RTL){' — STALE' if n['translation_stale_ur'] else ''}",
                f"<div dir=\"rtl\" lang=\"ur\">\n\n{n['urdu_translation']}\n\n</div>",
                "",
                "---",
                "",
            ])
        return "\n".join(lines), "text/markdown; charset=utf-8", "md"

    raise ValueError(f"Unsupported export format: {fmt!r}")
