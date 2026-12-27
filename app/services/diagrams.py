"""Persistent visual diagram model, validation, templates, and vector SVG rendering."""

from __future__ import annotations

from html import escape
import math
from typing import Any

from ..config import CALLOUT_PRESETS, DIAGRAM_TYPES

VALID_SHAPE_TYPES = {
    "rect",
    "rounded_rect",
    "square",
    "circle",
    "ellipse",
    "diamond",
    "line",
    "arrow",
    "connector",
    "textbox",
    "label",
    "callout",
    "highlight",
    "freehand",
}

CALLOUT_STYLE_MAP: dict[str, tuple[str, str, str]] = {
    "Quick Tip": ("#ecfdf5", "#047857", "TIP"),
    "Important": ("#fef2f2", "#b91c1c", "IMPORTANT"),
    "Remember": ("#eff6ff", "#1d4ed8", "REMEMBER"),
    "Key Concept": ("#f5f3ff", "#6d28d9", "KEY CONCEPT"),
    "Warning": ("#fff7ed", "#c2410c", "WARNING"),
    "Example": ("#f0fdfa", "#0f766e", "EXAMPLE"),
    "Definition": ("#eef2ff", "#4338ca", "DEFINITION"),
    "Exam Tip": ("#fefce8", "#a16207", "EXAM TIP"),
    "Formula": ("#f8fafc", "#0f172a", "FORMULA"),
    "Note": ("#f1f5f9", "#334155", "NOTE"),
}


def sanitize_diagram_objects(raw_objects: Any) -> list[dict[str, Any]]:
    """Validate and normalize diagram primitives before SQLite persistence and SVG rendering."""
    if not isinstance(raw_objects, list):
        raise ValueError("Diagram objects must be a JSON array.")
    cleaned: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_objects):
        if not isinstance(item, dict):
            continue
        otype = str(item.get("type") or "rect").strip().lower()
        if otype not in VALID_SHAPE_TYPES:
            otype = "rect"
        obj_id = str(item.get("id") or f"obj_{idx + 1}")
        x = float(item.get("x", 40.0))
        y = float(item.get("y", 40.0))
        w = max(12.0, float(item.get("w", item.get("width", 140.0))))
        h = max(12.0, float(item.get("h", item.get("height", 72.0))))
        if otype == "square":
            side = max(w, h)
            w = side
            h = side
        points = []
        if isinstance(item.get("points"), list):
            for pt in item["points"]:
                if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                    points.append([round(float(pt[0]), 2), round(float(pt[1]), 2)])
                elif isinstance(pt, dict) and "x" in pt and "y" in pt:
                    points.append([round(float(pt["x"]), 2), round(float(pt["y"]), 2)])

        callout_kind = str(item.get("callout_kind") or "Quick Tip").strip()
        if callout_kind not in CALLOUT_PRESETS:
            callout_kind = "Quick Tip"

        cleaned.append({
            "id": obj_id,
            "type": otype,
            "x": round(x, 2),
            "y": round(y, 2),
            "w": round(w, 2),
            "h": round(h, 2),
            "x2": round(float(item.get("x2", x + w)), 2),
            "y2": round(float(item.get("y2", y)), 2),
            "from_id": str(item.get("from_id") or ""),
            "to_id": str(item.get("to_id") or ""),
            "fill": str(item.get("fill") or ("#fef08a" if otype == "highlight" else "#ffffff")),
            "stroke": str(item.get("stroke") or "#1e3a5f"),
            "stroke_width": max(0.0, min(16.0, float(item.get("stroke_width", 2.0)))),
            "text_color": str(item.get("text_color") or "#0f172a"),
            "font_size": max(9, min(42, int(item.get("font_size", 14)))),
            "rx": max(0.0, min(60.0, float(item.get("rx", 10.0 if otype in {"rounded_rect", "callout"} else 4.0)))),
            "opacity": max(0.1, min(1.0, float(item.get("opacity", 0.38 if otype == "highlight" else 1.0)))),
            "text": str(item.get("text") or ""),
            "callout_kind": callout_kind,
            "z_index": int(item.get("z_index", idx)),
            "rotation": max(-360.0, min(360.0, float(item.get("rotation", 0.0)))),
            "group_id": str(item.get("group_id") or ""),
            "points": points,
        })
    cleaned.sort(key=lambda o: o["z_index"])
    return cleaned


def align_diagram_objects(raw_objects: list[dict[str, Any]], mode: str = "left") -> list[dict[str, Any]]:
    """Align non-connector diagram objects cleanly (left, center, top, middle)."""
    objs = sanitize_diagram_objects(raw_objects)
    shapes = [o for o in objs if o["type"] not in {"line", "arrow", "connector", "freehand"}]
    if len(shapes) < 2:
        return objs
    if mode == "left":
        target = min(o["x"] for o in shapes)
        for o in shapes:
            o["x"] = target
    elif mode == "center":
        avg_cx = sum(o["x"] + o["w"] / 2.0 for o in shapes) / len(shapes)
        for o in shapes:
            o["x"] = round(avg_cx - o["w"] / 2.0, 2)
    elif mode == "top":
        target = min(o["y"] for o in shapes)
        for o in shapes:
            o["y"] = target
    elif mode == "middle":
        avg_cy = sum(o["y"] + o["h"] / 2.0 for o in shapes) / len(shapes)
        for o in shapes:
            o["y"] = round(avg_cy - o["h"] / 2.0, 2)
    return objs


def _resolve_connector_endpoints(
    obj: dict[str, Any], by_id: dict[str, dict[str, Any]]
) -> tuple[float, float, float, float]:
    """Compute arrow/line start and end points, anchored cleanly to shape edges when bound."""
    src = by_id.get(obj.get("from_id") or "")
    dst = by_id.get(obj.get("to_id") or "")
    if src is None or dst is None:
        return obj["x"], obj["y"], obj["x2"], obj["y2"]

    sx = src["x"] + src["w"] / 2.0
    sy = src["y"] + src["h"] / 2.0
    dx = dst["x"] + dst["w"] / 2.0
    dy = dst["y"] + dst["h"] / 2.0
    ang = math.atan2(dy - sy, dx - sx)

    def _edge_offset(shape: dict[str, Any], theta: float) -> tuple[float, float]:
        hw = shape["w"] / 2.0
        hh = shape["h"] / 2.0
        cx = shape["x"] + hw
        cy = shape["y"] + hh
        cos_t = math.cos(theta)
        sin_t = math.sin(theta)
        scale_x = abs(hw / cos_t) if abs(cos_t) > 1e-6 else 1e9
        scale_y = abs(hh / sin_t) if abs(sin_t) > 1e-6 else 1e9
        t = min(scale_x, scale_y)
        return cx + cos_t * t, cy + sin_t * t

    x1, y1 = _edge_offset(src, ang)
    x2, y2 = _edge_offset(dst, ang + math.pi)
    return round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)


def _wrap_svg_lines(text: str, max_chars: int) -> list[str]:
    lines: list[str] = []
    for raw_para in (text or "").splitlines() or [""]:
        words = raw_para.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for w in words[1:]:
            if len(cur) + 1 + len(w) <= max_chars:
                cur += " " + w
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines[:8]


def _render_centered_text(
    text: str, cx: float, cy: float, width: float, font_size: int, color: str, *, hand_drawn: bool = False
) -> str:
    if not text.strip():
        return ""
    chars_per_line = max(8, int((width - 16) / max(6.0, font_size * 0.56)))
    lines = _wrap_svg_lines(text, chars_per_line)
    line_h = font_size * 1.28
    start_y = cy - ((len(lines) - 1) * line_h) / 2.0
    font_family = (
        "'LexiKalam', 'Kalam', 'LexiCaveat', 'Caveat', 'Segoe Print', 'Ink Free', 'Bradley Hand ITC', cursive, sans-serif"
        if hand_drawn
        else "Segoe UI, Nirmala UI, Noto Sans, Arial, sans-serif"
    )
    spans = []
    for i, ln in enumerate(lines):
        y_pos = start_y + i * line_h
        spans.append(
            f'<text x="{cx:.1f}" y="{y_pos:.1f}" text-anchor="middle" dominant-baseline="central" '
            f'fill="{escape(color)}" font-size="{font_size}" font-weight="{600 if hand_drawn else 500}" '
            f'font-family="{font_family}">{escape(ln)}</text>'
        )
    return "\n".join(spans)


def _sketch_diamond_path(x: float, y: float, w: float, h: float) -> str:
    cx = x + w / 2.0
    cy = y + h / 2.0
    return (
        f"M {cx:.1f} {y + 0.5:.1f} "
        f"Q {(cx + x + w) / 2.0 + 1.2:.1f} {(y + cy) / 2.0 - 1.0:.1f} {x + w - 0.5:.1f} {cy:.1f} "
        f"Q {(cx + x + w) / 2.0 + 1.0:.1f} {(cy + y + h) / 2.0 + 1.2:.1f} {cx:.1f} {y + h - 0.5:.1f} "
        f"Q {(x + cx) / 2.0 - 1.2:.1f} {(cy + y + h) / 2.0 + 1.0:.1f} {x + 0.5:.1f} {cy:.1f} "
        f"Q {(x + cx) / 2.0 - 1.0:.1f} {(y + cy) / 2.0 - 1.2:.1f} {cx:.1f} {y + 0.5:.1f} Z"
    )


def _sketch_rect_path(x: float, y: float, w: float, h: float, rx: float) -> str:
    r = min(rx, w / 4.0, h / 4.0)
    mx = x + w / 2.0
    my = y + h / 2.0
    return (
        f"M {x + r:.1f} {y:.1f} "
        f"Q {mx:.1f} {y - 1.4:.1f} {x + w - r:.1f} {y + 0.4:.1f} "
        f"Q {x + w:.1f} {y:.1f} {x + w:.1f} {y + r:.1f} "
        f"Q {x + w + 1.2:.1f} {my:.1f} {x + w - 0.3:.1f} {y + h - r:.1f} "
        f"Q {x + w:.1f} {y + h:.1f} {x + w - r:.1f} {y + h:.1f} "
        f"Q {mx:.1f} {y + h + 1.3:.1f} {x + r:.1f} {y + h - 0.3:.1f} "
        f"Q {x:.1f} {y + h:.1f} {x:.1f} {y + h - r:.1f} "
        f"Q {x - 1.1:.1f} {my:.1f} {x + 0.3:.1f} {y + r:.1f} "
        f"Q {x:.1f} {y:.1f} {x + r:.1f} {y:.1f} Z"
    )


def render_diagram_svg(diagram: dict[str, Any]) -> str:
    """Render persistent diagram objects into a standalone vector SVG with optional hand-drawn notebook styling."""
    width = max(320, int(diagram.get("width", 920) or 920))
    height = max(200, int(diagram.get("height", 480) or 480))
    objects = sanitize_diagram_objects(diagram.get("objects") or diagram.get("objects_json") or [])
    max_bottom = max(
        (
            o["y"] + o["h"] + 26.0
            for o in objects
            if o["type"] not in {"line", "arrow", "connector", "freehand"}
        ),
        default=0.0,
    )
    height = max(height, int(math.ceil(max_bottom)))
    by_id = {o["id"]: o for o in objects}
    style_mode = str(diagram.get("style_mode") or "hand_drawn").strip().lower()
    hand_drawn = style_mode != "clean"
    bg_color = "#fffdf6" if hand_drawn else "#ffffff"
    border_color = "#e5d5b5" if hand_drawn else "#dbe3ee"
    hw_font = "'LexiKalam', 'Kalam', 'LexiCaveat', 'Caveat', 'Segoe Print', 'Ink Free', 'Bradley Hand ITC', cursive, sans-serif"

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" style="max-width:{width}px;height:auto;background:{bg_color};border:1px solid {border_color};border-radius:10px;">',
        "<defs>",
        '<marker id="lt-arrowhead" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">',
        '<polygon points="0 0, 10 3.5, 0 7" fill="#78350f" />' if hand_drawn else '<polygon points="0 0, 10 3.5, 0 7" fill="#1e3a5f" />',
        "</marker>",
    ]
    if hand_drawn:
        parts.extend([
            '<pattern id="lt-notebook-grid" width="24" height="24" patternUnits="userSpaceOnUse">',
            '<circle cx="12" cy="12" r="0.85" fill="#d6c7a9" opacity="0.52" />',
            "</pattern>",
        ])
    parts.append("</defs>")
    if hand_drawn:
        parts.append(f'<rect x="0" y="0" width="{width}" height="{height}" fill="url(#lt-notebook-grid)" />')

    for o in objects:
        t = o["type"]
        x, y, w, h = o["x"], o["y"], o["w"], o["h"]
        fill = escape(o["fill"])
        stroke = escape(o["stroke"])
        sw = o["stroke_width"]
        op = o["opacity"]
        rot = float(o.get("rotation", 0.0) or 0.0)
        cx_r, cy_r = x + w / 2.0, y + h / 2.0
        has_rot = abs(rot) > 0.01 and t not in {"line", "arrow", "connector", "freehand"}
        if has_rot:
            parts.append(f'<g transform="rotate({rot:.1f} {cx_r:.1f} {cy_r:.1f})">')

        if t in {"rect", "rounded_rect", "square"}:
            rx = o["rx"] if t == "rounded_rect" else min(6.0, o["rx"])
            if hand_drawn:
                parts.append(
                    f'<path d="{_sketch_rect_path(x, y, w, h, rx)}" '
                    f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" opacity="{op}" />'
                )
            else:
                parts.append(
                    f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
                    f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}" opacity="{op}" />'
                )
            parts.append(_render_centered_text(o["text"], x + w / 2, y + h / 2, w, o["font_size"], o["text_color"], hand_drawn=hand_drawn))
        elif t == "highlight":
            parts.append(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
                f'fill="{fill}" stroke="none" opacity="{op}" />'
            )
            parts.append(_render_centered_text(o["text"], x + w / 2, y + h / 2, w, o["font_size"], o["text_color"], hand_drawn=hand_drawn))
        elif t in {"circle", "ellipse"}:
            rx = min(w, h) / 2.0 if t == "circle" else w / 2.0
            ry = min(w, h) / 2.0 if t == "circle" else h / 2.0
            cx, cy = x + w / 2.0, y + h / 2.0
            parts.append(
                f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" '
                f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-dasharray="{"none"}" opacity="{op}" />'
            )
            parts.append(_render_centered_text(o["text"], cx, cy, rx * 1.82, o["font_size"], o["text_color"], hand_drawn=hand_drawn))
        elif t == "diamond":
            cx, cy = x + w / 2.0, y + h / 2.0
            if hand_drawn:
                parts.append(
                    f'<path d="{_sketch_diamond_path(x, y, w, h)}" fill="{fill}" stroke="{stroke}" '
                    f'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" opacity="{op}" />'
                )
            else:
                pts = f"{cx},{y} {x + w},{cy} {cx},{y + h} {x},{cy}"
                parts.append(
                    f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round" opacity="{op}" />'
                )
            parts.append(_render_centered_text(o["text"], cx, cy, w * 0.72, o["font_size"], o["text_color"], hand_drawn=hand_drawn))
        elif t in {"textbox", "label"}:
            border = f'stroke="{stroke}" stroke-dasharray="4 3" stroke-width="1"' if t == "textbox" else 'stroke="none"'
            parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="transparent" {border} />')
            parts.append(_render_centered_text(o["text"], x + w / 2, y + h / 2, w, o["font_size"], o["text_color"], hand_drawn=hand_drawn))
        elif t == "callout":
            bg, accent, badge = CALLOUT_STYLE_MAP.get(o["callout_kind"], ("#fffbeb", "#b45309", "NOTE"))
            parts.append(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{bg}" '
                f'stroke="{accent}" stroke-width="1.8" />'
            )
            parts.append(f'<rect x="{x}" y="{y}" width="6" height="{h}" rx="3" fill="{accent}" />')
            parts.append(
                f'<text x="{x + 14}" y="{y + 18}" fill="{accent}" font-size="11" font-weight="700" '
                f'font-family="Segoe UI, Arial, sans-serif">{escape(badge)}</text>'
            )
            lines = _wrap_svg_lines(o["text"], max(14, int((w - 24) / 7.0)))
            body_font = hw_font if hand_drawn else "Segoe UI, Nirmala UI, Noto Sans, Arial, sans-serif"
            for i, ln in enumerate(lines[:5]):
                parts.append(
                    f'<text x="{x + 14}" y="{y + 38 + i * 17}" fill="#0f172a" font-size="{o["font_size"]}" '
                    f'font-weight="{600 if hand_drawn else 400}" font-family="{body_font}">{escape(ln)}</text>'
                )
        elif t in {"line", "arrow", "connector"}:
            x1, y1, x2, y2 = _resolve_connector_endpoints(o, by_id)
            marker = ' marker-end="url(#lt-arrowhead)"' if t in {"arrow", "connector"} else ""
            if hand_drawn:
                mx = (x1 + x2) / 2.0
                my = (y1 + y2) / 2.0 - 4.0
                parts.append(
                    f'<path d="M {x1} {y1} Q {mx:.1f} {my:.1f} {x2} {y2}" fill="none" '
                    f'stroke="{stroke}" stroke-width="{max(1.6, sw)}" stroke-linecap="round"{marker} />'
                )
            else:
                parts.append(
                    f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                    f'stroke="{stroke}" stroke-width="{max(1.5, sw)}"{marker} />'
                )
            if o["text"].strip():
                mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0 - 11.0
                lbl_txt = o["text"].strip()
                pill_w = max(46, min(180, len(lbl_txt) * 6.8 + 14))
                parts.append(
                    f'<rect x="{mx - pill_w / 2.0:.1f}" y="{my - 10.0:.1f}" width="{pill_w:.1f}" height="17" '
                    f'rx="5" fill="{bg_color}" fill-opacity="0.9" stroke="{border_color}" stroke-width="0.7" />'
                )
                lbl_font = hw_font if hand_drawn else "Segoe UI, Arial, sans-serif"
                parts.append(
                    f'<text x="{mx:.1f}" y="{my + 1.5:.1f}" text-anchor="middle" fill="{escape(o["text_color"])}" '
                    f'font-size="{max(11, o["font_size"] - 1)}" font-weight="{600 if hand_drawn else 500}" '
                    f'font-family="{lbl_font}">{escape(lbl_txt)}</text>'
                )
        elif t == "freehand" and o["points"]:
            pts_str = " ".join(f"{px},{py}" for px, py in o["points"])
            parts.append(
                f'<polyline points="{pts_str}" fill="none" stroke="{stroke}" '
                f'stroke-width="{max(1.5, sw)}" stroke-linecap="round" stroke-linejoin="round" opacity="{op}" />'
            )
        if has_rot:
            parts.append("</g>")

    parts.append("</svg>")
    return "\n".join(parts)


def get_diagram_template(template_key: str) -> dict[str, Any]:
    """Return a clean starter educational diagram layout (neural net, flowchart, concept map, etc.)."""
    key = (template_key or "concept_map").strip().lower()
    if key == "neural_network":
        return {
            "title": "Neural Network Forward Pass",
            "diagram_type": "concept_map",
            "objects": [
                {"id": "n1", "type": "rounded_rect", "x": 60, "y": 140, "w": 170, "h": 90, "fill": "#eff6ff", "stroke": "#1d4ed8", "text": "Input Layer (x1..xn)"},
                {"id": "n2", "type": "circle", "x": 340, "y": 115, "w": 140, "h": 140, "fill": "#f5f3ff", "stroke": "#6d28d9", "text": "Hidden Layer σ(Wx + b)"},
                {"id": "n3", "type": "rounded_rect", "x": 600, "y": 140, "w": 170, "h": 90, "fill": "#ecfdf5", "stroke": "#047857", "text": "Output Prediction ŷ"},
                {"id": "a1", "type": "arrow", "from_id": "n1", "to_id": "n2", "stroke": "#1e3a5f", "text": "Weights W1"},
                {"id": "a2", "type": "arrow", "from_id": "n2", "to_id": "n3", "stroke": "#1e3a5f", "text": "Weights W2"},
                {"id": "c1", "type": "callout", "callout_kind": "Formula", "x": 210, "y": 310, "w": 430, "h": 95, "text": "Backpropagation updates weights via θ := θ - α ∇L(θ)"},
            ],
        }
    if key == "flowchart":
        return {
            "title": "Algorithm Decision Flowchart",
            "diagram_type": "flowchart",
            "objects": [
                {"id": "f1", "type": "rounded_rect", "x": 60, "y": 150, "w": 160, "h": 70, "fill": "#f8fafc", "stroke": "#0f172a", "text": "Input Data"},
                {"id": "f2", "type": "diamond", "x": 300, "y": 125, "w": 180, "h": 120, "fill": "#fefce8", "stroke": "#a16207", "text": "Condition Met?"},
                {"id": "f3", "type": "rect", "x": 570, "y": 75, "w": 180, "h": 70, "fill": "#ecfdf5", "stroke": "#047857", "text": "True Branch (O(log n))"},
                {"id": "f4", "type": "rect", "x": 570, "y": 215, "w": 180, "h": 70, "fill": "#fef2f2", "stroke": "#b91c1c", "text": "Fallback Branch"},
                {"id": "e1", "type": "arrow", "from_id": "f1", "to_id": "f2"},
                {"id": "e2", "type": "arrow", "from_id": "f2", "to_id": "f3", "text": "Yes"},
                {"id": "e3", "type": "arrow", "from_id": "f2", "to_id": "f4", "text": "No"},
            ],
        }
    return {
        "title": "Concept Map",
        "diagram_type": key if key in DIAGRAM_TYPES else "concept_map",
        "objects": [
            {"id": "c1", "type": "rounded_rect", "x": 80, "y": 90, "w": 210, "h": 85, "fill": "#eff6ff", "stroke": "#1d4ed8", "text": "Core Concept"},
            {"id": "c2", "type": "rounded_rect", "x": 420, "y": 90, "w": 220, "h": 85, "fill": "#f0fdfa", "stroke": "#0f766e", "text": "Mechanism / Proof"},
            {"id": "e1", "type": "arrow", "from_id": "c1", "to_id": "c2", "text": "implies"},
            {"id": "t1", "type": "callout", "callout_kind": "Quick Tip", "x": 80, "y": 230, "w": 560, "h": 90, "text": "Add numeric bounds, edge cases, and lecture examples here."},
        ],
    }
