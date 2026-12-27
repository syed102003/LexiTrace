"""Clean single-language study document HTML preview and PDF exporter with tables, equations, callouts & vector SVGs."""

from __future__ import annotations

import base64
from functools import lru_cache
from html import escape
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any

from ..config import SUPPORTED_LANGUAGES
from .diagrams import render_diagram_svg
from .study_notes import markdown_to_study_html, sanitize_study_html


_FONTS_DIR = Path(__file__).resolve().parent.parent / "static" / "fonts"


@lru_cache(maxsize=1)
def _embedded_handwriting_font_css() -> str:
    """Build base64 @font-face CSS from bundled SIL-OFL handwriting fonts so PDFs render identically offline."""
    specs = (
        ("LexiCaveat", "Caveat-Variable.ttf", "400 700"),
        ("LexiKalam", "Kalam-Regular.ttf", "400"),
        ("LexiKalam", "Kalam-Bold.ttf", "700"),
    )
    rules: list[str] = []
    for fam, fname, weight in specs:
        fp = _FONTS_DIR / fname
        if not fp.is_file():
            continue
        b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
        rules.append(
            f"@font-face {{ font-family: '{fam}'; src: url('data:font/ttf;base64,{b64}') format('truetype'); font-weight: {weight}; font-style: normal; font-display: swap; }}"
        )
    return "\n".join(rules)


def _find_headless_browser() -> str | None:
    """Locate Chromium / Chrome / Microsoft Edge for Unicode + complex-script + SVG PDF rendering."""
    env_bin = os.environ.get("LEXITRACE_PDF_BROWSER", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    for name in ("msedge", "msedge.exe", "google-chrome", "chromium", "chromium-browser", "chrome", "chrome.exe"):
        found = shutil.which(name)
        if found:
            return found
    for candidate in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ):
        if Path(candidate).is_file():
            return candidate
    return None


def _resolve_pdf_backend_preference() -> str:
    pref = os.environ.get("LEXITRACE_PDF_BACKEND", "auto").strip().lower()
    if pref in {"chromium", "weasyprint"}:
        return pref
    has_weasyprint = importlib.util.find_spec("weasyprint") is not None
    if has_weasyprint and (os.environ.get("RENDER") or os.environ.get("RENDER_SERVICE_ID")):
        return "weasyprint"
    return "auto"


def get_pdf_renderer_status() -> dict[str, Any]:
    """Report available PDF rendering engine."""
    browser = _find_headless_browser()
    has_weasyprint = importlib.util.find_spec("weasyprint") is not None
    pref = _resolve_pdf_backend_preference()
    if pref == "weasyprint" and has_weasyprint:
        backend = "weasyprint"
    elif browser:
        backend = "chromium_headless"
    elif has_weasyprint:
        backend = "weasyprint"
    else:
        backend = "none"
    return {
        "available": bool(browser or has_weasyprint),
        "backend": backend,
        "browser_path": browser or "",
        "supports_complex_scripts": bool(browser or has_weasyprint),
    }


def _extract_note_translations(note: dict[str, Any]) -> dict[str, dict[str, Any]]:
    tr_map: dict[str, dict[str, Any]] = {}
    raw_tr = note.get("translations") or {}
    if isinstance(raw_tr, dict):
        for k, val in raw_tr.items():
            if isinstance(val, dict):
                tr_map[k] = dict(val)
    if note.get("hindi_translation") and "hi" not in tr_map:
        tr_map["hi"] = {
            "text": note["hindi_translation"],
            "stale": bool(note.get("translation_stale_hi")),
            "user_edited": bool(note.get("user_edited_hi")),
        }
    if note.get("urdu_translation") and "ur" not in tr_map:
        tr_map["ur"] = {
            "text": note["urdu_translation"],
            "stale": bool(note.get("translation_stale_ur")),
            "user_edited": bool(note.get("user_edited_ur")),
        }
    return tr_map


def _build_ordered_document_blocks(
    lecture: dict[str, Any],
    notes: list[dict[str, Any]],
    diagrams: list[dict[str, Any]],
    *,
    selected_only: bool,
    only_note_id: int | None = None,
) -> list[dict[str, Any]]:
    filtered_notes = [
        n for n in notes
        if n.get("note_status", "active") == "active"
        and (only_note_id is not None and int(n["id"]) == int(only_note_id) or (only_note_id is None and (not selected_only or n.get("is_selected", True))))
    ]
    filtered_diags = [
        d for d in diagrams
        if (only_note_id is not None or not selected_only or d.get("is_selected", True))
        and str(d.get("suggestion_status") or "accepted") != "rejected"
    ]

    note_by_id = {int(n["id"]): n for n in filtered_notes}
    attached_by_note: dict[int, list[dict[str, Any]]] = {}
    standalone_diags: dict[int, dict[str, Any]] = {}

    for d in filtered_diags:
        att_id = d.get("attached_note_id")
        if only_note_id is not None:
            if att_id is not None and int(att_id) == int(only_note_id):
                attached_by_note.setdefault(int(att_id), []).append(d)
            continue
        if att_id is not None:
            if int(att_id) in note_by_id:
                attached_by_note.setdefault(int(att_id), []).append(d)
        else:
            standalone_diags[int(d["id"])] = d

    blocks: list[dict[str, Any]] = []
    seen_notes: set[int] = set()
    seen_diags: set[int] = set()

    for entry in lecture.get("document_order") or []:
        if not isinstance(entry, dict):
            continue
        btype = entry.get("type")
        bid = entry.get("id")
        if bid is None:
            continue
        bid_int = int(bid)
        if btype == "note" and bid_int in note_by_id and bid_int not in seen_notes:
            seen_notes.add(bid_int)
            blocks.append({
                "type": "note",
                "note": note_by_id[bid_int],
                "attached_diagrams": attached_by_note.get(bid_int, []),
            })
        elif btype == "diagram" and bid_int in standalone_diags and bid_int not in seen_diags:
            seen_diags.add(bid_int)
            blocks.append({"type": "diagram", "diagram": standalone_diags[bid_int]})

    for n in sorted(filtered_notes, key=lambda x: (x.get("sort_order", 0), x.get("chunk_index", 0), x["id"])):
        nid = int(n["id"])
        if nid not in seen_notes:
            seen_notes.add(nid)
            blocks.append({
                "type": "note",
                "note": n,
                "attached_diagrams": attached_by_note.get(nid, []),
            })

    for did, d in sorted(standalone_diags.items(), key=lambda kv: (kv[1].get("sort_order", 0), kv[0])):
        if did not in seen_diags:
            blocks.append({"type": "diagram", "diagram": d})

    return blocks


_LOCAL_NOTE_IMG_SRC_RE = re.compile(r'src="(/api/lectures/\d+/images/([A-Za-z0-9_.-]+))"', re.I)
_IMG_MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def _embed_local_note_images(
    html_fragment: str,
    images_dir: Path | None,
    *,
    storage: Any = None,
) -> str:
    """Inline persistent lecture note images (from local disk or GCS) so PDF renders work across restarts."""
    if (not images_dir and not storage) or not html_fragment:
        return html_fragment

    def _repl(match: re.Match[str]) -> str:
        fname = match.group(2)
        if "/" in fname or "\\" in fname or ".." in fname:
            return match.group(0)
        raw_bytes: bytes | None = None
        if images_dir:
            p = images_dir / fname
            if p.is_file():
                raw_bytes = p.read_bytes()
        if raw_bytes is None and storage is not None:
            raw_bytes = storage.read_bytes(f"images/{fname}")
        if raw_bytes is None:
            return match.group(0)
        mime = _IMG_MIME_MAP.get(Path(fname).suffix.lower(), "image/png")
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        return f'src="data:{mime};base64,{b64}"'

    return _LOCAL_NOTE_IMG_SRC_RE.sub(_repl, html_fragment)


def render_document_html(
    lecture: dict[str, Any],
    segments: list[dict[str, Any]],
    notes: list[dict[str, Any]],
    diagrams: list[dict[str, Any]] | None = None,
    *,
    selected_only: bool = True,
    languages: list[str] | None = None,
    language: str | None = None,
    only_note_id: int | None = None,
    images_dir: Path | None = None,
    embed_local_images: bool = False,
    storage: Any = None,
) -> str:
    """Build polished handwritten notebook HTML for live preview and self-contained PDF export."""
    diagrams = diagrams or []
    doc_title = str(lecture.get("document_title") or lecture.get("title") or "LexiTrace Study Notes").strip()

    if language and language in SUPPORTED_LANGUAGES:
        render_langs = [language]
    elif languages:
        valid = [l for l in languages if l in SUPPORTED_LANGUAGES]
        render_langs = [valid[0]] if len(valid) == 1 else (valid or ["en"])
    else:
        pref = str(lecture.get("primary_language") or "en")
        render_langs = [pref if pref in SUPPORTED_LANGUAGES else "en"]

    primary_display = render_langs[0]
    blocks = _build_ordered_document_blocks(
        lecture,
        notes,
        diagrams,
        selected_only=selected_only,
        only_note_id=only_note_id,
    )

    dur_val = lecture.get("duration_sec")
    dur_label = f"{int(dur_val // 60)}m {int(dur_val % 60):02d}s" if isinstance(dur_val, (int, float)) and dur_val else "—"

    toc_items: list[str] = []
    blocks_html: list[str] = []
    section_counter = 0

    for idx, block in enumerate(blocks):
        anchor_id = f"sec_{idx + 1}"
        if block["type"] == "diagram":
            d = block["diagram"]
            d_title = str(d.get("title") or "Visual Diagram")
            d_ts = str(d.get("timestamp_label") or "").strip()
            toc_items.append(f'<li><a href="#{anchor_id}">{escape(d_title)} <span>(Visual Diagram{f" @ {escape(d_ts)}" if d_ts else ""})</span></a></li>')
            svg = render_diagram_svg(d)
            blocks_html.append(
                f"""
                <section class="study-section diagram-section" id="{anchor_id}">
                  <div class="section-head">
                    <h2>{escape(d_title)}</h2>
                    <div class="section-badges">
                      {f'<span class="section-time">@ {escape(d_ts)}</span>' if d_ts else ''}
                      <span class="section-tag">{escape(str(d.get("diagram_type") or "diagram").replace("_", " ").title())}</span>
                    </div>
                  </div>
                  <div class="svg-wrap">{svg}</div>
                </section>
                """
            )
            continue

        section_counter += 1
        n = block["note"]
        title_txt = str(n.get("note_title") or f"Section {section_counter}")
        ts_range = str(n.get("timestamp_range") or "")
        toc_items.append(
            f'<li><a href="#{anchor_id}">{escape(title_txt)} {f"<span>({escape(ts_range)})</span>" if ts_range else ""}</a></li>'
        )

        tr_map = _extract_note_translations(n)
        lang_bodies: list[str] = []
        for lk in render_langs:
            meta = SUPPORTED_LANGUAGES[lk]
            if lk == "en":
                body_html = sanitize_study_html(
                    n.get("content_html") or markdown_to_study_html(n.get("english_note", ""))
                )
                edited_badge = '<span class="tag-edited">Edited</span>' if n.get("user_edited_en") else ""
                lang_bodies.append(
                    f'<div class="study-body script-en" lang="en" dir="ltr">{edited_badge}{body_html}</div>'
                )
            else:
                entry = tr_map.get(lk) or {}
                txt = str(entry.get("text") or "").strip()
                if not txt:
                    fallback = sanitize_study_html(n.get("content_html") or markdown_to_study_html(n.get("english_note", "")))
                    lang_bodies.append(
                        f'<div class="study-body" lang="en" dir="ltr">'
                        f'<div class="callout-inline callout-warn"><strong>Translation Not Generated Yet:</strong> Showing original English study notes for this section.</div>'
                        f'{fallback}</div>'
                    )
                else:
                    body_html = sanitize_study_html(markdown_to_study_html(txt))
                    badges = ""
                    if entry.get("stale"):
                        badges += '<span class="tag-stale">Translation Needs Update</span> '
                    if entry.get("user_edited"):
                        badges += '<span class="tag-edited">Edited</span> '
                    is_rtl = meta["dir"] == "rtl"
                    rtl_cls = "rtl-body" if is_rtl else ""
                    meta_line = f"<div class='inline-meta'>{badges}</div>" if badges else ""
                    lang_bodies.append(
                        f'<div class="study-body script-{escape(lk)} {rtl_cls}" lang="{escape(lk)}" dir="{escape(meta["dir"])}">'
                        f'{meta_line}{body_html}</div>'
                    )

        att_html = ""
        for ad in block.get("attached_diagrams") or []:
            ad_ts = str(ad.get("timestamp_label") or "").strip()
            ts_badge = f' <span class="section-time">@ {escape(ad_ts)}</span>' if ad_ts else ""
            att_html += f"""
            <figure class="attached-diagram">
              <figcaption>{escape(ad.get("title") or "Visual Explanation")}{ts_badge}</figcaption>
              <div class="svg-wrap">{render_diagram_svg(ad)}</div>
            </figure>
            """

        review_chip = '<span class="tag-stale">Transcript Updated — Review</span>' if n.get("needs_review") else ""
        blocks_html.append(
            f"""
            <section class="study-section" id="{anchor_id}">
              <div class="section-head">
                <h2>{escape(title_txt)}</h2>
                <div class="section-badges">
                  {f'<span class="section-time">{escape(ts_range)}</span>' if ts_range else ''}
                  {review_chip}
                </div>
              </div>
              {"".join(lang_bodies)}
              {att_html}
            </section>
            """
        )

    lang_display_name = ", ".join(f"{SUPPORTED_LANGUAGES[k]['name']} ({SUPPORTED_LANGUAGES[k]['native_name']})" for k in render_langs)
    toc_html = ""
    if len(toc_items) >= 2:
        toc_html = f"""
        <nav class="toc-box">
          <div class="toc-title">Contents</div>
          <ol>{"".join(toc_items)}</ol>
        </nav>
        """

    root_dir = SUPPORTED_LANGUAGES[primary_display]["dir"] if len(render_langs) == 1 else "ltr"

    doc_html = f"""<!DOCTYPE html>
<html lang="{escape(primary_display)}" dir="{escape(root_dir)}">
<head>
  <meta charset="UTF-8" />
  <title>{escape(doc_title)} — Study Notes</title>
  <style>
    {_embedded_handwriting_font_css()}
    @page {{
      size: A4;
      margin: 14mm 12mm 16mm 12mm;
      @bottom-right {{
        content: "Page " counter(page) " of " counter(pages);
        font-family: "LexiKalam", "Kalam", "Segoe Print", "Ink Free", Arial, sans-serif;
        font-size: 9.5pt;
        color: #78716c;
      }}
      @bottom-left {{
        content: "LexiTrace Study Notebook";
        font-family: "LexiKalam", "Kalam", "Segoe Print", "Ink Free", Arial, sans-serif;
        font-size: 9.5pt;
        color: #a8a29e;
      }}
    }}
    * {{
      box-sizing: border-box;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }}
    body {{
      margin: 0;
      padding: 24px 28px;
      color: #1c1917;
      background: #fffdf6;
      font-family: "LexiKalam", "Kalam", "LexiCaveat", "Caveat", "Segoe Print", "Ink Free", "Nirmala UI", "Noto Sans", sans-serif;
      font-size: 14.5px;
      line-height: 28px;
    }}
    .doc-header {{
      background: #fffdf7;
      border: 1px solid #e7dcc6;
      border-left: 5px solid #b45309;
      border-bottom: 2px solid #b45309;
      border-radius: 10px;
      padding: 14px 18px;
      margin-bottom: 18px;
    }}
    .doc-course {{
      font-family: "Segoe UI", "Noto Sans", Arial, sans-serif;
      font-size: 10.5px;
      text-transform: uppercase;
      letter-spacing: 0.9px;
      color: #b45309;
      font-weight: 700;
    }}
    .doc-header h1 {{
      margin: 4px 0 8px 0;
      font-size: 29px;
      line-height: 1.24;
      color: #1e3a5f;
      font-family: "LexiCaveat", "Caveat", "Segoe Print", "Ink Free", cursive, sans-serif;
    }}
    .doc-meta {{
      font-family: "Segoe UI", "Noto Sans", Arial, sans-serif;
      font-size: 11.5px;
      color: #57534e;
      display: flex;
      flex-wrap: wrap;
      gap: 8px 18px;
    }}
    .toc-box {{
      background: #fffbeb;
      border: 1px solid #fde68a;
      border-left: 5px solid #d97706;
      border-radius: 8px;
      padding: 10px 16px;
      margin-bottom: 18px;
      break-inside: avoid;
      page-break-inside: avoid;
    }}
    .toc-title {{
      font-family: "Segoe UI", Arial, sans-serif;
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.6px;
      color: #92400e;
      margin-bottom: 4px;
    }}
    .toc-box ol {{ margin: 0; padding-left: 20px; line-height: 1.6; }}
    .toc-box li {{ margin: 2px 0; font-size: 13px; }}
    .toc-box a {{ color: #1e3a5f; text-decoration: none; font-weight: 600; }}
    .toc-box a span {{ color: #78716c; font-size: 11px; font-weight: 400; font-family: "Segoe UI", sans-serif; }}
    .study-section {{
      position: relative;
      margin-bottom: 22px;
      padding: 14px 20px 16px 52px;
      background-color: #fffdf6;
      background-image:
        linear-gradient(90deg, transparent 36px, rgba(225, 29, 72, 0.24) 36px, rgba(225, 29, 72, 0.24) 37.5px, transparent 37.5px, transparent 40px, rgba(225, 29, 72, 0.16) 40px, rgba(225, 29, 72, 0.16) 41px, transparent 41px),
        repeating-linear-gradient(to bottom, transparent 0px, transparent 27px, rgba(148, 163, 184, 0.22) 27px, rgba(148, 163, 184, 0.22) 28px);
      border: 1px solid #e7dcc6;
      border-radius: 10px;
      break-inside: auto;
    }}
    .section-head {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      margin-bottom: 8px;
      padding-bottom: 4px;
      border-bottom: 1.5px dashed #d97706;
      break-after: avoid;
      page-break-after: avoid;
    }}
    .section-head h2 {{
      margin: 0;
      font-size: 22px;
      color: #1e3a5f;
      line-height: 1.28;
      font-family: "LexiCaveat", "Caveat", "Segoe Print", "Ink Free", cursive, sans-serif;
    }}
    .section-badges {{ display: flex; gap: 6px; align-items: center; flex-shrink: 0; font-family: "Segoe UI", sans-serif; }}
    .section-time, .section-tag {{
      background: #fef3c7;
      color: #92400e;
      border: 1px solid #fcd34d;
      border-radius: 999px;
      padding: 1px 8px;
      font-size: 10.5px;
      font-weight: 600;
    }}
    .study-body h3 {{
      font-size: 19px;
      color: #92400e;
      margin: 10px 0 4px;
      line-height: 28px;
      text-decoration: underline;
      text-decoration-color: rgba(217, 119, 6, 0.45);
      text-underline-offset: 4px;
      font-family: "LexiCaveat", "Caveat", "Segoe Print", "Ink Free", cursive, sans-serif;
      break-after: avoid;
      page-break-after: avoid;
    }}
    .study-body h4 {{
      font-size: 16.5px;
      color: #334155;
      margin: 8px 0 2px;
      line-height: 28px;
      font-family: "LexiCaveat", "Caveat", "Segoe Print", "Ink Free", cursive, sans-serif;
      break-after: avoid;
      page-break-after: avoid;
    }}
    .study-body p {{ margin: 0 0 8px; }}
    .study-body ul, .study-body ol {{ margin: 4px 0 10px; padding-left: 22px; }}
    .study-body li {{ margin: 2px 0; }}
    .study-body mark {{
      background: linear-gradient(104deg, rgba(254, 240, 138, 0.35) 1%, rgba(254, 240, 138, 0.92) 4%, rgba(253, 224, 71, 0.72) 96%);
      padding: 1px 4px;
      border-radius: 4px;
    }}
    .study-body code {{
      background: #f5f5f4;
      padding: 1px 5px;
      border-radius: 4px;
      font-family: Consolas, "Courier New", monospace;
      font-size: 12px;
      color: #1e293b;
    }}
    .code-block {{
      background: #1c1917;
      color: #fef3c7;
      padding: 10px 14px;
      border-radius: 8px;
      font-family: Consolas, "Courier New", monospace;
      font-size: 12px;
      line-height: 1.5;
      white-space: pre-wrap;
      margin: 10px 0;
      break-inside: avoid;
      page-break-inside: avoid;
    }}
    .code-block code {{ background: transparent; color: inherit; padding: 0; }}
    .study-table {{
      width: 100%;
      border-collapse: collapse;
      margin: 10px 0;
      font-family: "Segoe UI", "Nirmala UI", sans-serif;
      font-size: 12px;
      line-height: 1.45;
      background: rgba(255, 255, 255, 0.92);
      break-inside: avoid;
      page-break-inside: avoid;
    }}
    .study-table th, .study-table td {{
      border: 1px solid #d6c7a9;
      padding: 6px 9px;
      text-align: left;
      vertical-align: top;
    }}
    .study-table th {{
      background: #fef3c7;
      color: #92400e;
      font-weight: 700;
    }}
    .formula-block {{
      background: #f8fafc;
      border: 1.5px solid #93c5fd;
      border-left: 5px solid #1d4ed8;
      border-radius: 8px;
      padding: 8px 13px;
      margin: 10px 0;
      font-family: Consolas, "Courier New", monospace;
      font-size: 13px;
      line-height: 1.5;
      break-inside: avoid;
      page-break-inside: avoid;
    }}
    .callout-inline {{
      border-radius: 8px;
      padding: 8px 12px;
      margin: 10px 0;
      font-size: 13.5px;
      line-height: 1.55;
      border: 1px solid #99f6e4;
      border-left: 5px solid #0f766e;
      background: #f0fdfa;
      break-inside: avoid;
      page-break-inside: avoid;
    }}
    .callout-warn {{
      border-color: #fed7aa;
      border-left-color: #d97706;
      background: #fffbeb;
    }}
    .callout-answer {{
      border-color: #bfdbfe;
      border-left-color: #1d4ed8;
      background: #eff6ff;
    }}
    .callout-supplement {{
      border-color: #ddd6fe;
      border-left-color: #6d28d9;
      background: #f5f3ff;
    }}
    .callout-correction {{
      border-color: #fecaca;
      border-left-color: #b91c1c;
      background: #fef2f2;
    }}
    .callout-example {{
      border-color: #bbf7d0;
      border-left-color: #15803d;
      background: #f0fdf4;
    }}
    .note-image-figure {{
      margin: 12px auto;
      max-width: 100%;
      display: block;
      break-inside: avoid;
      page-break-inside: avoid;
      background: #ffffff;
      border: 1px solid #e5d5b5;
      border-radius: 8px;
      padding: 6px;
      box-shadow: 0 2px 6px rgba(28, 25, 23, 0.06);
    }}
    .note-image-figure.align-left, .note-image-figure[data-img-align="left"] {{ margin-left: 0; margin-right: auto; }}
    .note-image-figure.align-center, .note-image-figure[data-img-align="center"] {{ margin-left: auto; margin-right: auto; }}
    .note-image-figure.align-right, .note-image-figure[data-img-align="right"] {{ margin-left: auto; margin-right: 0; }}
    .note-image-figure img {{
      display: block;
      width: 100%;
      max-width: 100%;
      height: auto;
      border-radius: 5px;
    }}
    .note-image-figure figcaption {{
      font-family: "LexiKalam", "Kalam", "Segoe Print", "Ink Free", sans-serif;
      font-size: 12.5px;
      color: #57534e;
      text-align: center;
      margin-top: 4px;
      line-height: 1.4;
    }}
    .rtl-body {{
      direction: rtl;
      text-align: right;
      unicode-bidi: isolate;
      font-size: 15px;
      line-height: 1.9;
      font-family: "Noto Nastaliq Urdu", "Segoe UI", "Tahoma", "Arial", sans-serif;
    }}
    .rtl-body ul, .rtl-body ol {{ padding-left: 0; padding-right: 22px; }}
    .rtl-body .study-table th, .rtl-body .study-table td {{ text-align: right; }}
    .script-hi {{
      font-family: "LexiKalam", "Kalam", "Nirmala UI", "Noto Sans Devanagari", "Segoe UI", sans-serif;
      font-size: 14.5px;
      line-height: 1.72;
    }}
    .script-kn, .script-ta, .script-ml {{
      font-family: "Nirmala UI", "Noto Sans Kannada", "Noto Sans Tamil", "Noto Sans Malayalam", "Segoe UI", sans-serif;
      font-size: 14px;
      line-height: 1.68;
    }}
    .tag-stale {{
      background: #fef2f2;
      color: #b91c1c;
      border: 1px solid #fecaca;
      border-radius: 4px;
      padding: 1px 6px;
      font-size: 10.5px;
      display: inline-block;
    }}
    .tag-edited {{
      background: #ecfdf5;
      color: #047857;
      border: 1px solid #a7f3d0;
      border-radius: 4px;
      padding: 1px 6px;
      font-size: 10.5px;
      display: inline-block;
      margin-bottom: 4px;
    }}
    .attached-diagram {{
      margin: 12px 0 4px;
      padding: 10px;
      border: 1px solid #e5d5b5;
      border-radius: 8px;
      background: #fffdf6;
      break-inside: avoid;
      page-break-inside: avoid;
    }}
    .attached-diagram figcaption {{
      font-family: "LexiCaveat", "Caveat", "Segoe Print", "Ink Free", sans-serif;
      font-size: 16px;
      font-weight: 700;
      color: #78350f;
      margin-bottom: 6px;
    }}
    .svg-wrap {{ overflow: hidden; text-align: center; }}
    .svg-wrap svg {{ max-width: 100%; height: auto; display: block; margin: 0 auto; }}
    .empty-doc {{ color: #64748b; padding: 24px; border: 1px dashed #cbd5e1; border-radius: 8px; text-align: center; }}
  </style>
</head>
<body>
  <header class="doc-header">
    <div class="doc-course">{escape(str(lecture.get("course_tag") or "Study Guide"))}</div>
    <h1>{escape(doc_title)}</h1>
    <div class="doc-meta" dir="ltr">
      <span><strong>Duration:</strong> {escape(dur_label)}</span>
      <span><strong>Language:</strong> {escape(lang_display_name)}</span>
      <span><strong>Sections:</strong> {section_counter}</span>
    </div>
  </header>
  {toc_html}
  {"".join(blocks_html) if blocks_html else '<div class="empty-doc">No selected study sections or diagrams are included yet.</div>'}
</body>
</html>"""
    return _embed_local_note_images(doc_html, images_dir, storage=storage) if embed_local_images else doc_html


def _render_via_weasyprint(html_str: str) -> bytes | None:
    if importlib.util.find_spec("weasyprint") is None:
        return None
    from weasyprint import HTML

    pdf_bytes = HTML(string=html_str).write_pdf()
    if pdf_bytes and pdf_bytes.startswith(b"%PDF-"):
        return pdf_bytes
    return None


def export_lecture_pdf(
    lecture: dict[str, Any],
    segments: list[dict[str, Any]],
    notes: list[dict[str, Any]],
    diagrams: list[dict[str, Any]] | None = None,
    *,
    selected_only: bool = True,
    languages: list[str] | None = None,
    language: str | None = None,
    images_dir: Path | None = None,
    storage: Any = None,
) -> bytes:
    """Render clean single-language handwritten notebook HTML, embedded images & vector SVG diagrams into a real PDF."""
    html_str = render_document_html(
        lecture,
        segments,
        notes,
        diagrams,
        selected_only=selected_only,
        languages=languages,
        language=language,
        images_dir=images_dir,
        embed_local_images=True,
        storage=storage,
    )
    pref = _resolve_pdf_backend_preference()
    if pref == "weasyprint":
        wp_bytes = _render_via_weasyprint(html_str)
        if wp_bytes is not None:
            return wp_bytes

    browser = _find_headless_browser()
    chromium_err: str = ""
    if browser:
        with tempfile.TemporaryDirectory(prefix="lexitrace_pdf_") as tmp:
            tmp_dir = Path(tmp)
            html_path = tmp_dir / "document.html"
            pdf_path = tmp_dir / "document.pdf"
            profile_dir = tmp_dir / "browser_profile"
            html_path.write_text(html_str, encoding="utf-8")
            cmd = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                "--no-first-run",
                "--no-default-browser-check",
                "--no-sandbox",
                f"--user-data-dir={profile_dir}",
                f"--print-to-pdf={pdf_path}",
                html_path.as_uri(),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
            if pdf_path.is_file() and pdf_path.stat().st_size > 100:
                pdf_bytes = pdf_path.read_bytes()
                if pdf_bytes.startswith(b"%PDF-"):
                    return pdf_bytes
            chromium_err = f"Headless browser PDF generation failed (exit={proc.returncode}): {(proc.stderr or proc.stdout)[:300]}"

    wp_bytes = _render_via_weasyprint(html_str)
    if wp_bytes is not None:
        return wp_bytes

    if chromium_err:
        raise RuntimeError(chromium_err)

    raise RuntimeError(
        "No PDF rendering engine found. Install Chromium/Google Chrome/Microsoft Edge or WeasyPrint."
    )
