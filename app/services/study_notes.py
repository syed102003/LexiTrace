"""Structured lecture understanding, topic-based study-note synthesis, and source-grounded diagram suggestions."""

from __future__ import annotations

from html import escape, unescape
import re
from typing import Any

from .diagrams import get_diagram_template, render_diagram_svg, sanitize_diagram_objects
from .guards import extract_preserved_terms
from .interfaces import ASRSegmentResult, SummaryChunkResult

_DEF_RE = re.compile(
    r"\b(is defined as|defined as|refers to|means|known as|is a technique|is an algorithm|is called|represents)\b",
    re.I,
)
_PROC_RE = re.compile(
    r"\b(step\s*\d+|first|second|third|then|next|initialize|set|repeat|loop|iterate|compare|halve|discard|return|base case|while|if\s+.+then)\b",
    re.I,
)
_NUM_EX_RE = re.compile(
    r"\b(example|suppose|consider|given|calculate|compute|find|array|trace|allocation|fault|hit ratio|throughput|answer|let\s+[a-z]\s*=)\b",
    re.I,
)
_EQUATION_RE = re.compile(
    r"([A-Za-z0-9_\)\]]+\s*=\s*[^,;.]+|O\([^)]+\)|Θ\([^)]+\)|Ω\([^)]+\)|\b\d+(?:\.\d+)?\s*(?:kHz|Hz|MHz|GHz|ms|ns|us|s|KB|MB|GB|%|bits)\b)",
    re.I,
)
_COMPARE_RE = re.compile(r"\b(vs\.?|versus|compared to|unlike|whereas|advantage|disadvantage|trade-?off)\b", re.I)
_SLIDE_LIMIT_RE = re.compile(r"\b(on the slide|on this slide|on the board|as shown here|look at this|this diagram|this figure|see here)\b", re.I)

_ALLOWED_HTML_TAGS = {
    "h2", "h3", "h4", "p", "br", "strong", "b", "em", "i", "u", "mark", "code", "pre",
    "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "div", "span", "blockquote",
}
_STRIP_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.I | re.S)
_EVENT_ATTR_RE = re.compile(r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.I)
_JS_URI_RE = re.compile(r"javascript\s*:", re.I)

def sanitize_study_html(raw_html: str) -> str:
    """Cleanly sanitize user/editor HTML while preserving study formatting, tables, formulas, and callouts."""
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
            return f"</{tag}>"
        attrs: list[str] = []
        for attr_name in ("class", "dir", "lang", "colspan", "rowspan"):
            am = re.search(rf"""\b{attr_name}\s*=\s*(?:"([^"]*)"|'([^']*)')""", full, re.I)
            if am:
                val = am.group(1) if am.group(1) is not None else am.group(2)
                safe_val = escape(val, quote=True)
                attrs.append(f'{attr_name}="{safe_val}"')
        attr_str = (" " + " ".join(attrs)) if attrs else ""
        self_close = " /" if tag == "br" or full.endswith("/>") else ""
        return f"<{tag}{attr_str}{self_close}>"

    return re.sub(r"<[^>]+>", _filter_tag, cleaned).strip()

def markdown_to_study_html(text: str) -> str:
    """Convert structured Markdown study text into clean HTML sections, lists, tables, formulas, and callouts."""
    lines = str(text or "").splitlines()
    out: list[str] = []
    in_ul = False
    in_ol = False
    table_rows: list[list[str]] = []

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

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
        elif re.match(r"^(Quick Tip|Important|Remember|Definition|Key Takeaway|Common Mistake|Final Answer|Source Note|Warning)\s*:", s, re.I):
            _close_lists()
            label, _, rest = s.partition(":")
            cls = "callout-warn" if label.lower() in {"warning", "common mistake", "source note", "important"} else (
                "callout-answer" if label.lower() == "final answer" else "callout-tip"
            )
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

    _close_lists()
    _flush_table()
    return "\n".join(out) if out else f"<p>{escape(text or '')}</p>"

def _inline_md_to_html(text: str) -> str:
    s = escape(text or "")
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"==([^=]+)==", r"<mark>\1</mark>", s)
    return s

def study_html_to_text(raw_html: str) -> str:
    """Extract clean readable structured Markdown/plain text from rich study HTML."""
    txt = str(raw_html or "")
    if "<" not in txt:
        return txt.strip()
    txt = re.sub(r"<h[23][^>]*>(.*?)</h[23]>", r"\n### \1\n", txt, flags=re.I | re.S)
    txt = re.sub(r"<h4[^>]*>(.*?)</h4>", r"\n#### \1\n", txt, flags=re.I | re.S)
    txt = re.sub(r"<li[^>]*>(.*?)</li>", r"\n- \1", txt, flags=re.I | re.S)
    txt = re.sub(r"<tr[^>]*>(.*?)</tr>", lambda m: "\n| " + " | ".join(re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", m.group(1), re.I | re.S)) + " |", txt, flags=re.I | re.S)
    txt = re.sub(r"<br\s*/?>", "\n", txt, flags=re.I)
    txt = re.sub(r"</(p|div|blockquote|ul|ol|table)>", "\n", txt, flags=re.I)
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

def analyze_lecture_structure(
    segments: list[ASRSegmentResult],
    template_key: str = "auto",
) -> dict[str, Any]:
    """Identify content structure (definitions, steps, formulas, worked examples, comparisons) from transcript."""
    full_text = " ".join(s.text for s in segments if s.text)
    sentences = _split_sentences(full_text)

    definitions: list[str] = []
    procedures: list[str] = []
    equations: list[str] = []
    examples: list[str] = []
    comparisons: list[str] = []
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
        "limitations": limitations,
        "preserved_terms": extract_preserved_terms(full_text),
    }

def _infer_section_title(excerpt: str, summary_text: str, idx: int, analysis: dict[str, Any]) -> str:
    combined = f"{summary_text} {excerpt}".lower()
    if idx == 0 and any(k in combined for k in ("definition", "precondition", "overview", "introduction", "fundamental", "foundation")):
        return "Core Concepts & Preconditions"
    if _NUM_EX_RE.search(combined) and any(c.isdigit() for c in combined):
        return "Worked Example & Numerical Trace"
    if _PROC_RE.search(combined) and any(k in combined for k in ("step", "loop", "midpoint", "algorithm", "procedure")):
        return "Step-by-Step Procedure & Mechanism"
    if _COMPARE_RE.search(combined) or "complexity" in combined or "o(log" in combined:
        return "Comparisons, Bounds & Key Takeaways"

    plain = re.sub(r"\[[^\]]+\]", "", summary_text or excerpt).strip()
    plain = re.sub(r"^[-*•#\s]+", "", plain)
    first_clause = re.split(r"[.;:\n]", plain)[0].strip()
    words = [w for w in first_clause.split() if len(w) > 1][:6]
    if len(words) >= 3:
        candidate = " ".join(words).rstrip(",:-")
        return candidate[:54].title() if candidate.islower() else candidate[:54]
    return f"Section {idx + 1}: Core Lecture Topic"

def _group_chunks_for_study_notes(
    chunk_summaries: list[SummaryChunkResult],
    seg_by_idx: dict[int, ASRSegmentResult],
    *,
    target_note_count: int | None = None,
) -> list[list[SummaryChunkResult]]:
    """Group or partition chunks/sentences to honor preferred target_note_count without inventing content."""
    if not chunk_summaries:
        return []

    if target_note_count is not None and target_note_count > 0:
        req_n = max(1, min(50, int(target_note_count)))
        if len(chunk_summaries) >= req_n:
            groups: list[list[SummaryChunkResult]] = []
            total = len(chunk_summaries)
            for i in range(req_n):
                start_i = (i * total) // req_n
                end_i = ((i + 1) * total) // req_n
                if start_i < end_i:
                    groups.append(chunk_summaries[start_i:end_i])
            return groups

        fine_units: list[SummaryChunkResult] = []
        for sc in chunk_summaries:
            sents = _split_sentences(sc.source_asr_excerpt or sc.english_note)
            if len(sents) <= 1:
                fine_units.append(sc)
                continue
            span = max(1.0, float(sc.end_sec) - float(sc.start_sec))
            for j, sent in enumerate(sents):
                s0 = round(float(sc.start_sec) + (span * j) / len(sents), 2)
                s1 = round(float(sc.start_sec) + (span * (j + 1)) / len(sents), 2)
                fine_units.append(
                    SummaryChunkResult(
                        chunk_index=len(fine_units),
                        source_segment_ids=list(sc.source_segment_ids),
                        start_sec=s0,
                        end_sec=s1,
                        source_asr_excerpt=sent,
                        english_note=sent if len(chunk_summaries) < req_n else sc.english_note,
                        hit_max_new_tokens=sc.hit_max_new_tokens,
                        natural_eos=sc.natural_eos,
                        model_info=sc.model_info,
                    )
                )
        if len(fine_units) <= req_n:
            return [[u] for u in fine_units]
        groups = []
        total_u = len(fine_units)
        for i in range(req_n):
            start_i = (i * total_u) // req_n
            end_i = ((i + 1) * total_u) // req_n
            if start_i < end_i:
                groups.append(fine_units[start_i:end_i])
        return groups

    n = len(chunk_summaries)
    if n <= 3:
        return [[sc] for sc in chunk_summaries]

    groups = []
    cur: list[SummaryChunkResult] = []
    cur_words = 0
    for sc in chunk_summaries:
        words = len((sc.source_asr_excerpt or "").split())
        should_split = bool(cur) and (
            cur_words + words > 420
            or (len(cur) >= 2)
            or bool(_NUM_EX_RE.search(sc.source_asr_excerpt or "") and not _NUM_EX_RE.search(cur[-1].source_asr_excerpt or ""))
        )
        if should_split:
            groups.append(cur)
            cur = [sc]
            cur_words = words
        else:
            cur.append(sc)
            cur_words += words
    if cur:
        groups.append(cur)
    return groups

def _compose_structured_section(
    group: list[SummaryChunkResult],
    sec_idx: int,
    seg_by_idx: dict[int, ASRSegmentResult],
    template_key: str,
    is_real_inference: bool,
) -> dict[str, Any]:
    """Turn grouped ASR/summary chunks into a rich structured study-note section without inventing facts."""
    combined_excerpt = " ".join(sc.source_asr_excerpt for sc in group if sc.source_asr_excerpt).strip()
    combined_summary = "\n".join(sc.english_note for sc in group if sc.english_note).strip()
    seg_ids: list[int] = []
    seen_ids: set[int] = set()
    for sc in group:
        for sid in sc.source_segment_ids:
            if sid not in seen_ids:
                seen_ids.add(sid)
                seg_ids.append(sid)

    start_sec = min(sc.start_sec for sc in group)
    end_sec = max(sc.end_sec for sc in group)
    dummy_segs = [
        seg_by_idx.get(sid)
        or ASRSegmentResult(chunk_index=sec_idx, segment_index=sid, start_sec=start_sec, end_sec=end_sec, text=combined_excerpt)
        for sid in seg_ids
    ]
    local_analysis = analyze_lecture_structure(dummy_segs, template_key=template_key)
    title = _infer_section_title(combined_excerpt, combined_summary, sec_idx, local_analysis)

    md_parts: list[str] = []
    profile = local_analysis["detected_profile"]

    if local_analysis["definitions"]:
        md_parts.append(f"Definition: {local_analysis['definitions'][0]}")

    summary_lines = [
        re.sub(r"^[-*•]\s*", "", ln).strip()
        for ln in combined_summary.splitlines()
        if ln.strip()
    ]
    if summary_lines:
        md_parts.append("## Key Explanations & Details")
        for ln in summary_lines:
            if ln.startswith("#") or re.match(r"^(Formula|Equation|Definition|Tip|Important|Remember|Final Answer)\s*:", ln, re.I):
                md_parts.append(ln)
            else:
                md_parts.append(f"- {ln}")

    if profile == "algorithm_notes" and local_analysis["procedures"]:
        md_parts.append("## Step-by-Step Procedure")
        for step_i, step_sent in enumerate(local_analysis["procedures"][:5], start=1):
            md_parts.append(f"{step_i}. {step_sent}")

    if local_analysis["equations"]:
        eq_joined = "  |  ".join(local_analysis["equations"][:6])
        md_parts.append(f"Formula: {eq_joined}")

    if local_analysis["examples"] and (profile in {"numerical_solutions", "algorithm_notes", "general"} or len(local_analysis["examples"]) >= 1):
        md_parts.append("## Worked Example / Context")
        for ex in local_analysis["examples"][:3]:
            md_parts.append(f"- {ex}")

    if local_analysis["comparisons"]:
        md_parts.append("## Key Comparison")
        md_parts.append("| Aspect / Source Statement | Notes from Lecture |")
        md_parts.append("|---|---|")
        for cmp_sent in local_analysis["comparisons"][:3]:
            md_parts.append(f"| Comparison Point | {cmp_sent} |")

    if local_analysis["limitations"]:
        md_parts.append(
            "Source Note: The lecturer referenced a visual slide or board diagram in this segment. "
            "Verify unseen equations or figures directly against the recording or insert a diagram below."
        )

    if not md_parts:
        md_parts.append(combined_summary or combined_excerpt)

    md_text = "\n".join(md_parts).strip()
    html_text = sanitize_study_html(markdown_to_study_html(md_text))
    preserved = extract_preserved_terms(f"{combined_excerpt}\n{md_text}")

    sec_type = "topic"
    if profile == "algorithm_notes" and local_analysis["procedures"]:
        sec_type = "algorithm"
    elif local_analysis["examples"] and local_analysis["equations"]:
        sec_type = "worked_example"
    elif local_analysis["definitions"]:
        sec_type = "definition"

    return {
        "chunk_index": sec_idx,
        "sort_order": sec_idx,
        "note_title": title,
        "section_type": sec_type,
        "source_segment_ids": seg_ids,
        "start_sec": start_sec,
        "end_sec": end_sec,
        "source_asr_excerpt": combined_excerpt,
        "english_note": md_text,
        "content_html": html_text,
        "preserved_terms": preserved,
        "model_info": group[0].model_info if group else ("Structured Study Synthesizer" if is_real_inference else "SAMPLE_STUB"),
    }

def synthesize_study_sections(
    segments: list[ASRSegmentResult],
    chunk_summaries: list[SummaryChunkResult],
    *,
    template_key: str = "auto",
    target_note_count: int | None = None,
    is_real_inference: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build coherent structured study sections from ASR segments and summary chunks."""
    seg_by_idx = {s.segment_index: s for s in segments}
    analysis = analyze_lecture_structure(segments, template_key=template_key)
    groups = _group_chunks_for_study_notes(
        chunk_summaries,
        seg_by_idx,
        target_note_count=target_note_count,
    )
    sections = [
        _compose_structured_section(grp, idx, seg_by_idx, template_key, is_real_inference)
        for idx, grp in enumerate(groups)
    ]
    return sections, analysis

def suggest_diagrams_for_lecture(
    sections: list[dict[str, Any]],
    analysis: dict[str, Any],
    *,
    lecture_title: str = "",
) -> list[dict[str, Any]]:
    """Suggest editable diagrams ONLY when source-supported procedures, comparisons, or concept relations exist."""
    profile = analysis.get("detected_profile", "general")
    procs = analysis.get("procedures") or []
    comps = analysis.get("comparisons") or []

    if not procs and not comps and len(sections) < 2:
        return []

    suggestions: list[dict[str, Any]] = []
    if procs:
        steps = [re.sub(r"\s+", " ", s).strip()[:52] for s in procs[:3]]
        while len(steps) < 3 and len(sections) >= len(steps) + 1:
            steps.append(sections[len(steps)]["note_title"][:44])
        if len(steps) >= 2:
            objs: list[dict[str, Any]] = []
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
            norm_objs = sanitize_diagram_objects(objs)
            att_idx = 0
            for idx_s, sec in enumerate(sections):
                if _PROC_RE.search(sec.get("source_asr_excerpt") or ""):
                    att_idx = idx_s
                    break
            suggestions.append({
                "title": f"{(lecture_title or 'Lecture').strip()[:36]} — Process Flow",
                "diagram_type": "flowchart",
                "placement_mode": "attached",
                "attached_section_index": att_idx,
                "suggestion_status": "suggested",
                "objects": norm_objs,
                "svg_snapshot": render_diagram_svg({"width": 920, "height": 420, "objects": norm_objs}),
            })
            return suggestions

    if len(sections) >= 2:
        objs = [
            {
                "id": "topic_main",
                "type": "rounded_rect",
                "x": 60,
                "y": 130,
                "w": 220,
                "h": 86,
                "fill": "#fffbeb",
                "stroke": "#b45309",
                "text": sections[0]["note_title"][:44],
            },
            {
                "id": "topic_next",
                "type": "rounded_rect",
                "x": 420,
                "y": 130,
                "w": 230,
                "h": 86,
                "fill": "#fef3c7",
                "stroke": "#d97706",
                "text": sections[1]["note_title"][:44],
            },
            {"id": "rel_1", "type": "arrow", "from_id": "topic_main", "to_id": "topic_next", "text": "leads to"},
        ]
        if profile == "algorithm_notes":
            tpl = get_diagram_template("flowchart")
            objs = tpl["objects"]
        norm_objs = sanitize_diagram_objects(objs)
        suggestions.append({
            "title": "Topic Concept Flow (Suggested)",
            "diagram_type": "concept_map",
            "placement_mode": "attached",
            "attached_section_index": 0,
            "suggestion_status": "suggested",
            "objects": norm_objs,
            "svg_snapshot": render_diagram_svg({"width": 920, "height": 420, "objects": norm_objs}),
        })
    return suggestions
