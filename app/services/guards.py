"""Research-informed heuristic guardrails for Stages 4, 6, and 8 (never claims automatic semantic proof)."""

from collections import Counter
import re
import struct
import unicodedata
import wave
from pathlib import Path

NUMBER_TOKEN_RE = re.compile(
    r"(?<![A-Za-z_])[-+]?\d+(?:[.,:/]\d+)*(?:\s?(?:%|kHz|MHz|Hz|ms|us|s|MB|GB|bytes))?"
)
EQUATION_SYMBOL_RE = re.compile(
    r"(?:O\([^)]+\)|\b(?:theta|omega|sigma|mu|lambda|alpha|beta|tau|phi|pi|log|sqrt|sin|cos|FFT|GNFA|SAT|NP|BPP|HALT_TM|A_TM)\b|[=<>^]{1,2}|!=|<=|>=)",
    re.IGNORECASE,
)
DEICTIC_SLIDE_RE = re.compile(
    r"\b(?:this equation|this formula|on the board|on the slide|right here on the screen|over here|look at this diagram|this expression|this figure)\b",
    re.IGNORECASE,
)
CONTRAST_PAIRS = (
    ("different", "same"),
    ("distinct", "identical"),
    ("unsorted", "sorted"),
    ("unstable", "stable"),
    ("non-regular", "regular"),
    ("undecidable", "decidable"),
    ("false", "true"),
)
NEGATION_RE = re.compile(r"\b(?:not|never|cannot|can't|must not|neither|nor|without|except|unless)\b|!=", re.IGNORECASE)
TERMINAL_PUNCT_CHARS = ".!?।۔\"')]"


def tokenize_unicode_words(text: str) -> list[str]:
    """Tokenize Unicode scripts keeping combining marks (Devanagari/Urdu) contiguous."""
    tokens: list[str] = []
    cur: list[str] = []
    for ch in text.lower():
        if ch.isalnum() or ch == "_" or unicodedata.category(ch).startswith("M"):
            cur.append(ch)
        elif cur:
            tokens.append("".join(cur))
            cur.clear()
    if cur:
        tokens.append("".join(cur))
    return tokens


def detect_repetition_loop(text: str) -> bool:
    """Detect repeated 4-grams or low lexical diversity across English, Hindi (Devanagari), and Urdu."""
    tokens = tokenize_unicode_words(text)
    if len(tokens) < 12:
        return False
    ngrams = [tuple(tokens[i : i + 4]) for i in range(len(tokens) - 3)]
    if ngrams and Counter(ngrams).most_common(1)[0][1] >= 3:
        return True
    if len(tokens) >= 20 and len(set(tokens)) / len(tokens) < 0.35:
        return True
    return False


def extract_numeric_tokens(text: str) -> list[str]:
    return sorted({" ".join(m.split()).lower() for m in NUMBER_TOKEN_RE.findall(text)})


def extract_math_terms(text: str) -> list[str]:
    return sorted({m.strip() for m in EQUATION_SYMBOL_RE.findall(text) if m.strip()})


ACRONYM_OR_TERM_RE = re.compile(r"\b(?:[A-Z]{2,}[A-Za-z0-9_-]*|[A-Z][a-z]+_[A-Za-z0-9]+)\b")


def extract_preserved_terms(text: str) -> list[str]:
    """Extract equations, numeric factors, acronyms, and technical identifiers to track across translations."""
    terms: set[str] = set()
    terms.update(extract_math_terms(text))
    terms.update(extract_numeric_tokens(text))
    terms.update(m.strip() for m in ACRONYM_OR_TERM_RE.findall(text) if len(m.strip()) >= 2)
    return sorted(terms)


def check_contrast_polarity_risk(source_text: str, candidate_text: str) -> list[str]:
    """Detect dropped negation cues or antonym polarity flips (C20 regression pattern)."""
    reasons: list[str] = []
    src_low = source_text.lower()
    cand_low = candidate_text.lower()

    for a, b in CONTRAST_PAIRS:
        if re.search(rf"\b{re.escape(a)}\b", src_low) and re.search(rf"\b{re.escape(b)}\b", cand_low) and not re.search(
            rf"\b{re.escape(a)}\b", cand_low
        ):
            reasons.append(f"Contrast flip watch: source has {a!r}, output has {b!r} without {a!r}.")
        if re.search(rf"\b{re.escape(b)}\b", src_low) and re.search(rf"\b{re.escape(a)}\b", cand_low) and not re.search(
            rf"\b{re.escape(b)}\b", cand_low
        ):
            reasons.append(f"Contrast flip watch: source has {b!r}, output has {a!r} without {b!r}.")

    src_neg = len(NEGATION_RE.findall(src_low))
    cand_neg = len(NEGATION_RE.findall(cand_low))
    if src_neg > 0 and cand_neg == 0:
        reasons.append("Source contains negation cue(s) absent from output; verify meaning was not inverted.")
    elif src_neg == 0 and cand_neg > 0:
        reasons.append("Output introduces negation cue absent from source; verify polarity.")
    return reasons


def screen_asr_segment_risks(text: str) -> tuple[str, str, bool]:
    """Stage 4: Screen one ASR segment for heuristic uncertainty (never claims semantic verification)."""
    issues: list[str] = []
    flag = "Clean"
    if detect_repetition_loop(text):
        flag = "Repetition_Loop_Suspected"
        issues.append("Heuristic repetition pattern detected (Stage C C12/C16 risk); verify against audio.")
    if DEICTIC_SLIDE_RE.search(text):
        if flag == "Clean":
            flag = "Slide_Context_Missing"
        issues.append("Deictic visual reference ('this equation/slide/board'); audio/ASR alone may omit symbols (C26 risk).")
    if extract_numeric_tokens(text) or extract_math_terms(text):
        if flag == "Clean":
            flag = "Numerical_Symbol_Risk"
        issues.append("Contains numbers/units/math symbols where ASR can omit factors or garble variables (C30 risk).")
    if any(re.search(rf"\b{re.escape(a)}\b", text.lower()) for a, _ in CONTRAST_PAIRS):
        if flag == "Clean":
            flag = "Contrast_Polarity_Risk"
        issues.append("Contains high-stakes contrastive polarity term (C20 verification target).")
    return flag, " ".join(issues), bool(issues)


def scan_wav_speech_gaps(wav_path: Path | None, segments: list[dict], min_gap_sec: float = 8.0) -> dict:
    """Stage 4 speech-coverage helper (C27-C29 pattern). Never claims complete speaker coverage."""
    disclaimer = (
        "Speaker diarization is not active; unmic'd student explanations or brief floor turns (<8s) "
        "may be omitted from ASR even when energy ratios appear low."
    )
    if not wav_path or not wav_path.is_file() or wav_path.suffix.lower() != ".wav":
        return {
            "scanned": False,
            "audible_gaps": [],
            "gap_count": 0,
            "coverage_disclaimer": disclaimer,
        }

    def rms_win(w: wave.Wave_read, t0: float, t1: float) -> float:
        sr = w.getframerate()
        tot = w.getnframes()
        f0 = max(0, min(tot, int(t0 * sr)))
        f1 = max(f0, min(tot, int(t1 * sr)))
        if f1 <= f0:
            return 0.0
        w.setpos(f0)
        raw = w.readframes(f1 - f0)
        n = len(raw) // 2
        if n == 0:
            return 0.0
        samples = struct.unpack(f"<{n}h", raw[: n * 2])
        return ((sum(s * s for s in samples) / n) ** 0.5) / 32768.0

    audible_gaps = []
    try:
        with wave.open(str(wav_path), "rb") as w:
            wav_dur = w.getnframes() / max(1, w.getframerate())
            base_vals = [rms_win(w, float(s["start_sec"]), float(s["end_sec"])) for s in segments[:5]]
            baseline = sum(base_vals) / max(1, len(base_vals))
            prev_end = 0.0
            for sg in segments:
                s0 = float(sg["start_sec"])
                s1 = float(sg["end_sec"])
                if s0 - prev_end >= min_gap_sec:
                    r = rms_win(w, prev_end, s0)
                    ratio = r / max(baseline, 1e-6)
                    if ratio >= 0.35 or r >= 0.015:
                        audible_gaps.append({
                            "start_sec": round(prev_end, 2),
                            "end_sec": round(s0, 2),
                            "gap_sec": round(s0 - prev_end, 2),
                            "rms_ratio": round(ratio, 3),
                            "risk": "Potential_VAD_Gap_Omission",
                        })
                prev_end = max(prev_end, s1)
    except Exception:
        return {
            "scanned": False,
            "audible_gaps": [],
            "gap_count": 0,
            "coverage_disclaimer": disclaimer,
        }

    return {
        "scanned": True,
        "audible_gaps": audible_gaps,
        "gap_count": len(audible_gaps),
        "coverage_disclaimer": disclaimer,
    }


def analyze_translation_surface_metrics(
    text: str,
    *,
    hit_max_new_tokens: bool = False,
    natural_eos: bool = True,
) -> dict:
    """Stage 8 surface translation telemetry (strictly heuristic, aligned with Stage C v2 metrics)."""
    stripped = (text or "").strip()
    words = stripped.split()
    return {
        "word_count": len(words),
        "is_empty": len(words) == 0,
        "is_short_le15w": 0 < len(words) <= 15,
        "missing_terminal_punct": bool(stripped) and stripped[-1] not in TERMINAL_PUNCT_CHARS,
        "has_repetition_loop": detect_repetition_loop(stripped),
        "hit_max_new_tokens": bool(hit_max_new_tokens),
        "natural_eos": bool(natural_eos),
        "potential_truncation": bool(hit_max_new_tokens) or not bool(natural_eos),
    }


def assess_note_risks(
    source_asr_excerpt: str,
    english_note: str,
    hindi_translation: str | None = None,
    urdu_translation: str | None = None,
    asr_uncertainty_flag: str = "Clean",
    has_video_track: bool = False,
    hi_hit_cap: bool = False,
    hi_natural_eos: bool = True,
    ur_hit_cap: bool = False,
    ur_natural_eos: bool = True,
    extra_translations: dict[str, dict] | None = None,
) -> tuple[list[dict], str, dict]:
    """Stages 4, 6 & 8 combined heuristic safeguards returning (flags, provenance, translation_metrics)."""
    flags: list[dict] = []
    origins: set[str] = set()

    def add_flag(code: str, stage: str, severity: str, message: str) -> None:
        flags.append({
            "code": code,
            "stage": stage,
            "severity": severity,
            "classification_type": "heuristic_warning",
            "message": message,
        })

    if asr_uncertainty_flag != "Clean":
        add_flag(
            "asr_uncertainty_propagated",
            "ASR",
            "warning",
            f"Upstream ASR flagged ({asr_uncertainty_flag}); verify against lecture audio before locking.",
        )
        origins.add("ASR_Origin")

    if DEICTIC_SLIDE_RE.search(source_asr_excerpt):
        add_flag(
            "missing_slide_context",
            "Source/Video",
            "info",
            (
                "Speech references board/slide visually; video frame verification recommended."
                if has_video_track
                else "Speech references board/slide visually without video frames."
            ),
        )

    src_nums = set(extract_numeric_tokens(source_asr_excerpt))
    en_nums = set(extract_numeric_tokens(english_note))
    dropped_nums = sorted(src_nums - en_nums)
    added_nums = sorted(en_nums - src_nums)
    if dropped_nums or added_nums:
        add_flag(
            "numeric_token_drift",
            "Summarisation",
            "warning",
            f"Numeric/unit mismatch src->EN (omitted={dropped_nums or 'none'}, added={added_nums or 'none'}).",
        )
        origins.add("Summarisation_Origin")

    src_math = set(extract_math_terms(source_asr_excerpt))
    en_math = set(extract_math_terms(english_note))
    dropped_math = sorted(src_math - en_math)
    if dropped_math:
        add_flag(
            "math_symbol_omission_watch",
            "Summarisation",
            "warning",
            f"Math/technical symbols in source omitted from EN note: {dropped_math}.",
        )
        origins.add("Summarisation_Origin")

    for msg in check_contrast_polarity_risk(source_asr_excerpt, english_note):
        add_flag("polarity_inversion_watch", "Summarisation", "warning", msg)
        origins.add("Summarisation_Origin")

    en_words = tokenize_unicode_words(english_note)
    if 0 < len(en_words) <= 15:
        add_flag(
            "short_summary_collapse_watch",
            "Summarisation",
            "info",
            f"Short English note ({len(en_words)} words); verify conditions/mechanisms were not omitted.",
        )

    if detect_repetition_loop(english_note):
        add_flag("repetition_loop_en", "Summarisation", "warning", "Potential repetition pattern in English note.")
        origins.add("Summarisation_Origin")

    hi_metrics = analyze_translation_surface_metrics(
        hindi_translation, hit_max_new_tokens=hi_hit_cap, natural_eos=hi_natural_eos
    ) if hindi_translation is not None else {}
    ur_metrics = analyze_translation_surface_metrics(
        urdu_translation, hit_max_new_tokens=ur_hit_cap, natural_eos=ur_natural_eos
    ) if urdu_translation is not None else {}

    for lang_code, lang_text, m, origin_tag in (
        ("HI", hindi_translation, hi_metrics, "Translation_Origin_HI"),
        ("UR", urdu_translation, ur_metrics, "Translation_Origin_UR"),
    ):
        if lang_text is None:
            continue
        stage_name = f"Translation_{lang_code}"
        if m.get("is_empty"):
            add_flag(f"empty_translation_{lang_code.lower()}", stage_name, "warning", f"{lang_code} translation is empty.")
            origins.add(origin_tag)
            continue
        if m.get("potential_truncation"):
            add_flag(
                f"potential_truncation_{lang_code.lower()}",
                stage_name,
                "warning",
                f"{lang_code} hit generation cap or lacked EOS (potential truncation; distinct from semantic omission).",
            )
            origins.add(origin_tag)
        if m.get("is_short_le15w"):
            add_flag(
                f"short_translation_watch_{lang_code.lower()}",
                stage_name,
                "info",
                f"Short {lang_code} output ({m['word_count']} words <= 15); check completeness.",
            )
        if m.get("missing_terminal_punct"):
            add_flag(
                f"missing_terminal_punct_{lang_code.lower()}",
                stage_name,
                "info",
                f"{lang_code} output lacks terminal punctuation (possible incomplete sentence).",
            )
        if m.get("has_repetition_loop"):
            add_flag(
                f"repetition_loop_{lang_code.lower()}",
                stage_name,
                "warning",
                f"Unicode-aware repetition pattern detected in {lang_code} output.",
            )
            origins.add(origin_tag)
        t_nums = set(extract_numeric_tokens(lang_text))
        if en_nums and en_nums != t_nums:
            add_flag(
                f"numeric_drift_{lang_code.lower()}",
                stage_name,
                "warning",
                f"Numeric tokens differ EN->{lang_code} (EN={sorted(en_nums)}, {lang_code}={sorted(t_nums)}).",
            )
            origins.add(origin_tag)

    all_metrics: dict[str, dict] = {"hi": hi_metrics, "ur": ur_metrics}
    if extra_translations:
        for lk, item in extra_translations.items():
            if lk in {"hi", "ur"} or not isinstance(item, dict):
                continue
            l_txt = item.get("text")
            if l_txt is None:
                continue
            em = analyze_translation_surface_metrics(
                str(l_txt),
                hit_max_new_tokens=bool(item.get("hit_max_new_tokens", False)),
                natural_eos=bool(item.get("natural_eos", True)),
            )
            all_metrics[lk] = em
            tag_u = lk.upper()
            st_name = f"Translation_{tag_u}"
            orig_tag = f"Translation_Origin_{tag_u}"
            if em.get("is_empty"):
                add_flag(f"empty_translation_{lk}", st_name, "warning", f"{tag_u} translation is empty.")
                origins.add(orig_tag)
                continue
            if em.get("potential_truncation"):
                add_flag(f"potential_truncation_{lk}", st_name, "warning", f"{tag_u} hit generation cap or lacked EOS.")
                origins.add(orig_tag)
            if em.get("is_short_le15w"):
                add_flag(f"short_translation_watch_{lk}", st_name, "info", f"Short {tag_u} output ({em['word_count']}w <= 15).")
            if em.get("has_repetition_loop"):
                add_flag(f"repetition_loop_{lk}", st_name, "warning", f"Repetition pattern detected in {tag_u} output.")
                origins.add(orig_tag)
            t_nums = set(extract_numeric_tokens(str(l_txt)))
            if en_nums and en_nums != t_nums:
                add_flag(f"numeric_drift_{lk}", st_name, "warning", f"Numeric tokens differ EN->{tag_u} (EN={sorted(en_nums)}, {tag_u}={sorted(t_nums)}).")
                origins.add(orig_tag)

    if len(origins) > 1:
        provenance = "Multiple_Compounded"
    elif len(origins) == 1:
        provenance = next(iter(origins))
    else:
        provenance = "None_Flagged"

    return flags, provenance, all_metrics


def audit_study_notes_quality(
    raw_transcript: str,
    cleaned_transcript: str,
    sections: list[dict],
    *,
    preserved_source_terms: list[str] | None = None,
    generation_engine: str = "local_academic_synthesizer",
) -> dict:
    """Evaluate generated study notes for concept coverage, numerical fidelity, copy ratio, and repetition."""
    from difflib import SequenceMatcher

    raw_words = len((raw_transcript or "").split())
    clean_words = len((cleaned_transcript or "").split())
    boilerplate_removed_pct = (
        round(max(0.0, (raw_words - clean_words) / raw_words) * 100.0, 2) if raw_words else 0.0
    )

    notes_texts = [str(s.get("english_note") or "") for s in sections]
    combined_notes = "\n".join(notes_texts)
    note_words = len(combined_notes.split())
    avg_words_per_note = round(note_words / len(sections), 1) if sections else 0.0

    src_terms = list(preserved_source_terms or extract_preserved_terms(cleaned_transcript or raw_transcript))
    notes_low = combined_notes.lower()
    covered_terms = [t for t in src_terms if t.lower() in notes_low]
    concept_coverage_ratio = round(len(covered_terms) / len(src_terms), 4) if src_terms else 1.0

    src_nums = set(extract_numeric_tokens(cleaned_transcript or raw_transcript))
    note_nums = set(extract_numeric_tokens(combined_notes))
    preserved_nums = src_nums & note_nums
    numerical_preservation_ratio = round(len(preserved_nums) / len(src_nums), 4) if src_nums else 1.0

    allowed_step_ordinals = {str(i) for i in range(1, 21)}
    unsupported_nums = sorted(
        tok for tok in (note_nums - src_nums) if tok not in allowed_step_ordinals and not tok.endswith(".")
    )

    raw_sample = " ".join((raw_transcript or "").lower().split()[:600])
    note_sample = " ".join(combined_notes.lower().split()[:600])
    verbatim_copy_ratio = round(SequenceMatcher(None, raw_sample, note_sample).ratio(), 4) if raw_sample and note_sample else 0.0

    repetition_notes = [s.get("note_title", f"Note {idx + 1}") for idx, s in enumerate(sections) if detect_repetition_loop(str(s.get("english_note") or ""))]
    supplement_count = sum(
        1 for s in sections if "callout-supplement" in str(s.get("content_html") or "") or "Optional Clarification:" in str(s.get("english_note") or "")
    )

    return {
        "generation_engine": generation_engine,
        "raw_word_count": raw_words,
        "cleaned_word_count": clean_words,
        "boilerplate_removed_pct": boilerplate_removed_pct,
        "section_count": len(sections),
        "total_note_words": note_words,
        "avg_words_per_note": avg_words_per_note,
        "source_terms_count": len(src_terms),
        "covered_terms_count": len(covered_terms),
        "concept_coverage_ratio": concept_coverage_ratio,
        "source_numbers_count": len(src_nums),
        "preserved_numbers_count": len(preserved_nums),
        "numerical_preservation_ratio": numerical_preservation_ratio,
        "unsupported_numeric_tokens": unsupported_nums,
        "verbatim_copy_ratio": verbatim_copy_ratio,
        "repetition_loop_notes": repetition_notes,
        "supplementary_callouts_count": supplement_count,
    }
