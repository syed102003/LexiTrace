"""Clean single-language study document HTML preview and PDF exporter with tables, equations, callouts & vector SVGs."""

from __future__ import annotations

from html import escape
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

from ..config import SUPPORTED_LANGUAGES
from .diagrams import render_diagram_svg
from .study_notes import markdown_to_study_html, sanitize_study_html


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


def get_pdf_renderer_status() -> dict[str, Any]:
    """Report available PDF rendering engine."""
    browser = _find_headless_browser()
    has_weasyprint = importlib.util.find_spec("weasyprint") is not None
    return {
        "available": bool(browser or has_weasyprint),
        "backend": "chromium_headless" if browser else ("weasyprint" if has_weasyprint else "none"),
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
) -> str:
    """Build polished study-document HTML (single active language by default) for preview and PDF export."""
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
            toc_items.append(f'<li><a href="#{anchor_id}">{escape(d_title)} <span>(Visual Diagram)</span></a></li>')
            svg = render_diagram_svg(d)
            blocks_html.append(
                f"""
                <section class="study-section diagram-section" id="{anchor_id}">
                  <div class="section-head">
                    <h2>{escape(d_title)}</h2>
                    <span class="section-tag">{escape(str(d.get("diagram_type") or "diagram").replace("_", " ").title())}</span>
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
            att_html += f"""
            <figure class="attached-diagram">
              <figcaption>{escape(ad.get("title") or "Visual Explanation")}</figcaption>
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

    return f"""<!DOCTYPE html>
<html lang="{escape(primary_display)}" dir="{escape(root_dir)}">
<head>
  <meta charset="UTF-8" />
  <title>{escape(doc_title)} — Study Notes</title>
  <style>
    @page {{
      size: A4;
      margin: 16mm 15mm 18mm 15mm;
      @bottom-right {{
        content: "Page " counter(page) " of " counter(pages);
        font-family: "Segoe UI", Arial, sans-serif;
        font-size: 9.5pt;
        color: #64748b;
      }}
      @bottom-left {{
        content: "LexiTrace Study Notes";
        font-family: "Segoe UI", Arial, sans-serif;
        font-size: 9.5pt;
        color: #94a3b8;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 26px 30px;
      color: #0f172a;
      background: #ffffff;
      font-family: "Segoe UI", "Nirmala UI", "Noto Sans", "Noto Sans Devanagari", "Noto Nastaliq Urdu", "Noto Sans Kannada", "Noto Sans Tamil", "Noto Sans Malayalam", "Tahoma", "Arial", sans-serif;
      font-size: 13.5px;
      line-height: 1.62;
    }}
    .doc-header {{
      border-bottom: 2px solid #b45309;
      padding-bottom: 14px;
      margin-bottom: 20px;
    }}
    .doc-course {{
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.8px;
      color: #b45309;
      font-weight: 700;
    }}
    .doc-header h1 {{
      margin: 4px 0 8px 0;
      font-size: 25px;
      line-height: 1.24;
      color: #1c1917;
    }}
    .doc-meta {{
      font-size: 12px;
      color: #57534e;
      display: flex;
      flex-wrap: wrap;
      gap: 8px 18px;
    }}
    .toc-box {{
      background: #fffbeb;
      border: 1px solid #fde68a;
      border-radius: 8px;
      padding: 12px 16px;
      margin-bottom: 20px;
    }}
    .toc-title {{
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.5px;
      color: #92400e;
      margin-bottom: 6px;
    }}
    .toc-box ol {{ margin: 0; padding-left: 20px; }}
    .toc-box li {{ margin: 3px 0; font-size: 12.5px; }}
    .toc-box a {{ color: #b45309; text-decoration: none; }}
    .toc-box a span {{ color: #78716c; font-size: 11px; }}
    .study-section {{
      margin-bottom: 22px;
      padding-bottom: 14px;
      border-bottom: 1px solid #e7e5e4;
      break-inside: avoid-page;
    }}
    .section-head {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      margin-bottom: 8px;
    }}
    .section-head h2 {{
      margin: 0;
      font-size: 17px;
      color: #92400e;
      line-height: 1.3;
    }}
    .section-badges {{ display: flex; gap: 6px; align-items: center; flex-shrink: 0; }}
    .section-time, .section-tag {{
      background: #fef3c7;
      color: #92400e;
      border: 1px solid #fcd34d;
      border-radius: 999px;
      padding: 1px 8px;
      font-size: 11px;
      font-weight: 600;
    }}
    .study-body h3 {{ font-size: 14.5px; color: #1e293b; margin: 12px 0 6px; }}
    .study-body h4 {{ font-size: 13.5px; color: #334155; margin: 10px 0 4px; }}
    .study-body p {{ margin: 6px 0; }}
    .study-body ul, .study-body ol {{ margin: 6px 0 8px; padding-left: 22px; }}
    .study-body li {{ margin: 3px 0; }}
    .study-body mark {{ background: #fef08a; padding: 0 3px; border-radius: 3px; }}
    .study-body code {{
      background: #f1f5f9;
      padding: 1px 5px;
      border-radius: 4px;
      font-family: Consolas, "Courier New", monospace;
      font-size: 12px;
    }}
    .study-table {{
      width: 100%;
      border-collapse: collapse;
      margin: 10px 0;
      font-size: 12.5px;
    }}
    .study-table th, .study-table td {{
      border: 1px solid #cbd5e1;
      padding: 6px 9px;
      text-align: left;
      vertical-align: top;
    }}
    .study-table th {{
      background: #f1f5f9;
      color: #0f172a;
      font-weight: 700;
    }}
    .formula-block {{
      background: #fafaf9;
      border: 1px solid #e7e5e4;
      border-left: 4px solid #d97706;
      border-radius: 6px;
      padding: 8px 12px;
      margin: 9px 0;
      font-family: Consolas, "Courier New", monospace;
      font-size: 13px;
    }}
    .callout-inline {{
      border-radius: 6px;
      padding: 8px 12px;
      margin: 9px 0;
      font-size: 12.8px;
      border: 1px solid #a7f3d0;
      border-left: 4px solid #047857;
      background: #ecfdf5;
    }}
    .callout-warn {{
      border-color: #fde68a;
      border-left-color: #d97706;
      background: #fffbeb;
    }}
    .callout-answer {{
      border-color: #bfdbfe;
      border-left-color: #1d4ed8;
      background: #eff6ff;
    }}
    .rtl-body {{
      direction: rtl;
      text-align: right;
      unicode-bidi: isolate;
      font-size: 15px;
      line-height: 1.9;
      font-family: "Segoe UI", "Tahoma", "Noto Nastaliq Urdu", "Arial", sans-serif;
    }}
    .rtl-body ul, .rtl-body ol {{ padding-left: 0; padding-right: 22px; }}
    .rtl-body .study-table th, .rtl-body .study-table td {{ text-align: right; }}
    .script-hi, .script-kn, .script-ta, .script-ml {{
      font-family: "Nirmala UI", "Noto Sans Devanagari", "Noto Sans Kannada", "Noto Sans Tamil", "Noto Sans Malayalam", "Segoe UI", sans-serif;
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
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      background: #fafcff;
    }}
    .attached-diagram figcaption {{
      font-size: 12px;
      font-weight: 600;
      color: #334155;
      margin-bottom: 6px;
    }}
    .svg-wrap {{ overflow: hidden; text-align: center; }}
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


def export_lecture_pdf(
    lecture: dict[str, Any],
    segments: list[dict[str, Any]],
    notes: list[dict[str, Any]],
    diagrams: list[dict[str, Any]] | None = None,
    *,
    selected_only: bool = True,
    languages: list[str] | None = None,
    language: str | None = None,
) -> bytes:
    """Render clean single-language study notes + vector SVG diagrams into a real PDF."""
    html_str = render_document_html(
        lecture,
        segments,
        notes,
        diagrams,
        selected_only=selected_only,
        languages=languages,
        language=language,
    )
    browser = _find_headless_browser()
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
            raise RuntimeError(
                f"Headless browser PDF generation failed (exit={proc.returncode}): {(proc.stderr or proc.stdout)[:300]}"
            )

    if importlib.util.find_spec("weasyprint") is not None:
        from weasyprint import HTML

        pdf_bytes = HTML(string=html_str).write_pdf()
        if pdf_bytes and pdf_bytes.startswith(b"%PDF-"):
            return pdf_bytes

    raise RuntimeError(
        "No PDF rendering engine found. Install Chromium/Google Chrome/Microsoft Edge or WeasyPrint."
    )
