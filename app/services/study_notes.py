"""Hierarchical academic lecture-to-study-notes engine, transcript hygiene, and diagram synthesis."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from html import escape, unescape
import json
import math
import re
from typing import Any

from .diagrams import get_diagram_template, render_diagram_svg, sanitize_diagram_objects
from .guards import audit_study_notes_quality, extract_preserved_terms
from .interfaces import ASRSegmentResult, SummaryChunkResult
from .llm_providers import (
    LLMGenerationConfig,
    LLMProviderError,
    LLMUsageTracker,
    StudyNoteLLMProvider,
    build_llm_provider,
)

_DEF_RE = re.compile(
    r"\b(is defined as|defined as|refers to|means|known as|is a technique|is an algorithm|is called|represents|is the process of)\b",
    re.I,
)
_PROC_RE = re.compile(
    r"\b(step\s*\d+|first|second|third|then|next|initialize|set|repeat|loop|iterate|compare|halve|discard|return|base case|while|for\s+each|if\s+.+then)\b",
    re.I,
)
_NUM_EX_RE = re.compile(
    r"\b(example|suppose|consider|given|calculate|compute|find|array|trace|allocation|fault|hit ratio|throughput|answer|equals|let\s+[a-z]\s*=|available\s*=|cost\s*=)\b",
    re.I,
)
_EQUATION_RE = re.compile(
    r"([A-Za-z0-9_\)\]]+\s*(?:=|<=|>=|!=|:=)\s*(?:[^,.;\n]|\.(?=\d))+|O\([^)]+\)|Θ\([^)]+\)|Ω\([^)]+\)|\([^)]+\)\([^)]+\)[A-Za-z0-9\s=]+|\b\d+(?:\.\d+)?\s*(?:kHz|Hz|MHz|GHz|ms|ns|us|s|KB|MB|GB|%|bits|channels)\b)",
    re.I,
)
_COMPARE_RE = re.compile(r"\b(vs\.?|versus|compared to|unlike|whereas|advantage|disadvantage|trade-?off|in contrast|difference between)\b", re.I)
_SLIDE_LIMIT_RE = re.compile(r"\b(on the slide|on this slide|on the board|as shown here|look at this|this diagram|this figure|see here|shown on screen)\b", re.I)
_CONDITION_RE = re.compile(r"\b(if and only if|provided that|assuming|must be|only when|subject to|precondition|invariant|unless|except)\b", re.I)

_BOILERPLATE_RE = re.compile(
    r"("
    r"creative commons license|mit opencourseware|ocw\.mit\.edu|to make a donation|high-quality educational resources|"
    r"like and subscribe|hit the bell|subscribe to (?:our|my|this|the) channel|"
    r"(?:press|click|hit) the (?:like|subscribe|bell)(?: button| icon)?|don't forget to subscribe|"
    r"(?:more|such) (?:informative|educational) videos|thanks? for watching|"
    r"see you (?:next|in the next) (?:week|lecture|class|time)|"
    r"good morning everyone|good afternoon everyone|welcome (?:back )?to (?:lecture|class|6\.\d+|18\.\d+|res\.)|"
    r"homework (?:is |will be )?due|problem set \d+ is due|midterm exam is on|quiz on (?:monday|tuesday|wednesday|thursday|friday)|"
    r"turn off your cell phone|don't forget to (?:turn in|submit)|any questions before we (?:begin|start)"
    r")",
    re.I,
)
_LEADING_FILLER_RE = re.compile(
    r"^(?:(?:okay|all right|alright|so|well|now|uh+|um+|you know|right|basically|actually|let's see|notice that|remember that)\s*[,.:;-]*\s*)+",
    re.I,
)

_STOPWORDS = {
    "the", "and", "that", "this", "with", "from", "they", "have", "what", "which", "about", "there", "their",
    "would", "could", "should", "into", "when", "where", "then", "than", "also", "because", "here", "just",
    "some", "more", "very", "such", "only", "will", "been", "being", "were", "your", "you", "for", "are", "was",
    "can", "not", "but", "all", "one", "two", "three", "four", "five", "how", "why", "use", "using", "used",
    "make", "made", "like", "going", "want", "know", "think", "thing", "things", "really", "actually", "basically",
    "many", "much", "number", "people", "call", "called", "right", "look", "take", "give", "said", "says",
    "mean", "means", "well", "good", "something", "anything", "everything", "first", "second", "next", "now",
    "example", "suppose", "consider", "lecture", "slide",
}

_ALLOWED_HTML_TAGS = {
    "h2", "h3", "h4", "p", "br", "strong", "b", "em", "i", "u", "mark", "code", "pre",
    "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "div", "span", "blockquote",
    "figure", "figcaption", "img",
}
_STRIP_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.I | re.S)
_EVENT_ATTR_RE = re.compile(r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.I)
_JS_URI_RE = re.compile(r"javascript\s*:", re.I)
_SAFE_IMG_SRC_RE = re.compile(
    r"^(?:/api/lectures/\d+/images/[A-Za-z0-9_.-]+|data:image/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+)$",
    re.I,
)
_SAFE_STYLE_PROP_RE = re.compile(
    r"^\s*(width|max-width|height|display|margin|margin-left|margin-right|text-align|border-radius)\s*:\s*([A-Za-z0-9.%()\s-]+)\s*$",
    re.I,
)


def _sanitize_inline_style(raw_style: str) -> str:
    kept: list[str] = []
    for part in str(raw_style or "").split(";"):
        m = _SAFE_STYLE_PROP_RE.match(part)
        if not m:
            continue
        prop = m.group(1).lower()
        val = " ".join(m.group(2).split())
        if "url(" in val.lower() or "expression(" in val.lower():
            continue
        kept.append(f"{prop}: {val}")
    return "; ".join(kept)


@dataclass
class CleanTranscriptResult:
    cleaned_segments: list[ASRSegmentResult]
    cleaned_text: str
    raw_word_count: int
    cleaned_word_count: int
    removed_segments_count: int
    removed_words_count: int
    removed_samples: list[str] = field(default_factory=list)


def sanitize_study_html(raw_html: str) -> str:
    """Cleanly sanitize user/editor HTML while preserving study formatting, tables, formulas, code, callouts, and note images."""
    cleaned = _STRIP_SCRIPT_STYLE_RE.sub("", str(raw_html or ""))
    cleaned = _EVENT_ATTR_RE.sub("", cleaned)
    cleaned = _JS_URI_RE.sub("", cleaned)

    def _filter_tag(match: re.Match[str]) -> str:
        full = match.group(0)
        is_close = full.startswith("</")
        name_m = re.match(r"</?\s*([a-zA-Z0-9]+)", full)
        if not name_m:
            return ""
        tag = name_m.group(1).lower()
        if tag not in _ALLOWED_HTML_TAGS:
            return ""
        if is_close:
            return "" if tag in {"img", "br"} else f"</{tag}>"
        attrs: list[str] = []
        allowed_attrs = ("class", "dir", "lang", "colspan", "rowspan")
        if tag == "img":
            allowed_attrs = ("class", "src", "alt", "width", "height", "style", "data-img-align", "data-img-width")
        elif tag in {"figure", "figcaption"}:
            allowed_attrs = ("class", "style", "data-img-align", "data-img-width")
        img_has_valid_src = False
        for attr_name in allowed_attrs:
            am = re.search(rf"""\b{attr_name}\s*=\s*(?:"([^"]*)"|'([^']*)')""", full, re.I)
            if not am:
                continue
            val = am.group(1) if am.group(1) is not None else am.group(2)
            if attr_name == "src":
                clean_src = val.strip()
                if not _SAFE_IMG_SRC_RE.match(clean_src) or ".." in clean_src:
                    return ""
                img_has_valid_src = True
                val = clean_src
            elif attr_name == "style":
                val = _sanitize_inline_style(val)
                if not val:
                    continue
            elif attr_name == "data-img-align":
                if val.strip().lower() not in {"left", "center", "right"}:
                    continue
                val = val.strip().lower()
            elif attr_name in {"width", "height", "data-img-width"}:
                digits = re.sub(r"[^0-9]", "", val)
                if not digits:
                    continue
                val = str(max(24, min(1600, int(digits))))
            safe_val = escape(val, quote=True)
            attrs.append(f'{attr_name}="{safe_val}"')
        if tag == "img" and not img_has_valid_src:
            return ""
        attr_str = (" " + " ".join(attrs)) if attrs else ""
        self_close = " /" if tag in {"br", "img"} or full.endswith("/>") else ""
        return f"<{tag}{attr_str}{self_close}>"

    return re.sub(r"<[^>]+>", _filter_tag, cleaned).strip()


def _inline_md_to_html(text: str) -> str:
    s = escape(text or "")
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\w)\*(?!\s)([^*]+?)(?<!\s)\*(?!\w)", r"<em>\1</em>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"==([^=]+)==", r"<mark>\1</mark>", s)
    return s


def markdown_to_study_html(text: str) -> str:
    """Convert structured Markdown study text into clean HTML sections, lists, tables, code, formulas, and callouts."""
    lines = str(text or "").splitlines()
    out: list[str] = []
    in_ul = False
    in_ol = False
    in_code = False
    code_lines: list[str] = []
    table_rows: list[list[str]] = []

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def _flush_code() -> None:
        nonlocal in_code, code_lines
        if in_code:
            joined = escape("\n".join(code_lines))
            out.append(f'<pre class="code-block"><code>{joined}</code></pre>')
            code_lines = []
            in_code = False

    def _flush_table() -> None:
        nonlocal table_rows
        if not table_rows:
            return
        rows = [
            r for r in table_rows
            if not all(re.fullmatch(r":?-{2,}:?", c.strip()) or c.strip() == "" for c in r)
        ]
        table_rows = []
        if not rows:
            return
        html = ['<table class="study-table"><thead><tr>']
        for cell in rows[0]:
            html.append(f"<th>{_inline_md_to_html(cell.strip())}</th>")
        html.append("</tr></thead>")
        if len(rows) > 1:
            html.append("<tbody>")
            for row in rows[1:]:
                html.append("<tr>" + "".join(f"<td>{_inline_md_to_html(c.strip())}</td>" for c in row) + "</tr>")
            html.append("</tbody>")
        html.append("</table>")
        out.append("".join(html))

    for raw in lines:
        s = raw.strip()
        if s.startswith("```"):
            _close_lists()
            _flush_table()
            if in_code:
                _flush_code()
            else:
                in_code = True
                code_lines = []
            continue
        if in_code:
            code_lines.append(raw.rstrip())
            continue

        if s.startswith("|") and "|" in s[1:]:
            _close_lists()
            cells = [c.strip() for c in s.strip("|").split("|")]
            table_rows.append(cells)
            continue
        _flush_table()

        if not s:
            _close_lists()
            continue

        if s.startswith("### "):
            _close_lists()
            out.append(f"<h4>{_inline_md_to_html(s[4:])}</h4>")
        elif s.startswith("## "):
            _close_lists()
            out.append(f"<h3>{_inline_md_to_html(s[3:])}</h3>")
        elif s.startswith("# "):
            _close_lists()
            out.append(f"<h3>{_inline_md_to_html(s[2:])}</h3>")
        elif re.match(r"^(Formula|Equation)\s*:", s, re.I):
            _close_lists()
            body = re.sub(r"^(Formula|Equation)\s*:\s*", "", s, flags=re.I)
            out.append(f'<div class="formula-block"><strong>Formula:</strong> <code>{escape(body)}</code></div>')
        elif re.match(
            r"^(Quick Tip|Important|Remember|Definition|Key Takeaway|Common Mistake|Final Answer|Source Note|Warning|Problem Statement|Problem|Given Information|Given|Step-by-Step Solution|Interpretation|Worked Lecture Example(?:\s*\([^)]+\))?|Worked Practice Example(?:\s*\([^)]+\))?|Calculation Verification Warning|Note on ASR Uncertainty|Optional Clarification|Supplementary Note|Academic Clarification|Scientific Correction|Factual Qualification|Scientific Qualification)\s*:",
            s,
            re.I,
        ):
            _close_lists()
            label, _, rest = s.partition(":")
            lbl_low = label.strip().lower()
            if lbl_low in {"scientific correction", "factual qualification", "scientific qualification", "calculation verification warning"}:
                cls = "callout-correction"
            elif lbl_low in {"warning", "common mistake", "source note", "important", "note on asr uncertainty"}:
                cls = "callout-warn"
            elif lbl_low in {"final answer", "key takeaway", "remember", "interpretation"}:
                cls = "callout-answer"
            elif lbl_low.startswith("worked lecture example") or lbl_low.startswith("worked practice example") or lbl_low in {"problem", "problem statement", "given", "given information", "step-by-step solution"}:
                cls = "callout-example"
            elif lbl_low in {"optional clarification", "supplementary note", "academic clarification"}:
                cls = "callout-supplement"
            else:
                cls = "callout-tip"
            out.append(f'<div class="callout-inline {cls}"><strong>{escape(label.strip())}:</strong> {_inline_md_to_html(rest.strip())}</div>')
        elif re.match(r"^[-*•]\s+", s):
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            li_txt = re.sub(r"^[-*•]\s+", "", s)
            out.append(f"<li>{_inline_md_to_html(li_txt)}</li>")
        elif re.match(r"^\d+[.)]\s+", s):
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            li_txt = re.sub(r"^\d+[.)]\s+", "", s)
            out.append(f"<li>{_inline_md_to_html(li_txt)}</li>")
        else:
            _close_lists()
            out.append(f"<p>{_inline_md_to_html(s)}</p>")

    _flush_code()
    _close_lists()
    _flush_table()
    return "\n".join(out) if out else f"<p>{escape(text or '')}</p>"


def study_html_to_text(raw_html: str) -> str:
    """Extract clean readable structured Markdown/plain text from rich study HTML."""
    txt = str(raw_html or "")
    if "<" not in txt:
        return txt.strip()
    txt = re.sub(r"<pre[^>]*><code[^>]*>(.*?)</code></pre>", lambda m: f"\n```\n{m.group(1)}\n```\n", txt, flags=re.I | re.S)
    txt = re.sub(r"<h[23][^>]*>(.*?)</h[23]>", r"\n### \1\n", txt, flags=re.I | re.S)
    txt = re.sub(r"<h4[^>]*>(.*?)</h4>", r"\n#### \1\n", txt, flags=re.I | re.S)
    txt = re.sub(r"<li[^>]*>(.*?)</li>", r"\n- \1", txt, flags=re.I | re.S)
    txt = re.sub(
        r"<tr[^>]*>(.*?)</tr>",
        lambda m: "\n| " + " | ".join(re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", m.group(1), re.I | re.S)) + " |",
        txt,
        flags=re.I | re.S,
    )
    txt = re.sub(
        r"<img\b[^>]*alt=\"([^\"]*)\"[^>]*>",
        lambda m: f"\n[Image: {m.group(1) or 'Inserted Figure'}]\n",
        txt,
        flags=re.I,
    )
    txt = re.sub(r"<img\b[^>]*>", "\n[Image: Inserted Figure]\n", txt, flags=re.I)
    txt = re.sub(r"<figcaption[^>]*>(.*?)</figcaption>", r"\nCaption: \1\n", txt, flags=re.I | re.S)
    txt = re.sub(r"<br\s*/?>", "\n", txt, flags=re.I)
    txt = re.sub(r"</(p|div|blockquote|ul|ol|table|figure)>", "\n", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = unescape(txt)
    lines = [ln.strip() for ln in txt.splitlines()]
    return "\n".join(ln for ln in lines if ln).strip()


def _split_sentences(text: str) -> list[str]:
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])", cleaned)
    return [p.strip() for p in parts if p.strip()]


def _clean_sentence_filler(sentence: str) -> str:
    s = " ".join(str(sentence or "").split())
    s = _LEADING_FILLER_RE.sub("", s).strip()
    s = re.sub(r"\b(?:uh+|um+|you know|sort of like|kind of like)\b[,]?\s*", "", s, flags=re.I)
    s = re.sub(r"\b(?:so\s+)?(?:we're|we are|i'm|i am)\s+going\s+to\s+", "", s, flags=re.I)
    s = re.sub(r"\b([a-z]+(?:\s+[a-z]+){0,3})(?:\s*,\s*|\s+)\1\b", r"\1", s, flags=re.I)
    s = re.sub(r"\s{2,}", " ", s).strip()
    if s and s[0].islower() and not s.startswith(("http", "dp[", "f(")):
        s = s[0].upper() + s[1:]
    return s


def _has_technical_substance(text: str) -> bool:
    if _EQUATION_RE.search(text) or _DEF_RE.search(text) or _PROC_RE.search(text) or _COMPARE_RE.search(text) or _CONDITION_RE.search(text):
        return True
    if any(ch.isdigit() for ch in text):
        return True
    return len(re.findall(r"\b[A-Za-z]{4,}\b", text)) >= 4


def clean_lecture_transcript(segments: list[ASRSegmentResult]) -> CleanTranscriptResult:
    """Remove boilerplate, greetings, course announcements, filler, and repeated loops while preserving academic facts."""
    raw_words = sum(len((s.text or "").split()) for s in segments)
    cleaned_segs: list[ASRSegmentResult] = []
    removed_samples: list[str] = []
    removed_count = 0
    seen_recent: list[str] = []

    for seg in segments:
        raw_txt = " ".join((seg.text or "").split())
        if not raw_txt:
            continue
        sents = _split_sentences(raw_txt) or [raw_txt]
        kept_sents: list[str] = []
        for sent in sents:
            if _BOILERPLATE_RE.search(sent) and not _EQUATION_RE.search(sent) and not _DEF_RE.search(sent):
                removed_count += 1
                if len(removed_samples) < 8:
                    removed_samples.append(sent[:140])
                continue
            cleaned_s = _clean_sentence_filler(sent)
            if not cleaned_s or (len(cleaned_s.split()) <= 4 and not _has_technical_substance(cleaned_s)):
                removed_count += 1
                continue
            norm = re.sub(r"[^a-z0-9]+", " ", cleaned_s.lower()).strip()
            if any(SequenceMatcher(None, norm, prev).ratio() > 0.88 for prev in seen_recent[-8:]):
                removed_count += 1
                continue
            seen_recent.append(norm)
            kept_sents.append(cleaned_s)

        if not kept_sents:
            continue
        joined = " ".join(kept_sents)
        cleaned_segs.append(
            ASRSegmentResult(
                chunk_index=seg.chunk_index,
                segment_index=seg.segment_index,
                start_sec=seg.start_sec,
                end_sec=seg.end_sec,
                text=joined,
                asr_uncertainty_flag=seg.asr_uncertainty_flag,
                uncertainty_detail=seg.uncertainty_detail,
                needs_audio_check=seg.needs_audio_check,
            )
        )

    if not cleaned_segs and segments:
        cleaned_segs = [s for s in segments if (s.text or "").strip()]

    cleaned_text = " ".join(s.text for s in cleaned_segs)
    cleaned_words = len(cleaned_text.split())
    return CleanTranscriptResult(
        cleaned_segments=cleaned_segs,
        cleaned_text=cleaned_text,
        raw_word_count=raw_words,
        cleaned_word_count=cleaned_words,
        removed_segments_count=removed_count,
        removed_words_count=max(0, raw_words - cleaned_words),
        removed_samples=removed_samples,
    )


def analyze_lecture_structure(
    segments: list[ASRSegmentResult],
    template_key: str = "auto",
) -> dict[str, Any]:
    """Identify content structure (definitions, steps, formulas, worked examples, comparisons) from transcript."""
    cleaned = clean_lecture_transcript(segments)
    full_text = cleaned.cleaned_text
    sentences = _split_sentences(full_text)

    definitions: list[str] = []
    procedures: list[str] = []
    equations: list[str] = []
    examples: list[str] = []
    comparisons: list[str] = []
    conditions: list[str] = []
    limitations: list[str] = []

    for sent in sentences:
        if _DEF_RE.search(sent):
            definitions.append(sent)
        if _PROC_RE.search(sent):
            procedures.append(sent)
        if _NUM_EX_RE.search(sent):
            examples.append(sent)
        if _COMPARE_RE.search(sent):
            comparisons.append(sent)
        if _CONDITION_RE.search(sent):
            conditions.append(sent)
        if _SLIDE_LIMIT_RE.search(sent):
            limitations.append(sent)
        for m in _EQUATION_RE.finditer(sent):
            tok = m.group(0).strip()
            if tok not in equations:
                equations.append(tok)

    detected_profile = template_key if template_key and template_key != "auto" else "general"
    if not template_key or template_key == "auto":
        if len(procedures) >= 2 and (len(examples) >= 1 or "algorithm" in full_text.lower() or "search" in full_text.lower()):
            detected_profile = "algorithm_notes"
        elif len(examples) >= 2 and len(equations) >= 2:
            detected_profile = "numerical_solutions"
        elif len(equations) >= 3:
            detected_profile = "formula_sheet"
        elif len(definitions) >= 2 or len(comparisons) >= 1:
            detected_profile = "detailed_theory"

    return {
        "detected_profile": detected_profile,
        "definitions": definitions,
        "procedures": procedures,
        "equations": equations,
        "examples": examples,
        "comparisons": comparisons,
        "conditions": conditions,
        "limitations": limitations,
        "preserved_terms": extract_preserved_terms(full_text),
        "boilerplate_removed_words": cleaned.removed_words_count,
        "raw_word_count": cleaned.raw_word_count,
        "cleaned_word_count": cleaned.cleaned_word_count,
    }


def _topic_keywords(text: str) -> set[str]:
    return {
        w for w in re.findall(r"[a-z]{4,}", (text or "").lower())
        if w not in _STOPWORDS
    }


def _segment_cleaned_segments_by_topic(
    cleaned_segments: list[ASRSegmentResult],
    *,
    target_note_count: int | None = None,
) -> list[list[ASRSegmentResult]]:
    """Cluster cleaned segments into cohesive academic topic blocks using semantic overlap & topic transitions."""
    if not cleaned_segments:
        return []
    if target_note_count is None and len(cleaned_segments) <= 3:
        return [[s] for s in cleaned_segments]

    units: list[ASRSegmentResult] = []
    for seg in cleaned_segments:
        sents = _split_sentences(seg.text)
        if len(sents) <= 1 or (target_note_count is None and len(cleaned_segments) >= 6):
            units.append(seg)
            continue
        span = max(1.0, float(seg.end_sec) - float(seg.start_sec))
        for j, sent in enumerate(sents):
            s0 = round(float(seg.start_sec) + (span * j) / len(sents), 2)
            s1 = round(float(seg.start_sec) + (span * (j + 1)) / len(sents), 2)
            units.append(
                ASRSegmentResult(
                    chunk_index=seg.chunk_index,
                    segment_index=seg.segment_index,
                    start_sec=s0,
                    end_sec=s1,
                    text=sent,
                    asr_uncertainty_flag=seg.asr_uncertainty_flag,
                    uncertainty_detail=seg.uncertainty_detail,
                    needs_audio_check=seg.needs_audio_check,
                )
            )

    if len(units) <= 2:
        return [[u] for u in units]

    if target_note_count is not None and target_note_count > 0:
        req_n = max(1, min(50, int(target_note_count)))
        if len(units) <= req_n:
            return [[u] for u in units]
        groups: list[list[ASRSegmentResult]] = []
        total_u = len(units)
        for i in range(req_n):
            a = (i * total_u) // req_n
            b = ((i + 1) * total_u) // req_n
            if a < b:
                groups.append(units[a:b])
        return groups

    topic_cue_re = re.compile(
        r"^(?:now\s+let(?:'s| us)\s+(?:turn|move|look)|next\s+(?:topic|concept|method)|another\s+(?:important|key)|for\s+example|suppose\s+we|in\s+contrast|to\s+summarize)",
        re.I,
    )
    groups = []
    cur: list[ASRSegmentResult] = []
    cur_words = 0
    total_words = sum(len((u.text or "").split()) for u in units)
    if total_words <= 320:
        ideal_block_words = max(160, total_words // 2)
    elif total_words <= 700:
        ideal_block_words = max(180, total_words // 3)
    elif total_words <= 1500:
        ideal_block_words = max(210, total_words // 5)
    else:
        ideal_block_words = max(240, min(680, total_words // 8))

    for idx, u in enumerate(units):
        w_cnt = len((u.text or "").split())
        if cur:
            prev_kw = _topic_keywords(" ".join(x.text for x in cur[-3:]))
            cur_kw = _topic_keywords(u.text)
            overlap = len(prev_kw & cur_kw) / max(1, len(prev_kw | cur_kw))
            hit_cue = bool(topic_cue_re.search(u.text))
            over_budget = cur_words + w_cnt > ideal_block_words * 1.45
            semantic_shift = cur_words >= max(105, ideal_block_words * 0.55) and (overlap < 0.08 or hit_cue)
            if over_budget or semantic_shift:
                groups.append(cur)
                cur = [u]
                cur_words = w_cnt
                continue
        cur.append(u)
        cur_words += w_cnt

    if cur:
        groups.append(cur)

    if len(groups) >= 2:
        last_words = sum(len((u.text or "").split()) for u in groups[-1])
        if last_words < 45:
            groups[-2].extend(groups[-1])
            groups.pop()

    if len(groups) >= len(units) and len(units) >= 4:
        merged: list[list[ASRSegmentResult]] = []
        for i in range(0, len(units), 2):
            merged.append(units[i : i + 2])
        return merged
    return groups


def _deduplicate_sentences(sentences: list[str]) -> list[str]:
    out: list[str] = []
    seen_norms: list[str] = []
    seen_4grams: dict[tuple[str, ...], int] = {}
    for sent in sentences:
        s = _clean_sentence_filler(sent)
        if not s:
            continue
        norm = re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
        if not norm:
            continue
        if any(SequenceMatcher(None, norm, prev).ratio() >= 0.72 for prev in seen_norms):
            continue
        words = norm.split()
        grams = [tuple(words[i : i + 4]) for i in range(max(0, len(words) - 3))]
        if grams and any(seen_4grams.get(g, 0) >= 2 for g in grams):
            continue
        for g in grams:
            seen_4grams[g] = seen_4grams.get(g, 0) + 1
        seen_norms.append(norm)
        out.append(s)
    return out


def _infer_academic_title(text: str, idx: int, nature: str) -> str:
    clean_txt = re.sub(r"\[[^\]]+\]", "", text).strip()
    sents = _split_sentences(clean_txt)
    for sent in sents[:3]:
        m_def = re.match(r"^([A-Za-z0-9'()\-/ ]{3,48}?)\s+(?:is defined as|refers to|means|solves|is a technique|is an algorithm)\b", sent, re.I)
        if m_def:
            cand = m_def.group(1).strip().rstrip(".,:")
            if 2 <= len(cand.split()) <= 6:
                return f"{cand}"
    kw_counts: dict[str, int] = {}
    for w in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,}\b", clean_txt):
        wl = w.lower()
        if wl not in _STOPWORDS and wl not in {
            "example", "suppose", "consider", "lecture", "slide", "basically",
            "complex", "simple", "different", "often", "used", "without", "word",
        }:
            fmt_w = w if w.isupper() else w.capitalize()
            kw_counts[fmt_w] = kw_counts.get(fmt_w, 0) + 1
    top_terms = [k for k, _ in sorted(kw_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    suffix = {
        "algorithmic": "Algorithm & Complexity",
        "numerical": "Worked Example & Equations",
        "theoretical": "Theory & Concepts",
        "technical": "Technical Architecture & Rules",
    }.get(nature, "Study Topic")
    if top_terms:
        joined = " / ".join(top_terms[:2])
        if len(joined) <= 44:
            return f"{joined} — {suffix}"
    first_words = [w for w in (sents[0] if sents else clean_txt).split() if len(w) > 1][:6]
    if first_words:
        return " ".join(first_words).rstrip(",.:;-")[:56]
    return f"Topic {idx + 1}: {suffix}"


def _classify_topic_nature(text: str, template_key: str) -> str:
    if template_key and template_key not in {"auto", "general"}:
        if template_key == "algorithm_notes":
            return "algorithmic"
        if template_key in {"numerical_solutions", "formula_sheet"}:
            return "numerical"
        if template_key == "detailed_theory":
            return "theoretical"
    low = text.lower()
    algo_hits = len(_PROC_RE.findall(low)) + int(any(k in low for k in ("algorithm", "complexity", "pseudocode", "loop", "invariant", "tree", "graph")))
    num_hits = len(_NUM_EX_RE.findall(low)) + len(_EQUATION_RE.findall(text))
    theo_hits = len(_DEF_RE.findall(low)) + len(_COMPARE_RE.findall(low))
    if algo_hits >= max(2, num_hits):
        return "algorithmic"
    if num_hits >= 2:
        return "numerical"
    if theo_hits >= 1:
        return "theoretical"
    return "technical"


def _build_local_comparison_table(comparisons: list[str]) -> list[str]:
    if not comparisons:
        return []
    rows: list[str] = []
    for c in comparisons[:4]:
        split_m = re.split(r"\b(?:whereas|versus|vs\.?|compared to|unlike)\b", c, maxsplit=1, flags=re.I)
        if len(split_m) == 2:
            left_s = split_m[0].strip().rstrip(",;.")
            right_s = split_m[1].strip().lstrip(",;.")
            if len(re.sub(r"[^A-Za-z0-9]+", "", left_s)) < 3 or len(re.sub(r"[^A-Za-z0-9]+", "", right_s)) < 3:
                continue
            rows.append(f"| {left_s} | {right_s} |")
        else:
            clean_c = c.strip()
            if len(re.sub(r"[^A-Za-z0-9]+", "", clean_c)) >= 8:
                rows.append(f"| Lecture Distinction | {clean_c} |")
    if not rows:
        return []
    return ["## Comparisons & Contrasts", "| Concept / Side A | Distinction / Side B |", "|---|---|", *rows]


def _extract_academic_clarifications_and_corrections(
    raw_text: str,
    sents: list[str],
    *,
    max_items: int = 3,
) -> list[str]:
    """Identify misleading speaker claims to qualify and named technical concepts needing brief unpacking."""
    low = f"{raw_text} {' '.join(sents)}".lower()
    items: list[str] = []

    if any(p in low for p in ("unlimited learning capacity", "infinite learning capacity", "unlimited capacity", "learn anything without limit")):
        items.append(
            "Scientific Correction: Deep neural networks do not literally have unlimited learning capacity. "
            "While representational capacity grows with depth, parameters, and data, practical performance remains bounded by finite training data, "
            "architecture expressivity, gradient optimization limits, overfitting risk, compute budget, and distribution shift."
        )

    if "tabular" in low and ("deep learning" in low or "neural network" in low) and any(m in low for m in ("image", "audio", "video")):
        items.append(
            "Scientific Correction: ML and DL are not rigidly partitioned by data type. Tree-based and classical ML often perform strongly on tabular data "
            "and deep networks excel at representation learning from unstructured images, audio, and text, yet deep tabular architectures and classical "
            "feature-engineered media pipelines overlap significantly across both domains."
        )

    if "hypothesis testing" in low and not any(k in low for k in ("null hypothesis", "p-value", "significance level")):
        items.append(
            "Academic Clarification: Hypothesis testing evaluates sample evidence against a baseline null hypothesis (H0) versus an alternative (H1) "
            "using a test statistic and decision threshold (e.g., p-value vs significance level alpha) to determine whether an observed effect is unlikely by chance."
        )

    if any(k in low for k in ("deep learning", "neural network")) and not any(k in low for k in ("backpropagation", "activation function", "gradient descent", "weighted sum")):
        items.append(
            "Academic Clarification: Deep neural networks learn hierarchical representations through stacked layers of parameterized linear transformations "
            "(weighted sums plus biases), nonlinear activation functions (e.g., ReLU), and iterative weight updates via backpropagation and gradient descent."
        )

    if "machine learning" in low and not any(k in low for k in ("loss function", "objective function", "parameterized", "gradient")):
        items.append(
            "Academic Clarification: Machine learning algorithms fit parameterized mathematical models to training examples by minimizing an explicit loss "
            "or objective function so decision boundaries or predictions generalize to unseen inputs."
        )

    if "data science" in low and not any(k in low for k in ("exploratory", "statistical inference", "data pipeline", "cleaning")):
        items.append(
            "Academic Clarification: Data science integrates data collection/cleaning, exploratory data analysis, statistical inference, visualization, "
            "and domain communication—drawing on ML or DL whenever predictive modeling or pattern automation is required."
        )

    if any(k in low for k in ("monte carlo", "stochastic", "random walk")) and not any(k in low for k in ("law of large numbers", "standard error", "1/sqrt")):
        items.append(
            "Academic Clarification: Stochastic and Monte Carlo estimation rely on repeated independent random trials; by the Law of Large Numbers, "
            "sample averages converge toward the true expectation with estimation error decreasing proportionally to 1/sqrt(N)."
        )

    if "admissible heuristic" in low or ("heuristic" in low and any(k in low for k in ("shortest path", "search", "a*"))):
        if "underestimate" not in low and "overestimate" not in low:
            items.append(
                "Academic Clarification: In informed graph search (such as A*), a heuristic h(n) is admissible if it never overestimates the true remaining "
                "cost to the goal (h(n) <= h*(n)), which guarantees optimality when combined with path-cost g(n)."
            )

    return items[:max_items]


_SAFE_MATH_FUNCS: dict[str, Any] = {
    "sqrt": math.sqrt,
    "log": math.log,
    "log2": math.log2,
    "log10": math.log10,
    "exp": math.exp,
    "abs": abs,
    "round": round,
    "ceil": math.ceil,
    "floor": math.floor,
    "pow": pow,
    "min": min,
    "max": max,
}
_SAFE_MATH_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}
_UNIT_TAIL_RE = re.compile(
    r"\s*(?:hz|khz|mhz|ghz|samples(?:/s|/sec)?|seconds?|secs?|ms|ns|us|s|steps?|operations?|ops|comparisons?|bits?|bytes?|kb|mb|gb|units?|observations?|trials?|epochs?|parameters?|flops)\s*$",
    re.I,
)
_QUALITATIVE_BLOCK_RE = re.compile(
    r"\b(ethics|ethical|governance|policy|regulation|moral|fairness framework|history of|historical background|philosophy|stakeholder|societal impact|qualitative)\b",
    re.I,
)
_QUANTITATIVE_TOPIC_RE = re.compile(
    r"\b(sampling|nyquist|frequency|bandwidth|fft|fourier|entropy|probability|variance|standard deviation|standard error|mean|median|expectation|expected value|bayes|monte carlo|binomial|normal distribution|loss function|cross-?entropy|gradient descent|learning rate|matrix|determinant|eigen|dot product|complexity|big-?o|binary search|recurrence|throughput|latency|precision|recall|f1|accuracy|confusion matrix|voltage|current|resistance|ohms?|momentum|velocity|acceleration|kinetic|derivative|integral|regression|mse|rmse)\b",
    re.I,
)


def _normalize_math_candidate(raw: str) -> str:
    txt = str(raw or "").strip()
    if not txt or "[" in txt or "]" in txt:
        return ""
    txt = re.sub(r"`([^`]+)`", r"\1", txt)
    txt = re.sub(r"^[^0-9+\-(sqrtlogabspie]+", "", txt, flags=re.I)
    txt = _UNIT_TAIL_RE.sub("", txt).strip()
    txt = re.sub(r"\([^)]*[a-zA-Z]{4,}[^)]*\)$", "", txt).strip()
    txt = _UNIT_TAIL_RE.sub("", txt).strip()
    txt = txt.rstrip(".,;:")
    txt = re.sub(r"(?<=\d),(?=\d{3}\b)", "", txt)
    txt = txt.replace("×", "*").replace("·", "*").replace("÷", "/").replace("−", "-").replace("^", "**")
    txt = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1 * 0.01)", txt)
    txt = re.sub(r"^[~≈]+", "", txt).strip()
    return txt


def _eval_ast_math_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_math_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name) and node.id in _SAFE_MATH_CONSTS:
        return float(_SAFE_MATH_CONSTS[node.id])
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        val = _eval_ast_math_node(node.operand)
        return val if isinstance(node.op, ast.UAdd) else -val
    if isinstance(node, ast.BinOp):
        left = _eval_ast_math_node(node.left)
        right = _eval_ast_math_node(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if abs(right) < 1e-12:
                raise ValueError("Division by zero in verification")
            return left / right
        if isinstance(node.op, ast.FloorDiv):
            if abs(right) < 1e-12:
                raise ValueError("Division by zero in verification")
            return float(left // right)
        if isinstance(node.op, ast.Mod):
            return float(left % right)
        if isinstance(node.op, ast.Pow):
            if abs(right) > 64:
                raise ValueError("Exponent too large")
            return float(left**right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = _SAFE_MATH_FUNCS.get(node.func.id)
        if fn is None or node.keywords:
            raise ValueError("Unsupported function")
        args = [_eval_ast_math_node(arg) for arg in node.args]
        return float(fn(*args))
    raise ValueError("Unsupported math expression")


def _safe_eval_math_expr(expr: str) -> float | None:
    """Safely evaluate a pure numeric expression using AST without executing arbitrary Python."""
    cleaned = _normalize_math_candidate(expr)
    if not cleaned or len(cleaned) > 160:
        return None
    if re.search(r"[A-Za-z_]", re.sub(r"\b(?:sqrt|log2|log10|log|exp|abs|round|ceil|floor|pow|min|max|pi|e)\b", "", cleaned)):
        return None
    try:
        tree = ast.parse(cleaned, mode="eval")
        val = _eval_ast_math_node(tree)
        if math.isfinite(val):
            return float(val)
    except Exception:
        return None
    return None


def _verify_worked_example_calculations(md_text: str) -> tuple[str, list[dict[str, Any]]]:
    """Deterministically verify arithmetic equations inside study notes and flag discrepancies."""
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    for raw_line in str(md_text or "").splitlines():
        line = raw_line.strip()
        if not line or "=" not in line:
            continue
        clean_line = re.sub(r"^(?:[-*•]|\d+[.)]|Formula:|Given:|Step-by-Step Solution:|Final Answer:|Important:|Worked[^:]+:)\s*", "", line, flags=re.I)
        parts = [p.strip() for p in re.split(r"(?<![<>!:=])=(?!=)", clean_line) if p.strip()]
        if len(parts) < 2:
            continue
        for idx in range(len(parts) - 1):
            lhs_raw = parts[idx]
            rhs_raw = parts[idx + 1]
            if not re.search(r"[\+\-\*/\^]|sqrt|log2?|log10|ceil|floor|pow|exp", lhs_raw, re.I):
                continue
            lhs_val = _safe_eval_math_expr(lhs_raw)
            rhs_val = _safe_eval_math_expr(rhs_raw)
            if lhs_val is None or rhs_val is None:
                continue
            tol = max(1e-2, 0.015 * max(1.0, abs(rhs_val)))
            if abs(lhs_val - rhs_val) > tol:
                rec = {
                    "expression": lhs_raw,
                    "expected": round(lhs_val, 6),
                    "claimed": round(rhs_val, 6),
                    "status": "mismatch",
                }
                checks.append(rec)
                exp_str = str(int(lhs_val)) if abs(lhs_val - round(lhs_val)) < 1e-6 else f"{lhs_val:.4f}".rstrip("0").rstrip(".")
                clm_str = str(int(rhs_val)) if abs(rhs_val - round(rhs_val)) < 1e-6 else f"{rhs_val:.4f}".rstrip("0").rstrip(".")
                warnings.append(
                    f"Calculation Verification Warning: Checked `{lhs_raw}` -> evaluates to {exp_str} rather than {clm_str}."
                )
            else:
                checks.append({
                    "expression": lhs_raw,
                    "expected": round(lhs_val, 6),
                    "claimed": round(rhs_val, 6),
                    "status": "verified",
                })
    if warnings:
        existing_low = str(md_text or "").lower()
        new_warns = [w for w in warnings if w.lower() not in existing_low]
        if new_warns:
            md_text = f"{str(md_text or '').rstrip()}\n" + "\n".join(new_warns)
    return md_text, checks


def _is_quantitative_section(text: str, title: str, nature: str, template_key: str) -> bool:
    if template_key in {"numerical_solutions", "formula_sheet"}:
        return True
    combined = f"{title} {text}"
    if _QUALITATIVE_BLOCK_RE.search(combined) and not _EQUATION_RE.search(combined) and not _QUANTITATIVE_TOPIC_RE.search(combined):
        return False
    if nature in {"numerical", "algorithmic"}:
        return True
    if _QUANTITATIVE_TOPIC_RE.search(combined):
        return True
    if len(_EQUATION_RE.findall(combined)) >= 1:
        return True
    return False


def _build_grounded_numerical_supplement(
    text: str,
    title: str,
    nature: str,
    template_key: str,
) -> list[str] | None:
    """Create a domain-accurate worked numerical example only when quantitative reasoning fits the section."""
    if not _is_quantitative_section(text, title, nature, template_key):
        return None
    low = f"{title} {text}".lower()

    if any(k in low for k in ("nyquist", "sampling rate", "sampling frequency", "aliasing")):
        f_max = 4000
        dur = 3
        fs = 2 * f_max
        total_samples = fs * dur
        return [
            "Worked Practice Example (AI-Generated): Nyquist Sampling Requirement & Sample Budget",
            f"Problem: Determine the minimum Nyquist sampling rate and total discrete samples captured over {dur} seconds for a signal with highest frequency component f_max = {f_max} Hz.",
            f"Given: Highest signal frequency f_max = {f_max} Hz; recording duration T = {dur} s.",
            "Formula: f_s_min = 2 * f_max and N = f_s * T",
            f"Step-by-Step Solution: Minimum Nyquist rate is 2 * {f_max} = {fs} Hz. Multiplying by T = {dur} s yields 2 * {f_max} * {dur} = {total_samples} samples.",
            f"Final Answer: f_s_min = 2 * {f_max} = {fs} Hz; minimum N = {fs} * {dur} = {total_samples} samples",
            "Interpretation: Sampling strictly above this threshold prevents high-frequency spectral fold-over (aliasing) during analog-to-digital reconstruction.",
        ]

    if any(k in low for k in ("binary search", "logarithmic", "o(log n)", "divide and conquer")):
        n_items = 1024
        steps = int(math.ceil(math.log2(n_items))) + 1
        return [
            "Worked Practice Example (AI-Generated): Worst-Case Binary Search Comparisons",
            f"Problem: Calculate the maximum number of midpoint comparisons needed to locate or confirm the absence of a target in a sorted array of N = {n_items} elements.",
            f"Given: Sorted array length N = {n_items}.",
            "Formula: max_comparisons = floor(log2(N)) + 1",
            f"Step-by-Step Solution: Since log2({n_items}) = {int(math.log2(n_items))}, each comparison halves the search interval, giving log2({n_items}) + 1 = {steps} steps.",
            f"Final Answer: log2({n_items}) + 1 = {steps} comparisons",
            "Interpretation: Even when array size exceeds one thousand items, logarithmic halving keeps worst-case lookup latency bounded to 11 comparisons.",
        ]

    if any(k in low for k in ("monte carlo", "stochastic", "standard error", "random walk")):
        sigma = 2.0
        n_trials = 100
        std_err = sigma / math.sqrt(n_trials)
        return [
            "Worked Practice Example (AI-Generated): Monte Carlo Standard Error Scaling",
            f"Problem: Estimate the standard error of the sample mean after N = {n_trials} independent trials when single-trial standard deviation is sigma = {sigma:.1f}.",
            f"Given: Single-trial standard deviation sigma = {sigma:.1f}; independent sample count N = {n_trials}.",
            "Formula: SE = sigma / sqrt(N)",
            f"Step-by-Step Solution: Compute sqrt({n_trials}) = {int(math.sqrt(n_trials))}, then divide SE = {sigma:.1f} / sqrt({n_trials}) = {std_err:.2f}.",
            f"Final Answer: {sigma:.1f} / sqrt({n_trials}) = {std_err:.2f}",
            "Interpretation: Reducing estimation error by another factor of 10 requires 100x more independent simulation trials because uncertainty scales as 1/sqrt(N).",
        ]

    if any(k in low for k in ("precision", "recall", "f1", "confusion matrix", "classification", "accuracy")):
        tp, fp, fn = 18, 2, 6
        prec = tp / (tp + fp)
        rec = tp / (tp + fn)
        f1 = (2 * prec * rec) / (prec + rec)
        return [
            "Worked Practice Example (AI-Generated): Binary Classifier Precision, Recall & F1-Score",
            f"Problem: Evaluate a diagnostic classifier given TP = {tp}, FP = {fp}, and FN = {fn}.",
            f"Given: True Positives TP = {tp}; False Positives FP = {fp}; False Negatives FN = {fn}.",
            "Formula: Precision = TP / (TP + FP), Recall = TP / (TP + FN), F1 = 2 * Precision * Recall / (Precision + Recall)",
            f"Step-by-Step Solution: Precision = {tp} / ({tp} + {fp}) = {prec:.2f}. Recall = {tp} / ({tp} + {fn}) = {rec:.2f}. Harmonic mean F1 = 2 * {prec:.2f} * {rec:.2f} / ({prec:.2f} + {rec:.2f}) = {f1:.2f}.",
            f"Final Answer: 2 * 0.90 * 0.75 / (0.90 + 0.75) = {f1:.2f} (Precision = {prec:.2f}, Recall = {rec:.2f})",
            "Interpretation: Although 90% of positive predictions are correct, missed detections reduce Recall to 75%, yielding a balanced F1 score of 0.82.",
        ]

    if any(k in low for k in ("gradient descent", "learning rate", "weight update", "backprop", "loss function", "neural network", "machine learning", "deep learning")):
        w0 = 1.5
        lr = 0.1
        grad = 3.0
        w1 = w0 - lr * grad
        return [
            "Worked Practice Example (AI-Generated): Single Gradient Descent Parameter Update",
            f"Problem: Perform one gradient descent weight update starting from w_0 = {w0} with learning rate alpha = {lr} when the loss gradient is dL/dw = {grad:.1f}.",
            f"Given: Initial weight w_0 = {w0}; learning rate alpha = {lr}; derivative dL/dw = {grad:.1f}.",
            "Formula: w_new = w_0 - alpha * (dL/dw)",
            f"Step-by-Step Solution: Multiply step size {lr} * {grad:.1f} = {lr * grad:.2f}, then subtract from w_0: {w0} - {lr} * {grad:.1f} = {w1:.2f}.",
            f"Final Answer: {w0} - {lr} * {grad:.1f} = {w1:.2f}",
            "Interpretation: Stepping opposite the positive gradient lowers the objective value, while keeping alpha small prevents overshooting the minimum.",
        ]

    if any(k in low for k in ("probability", "bayes", "entropy", "variance", "mean")):
        p = 0.8
        var = p * (1.0 - p)
        return [
            "Worked Practice Example (AI-Generated): Bernoulli Trial Expected Value & Variance",
            f"Problem: Compute the expected value and variance of a binary random variable X with success probability p = {p}.",
            f"Given: Success probability p = {p}.",
            "Formula: E[X] = p and Var(X) = p * (1 - p)",
            f"Step-by-Step Solution: E[X] = {p}, and Var(X) = {p} * (1 - {p}) = {var:.2f}.",
            f"Final Answer: {p} * (1 - {p}) = {var:.2f}",
            "Interpretation: Variance quantifies outcome spread around the mean and reaches its maximum at p = 0.5.",
        ]

    return None


def _apply_numerical_verification_to_sections(sections: list[dict[str, Any]]) -> dict[str, Any]:
    """Run deterministic arithmetic checks across all synthesized sections and re-render HTML if warnings were added."""
    total_checked = 0
    total_verified = 0
    total_mismatches = 0
    details: list[dict[str, Any]] = []
    for sec in sections:
        md_body = str(sec.get("english_note") or "")
        updated_md, checks = _verify_worked_example_calculations(md_body)
        if checks:
            total_checked += len(checks)
            verified_n = sum(1 for c in checks if c["status"] == "verified")
            mismatch_n = sum(1 for c in checks if c["status"] == "mismatch")
            total_verified += verified_n
            total_mismatches += mismatch_n
            details.extend({"section": sec.get("note_title", ""), **c} for c in checks)
        if updated_md != md_body:
            sec["english_note"] = updated_md
            sec["content_html"] = sanitize_study_html(markdown_to_study_html(updated_md))
    return {
        "equations_checked": total_checked,
        "verified_count": total_verified,
        "mismatch_count": total_mismatches,
        "checks": details[:25],
    }


def _compose_local_academic_section(
    group: list[ASRSegmentResult],
    sec_idx: int,
    *,
    template_key: str,
    model_info: str,
    summary_hint: str = "",
) -> dict[str, Any]:
    raw_excerpt = " ".join(s.text for s in group if s.text).strip()
    sents = _deduplicate_sentences(_split_sentences(raw_excerpt))
    if not sents and summary_hint:
        sents = _deduplicate_sentences(_split_sentences(summary_hint))
    combined_clean = " ".join(sents).strip()
    seg_ids: list[int] = []
    for s in group:
        if s.segment_index not in seg_ids:
            seg_ids.append(s.segment_index)
    start_sec = min(s.start_sec for s in group)
    end_sec = max(s.end_sec for s in group)

    nature = _classify_topic_nature(combined_clean, template_key)
    title = _infer_academic_title(combined_clean, sec_idx, nature)

    defs = [s for s in sents if _DEF_RE.search(s)]
    procs = [s for s in sents if _PROC_RE.search(s)]
    nums = [s for s in sents if _NUM_EX_RE.search(s)]
    comps = [s for s in sents if _COMPARE_RE.search(s)]
    conds = [s for s in sents if _CONDITION_RE.search(s)]
    slide_refs = [s for s in sents if _SLIDE_LIMIT_RE.search(s)]
    eqs: list[str] = []
    for s in sents:
        for m in _EQUATION_RE.finditer(s):
            tok = m.group(0).strip()
            if tok not in eqs:
                eqs.append(tok)

    used_in_special: set[str] = set()
    used_norms: set[str] = set()

    def _claim(item: str) -> bool:
        norm = re.sub(r"[^a-z0-9]+", " ", item.lower()).strip()
        if not norm or item in used_in_special or norm in used_norms:
            return False
        used_in_special.add(item)
        used_norms.add(norm)
        return True

    md_parts: list[str] = []

    if defs and _claim(defs[0]):
        md_parts.append(f"Definition: {defs[0]}")

    if nature == "algorithmic":
        if procs:
            step_lines: list[str] = []
            for step_s in procs[:6]:
                if _claim(step_s):
                    step_lines.append(f"{len(step_lines) + 1}. {step_s}")
            if step_lines:
                md_parts.append("## Algorithm Execution Steps")
                md_parts.extend(step_lines)
        if eqs:
            md_parts.append(f"Formula: {'  |  '.join(eqs[:8])}")
    elif nature == "numerical":
        has_uncertain_asr = any(getattr(s, "asr_uncertainty_flag", False) or getattr(s, "needs_audio_check", False) for s in group)
        md_parts.append("Worked Lecture Example (From Transcript): Quantitative problem covered in lecture.")
        md_parts.append(f"Problem: Determine the required outcome for {title}.")
        if nums and _claim(nums[0]):
            md_parts.append(f"Given: {nums[0]}")
        if eqs:
            md_parts.append(f"Formula: {'  |  '.join(eqs[:8])}")
        mid_nums = [x for x in nums[1:-1] if _claim(x)] if len(nums) > 2 else [x for x in nums[1:] if _claim(x)]
        if mid_nums:
            md_parts.append("Step-by-Step Solution: " + " ".join(mid_nums))
        if len(nums) >= 2:
            ans_cand = next((n for n in reversed(nums) if n not in used_in_special and any(ch.isdigit() for ch in n)), "")
            if ans_cand and _claim(ans_cand):
                md_parts.append(f"Final Answer: {ans_cand}")
        if has_uncertain_asr:
            md_parts.append(
                "Note on ASR Uncertainty: One or more spoken figures or symbols in this segment had elevated ASR uncertainty; confirm against the source recording or board slide."
            )
    else:
        if eqs:
            md_parts.append(f"Formula: {'  |  '.join(eqs[:8])}")

    core_points = [s for s in sents if s not in comps and _claim(s)]
    if core_points:
        heading = "## Technical Mechanisms & Analysis" if nature == "technical" else "## Conceptual Mechanisms & Lecture Coverage"
        kept_core = [
            cp for idx_cp, cp in enumerate(core_points)
            if idx_cp < 8 or any(ch.isdigit() for ch in cp) or _EQUATION_RE.search(cp) or _CONDITION_RE.search(cp) or _DEF_RE.search(cp)
        ]
        if kept_core:
            md_parts.append(heading)
            for cp in kept_core:
                md_parts.append(f"- {cp}")

    if conds:
        for cond_s in conds[:3]:
            if _claim(cond_s):
                md_parts.append(f"Important: Condition / Qualification — {cond_s}")

    if comps:
        fresh_comps = [c for c in comps if _claim(c)]
        if fresh_comps:
            md_parts.extend(_build_local_comparison_table(fresh_comps))

    if nature != "numerical" and nums:
        rem_nums = [x for x in nums if _claim(x)]
        if rem_nums:
            md_parts.append("## Worked Examples & Empirical Evidence")
            for ex in rem_nums:
                md_parts.append(f"- {ex}")

    for enrich_line in _extract_academic_clarifications_and_corrections(raw_excerpt, sents, max_items=3):
        md_parts.append(enrich_line)

    if nature != "numerical" and not nums:
        supp_example = _build_grounded_numerical_supplement(combined_clean, title, nature, template_key)
        if supp_example:
            md_parts.extend(supp_example)

    if slide_refs:
        md_parts.append(
            "Source Note: The lecturer referenced a visual board or slide diagram here. "
            "Verify unseen visual equations against the lecture recording."
        )

    if not md_parts and sents:
        md_parts.append("## Key Points")
        for s in sents[:5]:
            if _claim(s):
                md_parts.append(f"- {s}")

    md_text = "\n".join(md_parts).strip()
    html_text = sanitize_study_html(markdown_to_study_html(md_text))
    preserved = extract_preserved_terms(f"{raw_excerpt}\n{md_text}")

    sec_type = "topic"
    if nature == "algorithmic":
        sec_type = "algorithm"
    elif nature == "numerical":
        sec_type = "worked_example"
    elif defs:
        sec_type = "definition"

    return {
        "chunk_index": sec_idx,
        "sort_order": sec_idx,
        "note_title": title,
        "section_type": sec_type,
        "source_segment_ids": seg_ids,
        "start_sec": start_sec,
        "end_sec": end_sec,
        "source_asr_excerpt": raw_excerpt,
        "english_note": md_text,
        "content_html": html_text,
        "preserved_terms": preserved,
        "model_info": model_info,
    }


_LLM_EXTRACT_SYSTEM = (
    "You are an expert university-level academic note extraction engine. Analyze the cleaned lecture transcript segment "
    "and extract structured technical concepts, mechanisms, equations, procedures, numerical examples, comparisons, and "
    "potential speaker oversimplifications as strict JSON. Completely IGNORE greetings, housekeeping, and promotional calls to action "
    "(e.g., subscribe/like/bell reminders). NEVER invent lecture examples, equations, or claims absent from the transcript. "
    "Flag any scientifically imprecise or exaggerated generalizations, and mark any garbled/ambiguous ASR numbers as uncertain "
    "(asr_uncertain: true) rather than guessing."
)

_LLM_DIAGRAM_PLAN_SYSTEM = (
    "You are LexiTrace's Visual Diagram Planning Architect. Analyze the complete lecture transcript or concept inventories BEFORE note writing.\n"
    "Your job is ONLY to plan genuinely helpful visual diagrams (0 to 3 max) where spatial relationships clarify complex concepts.\n"
    "Do NOT generate filler diagrams when simple prose suffices—return {\"diagrams\": []} if no visual explanation is warranted.\n\n"
    "Choose the best representation type per concept:\n"
    "- 'hierarchy': subset/parent-child taxonomies (e.g., AI -> ML -> Deep Learning & intersecting disciplines)\n"
    "- 'mind_map': central core idea radiating to 3-5 interconnected concepts or properties (use central 'ellipse' or 'circle' + outer 'rounded_rect' nodes)\n"
    "- 'architecture': multi-stage pipelines, neural layers, memory hierarchies, system components\n"
    "- 'flowchart': branching algorithms, loops, decision diamonds, step-by-step derivations\n"
    "- 'comparison': side-by-side contrasting mechanisms or trade-offs\n"
    "- 'concept_map': causal/mathematical dependencies across multiple variables or theorems\n\n"
    "Layout schema on 920x440 canvas (keep shapes in x=24..880, y=24..410, >=28px apart, w=160..260, h=64..96):\n"
    "{\"diagrams\": [{\"diagram_id\": \"diag_1\", \"title\": string, \"diagram_type\": string, \"rationale\": string, "
    "\"anchor_segment_indices\": [int], \"objects\": [{\"id\": string, \"type\": \"rounded_rect\"|\"rect\"|\"diamond\"|\"circle\"|\"ellipse\"|\"callout\", "
    "\"x\": number, \"y\": number, \"w\": number, \"h\": number, \"fill\": hex, \"stroke\": hex, \"text\": string}, "
    "{\"id\": string, \"type\": \"arrow\", \"from_id\": string, \"to_id\": string, \"text\": string}]}]}"
)

_LLM_SYNTHESIS_SYSTEM = (
    "You are LexiTrace, an expert academic Lecture-to-Study-Notes synthesizer producing rigorous university-grade study notes.\n"
    "The transcript is raw source material—do NOT merely rename, mirror, or paraphrase transcript sentences.\n\n"
    "PEDAGOGICAL & SCIENTIFIC QUALITY RULES:\n"
    "1. Depth & Mechanism Over Labeling: Explain HOW and WHY concepts work—mechanisms, mathematical/logical operations, inputs -> transformations -> outputs, "
    "conditions, and relationships between concepts. If the lecturer merely names a technical term without explaining it (e.g., hypothesis testing, "
    "gradient optimization, neural layers), unpack its core mechanism concisely inside a clearly labeled line starting strictly with 'Academic Clarification:'.\n"
    "2. Scientific Accuracy & Clear Provenance: Strictly separate (a) what the lecture stated, (b) conceptual unpacking ('Academic Clarification:'), and "
    "(c) factual/scientific qualification ('Scientific Correction:'). Whenever the speaker makes an inaccurate, exaggerated, or overly rigid claim "
    "(for instance claiming deep learning has 'unlimited learning capacity', or asserting rigid 'tabular = ML vs images/audio = DL' silos), do NOT parrot "
    "the distortion uncritically; state what the speaker claimed and add a precise 'Scientific Correction:' explaining the actual bounded capacity or overlapping tendencies. "
    "Never invent fake lecture examples, datasets, or equations.\n"
    "3. Zero Redundancy & Adaptive Formatting: Ban mechanical boilerplate headings across every note (do NOT force Definition:/Explanation:/Key Takeaway: checklists). "
    "Include ONLY subsections that add genuine new information—never restate the same point across multiple bullets or callouts. "
    "Use Markdown tables for structured comparisons, fenced ``` code blocks for algorithms, numbered steps for procedures, and Formula:/Given:/Final Answer: for math/numerical derivation. "
    "Exclude all channel CTAs (subscribe/like/bell), filler, and greetings.\n"
    "4. Optimal Cohesive Organization: Merge overlapping segments cleanly. For short conceptual talks when no fixed count is locked, prefer 2-4 dense, well-structured notes rather than padding tiny fragmented sections.\n"
    "5. Planned Diagram Placement: If Planned Visual Diagrams are supplied below, link each diagram_id to the single best matching note via 'planned_diagram_ids': [string] so each visual appears alongside its explanation. "
    "You may also include an inline 'diagram' object ({title, diagram_type, objects}) using 920x440 shapes and arrow from_id/to_id if helpful.\n"
    "6. Quantitative Reasoning & Worked Numerical Examples:\n"
    "   - First determine whether the lecture or section is quantitative, formula-driven, algorithmic/complexity-based, statistical, mathematical, or engineering-calculation oriented.\n"
    "   - If the lecturer walked through an explicit numerical example: preserve every step faithfully under clearly labeled lines starting with 'Worked Lecture Example (From Transcript):', 'Problem:', 'Given:', 'Formula:', 'Step-by-Step Solution:', 'Final Answer:', and 'Interpretation:'. If ASR numbers/symbols seem garbled or incomplete, add 'Note on ASR Uncertainty:' instead of fabricating unstated digits.\n"
    "   - If a quantitative/formula/algorithmic section lacks an explicit worked example (or would substantially benefit from practice), generate 1 domain-accurate practice problem starting strictly with 'Worked Practice Example (AI-Generated):' followed by all 6 labeled lines: 'Problem:', 'Given:', 'Formula:', 'Step-by-Step Solution:', 'Final Answer:', and 'Interpretation:'. Double-check all arithmetic so every equality evaluates exactly.\n"
    "   - RELEVANCE GUARD: If the lecture/topic is purely conceptual, qualitative, ethical, policy-oriented, or historical without mathematical models, do NOT invent forced numerical or toy arithmetic examples.\n\n"
    "OUTPUT STRICT JSON ONLY:\n"
    "{\"detected_profile\": string, \"diagrams\": [optional diagrams], \"notes\": [{\"note_title\": string, "
    "\"section_type\": \"topic\"|\"definition\"|\"algorithm\"|\"worked_example\", \"source_segment_indices\": [int], "
    "\"planned_diagram_ids\": [optional strings], \"body_markdown\": string, \"diagram\": optional diagram object}]}"
)


def _partition_macro_sections(segments: list[ASRSegmentResult], max_chars: int = 10500) -> list[list[ASRSegmentResult]]:
    blocks: list[list[ASRSegmentResult]] = []
    cur: list[ASRSegmentResult] = []
    cur_len = 0
    for seg in segments:
        line = f"[{seg.segment_index} @ {int(seg.start_sec)}s] {seg.text}\n"
        if cur and cur_len + len(line) > max_chars:
            blocks.append(cur)
            cur = [seg]
            cur_len = len(line)
        else:
            cur.append(seg)
            cur_len += len(line)
    if cur:
        blocks.append(cur)
    return blocks


def _resolve_diagram_node_overlaps(objs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Clamp shapes inside 920x440 canvas and resolve overlapping bounding boxes."""
    connector_types = {"line", "arrow", "connector", "freehand"}
    placed: list[dict[str, Any]] = []
    for obj in objs:
        if obj["type"] in connector_types:
            continue
        obj["w"] = max(80.0, min(580.0, float(obj["w"])))
        obj["h"] = max(48.0, min(180.0, float(obj["h"])))
        obj["x"] = max(20.0, min(900.0 - obj["w"], float(obj["x"])))
        obj["y"] = max(20.0, min(420.0 - obj["h"], float(obj["y"])))
        for _ in range(12):
            hit = None
            for prev in placed:
                pad = 18.0
                if (
                    obj["x"] < prev["x"] + prev["w"] + pad
                    and obj["x"] + obj["w"] + pad > prev["x"]
                    and obj["y"] < prev["y"] + prev["h"] + pad
                    and obj["y"] + obj["h"] + pad > prev["y"]
                ):
                    hit = prev
                    break
            if hit is None:
                break
            next_x = hit["x"] + hit["w"] + 26.0
            if next_x + obj["w"] <= 900.0:
                obj["x"] = round(next_x, 2)
            else:
                obj["x"] = 40.0
                obj["y"] = round(min(420.0 - obj["h"], hit["y"] + hit["h"] + 28.0), 2)
        placed.append(obj)
    return objs


def _build_llm_diagram_from_spec(raw_diag: Any, attach_idx: int) -> dict[str, Any] | None:
    if not isinstance(raw_diag, dict):
        return None
    objs = raw_diag.get("objects")
    if not isinstance(objs, list) or len(objs) < 2:
        return None
    norm = _resolve_diagram_node_overlaps(sanitize_diagram_objects(objs))
    if len(norm) < 2:
        return None
    title = str(raw_diag.get("title") or "Concept Diagram").strip()[:64]
    dtype = str(raw_diag.get("diagram_type") or "concept_map").strip().lower()
    valid_attach = attach_idx if isinstance(attach_idx, int) and attach_idx >= 0 else None
    return {
        "title": title,
        "diagram_type": dtype,
        "placement_mode": "attached" if valid_attach is not None else "standalone",
        "attached_section_index": valid_attach,
        "suggestion_status": "suggested",
        "style_mode": "hand_drawn",
        "objects": norm,
        "svg_snapshot": render_diagram_svg({"width": 920, "height": 440, "style_mode": "hand_drawn", "objects": norm}),
    }


def _plan_diagrams_via_llm(
    provider: StudyNoteLLMProvider,
    source_material: str,
    *,
    lecture_title: str,
    tracker: LLMUsageTracker,
) -> list[dict[str, Any]]:
    """Run dedicated pre-synthesis LLM pass to plan genuinely informative conceptual/process diagrams."""
    plan_prompt = (
        "Stage: Diagram Planning Stage (Pre-Synthesis)\n"
        f"Lecture Title: {lecture_title or 'Academic Lecture'}\n"
        "Inspect the complete lecture material below. Identify ONLY concepts where a labelled visual diagram "
        "(hierarchy, mind_map, architecture, flowchart, comparison, or concept_map) materially improves understanding. "
        "Do not generate decorative or space-filling diagrams.\n\n"
        f"{source_material}"
    )
    try:
        plan_json, plan_res = provider.complete_json(_LLM_DIAGRAM_PLAN_SYSTEM, plan_prompt)
        tracker.record(plan_res)
    except LLMProviderError:
        return []
    raw_diags = plan_json.get("diagrams")
    if not isinstance(raw_diags, list):
        return []
    planned: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_diags[:3]):
        if not isinstance(item, dict):
            continue
        objs = item.get("objects")
        if not isinstance(objs, list) or len(objs) < 2:
            continue
        did = str(item.get("diagram_id") or f"diag_{idx + 1}").strip()
        anchor_ids = [
            int(x) for x in (item.get("anchor_segment_indices") or [])
            if isinstance(x, (int, float, str)) and str(x).isdigit()
        ]
        planned.append({
            "diagram_id": did,
            "title": str(item.get("title") or f"Concept Visual {idx + 1}").strip()[:64],
            "diagram_type": str(item.get("diagram_type") or "concept_map").strip().lower(),
            "rationale": str(item.get("rationale") or "").strip()[:180],
            "anchor_segment_indices": anchor_ids,
            "objects": objs,
        })
    return planned


def _synthesize_via_external_llm(
    provider: StudyNoteLLMProvider,
    cleaned: CleanTranscriptResult,
    *,
    lecture_title: str,
    template_key: str,
    target_note_count: int | None,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]], LLMUsageTracker]:
    tracker = LLMUsageTracker(provider=provider.config.provider, model=provider.config.model)
    seg_by_idx = {s.segment_index: s for s in cleaned.cleaned_segments}
    macro_blocks = _partition_macro_sections(cleaned.cleaned_segments, max_chars=10500)

    extracted_inventories: list[dict[str, Any]] = []
    if len(macro_blocks) > 1:
        for b_idx, blk in enumerate(macro_blocks):
            blk_text = "\n".join(f"[{s.segment_index}] ({s.start_sec:.0f}s-{s.end_sec:.0f}s) {s.text}" for s in blk)
            extract_prompt = (
                f"Lecture: {lecture_title or 'Academic Lecture'} (Macro-Section {b_idx + 1}/{len(macro_blocks)})\n"
                "Return strict JSON: {topics: [{title, nature, segment_indices, definitions, formulas, algorithm_steps, worked_examples, comparisons, conditions, speaker_oversimplifications, visual_nodes}]}.\n"
                "Remove all greetings, announcements, and promotional CTAs.\n\n"
                f"TRANSCRIPT SECTION:\n{blk_text}"
            )
            inv, call_res = provider.complete_json(_LLM_EXTRACT_SYSTEM, extract_prompt)
            tracker.record(call_res)
            extracted_inventories.append(inv)
        source_material = "HIERARCHICAL CONCEPT INVENTORIES:\n" + json.dumps(extracted_inventories, ensure_ascii=False)
    else:
        source_material = "CLEANED TIMESTAMPED TRANSCRIPT:\n" + "\n".join(
            f"[{s.segment_index}] ({s.start_sec:.0f}s-{s.end_sec:.0f}s) {s.text}" for s in cleaned.cleaned_segments
        )

    planned_diagrams = _plan_diagrams_via_llm(
        provider,
        source_material,
        lecture_title=lecture_title,
        tracker=tracker,
    )
    plan_manifest = [
        {
            "diagram_id": d["diagram_id"],
            "title": d["title"],
            "diagram_type": d["diagram_type"],
            "rationale": d["rationale"],
            "anchor_segment_indices": d["anchor_segment_indices"],
        }
        for d in planned_diagrams
    ]

    word_total = cleaned.cleaned_word_count
    if target_note_count and target_note_count > 0:
        count_rule = f"Organize into EXACTLY {target_note_count} distinct, non-overlapping academic notes covering the whole lecture."
    elif word_total <= 700:
        count_rule = (
            f"This is a short lecture (~{word_total} words). Choose the OPTIMAL natural count (typically 2 to 4 cohesive, richly explained topic notes) "
            "without forcing artificial fragmentation or duplicate headings."
        )
    else:
        count_rule = (
            f"Organize into the optimal number of cohesive, non-overlapping academic topic notes for a {word_total}-word lecture "
            "(typically 5 to 12 deep notes) covering distinct concepts and worked examples cleanly."
        )

    supp_rule = (
        "Clarifications: Include helpful conceptual unpacking prefixed with 'Academic Clarification:' (or 'Optional Clarification:' for optional extras) "
        "AND include 'Scientific Correction:' whenever speaker claims require scientific qualification."
        if provider.config.include_optional_supplements
        else "Grounding: Base lecture examples and claims strictly on the transcript (do not invent lecture examples/equations), "
        "but concisely unpack unnamed technical mechanisms in 'Academic Clarification:' and qualify inaccurate/exaggerated speaker claims in 'Scientific Correction:'."
    )
    planned_block = (
        f"Planned Visual Diagrams (attach matching IDs via 'planned_diagram_ids' on the relevant note):\n{json.dumps(plan_manifest, ensure_ascii=False)}\n"
        if plan_manifest
        else "Planned Visual Diagrams: None required unless an inline diagram directly clarifies a multi-step mechanism.\n"
    )
    synthesis_prompt = (
        f"Lecture Title: {lecture_title or 'Academic Lecture'}\n"
        f"Preferred Template Guidance: {template_key}\n"
        f"Topic Organization Requirement: {count_rule}\n"
        f"Epistemic & Scientific Accuracy Requirement: {supp_rule}\n"
        f"{planned_block}\n"
        f"{source_material}"
    )

    synth_json, synth_res = provider.complete_json(_LLM_SYNTHESIS_SYSTEM, synthesis_prompt)
    tracker.record(synth_res)

    raw_notes = synth_json.get("notes")
    if not isinstance(raw_notes, list) or not raw_notes:
        raise LLMProviderError("LLM synthesis response returned no structured 'notes' items.")

    if target_note_count and len(raw_notes) > target_note_count:
        raw_notes = raw_notes[:target_note_count]

    sections: list[dict[str, Any]] = []
    llm_diagrams: list[dict[str, Any]] = []
    note_claimed_diag_ids: dict[str, int] = {}
    default_start = cleaned.cleaned_segments[0].start_sec if cleaned.cleaned_segments else 0.0
    default_end = cleaned.cleaned_segments[-1].end_sec if cleaned.cleaned_segments else 0.0

    for idx, item in enumerate(raw_notes):
        if not isinstance(item, dict):
            continue
        title = str(item.get("note_title") or f"Topic {idx + 1}").strip()[:110]
        sec_type = str(item.get("section_type") or "topic").strip().lower()
        if sec_type not in {"topic", "definition", "algorithm", "worked_example"}:
            sec_type = "topic"
        md_body = str(item.get("body_markdown") or item.get("markdown") or "").strip()
        if not md_body:
            continue
        seg_ids_raw = item.get("source_segment_indices") or item.get("source_segment_ids") or []
        seg_ids = [int(x) for x in seg_ids_raw if isinstance(x, (int, float, str)) and str(x).isdigit() and int(x) in seg_by_idx]
        if seg_ids:
            start_sec = min(seg_by_idx[sid].start_sec for sid in seg_ids)
            end_sec = max(seg_by_idx[sid].end_sec for sid in seg_ids)
            excerpt = " ".join(seg_by_idx[sid].text for sid in seg_ids)
        else:
            start_sec, end_sec = default_start, default_end
            excerpt = ""

        html_text = sanitize_study_html(markdown_to_study_html(md_body))
        preserved = extract_preserved_terms(f"{excerpt}\n{md_body}")
        sec_pos = len(sections)
        sections.append({
            "chunk_index": idx,
            "sort_order": idx,
            "note_title": title,
            "section_type": sec_type,
            "source_segment_ids": seg_ids or [s.segment_index for s in cleaned.cleaned_segments[:2]],
            "start_sec": start_sec,
            "end_sec": end_sec,
            "source_asr_excerpt": excerpt or cleaned.cleaned_text[:800],
            "english_note": md_body,
            "content_html": html_text,
            "preserved_terms": preserved,
            "model_info": f"LLM_{provider.config.provider.upper()}:{provider.config.model}",
        })
        for pdid in item.get("planned_diagram_ids") or []:
            key_pd = str(pdid).strip()
            if key_pd and key_pd not in note_claimed_diag_ids:
                note_claimed_diag_ids[key_pd] = sec_pos
        diag = _build_llm_diagram_from_spec(item.get("diagram"), sec_pos)
        if diag:
            llm_diagrams.append(diag)

    if planned_diagrams:
        for pd in planned_diagrams:
            attach_idx = note_claimed_diag_ids.get(pd["diagram_id"])
            if attach_idx is None and sections:
                anchor_set = set(pd.get("anchor_segment_indices") or [])
                best_sec = 0
                best_score = -1
                for s_i, sec in enumerate(sections):
                    sec_sids = set(sec.get("source_segment_ids") or [])
                    score = len(anchor_set & sec_sids)
                    if score > best_score:
                        best_score = score
                        best_sec = s_i
                attach_idx = best_sec
            built = _build_llm_diagram_from_spec(pd, attach_idx if attach_idx is not None else 0)
            if built:
                llm_diagrams.append(built)

    top_diagrams = synth_json.get("diagrams")
    if isinstance(top_diagrams, list):
        for td in top_diagrams[:2]:
            attach_idx = td.get("attached_section_index", 0) if isinstance(td, dict) else 0
            if not isinstance(attach_idx, int) or attach_idx >= len(sections):
                attach_idx = 0
            diag = _build_llm_diagram_from_spec(td, attach_idx)
            if diag:
                llm_diagrams.append(diag)

    if not sections:
        raise LLMProviderError("LLM synthesis produced zero valid notes.")

    analysis = analyze_lecture_structure(cleaned.cleaned_segments, template_key=template_key)
    if synth_json.get("detected_profile"):
        analysis["detected_profile"] = str(synth_json["detected_profile"])
    analysis["llm_usage"] = tracker.to_dict()
    analysis["planned_diagrams_count"] = len(planned_diagrams)
    analysis["llm_diagrams"] = llm_diagrams
    return sections, analysis, llm_diagrams, tracker


def synthesize_study_sections(
    segments: list[ASRSegmentResult],
    chunk_summaries: list[SummaryChunkResult] | None = None,
    *,
    template_key: str = "auto",
    target_note_count: int | None = None,
    is_real_inference: bool = True,
    lecture_title: str = "",
    llm_config: LLMGenerationConfig | None = None,
    llm_provider: StudyNoteLLMProvider | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Transform lecture transcript into coherent, subject-adaptive structured study notes."""
    cleaned = clean_lecture_transcript(segments)
    analysis = analyze_lecture_structure(segments, template_key=template_key)
    summary_hint_by_seg: dict[int, str] = {}
    for sc in chunk_summaries or []:
        for sid in sc.source_segment_ids:
            summary_hint_by_seg[sid] = sc.english_note

    active_provider = llm_provider
    if active_provider is None and llm_config is not None and llm_config.provider != "none":
        active_provider = build_llm_provider(llm_config)

    if active_provider is not None and cleaned.cleaned_segments:
        try:
            sections, llm_analysis, llm_diagrams, tracker = _synthesize_via_external_llm(
                active_provider,
                cleaned,
                lecture_title=lecture_title,
                template_key=template_key,
                target_note_count=target_note_count,
            )
            llm_analysis["numerical_verification"] = _apply_numerical_verification_to_sections(sections)
            quality = audit_study_notes_quality(
                " ".join(s.text for s in segments),
                cleaned.cleaned_text,
                sections,
                preserved_source_terms=llm_analysis.get("preserved_terms"),
                generation_engine=f"external_llm:{active_provider.config.provider}:{active_provider.config.model}",
            )
            llm_analysis["study_quality_audit"] = quality
            llm_analysis["llm_usage"] = tracker.to_dict()
            llm_analysis["llm_diagrams"] = llm_diagrams
            return sections, llm_analysis
        except LLMProviderError as exc:
            analysis["llm_fallback_error"] = str(exc)

    if chunk_summaries and target_note_count is None and len(chunk_summaries) <= 3:
        groups = [
            [
                ASRSegmentResult(
                    chunk_index=sc.chunk_index,
                    segment_index=sc.source_segment_ids[0] if sc.source_segment_ids else sc.chunk_index,
                    start_sec=sc.start_sec,
                    end_sec=sc.end_sec,
                    text=sc.source_asr_excerpt or sc.english_note,
                )
            ]
            for sc in chunk_summaries
        ]
    else:
        groups = _segment_cleaned_segments_by_topic(
            cleaned.cleaned_segments,
            target_note_count=target_note_count,
        )
    model_label = "Local Academic Note Synthesizer" if is_real_inference else "SAMPLE_STUB_SYNTHESIZER"
    sections = []
    for idx, grp in enumerate(groups):
        hints = " ".join(summary_hint_by_seg.get(s.segment_index, "") for s in grp).strip()
        if not hints and chunk_summaries and idx < len(chunk_summaries) and len(chunk_summaries) <= 3:
            hints = chunk_summaries[idx].english_note
        sec = _compose_local_academic_section(
            grp,
            idx,
            template_key=template_key,
            model_info=chunk_summaries[idx].model_info if (chunk_summaries and idx < len(chunk_summaries) and len(chunk_summaries) <= 3 and chunk_summaries[idx].model_info) else model_label,
            summary_hint=hints,
        )
        if chunk_summaries and idx < len(chunk_summaries) and len(chunk_summaries) <= 3:
            sec["source_segment_ids"] = list(chunk_summaries[idx].source_segment_ids) or sec["source_segment_ids"]
            sec["chunk_index"] = chunk_summaries[idx].chunk_index
        sections.append(sec)

    analysis["numerical_verification"] = _apply_numerical_verification_to_sections(sections)
    engine_tag = "local_academic_synthesizer" if is_real_inference else "sample_stub_synthesizer"
    analysis["study_quality_audit"] = audit_study_notes_quality(
        " ".join(s.text for s in segments),
        cleaned.cleaned_text,
        sections,
        preserved_source_terms=analysis.get("preserved_terms"),
        generation_engine=engine_tag,
    )
    return sections, analysis


def regenerate_single_study_note(
    note_segments: list[ASRSegmentResult],
    *,
    lecture_title: str = "",
    template_key: str = "auto",
    is_real_inference: bool = True,
    llm_config: LLMGenerationConfig | None = None,
    llm_provider: StudyNoteLLMProvider | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Regenerate one selected study note cleanly from its supporting transcript segments."""
    sections, analysis = synthesize_study_sections(
        note_segments,
        template_key=template_key,
        target_note_count=1,
        is_real_inference=is_real_inference,
        lecture_title=lecture_title,
        llm_config=llm_config,
        llm_provider=llm_provider,
    )
    if not sections:
        raise ValueError("Unable to synthesize note from empty transcript segments.")
    return sections[0], analysis


def suggest_diagrams_for_lecture(
    sections: list[dict[str, Any]],
    analysis: dict[str, Any],
    *,
    lecture_title: str = "",
) -> list[dict[str, Any]]:
    """Suggest editable hand-drawn-style diagrams grounded in LLM specs, hierarchies, comparisons, or workflows."""
    llm_diags = analysis.get("llm_diagrams") or []
    if llm_diags:
        return list(llm_diags)

    procs = analysis.get("procedures") or []
    comps = analysis.get("comparisons") or []
    corpus = f"{lecture_title}\n" + "\n".join(
        f"{s.get('note_title', '')} {s.get('source_asr_excerpt', '')} {s.get('english_note', '')}" for s in sections
    ).lower()

    has_ai_hierarchy = (
        "artificial intelligence" in corpus
        and "machine learning" in corpus
        and ("deep learning" in corpus or "neural network" in corpus)
    )
    if has_ai_hierarchy:
        objs: list[dict[str, Any]] = [
            {
                "id": "node_ai",
                "type": "rounded_rect",
                "x": 50,
                "y": 32,
                "w": 240,
                "h": 74,
                "fill": "#fffbeb",
                "stroke": "#b45309",
                "text": "Artificial Intelligence (Umbrella)",
            },
            {
                "id": "node_explicit",
                "type": "rounded_rect",
                "x": 360,
                "y": 32,
                "w": 240,
                "h": 74,
                "fill": "#f8fafc",
                "stroke": "#475569",
                "text": "Rule-Based / Explicit AI",
            },
            {
                "id": "node_ml",
                "type": "rounded_rect",
                "x": 50,
                "y": 168,
                "w": 240,
                "h": 76,
                "fill": "#fef3c7",
                "stroke": "#d97706",
                "text": "Machine Learning (Data-Driven)",
            },
            {
                "id": "node_dl",
                "type": "rounded_rect",
                "x": 50,
                "y": 308,
                "w": 240,
                "h": 76,
                "fill": "#ecfdf5",
                "stroke": "#047857",
                "text": "Deep Learning (Neural Networks)",
            },
            {"id": "edge_ai_rule", "type": "arrow", "from_id": "node_ai", "to_id": "node_explicit", "text": "hardcoded rules"},
            {"id": "edge_ai_ml", "type": "arrow", "from_id": "node_ai", "to_id": "node_ml", "text": "subset"},
            {"id": "edge_ml_dl", "type": "arrow", "from_id": "node_ml", "to_id": "node_dl", "text": "neural subset"},
        ]
        if "data science" in corpus:
            objs.extend([
                {
                    "id": "node_ds",
                    "type": "rounded_rect",
                    "x": 635,
                    "y": 168,
                    "w": 245,
                    "h": 82,
                    "fill": "#eff6ff",
                    "stroke": "#1d4ed8",
                    "text": "Data Science (Stats, EDA, Insights)",
                },
                {"id": "edge_ds_ml", "type": "arrow", "from_id": "node_ds", "to_id": "node_ml", "text": "uses ML models"},
                {"id": "edge_ds_dl", "type": "arrow", "from_id": "node_ds", "to_id": "node_dl", "text": "uses DL models"},
                {
                    "id": "note_overlap",
                    "type": "callout",
                    "callout_kind": "Important",
                    "x": 360,
                    "y": 298,
                    "w": 520,
                    "h": 86,
                    "text": "Overlap note: ML & DL excel at pattern fitting across tabular and media tasks; Data Science blends modeling with statistical inference.",
                },
            ])
        norm_objs = _resolve_diagram_node_overlaps(sanitize_diagram_objects(objs))
        return [{
            "title": "AI -> ML -> Deep Learning & Data Science Relationship",
            "diagram_type": "hierarchy",
            "placement_mode": "attached",
            "attached_section_index": 0,
            "suggestion_status": "suggested",
            "style_mode": "hand_drawn",
            "objects": norm_objs,
            "svg_snapshot": render_diagram_svg({"width": 920, "height": 440, "style_mode": "hand_drawn", "objects": norm_objs}),
        }]

    if not procs and not comps and len(sections) < 2:
        return []

    suggestions: list[dict[str, Any]] = []
    if procs:
        steps = [re.sub(r"\s+", " ", s).strip()[:52] for s in procs[:3]]
        while len(steps) < 3 and len(sections) >= len(steps) + 1:
            steps.append(sections[len(steps)]["note_title"][:44])
        if len(steps) >= 2:
            objs = []
            prev_id = ""
            for i, step_label in enumerate(steps[:3]):
                nid = f"step_{i + 1}"
                objs.append({
                    "id": nid,
                    "type": "diamond" if ("?" in step_label or "compare" in step_label.lower() or "if " in step_label.lower()) else "rounded_rect",
                    "x": 50 + i * 280,
                    "y": 115,
                    "w": 210,
                    "h": 88,
                    "fill": "#fffbeb" if i == 0 else ("#fef3c7" if i == 1 else "#ecfdf5"),
                    "stroke": "#b45309" if i == 0 else ("#d97706" if i == 1 else "#047857"),
                    "text": step_label,
                })
                if prev_id:
                    objs.append({
                        "id": f"edge_{i}",
                        "type": "arrow",
                        "from_id": prev_id,
                        "to_id": nid,
                        "text": f"Step {i}",
                    })
                prev_id = nid
            eqs = analysis.get("equations") or []
            if eqs:
                objs.append({
                    "id": "tip_eq",
                    "type": "callout",
                    "callout_kind": "Formula",
                    "x": 140,
                    "y": 270,
                    "w": 560,
                    "h": 92,
                    "text": "Source expression(s): " + " | ".join(eqs[:3]),
                })
            norm_objs = _resolve_diagram_node_overlaps(sanitize_diagram_objects(objs))
            att_idx = 0
            for idx_s, sec in enumerate(sections):
                if _PROC_RE.search(sec.get("source_asr_excerpt") or ""):
                    att_idx = idx_s
                    break
            suggestions.append({
                "title": f"{(lecture_title or 'Lecture').strip()[:36]} — Flow Sketch",
                "diagram_type": "flowchart",
                "placement_mode": "attached",
                "attached_section_index": att_idx,
                "suggestion_status": "suggested",
                "style_mode": "hand_drawn",
                "objects": norm_objs,
                "svg_snapshot": render_diagram_svg({"width": 920, "height": 420, "style_mode": "hand_drawn", "objects": norm_objs}),
            })
            return suggestions

    if comps:
        split_m = re.split(r"\b(?:whereas|versus|vs\.?|compared to|unlike)\b", comps[0], maxsplit=1, flags=re.I)
        fallback_left = sections[0]["note_title"][:44] if sections else "Approach A"
        fallback_right = sections[1]["note_title"][:44] if len(sections) >= 2 else "Approach B"
        left_lbl = (split_m[0].strip()[:44] if len(split_m) == 2 else fallback_left) or fallback_left
        right_lbl = (split_m[1].strip()[:44] if len(split_m) == 2 else fallback_right) or fallback_right
        objs = [
            {
                "id": "cmp_root",
                "type": "rounded_rect",
                "x": 310,
                "y": 28,
                "w": 290,
                "h": 72,
                "fill": "#fffbeb",
                "stroke": "#b45309",
                "text": (lecture_title or "Lecture Contrast")[:44],
            },
            {
                "id": "cmp_left",
                "type": "rounded_rect",
                "x": 60,
                "y": 175,
                "w": 270,
                "h": 92,
                "fill": "#fef3c7",
                "stroke": "#d97706",
                "text": left_lbl,
            },
            {
                "id": "cmp_mid",
                "type": "diamond",
                "x": 395,
                "y": 182,
                "w": 120,
                "h": 78,
                "fill": "#f8fafc",
                "stroke": "#475569",
                "text": "vs",
            },
            {
                "id": "cmp_right",
                "type": "rounded_rect",
                "x": 580,
                "y": 175,
                "w": 270,
                "h": 92,
                "fill": "#ecfdf5",
                "stroke": "#047857",
                "text": right_lbl,
            },
            {"id": "edge_l", "type": "arrow", "from_id": "cmp_root", "to_id": "cmp_left", "text": "approach A"},
            {"id": "edge_r", "type": "arrow", "from_id": "cmp_root", "to_id": "cmp_right", "text": "approach B"},
            {"id": "edge_m1", "type": "arrow", "from_id": "cmp_left", "to_id": "cmp_mid", "text": "compare"},
            {"id": "edge_m2", "type": "arrow", "from_id": "cmp_mid", "to_id": "cmp_right", "text": "contrast"},
        ]
        norm_objs = _resolve_diagram_node_overlaps(sanitize_diagram_objects(objs))
        suggestions.append({
            "title": f"{(lecture_title or 'Lecture').strip()[:36]} — Concept Comparison",
            "diagram_type": "comparison",
            "placement_mode": "attached",
            "attached_section_index": 0,
            "suggestion_status": "suggested",
            "style_mode": "hand_drawn",
            "objects": norm_objs,
            "svg_snapshot": render_diagram_svg({"width": 920, "height": 340, "style_mode": "hand_drawn", "objects": norm_objs}),
        })
        return suggestions

    has_arch = any(k in corpus for k in ("architecture", "pipeline", "encoder", "decoder", "input layer", "hidden layer", "stage "))
    if has_arch and (len(sections) >= 2 or any("neural" in corpus or "deep" in corpus or "input" in corpus for _ in [0])):
        layer_labels = [s["note_title"][:36] for s in sections[:4]] if len(sections) >= 2 else ["Input Features", "Transform / Layers", "Loss / Objective", "Output Prediction"]
        if "neural" in corpus or "deep" in corpus or "hidden layer" in corpus:
            layer_labels = ["Input Features (x)", "Hidden Layers (Wx + b)", "Nonlinearity + Loss", "Prediction & Update"]
        objs = []
        prev_id = ""
        x_step = 225 if len(layer_labels) <= 4 else 180
        for i_l, lbl in enumerate(layer_labels[:4]):
            nid = f"arch_{i_l + 1}"
            objs.append({
                "id": nid,
                "type": "rounded_rect",
                "x": 36 + i_l * x_step,
                "y": 95,
                "w": 185,
                "h": 88,
                "fill": "#fffbeb" if i_l == 0 else ("#fef3c7" if i_l == 1 else ("#eff6ff" if i_l == 2 else "#ecfdf5")),
                "stroke": "#b45309" if i_l == 0 else ("#d97706" if i_l == 1 else ("#1d4ed8" if i_l == 2 else "#047857")),
                "text": lbl,
            })
            if prev_id:
                objs.append({"id": f"arch_e_{i_l}", "type": "arrow", "from_id": prev_id, "to_id": nid, "text": "feeds"})
            prev_id = nid
        eqs = analysis.get("equations") or []
        if eqs:
            objs.append({
                "id": "arch_eq",
                "type": "callout",
                "callout_kind": "Formula",
                "x": 140,
                "y": 245,
                "w": 620,
                "h": 92,
                "text": "Key expressions: " + " | ".join(eqs[:3]),
            })
        norm_objs = _resolve_diagram_node_overlaps(sanitize_diagram_objects(objs))
        return [{
            "title": f"{(lecture_title or 'System').strip()[:36]} — Architecture Pipeline",
            "diagram_type": "architecture",
            "placement_mode": "attached",
            "attached_section_index": 0,
            "suggestion_status": "suggested",
            "style_mode": "hand_drawn",
            "objects": norm_objs,
            "svg_snapshot": render_diagram_svg({"width": 920, "height": 380, "style_mode": "hand_drawn", "objects": norm_objs}),
        }]

    if len(sections) >= 3:
        center_title = (lecture_title or sections[0]["note_title"]).strip()[:34]
        branch_coords = [(50, 42), (610, 42), (50, 290), (610, 290)]
        fills = ["#fffbeb", "#fef3c7", "#ecfdf5", "#eff6ff"]
        strokes = ["#b45309", "#d97706", "#047857", "#1d4ed8"]
        objs = [
            {
                "id": "mind_center",
                "type": "ellipse",
                "x": 330,
                "y": 152,
                "w": 250,
                "h": 110,
                "fill": "#fef3c7",
                "stroke": "#b45309",
                "text": center_title,
            }
        ]
        for idx_s, sec in enumerate(sections[:4]):
            bx, by = branch_coords[idx_s]
            bid = f"branch_{idx_s + 1}"
            objs.append({
                "id": bid,
                "type": "rounded_rect",
                "x": bx,
                "y": by,
                "w": 240,
                "h": 82,
                "fill": fills[idx_s],
                "stroke": strokes[idx_s],
                "text": sec["note_title"][:42],
            })
            objs.append({
                "id": f"mind_e_{idx_s + 1}",
                "type": "arrow",
                "from_id": "mind_center",
                "to_id": bid,
                "text": sec.get("section_type", "concept").replace("_", " "),
            })
        norm_objs = _resolve_diagram_node_overlaps(sanitize_diagram_objects(objs))
        return [{
            "title": f"{(lecture_title or 'Lecture').strip()[:36]} — Concept Mind Map",
            "diagram_type": "mind_map",
            "placement_mode": "attached",
            "attached_section_index": 0,
            "suggestion_status": "suggested",
            "style_mode": "hand_drawn",
            "objects": norm_objs,
            "svg_snapshot": render_diagram_svg({"width": 920, "height": 420, "style_mode": "hand_drawn", "objects": norm_objs}),
        }]

    if len(sections) >= 2 and (analysis.get("definitions") or analysis.get("equations")):
        shown = sections[:4]
        coords = [(60, 48), (480, 48), (60, 210), (480, 210)]
        fills = ["#fffbeb", "#fef3c7", "#ecfdf5", "#eff6ff"]
        strokes = ["#b45309", "#d97706", "#047857", "#1d4ed8"]
        objs = []
        for idx_s, sec in enumerate(shown):
            x_c, y_c = coords[idx_s]
            objs.append({
                "id": f"topic_{idx_s + 1}",
                "type": "rounded_rect",
                "x": x_c,
                "y": y_c,
                "w": 300,
                "h": 88,
                "fill": fills[idx_s],
                "stroke": strokes[idx_s],
                "text": sec["note_title"][:44],
            })
            if idx_s > 0:
                objs.append({
                    "id": f"edge_t_{idx_s}",
                    "type": "arrow",
                    "from_id": f"topic_{idx_s}",
                    "to_id": f"topic_{idx_s + 1}",
                    "text": "connects",
                })
        norm_objs = _resolve_diagram_node_overlaps(sanitize_diagram_objects(objs))
        suggestions.append({
            "title": f"{(lecture_title or 'Lecture').strip()[:36]} — Concept Map",
            "diagram_type": "concept_map",
            "placement_mode": "attached",
            "attached_section_index": 0,
            "suggestion_status": "suggested",
            "style_mode": "hand_drawn",
            "objects": norm_objs,
            "svg_snapshot": render_diagram_svg({"width": 920, "height": 360, "style_mode": "hand_drawn", "objects": norm_objs}),
        })
    return suggestions
