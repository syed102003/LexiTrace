"""Read-only structural parity and automated telemetry audit for Stage C outputs."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata

from stage_c_schema import (
    MANIFEST_PATH,
    compute_chunks_sha256,
    load_manifest_primary_lectures,
    write_csv_rows,
)

DEFAULT_DRIVE_LECTURES_ROOT = Path(r"G:\My Drive\LexiTrace_StageC\lectures")
LEGACY_WORD_RE = re.compile(r"\w+", re.UNICODE)
TERMINAL_PUNCT_CHARS = ".!?।۔\"')]"


def tokenize_unicode_words(text: str) -> list[str]:
    """Tokenize text while keeping Unicode combining marks (e.g., Devanagari matras) attached to words."""
    tokens: list[str] = []
    current: list[str] = []
    for ch in text.lower():
        if ch.isalnum() or ch == "_" or unicodedata.category(ch).startswith("M"):
            current.append(ch)
        elif current:
            tokens.append("".join(current))
            current.clear()
    if current:
        tokens.append("".join(current))
    return tokens


def _check_repetition_from_tokens(tokens: list[str]) -> bool:
    if len(tokens) < 12:
        return False
    ngrams = [tuple(tokens[i : i + 4]) for i in range(len(tokens) - 3)]
    if ngrams and Counter(ngrams).most_common(1)[0][1] >= 3:
        return True
    if len(tokens) >= 20 and len(set(tokens)) / len(tokens) < 0.35:
        return True
    return False


def detect_repetition_signal_unicode(text: str) -> bool:
    """Unicode-aware repetition heuristic preserving Devanagari and Arabic/Urdu combining marks."""
    return _check_repetition_from_tokens(tokenize_unicode_words(text))


def detect_repetition_signal_legacy_regex(text: str) -> bool:
    """Legacy regex heuristic (re '\\w+'); UNRELIABLE on Devanagari due to combining-mark splitting."""
    return _check_repetition_from_tokens(LEGACY_WORD_RE.findall(text.lower()))


def analyze_text_telemetry(text: str) -> dict:
    """Compute surface diagnostic metrics strictly separate from semantic accuracy."""
    stripped = text.strip()
    words = stripped.split()
    return {
        "word_count": len(words),
        "char_count": len(stripped),
        "is_empty": len(words) == 0,
        "is_short_collapse_le15w": 0 < len(words) <= 15,
        "missing_terminal_punct": bool(stripped) and stripped[-1] not in TERMINAL_PUNCT_CHARS,
        "has_repetition_signal": detect_repetition_signal_unicode(stripped),
        "has_repetition_signal_legacy_regex_unreliable": detect_repetition_signal_legacy_regex(stripped),
    }


def extract_chunk_list(chunks_obj) -> list[str]:
    """Normalize chunks_input.json whether formatted as a dict or raw list."""
    if isinstance(chunks_obj, dict) and isinstance(chunks_obj.get("chunks"), list):
        raw = chunks_obj["chunks"]
    elif isinstance(chunks_obj, list):
        raw = chunks_obj
    else:
        raise ValueError("Unsupported chunks_input.json structure")
    if raw and isinstance(raw[0], dict):
        return [str(item.get("source_text", item.get("text", ""))) for item in raw]
    return [str(x) for x in raw]


def _extract_gen_flags(chunk_obj: dict) -> tuple[int | None, int | None, bool | None, bool | None]:
    in_tok = chunk_obj.get("input_tokens")
    out_tok = chunk_obj.get("output_tokens")
    hit_cap = chunk_obj.get("hit_max_new_tokens")
    nat_eos = chunk_obj.get("natural_eos")
    return (
        int(in_tok) if in_tok is not None else None,
        int(out_tok) if out_tok is not None else None,
        bool(hit_cap) if hit_cap is not None else None,
        bool(nat_eos) if nat_eos is not None else None,
    )


def audit_single_lecture(
    lecture_meta: dict,
    lecture_dir: Path,
    require_media_stat: bool = True,
) -> tuple[dict, list[dict]]:
    """Verify structural parity and collect chunk telemetry for one lecture read-only."""
    lid = lecture_meta["lecture_id"]
    errors = []

    if require_media_stat:
        mp4_p = lecture_dir / "source.mp4"
        wav_p = lecture_dir / "audio_16k_mono.wav"
        if not mp4_p.is_file():
            errors.append("missing source.mp4")
        elif mp4_p.stat().st_size != int(lecture_meta["mp4_size_bytes"]):
            errors.append(
                f"source.mp4 byte mismatch: {mp4_p.stat().st_size} != {lecture_meta['mp4_size_bytes']}"
            )
        if not wav_p.is_file() or wav_p.stat().st_size <= 44:
            errors.append("missing or invalid audio_16k_mono.wav")

    asr_p = lecture_dir / "asr.json"
    chk_p = lecture_dir / "chunks_input.json"
    sum_p = lecture_dir / "summary_en.json"
    hi_p = lecture_dir / "translation_hi.json"
    ur_p = lecture_dir / "translation_ur.json"
    log_p = lecture_dir / "execution_log.json"

    for name, p in (
        ("asr.json", asr_p),
        ("chunks_input.json", chk_p),
        ("summary_en.json", sum_p),
        ("translation_hi.json", hi_p),
        ("translation_ur.json", ur_p),
    ):
        if not p.is_file():
            errors.append(f"missing {name}")

    if errors:
        return {
            "lecture_id": lid,
            "slug": lecture_meta["slug"],
            "course": lecture_meta["code"],
            "domain_group": lecture_meta["domain_group"],
            "structural_pass": False,
            "errors": errors,
        }, []

    asr_data = json.loads(asr_p.read_text(encoding="utf-8"))
    chk_data = json.loads(chk_p.read_text(encoding="utf-8"))
    sum_data = json.loads(sum_p.read_text(encoding="utf-8"))
    hi_data = json.loads(hi_p.read_text(encoding="utf-8"))
    ur_data = json.loads(ur_p.read_text(encoding="utf-8"))
    exec_log = json.loads(log_p.read_text(encoding="utf-8")) if log_p.is_file() else {}

    chunks = extract_chunk_list(chk_data)
    computed_sha = compute_chunks_sha256(chunks)
    if isinstance(chk_data, dict) and chk_data.get("inputs_sha256"):
        if chk_data["inputs_sha256"] != computed_sha:
            errors.append("chunks_input inputs_sha256 mismatch")

    sum_chunks = sum_data.get("chunks", [])
    hi_chunks = hi_data.get("chunks", [])
    ur_chunks = ur_data.get("chunks", [])

    if not (len(chunks) == len(sum_chunks) == len(hi_chunks) == len(ur_chunks)):
        errors.append(
            f"chunk count mismatch: chunks={len(chunks)}, sum={len(sum_chunks)}, hi={len(hi_chunks)}, ur={len(ur_chunks)}"
        )

    chunk_rows = []
    if not errors:
        for i, src in enumerate(chunks):
            sc = sum_chunks[i]
            hc = hi_chunks[i]
            uc = ur_chunks[i]
            if sc.get("index") != i or hc.get("index") != i or uc.get("index") != i:
                errors.append(f"chunk index gap at {i}")
            if sc.get("source_text") != src:
                errors.append(f"summary_en source_text mismatch at chunk {i}")
            notes_en = sc.get("notes", "")
            if hc.get("english_notes") != notes_en:
                errors.append(f"translation_hi english_notes mismatch at chunk {i}")
            if uc.get("english_notes") != notes_en:
                errors.append(f"translation_ur english_notes mismatch at chunk {i}")

            hi_txt = hc.get("translation", "")
            ur_txt = uc.get("translation", "")
            qt = analyze_text_telemetry(notes_en)
            ht = analyze_text_telemetry(hi_txt)
            ut = analyze_text_telemetry(ur_txt)

            en_in_t, en_out_t, en_cap, en_eos = _extract_gen_flags(sc)
            hi_in_t, hi_out_t, hi_cap, hi_eos = _extract_gen_flags(hc)
            ur_in_t, ur_out_t, ur_cap, ur_eos = _extract_gen_flags(uc)

            chunk_rows.append(
                {
                    "lecture_id": lid,
                    "course": lecture_meta["code"],
                    "domain_group": lecture_meta["domain_group"],
                    "chunk_index": i,
                    "chunk_uid": f"{lid}#{i:02d}",
                    "source_words": len(src.split()),
                    "summary_en_words": qt["word_count"],
                    "summary_en_empty": qt["is_empty"],
                    "summary_en_short_le15w": qt["is_short_collapse_le15w"],
                    "summary_en_missing_punct": qt["missing_terminal_punct"],
                    "summary_en_rep_flag": qt["has_repetition_signal"],
                    "summary_en_input_tokens": "" if en_in_t is None else en_in_t,
                    "summary_en_output_tokens": "" if en_out_t is None else en_out_t,
                    "summary_en_hit_max_new_tokens": "" if en_cap is None else en_cap,
                    "summary_en_natural_eos": "" if en_eos is None else en_eos,
                    "translation_hi_words": ht["word_count"],
                    "translation_hi_empty": ht["is_empty"],
                    "translation_hi_short_le15w": ht["is_short_collapse_le15w"],
                    "translation_hi_missing_punct": ht["missing_terminal_punct"],
                    "translation_hi_rep_flag": ht["has_repetition_signal"],
                    "translation_hi_rep_flag_legacy_regex_unreliable": ht["has_repetition_signal_legacy_regex_unreliable"],
                    "translation_hi_input_tokens": "" if hi_in_t is None else hi_in_t,
                    "translation_hi_output_tokens": "" if hi_out_t is None else hi_out_t,
                    "translation_hi_hit_max_new_tokens": "" if hi_cap is None else hi_cap,
                    "translation_hi_natural_eos": "" if hi_eos is None else hi_eos,
                    "translation_ur_words": ut["word_count"],
                    "translation_ur_empty": ut["is_empty"],
                    "translation_ur_short_le15w": ut["is_short_collapse_le15w"],
                    "translation_ur_missing_punct": ut["missing_terminal_punct"],
                    "translation_ur_rep_flag": ut["has_repetition_signal"],
                    "translation_ur_rep_flag_legacy_regex_unreliable": ut["has_repetition_signal_legacy_regex_unreliable"],
                    "translation_ur_input_tokens": "" if ur_in_t is None else ur_in_t,
                    "translation_ur_output_tokens": "" if ur_out_t is None else ur_out_t,
                    "translation_ur_hit_max_new_tokens": "" if ur_cap is None else ur_cap,
                    "translation_ur_natural_eos": "" if ur_eos is None else ur_eos,
                }
            )

    summary_rec = {
        "lecture_id": lid,
        "slug": lecture_meta["slug"],
        "course": lecture_meta["code"],
        "domain_group": lecture_meta["domain_group"],
        "structural_pass": len(errors) == 0,
        "errors": errors,
        "asr_words": len(str(asr_data.get("text", "")).split()),
        "chunk_count": len(chunks),
        "inputs_sha256": computed_sha,
        "summary_en_words_total": sum(r["summary_en_words"] for r in chunk_rows),
        "summary_en_empty_chunks": sum(1 for r in chunk_rows if r["summary_en_empty"] is True),
        "summary_en_short_le15w_chunks": sum(1 for r in chunk_rows if r["summary_en_short_le15w"] is True),
        "summary_en_missing_punct_chunks": sum(1 for r in chunk_rows if r["summary_en_missing_punct"] is True),
        "summary_en_rep_flagged_chunks": sum(1 for r in chunk_rows if r["summary_en_rep_flag"] is True),
        "summary_en_hit_max_new_tokens_chunks": sum(1 for r in chunk_rows if r["summary_en_hit_max_new_tokens"] is True),
        "summary_en_non_eos_chunks": sum(1 for r in chunk_rows if r["summary_en_natural_eos"] is False),
        "translation_hi_words_total": sum(r["translation_hi_words"] for r in chunk_rows),
        "translation_hi_empty_chunks": sum(1 for r in chunk_rows if r["translation_hi_empty"] is True),
        "translation_hi_short_le15w_chunks": sum(1 for r in chunk_rows if r["translation_hi_short_le15w"] is True),
        "translation_hi_missing_punct_chunks": sum(1 for r in chunk_rows if r["translation_hi_missing_punct"] is True),
        "translation_hi_rep_flagged_chunks": sum(1 for r in chunk_rows if r["translation_hi_rep_flag"] is True),
        "translation_hi_rep_flagged_chunks_legacy_regex_unreliable": sum(
            1 for r in chunk_rows if r["translation_hi_rep_flag_legacy_regex_unreliable"] is True
        ),
        "translation_hi_hit_max_new_tokens_chunks": sum(1 for r in chunk_rows if r["translation_hi_hit_max_new_tokens"] is True),
        "translation_hi_non_eos_chunks": sum(1 for r in chunk_rows if r["translation_hi_natural_eos"] is False),
        "translation_ur_words_total": sum(r["translation_ur_words"] for r in chunk_rows),
        "translation_ur_empty_chunks": sum(1 for r in chunk_rows if r["translation_ur_empty"] is True),
        "translation_ur_short_le15w_chunks": sum(1 for r in chunk_rows if r["translation_ur_short_le15w"] is True),
        "translation_ur_missing_punct_chunks": sum(1 for r in chunk_rows if r["translation_ur_missing_punct"] is True),
        "translation_ur_rep_flagged_chunks": sum(1 for r in chunk_rows if r["translation_ur_rep_flag"] is True),
        "translation_ur_rep_flagged_chunks_legacy_regex_unreliable": sum(
            1 for r in chunk_rows if r["translation_ur_rep_flag_legacy_regex_unreliable"] is True
        ),
        "translation_ur_hit_max_new_tokens_chunks": sum(1 for r in chunk_rows if r["translation_ur_hit_max_new_tokens"] is True),
        "translation_ur_non_eos_chunks": sum(1 for r in chunk_rows if r["translation_ur_natural_eos"] is False),
        "has_execution_log": bool(exec_log),
    }
    return summary_rec, chunk_rows


def _build_corpus_summary(lecture_summaries: list[dict], chunk_rows: list[dict]) -> dict:
    def _uids(col: str, target=True) -> list[str]:
        return [r["chunk_uid"] for r in chunk_rows if r.get(col) is target]

    return {
        "word_totals": {
            "asr_words": sum(r.get("asr_words", 0) for r in lecture_summaries),
            "source_words": sum(r.get("source_words", 0) for r in chunk_rows),
            "summary_en_words": sum(r.get("summary_en_words", 0) for r in chunk_rows),
            "translation_hi_words": sum(r.get("translation_hi_words", 0) for r in chunk_rows),
            "translation_ur_words": sum(r.get("translation_ur_words", 0) for r in chunk_rows),
        },
        "affected_chunk_ids": {
            "summary_en_empty": _uids("summary_en_empty", True),
            "summary_en_short_le15w": _uids("summary_en_short_le15w", True),
            "summary_en_missing_punct": _uids("summary_en_missing_punct", True),
            "summary_en_rep_flag": _uids("summary_en_rep_flag", True),
            "summary_en_hit_max_new_tokens": _uids("summary_en_hit_max_new_tokens", True),
            "summary_en_non_eos": _uids("summary_en_natural_eos", False),
            "translation_hi_empty": _uids("translation_hi_empty", True),
            "translation_hi_short_le15w": _uids("translation_hi_short_le15w", True),
            "translation_hi_missing_punct": _uids("translation_hi_missing_punct", True),
            "translation_hi_rep_flag_unicode": _uids("translation_hi_rep_flag", True),
            "translation_hi_rep_flag_legacy_regex_unreliable": _uids("translation_hi_rep_flag_legacy_regex_unreliable", True),
            "translation_hi_hit_max_new_tokens": _uids("translation_hi_hit_max_new_tokens", True),
            "translation_hi_non_eos": _uids("translation_hi_natural_eos", False),
            "translation_ur_empty": _uids("translation_ur_empty", True),
            "translation_ur_short_le15w": _uids("translation_ur_short_le15w", True),
            "translation_ur_missing_punct": _uids("translation_ur_missing_punct", True),
            "translation_ur_rep_flag_unicode": _uids("translation_ur_rep_flag", True),
            "translation_ur_rep_flag_legacy_regex_unreliable": _uids("translation_ur_rep_flag_legacy_regex_unreliable", True),
            "translation_ur_hit_max_new_tokens": _uids("translation_ur_hit_max_new_tokens", True),
            "translation_ur_non_eos": _uids("translation_ur_natural_eos", False),
        },
        "affected_chunk_counts": {
            "summary_en_empty": len(_uids("summary_en_empty", True)),
            "summary_en_short_le15w": len(_uids("summary_en_short_le15w", True)),
            "summary_en_missing_punct": len(_uids("summary_en_missing_punct", True)),
            "summary_en_rep_flag": len(_uids("summary_en_rep_flag", True)),
            "summary_en_hit_max_new_tokens": len(_uids("summary_en_hit_max_new_tokens", True)),
            "summary_en_non_eos": len(_uids("summary_en_natural_eos", False)),
            "translation_hi_empty": len(_uids("translation_hi_empty", True)),
            "translation_hi_short_le15w": len(_uids("translation_hi_short_le15w", True)),
            "translation_hi_missing_punct": len(_uids("translation_hi_missing_punct", True)),
            "translation_hi_rep_flag_unicode": len(_uids("translation_hi_rep_flag", True)),
            "translation_hi_rep_flag_legacy_regex_unreliable": len(_uids("translation_hi_rep_flag_legacy_regex_unreliable", True)),
            "translation_hi_hit_max_new_tokens": len(_uids("translation_hi_hit_max_new_tokens", True)),
            "translation_hi_non_eos": len(_uids("translation_hi_natural_eos", False)),
            "translation_ur_empty": len(_uids("translation_ur_empty", True)),
            "translation_ur_short_le15w": len(_uids("translation_ur_short_le15w", True)),
            "translation_ur_missing_punct": len(_uids("translation_ur_missing_punct", True)),
            "translation_ur_rep_flag_unicode": len(_uids("translation_ur_rep_flag", True)),
            "translation_ur_rep_flag_legacy_regex_unreliable": len(_uids("translation_ur_rep_flag_legacy_regex_unreliable", True)),
            "translation_ur_hit_max_new_tokens": len(_uids("translation_ur_hit_max_new_tokens", True)),
            "translation_ur_non_eos": len(_uids("translation_ur_natural_eos", False)),
        },
    }


def _render_markdown_report(report: dict) -> str:
    cs = report["corpus_summary"]
    wt = cs["word_totals"]
    cnt = cs["affected_chunk_counts"]
    aff = cs["affected_chunk_ids"]
    total_chunks = max(1, report["total_chunks"])

    def _fmt_uids(uids: list[str]) -> str:
        return ", ".join(f"`{u}`" for u in uids) if uids else "None"

    lines = [
        "# LexiTrace Stage C Structural and Telemetry Audit Report (v2 Corrected Reporting)",
        "",
        f"**Version:** `{report['report_version']}` (original v1 audit files preserved untouched for traceability)",
        f"**Drive Source Audited Read-Only:** `{report['lectures_root']}`",
        "",
        "> **Methodological Distinction — Telemetry vs. Semantic Concept Evaluation:**",
        "> - **Structural & surface telemetry** (`hit_max_new_tokens`, `natural_eos=False`, `missing_terminal_punct`, `short_le15w`, `rep_flag`) are automated surface diagnostics only.",
        "> - **Potential truncation** (`hit_max_new_tokens=True` or `natural_eos=False` / incomplete ending) identifies candidate chunks where generation reached `max_new_tokens` or ended without EOS; it is **not** confirmed semantic omission.",
        "> - **Confirmed semantic omission** (`Omitted` / `Omitted_in_T`) can only be determined during human concept-level evaluation against audio/ASR evidence.",
        "",
        "## 1. Structural Parity Summary",
        "",
        f"- **Lectures passed:** `{report['structural_passed']} / {report['total_lectures']}` (`structural_failed = {report['structural_failed']}`)",
        f"- **Total aligned chunks:** `{report['total_chunks']}`",
        f"- **Corpus words:** ASR/Source `{wt['source_words']:,}` | English summary `{wt['summary_en_words']:,}` | Hindi `{wt['translation_hi_words']:,}` | Urdu `{wt['translation_ur_words']:,}`",
        "",
        "## 2. Hindi Repetition Tokenisation Correction",
        "",
        "- **Issue in v1:** `re.compile(r\"\\w+\", re.UNICODE)` excludes Unicode combining marks (`Mn`/`Mc`), splitting Devanagari words at vowel matras/halant/anusvara into consonant fragments and misflagging `translation_hi` repetition.",
        f"- **Legacy `\\w+` metric (preserved for comparison; UNRELIABLE for Devanagari):** `{cnt['translation_hi_rep_flag_legacy_regex_unreliable']}` / `{total_chunks}` chunks (`{100.0 * cnt['translation_hi_rep_flag_legacy_regex_unreliable'] / total_chunks:.2f}%`). **Do not classify these {cnt['translation_hi_rep_flag_legacy_regex_unreliable']} flags as genuine Hindi repetition.**",
        f"- **Corrected Unicode-aware metric (preserves combining marks `M*` with base characters):** `{cnt['translation_hi_rep_flag_unicode']}` / `{total_chunks}` Hindi chunks (`{100.0 * cnt['translation_hi_rep_flag_unicode'] / total_chunks:.2f}%`).",
        "",
        "## 3. Multilingual Telemetry Coverage (`N = " + f"{report['total_chunks']}" + "` Chunks)",
        "",
        "| Metric | English (`summary_en`) | Hindi (`translation_hi`) | Urdu (`translation_ur`) | Semantic Interpretation |",
        "|---|---:|---:|---:|---|",
        f"| Empty chunks (`word_count == 0`) | {cnt['summary_en_empty']} ({100.0*cnt['summary_en_empty']/total_chunks:.2f}%) | {cnt['translation_hi_empty']} ({100.0*cnt['translation_hi_empty']/total_chunks:.2f}%) | {cnt['translation_ur_empty']} ({100.0*cnt['translation_ur_empty']/total_chunks:.2f}%) | Structural failure indicator |",
        f"| Short outputs (`<= 15` words) | {cnt['summary_en_short_le15w']} ({100.0*cnt['summary_en_short_le15w']/total_chunks:.2f}%) | {cnt['translation_hi_short_le15w']} ({100.0*cnt['translation_hi_short_le15w']/total_chunks:.2f}%) | {cnt['translation_ur_short_le15w']} ({100.0*cnt['translation_ur_short_le15w']/total_chunks:.2f}%) | Compression/collapse screen; NOT confirmed omission |",
        f"| Missing terminal punctuation | {cnt['summary_en_missing_punct']} ({100.0*cnt['summary_en_missing_punct']/total_chunks:.2f}%) | {cnt['translation_hi_missing_punct']} ({100.0*cnt['translation_hi_missing_punct']/total_chunks:.2f}%) | {cnt['translation_ur_missing_punct']} ({100.0*cnt['translation_ur_missing_punct']/total_chunks:.2f}%) | Surface formatting / possible incomplete end |",
        f"| Repetition signal (Unicode-aware) | {cnt['summary_en_rep_flag']} ({100.0*cnt['summary_en_rep_flag']/total_chunks:.2f}%) | {cnt['translation_hi_rep_flag_unicode']} ({100.0*cnt['translation_hi_rep_flag_unicode']/total_chunks:.2f}%) | {cnt['translation_ur_rep_flag_unicode']} ({100.0*cnt['translation_ur_rep_flag_unicode']/total_chunks:.2f}%) | Heuristic n-gram / low-TTR signal |",
        f"| Repetition signal (Legacy `\\w+`, **UNRELIABLE on Devanagari**) | — | {cnt['translation_hi_rep_flag_legacy_regex_unreliable']} ({100.0*cnt['translation_hi_rep_flag_legacy_regex_unreliable']/total_chunks:.2f}%) | {cnt['translation_ur_rep_flag_legacy_regex_unreliable']} ({100.0*cnt['translation_ur_rep_flag_legacy_regex_unreliable']/total_chunks:.2f}%) | Retained solely for v1/v2 comparison |",
        f"| Generation cap hits (`hit_max_new_tokens=True`) | {cnt['summary_en_hit_max_new_tokens']} ({100.0*cnt['summary_en_hit_max_new_tokens']/total_chunks:.2f}%) | {cnt['translation_hi_hit_max_new_tokens']} ({100.0*cnt['translation_hi_hit_max_new_tokens']/total_chunks:.2f}%) | {cnt['translation_ur_hit_max_new_tokens']} ({100.0*cnt['translation_ur_hit_max_new_tokens']/total_chunks:.2f}%) | Potential truncation candidate; NOT semantic omission |",
        f"| Non-EOS termination (`natural_eos=False`) | {cnt['summary_en_non_eos']} ({100.0*cnt['summary_en_non_eos']/total_chunks:.2f}%) | {cnt['translation_hi_non_eos']} ({100.0*cnt['translation_hi_non_eos']/total_chunks:.2f}%) | {cnt['translation_ur_non_eos']} ({100.0*cnt['translation_ur_non_eos']/total_chunks:.2f}%) | Forced generation stop |",
        "",
        "## 4. Exact Affected Chunk IDs (Generation Caps, Non-EOS & Repetition Candidates)",
        "",
        f"- **English `hit_max_new_tokens=True` / `natural_eos=False`:** {_fmt_uids(aff['summary_en_hit_max_new_tokens'])}",
        f"- **Hindi `hit_max_new_tokens=True` (`natural_eos=False`):** {_fmt_uids(aff['translation_hi_hit_max_new_tokens'])}",
        f"- **Urdu `hit_max_new_tokens=True` (`natural_eos=False`):** {_fmt_uids(aff['translation_ur_hit_max_new_tokens'])}",
        f"- **English `rep_flag` chunks ({len(aff['summary_en_rep_flag'])}):** {_fmt_uids(aff['summary_en_rep_flag'])}",
        f"- **Hindi Unicode-aware `rep_flag` chunks ({len(aff['translation_hi_rep_flag_unicode'])}):** {_fmt_uids(aff['translation_hi_rep_flag_unicode'])}",
        f"- **Urdu Unicode-aware `rep_flag` chunks ({len(aff['translation_ur_rep_flag_unicode'])}):** {_fmt_uids(aff['translation_ur_rep_flag_unicode'])}",
        f"- **English `missing_punct` chunks ({len(aff['summary_en_missing_punct'])}):** {_fmt_uids(aff['summary_en_missing_punct'])}",
        f"- **Hindi `missing_punct` chunks ({len(aff['translation_hi_missing_punct'])}):** {_fmt_uids(aff['translation_hi_missing_punct'])}",
        f"- **Urdu `missing_punct` chunks ({len(aff['translation_ur_missing_punct'])}):** {_fmt_uids(aff['translation_ur_missing_punct'])}",
        "",
        "*(All short `<=15w` chunk IDs for English, Hindi, and Urdu are preserved in full in `stage_c_telemetry_audit_v2.json` and `stage_c_chunk_telemetry_v2.csv`.)*",
        "",
        "## 5. Per-Lecture Summary (`C01`–`C30`)",
        "",
        "| ID | Course | Pass | Chunks | EN Short | EN Punct | EN Rep | EN Cap | HI Short | HI Punct | HI Rep (Unicode) | HI Rep (Legacy Unreliable) | HI Cap | UR Short | UR Punct | UR Rep (Unicode) | UR Cap |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for lr in report["lectures"]:
        lines.append(
            f"| `{lr['lecture_id']}` | `{lr['course']}` | `{lr['structural_pass']}` | {lr.get('chunk_count', 0)} | "
            f"{lr.get('summary_en_short_le15w_chunks', 0)} | {lr.get('summary_en_missing_punct_chunks', 0)} | "
            f"{lr.get('summary_en_rep_flagged_chunks', 0)} | {lr.get('summary_en_hit_max_new_tokens_chunks', 0)} | "
            f"{lr.get('translation_hi_short_le15w_chunks', 0)} | {lr.get('translation_hi_missing_punct_chunks', 0)} | "
            f"{lr.get('translation_hi_rep_flagged_chunks', 0)} | {lr.get('translation_hi_rep_flagged_chunks_legacy_regex_unreliable', 0)} | "
            f"{lr.get('translation_hi_hit_max_new_tokens_chunks', 0)} | "
            f"{lr.get('translation_ur_short_le15w_chunks', 0)} | {lr.get('translation_ur_missing_punct_chunks', 0)} | "
            f"{lr.get('translation_ur_rep_flagged_chunks', 0)} | {lr.get('translation_ur_hit_max_new_tokens_chunks', 0)} |"
        )
    return "\n".join(lines) + "\n"


def run_telemetry_audit(
    lectures_root: Path,
    out_dir: Path,
    manifest_path: Path = MANIFEST_PATH,
    require_media_stat: bool = True,
    output_suffix: str = "_v2",
) -> dict:
    """Audit all 30 Stage C primary lectures read-only and save versioned telemetry artifacts."""
    primary = load_manifest_primary_lectures(manifest_path)
    lecture_summaries = []
    all_chunk_rows = []
    for meta in primary:
        rec, chunks = audit_single_lecture(meta, lectures_root / meta["slug"], require_media_stat=require_media_stat)
        lecture_summaries.append(rec)
        all_chunk_rows.extend(chunks)

    passed = sum(1 for r in lecture_summaries if r["structural_pass"])
    report = {
        "audit_type": "read_only_structural_and_surface_telemetry",
        "report_version": output_suffix.lstrip("_") or "v1",
        "note": (
            "Surface telemetry only (v2 Unicode-aware tokenization for Devanagari + full EN/HI/UR coverage). "
            "Potential truncation (hit_max_new_tokens/natural_eos=False) is distinct from confirmed semantic omission. "
            "Legacy regex_unreliable metric is preserved solely for comparison and must not be classified as genuine Hindi repetition."
        ),
        "lectures_root": str(lectures_root),
        "total_lectures": len(lecture_summaries),
        "structural_passed": passed,
        "structural_failed": len(lecture_summaries) - passed,
        "total_chunks": len(all_chunk_rows),
        "corpus_summary": _build_corpus_summary(lecture_summaries, all_chunk_rows),
        "lectures": lecture_summaries,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    json_p = out_dir / f"stage_c_telemetry_audit{output_suffix}.json"
    lec_csv_p = out_dir / f"stage_c_lecture_telemetry{output_suffix}.csv"
    chk_csv_p = out_dir / f"stage_c_chunk_telemetry{output_suffix}.csv"
    md_p = out_dir / f"stage_c_telemetry_audit_report{output_suffix}.md"

    json_p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if lecture_summaries:
        csv_rows = [{k: ("; ".join(v) if isinstance(v, list) else v) for k, v in r.items()} for r in lecture_summaries]
        write_csv_rows(lec_csv_p, list(csv_rows[0].keys()), csv_rows)
    if all_chunk_rows:
        write_csv_rows(chk_csv_p, list(all_chunk_rows[0].keys()), all_chunk_rows)
    md_p.write_text(_render_markdown_report(report), encoding="utf-8")

    report["generated_files"] = {
        "json": str(json_p),
        "lecture_csv": str(lec_csv_p),
        "chunk_csv": str(chk_csv_p),
        "markdown_report": str(md_p),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only structural & telemetry audit for Stage C lectures")
    parser.add_argument("--lectures-root", type=Path, default=DEFAULT_DRIVE_LECTURES_ROOT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--skip-media-stat", action="store_true")
    parser.add_argument("--suffix", default="_v2", help="Version suffix for generated files (default: _v2)")
    args = parser.parse_args()
    res = run_telemetry_audit(
        args.lectures_root,
        args.out_dir,
        manifest_path=args.manifest,
        require_media_stat=not args.skip_media_stat,
        output_suffix=args.suffix,
    )
    print(
        json.dumps(
            {
                "report_version": res["report_version"],
                "total_lectures": res["total_lectures"],
                "passed": res["structural_passed"],
                "total_chunks": res["total_chunks"],
                "affected_chunk_counts": res["corpus_summary"]["affected_chunk_counts"],
                "generated_files": res["generated_files"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
