(function () {
  "use strict";

  const CALLOUT_COLORS = {
    "Quick Tip": ["#ecfdf5", "#047857", "TIP"],
    "Important": ["#fef2f2", "#b91c1c", "IMPORTANT"],
    "Remember": ["#eff6ff", "#1d4ed8", "REMEMBER"],
    "Key Concept": ["#f5f3ff", "#6d28d9", "KEY CONCEPT"],
    "Warning": ["#fff7ed", "#c2410c", "WARNING"],
    "Example": ["#f0fdfa", "#0f766e", "EXAMPLE"],
    "Definition": ["#eef2ff", "#4338ca", "DEFINITION"],
    "Exam Tip": ["#fefce8", "#a16207", "EXAM TIP"],
    "Formula": ["#f8fafc", "#0f172a", "FORMULA"],
    "Note": ["#f1f5f9", "#334155", "NOTE"],
  };

  function svgEl(tag, attrs = {}, textContent = null) {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v !== null && v !== undefined) el.setAttribute(k, String(v));
    }
    if (textContent !== null) el.textContent = textContent;
    return el;
  }

  function wrapLines(text, maxChars) {
    const out = [];
    const paras = String(text || "").split(/\r?\n/);
    for (const raw of paras) {
      const words = raw.trim().split(/\s+/).filter(Boolean);
      if (!words.length) {
        out.push("");
        continue;
      }
      let cur = words[0];
      for (let i = 1; i < words.length; i++) {
        if (cur.length + 1 + words[i].length <= maxChars) {
          cur += " " + words[i];
        } else {
          out.push(cur);
          cur = words[i];
        }
      }
      out.push(cur);
    }
    return out.slice(0, 8);
  }

  class LexiTraceDiagramEditor {
    constructor(options = {}) {
      this.api = options.api;
      this.toast = options.toast || (() => {});
      this.onSaved = options.onSaved || (() => {});
      this.onDeleted = options.onDeleted || (() => {});
      this.getAudioTimeSec = options.getAudioTimeSec || (() => 0);
      this.onSeekTimestamp = options.onSeekTimestamp || (() => {});

      this.lectureId = null;
      this.diagramId = null;
      this.diagrams = [];
      this.notes = [];
      this.objects = [];
      this.history = [];
      this.selectedId = null;
      this.activeTool = "select";
      this.connectFromId = null;
      this.dragState = null;
      this.isSaving = false;

      this.svg = document.getElementById("diagramCanvasSvg");
      this.hint = document.getElementById("diagramCanvasHint");
      this.titleInput = document.getElementById("diagramTitleInput");
      this.typeSelect = document.getElementById("diagramTypeSelect");
      this.attachNoteSelect = document.getElementById("diagramAttachNoteSelect");
      this.timestampInput = document.getElementById("diagramTimestampInput");
      this.toolBadge = document.getElementById("diagramActiveToolBadge");
      this.saveBtn = document.getElementById("saveDiagramBtn");
      this.calloutSelect = document.getElementById("calloutPresetSelect");
      this.templateSelect = document.getElementById("diagramTemplateSelect");
      this.savedList = document.getElementById("savedDiagramsList");

      this.inspectorEmpty = document.getElementById("objInspectorEmpty");
      this.inspectorFields = document.getElementById("objInspectorFields");
      this.objTextInput = document.getElementById("objTextInput");
      this.objCalloutWrap = document.getElementById("objCalloutWrap");
      this.objCalloutKindSelect = document.getElementById("objCalloutKindSelect");
      this.objFillInput = document.getElementById("objFillInput");
      this.objStrokeInput = document.getElementById("objStrokeInput");
      this.objStrokeWidthInput = document.getElementById("objStrokeWidthInput");
      this.objFontSizeInput = document.getElementById("objFontSizeInput");
      this.objWidthInput = document.getElementById("objWidthInput");
      this.objHeightInput = document.getElementById("objHeightInput");
      this.objRotationInput = document.getElementById("objRotationInput");

      this.bindDom();
      this.render();
    }

    bindDom() {
      const toolBar = document.getElementById("diagramToolButtons");
      if (toolBar) {
        toolBar.addEventListener("click", (e) => {
          const btn = e.target.closest(".tool-btn");
          if (!btn) return;
          const clickedTool = btn.dataset.tool || "select";
          if (clickedTool !== "select" && this.activeTool === clickedTool) {
            this.setTool("select");
            return;
          }
          this.setTool(clickedTool);
        });
      }
      document.getElementById("deselectToolBtn")?.addEventListener("click", () => this.setTool("select"));
      document.getElementById("diagramSyncTimeBtn")?.addEventListener("click", () => {
        if (this.timestampInput) {
          this.timestampInput.value = this.formatTimestamp(this.getAudioTimeSec());
        }
      });

      document.getElementById("insertCalloutBtn")?.addEventListener("click", () => {
        const kind = this.calloutSelect?.value || "Quick Tip";
        const [bg, stroke] = CALLOUT_COLORS[kind] || ["#ecfdf5", "#047857"];
        this.pushHistory();
        const obj = this.makeDefaultObject("callout", 80, 90, 290, 108);
        obj.callout_kind = kind;
        obj.fill = bg;
        obj.stroke = stroke;
        obj.text = `${kind}: Double-click or use the inspector to add your key note.`;
        this.objects.push(obj);
        this.selectedId = obj.id;
        this.setTool("select");
        this.render();
        this.objTextInput?.focus();
      });

      document.getElementById("loadDiagramTemplateBtn")?.addEventListener("click", async () => {
        const key = this.templateSelect?.value || "concept_map";
        try {
          const tpl = await this.api(`/api/diagrams/templates/${encodeURIComponent(key)}`);
          this.pushHistory();
          this.diagramId = null;
          if (this.titleInput) this.titleInput.value = tpl.title || "Concept Diagram";
          if (this.typeSelect && tpl.diagram_type) this.typeSelect.value = tpl.diagram_type;
          this.objects = Array.isArray(tpl.objects) ? tpl.objects.map((o, idx) => this.normalizeLocalObj(o, idx)) : [];
          this.selectedId = this.objects[0]?.id || null;
          this.setTool("select");
          this.render();
          this.toast("Template loaded onto canvas. Edit shapes freely and click Save Diagram.");
        } catch (err) {
          this.toast(err.message || "Could not load template.", true);
        }
      });

      document.getElementById("diagUndoBtn")?.addEventListener("click", () => this.undo());
      document.getElementById("diagNewBtn")?.addEventListener("click", () => this.resetBlank());
      document.getElementById("saveDiagramBtn")?.addEventListener("click", () => this.saveCurrentDiagram());
      document.getElementById("savedDiagramsList")?.addEventListener("click", (e) => {
        const seekBtn = e.target.closest("[data-seek-diagram-ts]");
        if (!seekBtn) return;
        e.stopPropagation();
        const sec = Number(seekBtn.dataset.seekDiagramTs);
        if (Number.isFinite(sec) && sec >= 0) {
          this.onSeekTimestamp(sec);
        }
      });
      document.addEventListener("keydown", (e) => {
        const modal = document.getElementById("diagramStudioModal");
        if (!modal || modal.hidden) return;
        const activeTag = (document.activeElement?.tagName || "").toLowerCase();
        const typing =
          activeTag === "input" ||
          activeTag === "textarea" ||
          activeTag === "select" ||
          Boolean(document.activeElement?.isContentEditable);
        if (e.key === "Escape") {
          if (this.activeTool !== "select") {
            this.setTool("select");
          } else if (this.selectedId) {
            this.selectedId = null;
            this.render();
          }
          return;
        }
        if (typing) return;
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
          e.preventDefault();
          this.undo();
          return;
        }
        if (e.key === "Delete" || e.key === "Backspace") {
          if (this.selectedId) {
            e.preventDefault();
            this.pushHistory();
            const removedId = this.selectedId;
            this.objects = this.objects.filter(
              (o) => o.id !== removedId && o.from_id !== removedId && o.to_id !== removedId
            );
            this.selectedId = null;
            this.render();
          }
          return;
        }
        const keyMap = {
          v: "select",
          r: "rect",
          u: "square",
          c: "circle",
          e: "ellipse",
          d: "diamond",
          a: "arrow",
          l: "line",
          k: "connect",
          t: "text",
          f: "freehand",
        };
        const mapped = keyMap[e.key.toLowerCase()];
        if (mapped) {
          e.preventDefault();
          this.setTool(mapped);
        }
      });

      const updateSelected = (mutator, recordHistory = false) => {
        const obj = this.getSelected();
        if (!obj) return;
        if (recordHistory) this.pushHistory();
        mutator(obj);
        this.render();
      };

      this.objTextInput?.addEventListener("input", () => updateSelected((o) => { o.text = this.objTextInput.value; }));
      this.objCalloutKindSelect?.addEventListener("change", () =>
        updateSelected((o) => {
          o.callout_kind = this.objCalloutKindSelect.value;
          const colors = CALLOUT_COLORS[o.callout_kind];
          if (colors) {
            o.fill = colors[0];
            o.stroke = colors[1];
          }
        }, true)
      );
      this.objFillInput?.addEventListener("input", () => updateSelected((o) => { o.fill = this.objFillInput.value; }));
      this.objStrokeInput?.addEventListener("input", () => updateSelected((o) => { o.stroke = this.objStrokeInput.value; }));
      this.objStrokeWidthInput?.addEventListener("change", () =>
        updateSelected((o) => { o.stroke_width = Math.max(0, Math.min(16, Number(this.objStrokeWidthInput.value) || 2)); }, true)
      );
      this.objFontSizeInput?.addEventListener("change", () =>
        updateSelected((o) => { o.font_size = Math.max(9, Math.min(42, Number(this.objFontSizeInput.value) || 14)); }, true)
      );
      this.objWidthInput?.addEventListener("change", () =>
        updateSelected((o) => {
          o.w = Math.max(20, Number(this.objWidthInput.value) || 120);
          if (o.type === "square") o.h = o.w;
        }, true)
      );
      this.objHeightInput?.addEventListener("change", () =>
        updateSelected((o) => {
          o.h = Math.max(20, Number(this.objHeightInput.value) || 70);
          if (o.type === "square") o.w = o.h;
        }, true)
      );
      this.objRotationInput?.addEventListener("change", () =>
        updateSelected((o) => {
          const deg = Number(this.objRotationInput.value) || 0;
          o.rotation = Math.max(-360, Math.min(360, deg));
        }, true)
      );

      document.getElementById("alignLeftBtn")?.addEventListener("click", () => this.alignShapes("left"));
      document.getElementById("alignCenterBtn")?.addEventListener("click", () => this.alignShapes("center"));
      document.getElementById("alignTopBtn")?.addEventListener("click", () => this.alignShapes("top"));

      document.getElementById("objBringFrontBtn")?.addEventListener("click", () => {
        const obj = this.getSelected();
        if (!obj) return;
        this.pushHistory();
        const maxZ = Math.max(0, ...this.objects.map((o) => o.z_index || 0));
        obj.z_index = maxZ + 1;
        this.objects.sort((a, b) => (a.z_index || 0) - (b.z_index || 0));
        this.render();
      });

      document.getElementById("objSendBackBtn")?.addEventListener("click", () => {
        const obj = this.getSelected();
        if (!obj) return;
        this.pushHistory();
        const minZ = Math.min(0, ...this.objects.map((o) => o.z_index || 0));
        obj.z_index = minZ - 1;
        this.objects.sort((a, b) => (a.z_index || 0) - (b.z_index || 0));
        this.render();
      });

      document.getElementById("objDuplicateBtn")?.addEventListener("click", () => {
        const obj = this.getSelected();
        if (!obj) return;
        this.pushHistory();
        const copy = JSON.parse(JSON.stringify(obj));
        copy.id = this.nextId();
        copy.x += 24;
        copy.y += 24;
        if (copy.x2 !== undefined) copy.x2 += 24;
        if (copy.y2 !== undefined) copy.y2 += 24;
        copy.from_id = "";
        copy.to_id = "";
        copy.z_index = (this.objects.length ? Math.max(...this.objects.map((o) => o.z_index || 0)) + 1 : 0);
        this.objects.push(copy);
        this.selectedId = copy.id;
        this.render();
      });

      document.getElementById("objDeleteBtn")?.addEventListener("click", () => this.deleteSelected());

      if (this.svg) {
        this.svg.addEventListener("pointerdown", (e) => this.onPointerDown(e));
        window.addEventListener("pointermove", (e) => this.onPointerMove(e));
        window.addEventListener("pointerup", (e) => this.onPointerUp(e));
        this.svg.addEventListener("dblclick", (e) => {
          const g = e.target.closest("[data-obj-id]");
          if (g) {
            this.selectedId = g.dataset.objId;
            this.renderInspector();
            this.objTextInput?.focus();
          }
        });
      }
    }

    setLectureContext({ lectureId, notes = [], diagrams = [] }) {
      const lectureChanged = this.lectureId !== lectureId;
      this.lectureId = lectureId;
      this.notes = notes;
      this.diagrams = diagrams;
      this.populateAttachSelect();
      this.renderSavedList();
      if (lectureChanged) {
        if (diagrams.length) {
          this.loadDiagramObject(diagrams[0]);
        } else {
          this.resetBlank();
        }
      } else if (this.diagramId) {
        const current = diagrams.find((d) => Number(d.id) === Number(this.diagramId));
        if (current) this.populateMetadata(current);
      }
    }

    populateAttachSelect() {
      if (!this.attachNoteSelect) return;
      const prev = this.attachNoteSelect.value;
      this.attachNoteSelect.innerHTML = `<option value="">Standalone in Document</option>`;
      for (const note of this.notes) {
        if (note.deleted) continue;
        const opt = document.createElement("option");
        opt.value = String(note.id);
        const ts = note.timestamp_range || note.timestamp_label || "";
        const title = note.note_title ? `${note.note_title} (${ts})` : `Note #${note.chunk_index + 1} (${ts})`;
        opt.textContent = `Attach to: ${title}`;
        this.attachNoteSelect.appendChild(opt);
      }
      if (prev) this.attachNoteSelect.value = prev;
    }

    formatTimestamp(sec) {
      const clean = Math.max(0, Math.round(Number(sec) || 0));
      const hrs = Math.floor(clean / 3600);
      const mins = Math.floor((clean % 3600) / 60);
      const secs = clean % 60;
      if (hrs > 0) {
        return `${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
      }
      return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
    }

    parseTimestamp(raw) {
      const text = String(raw || "").trim();
      if (!text) return { sec: null, label: "" };
      if (/^\d+(\.\d+)?$/.test(text)) {
        const sec = Math.max(0, Number(text));
        return { sec, label: this.formatTimestamp(sec) };
      }
      const parts = text.split(":").map((p) => Number(p));
      if (parts.some((n) => !Number.isFinite(n) || n < 0)) return { sec: null, label: "" };
      let sec = 0;
      if (parts.length === 2) {
        sec = parts[0] * 60 + parts[1];
      } else if (parts.length === 3) {
        sec = parts[0] * 3600 + parts[1] * 60 + parts[2];
      } else {
        return { sec: null, label: "" };
      }
      return { sec, label: this.formatTimestamp(sec) };
    }

    renderSavedList() {
      if (!this.savedList) return;
      if (!this.diagrams.length) {
        this.savedList.innerHTML = `<p class="muted small">No saved diagrams yet for this lecture.</p>`;
        return;
      }
      const esc = (s) => String(s || "").replace(/[&<>"]/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[m]));
      this.savedList.innerHTML = this.diagrams
        .map((d) => {
          const active = Number(d.id) === Number(this.diagramId) ? "border-color:#0f4c81;background:#f8fafc;" : "";
          const placement = d.attached_note_id ? `Attached to Note #${d.attached_note_id}` : "Standalone section";
          const tsLabel =
            d.timestamp_label ||
            (d.timestamp_sec !== null && d.timestamp_sec !== undefined && Number.isFinite(Number(d.timestamp_sec))
              ? this.formatTimestamp(Number(d.timestamp_sec))
              : "");
          const tsHtml = tsLabel
            ? `<button type="button" class="timestamp-pill diag-ts-pill" data-seek-diagram-ts="${Number(d.timestamp_sec || 0)}" title="Jump lecture audio to ${esc(tsLabel)}">@ ${esc(tsLabel)}</button>`
            : "";
          return `
            <div class="saved-diagram-item" style="${active}">
              <div>
                <strong>${esc(d.title)}</strong> ${tsHtml}
                <div class="muted small">${esc(d.diagram_type)} · ${esc(placement)} · ${(d.objects || []).length} shapes</div>
              </div>
              <div class="row-actions">
                <button type="button" class="btn btn-sm btn-secondary" data-load-diagram="${d.id}">Open</button>
                <button type="button" class="btn btn-sm btn-danger" data-del-diagram="${d.id}">Delete</button>
              </div>
            </div>
          `;
        })
        .join("");

      this.savedList.querySelectorAll("[data-load-diagram]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const d = this.diagrams.find((item) => Number(item.id) === Number(btn.dataset.loadDiagram));
          if (d) this.loadDiagramObject(d);
        });
      });
      this.savedList.querySelectorAll("[data-del-diagram]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const id = Number(btn.dataset.delDiagram);
          if (!confirm("Delete this saved diagram?")) return;
          try {
            await this.api(`/api/diagrams/${id}`, { method: "DELETE" });
            if (Number(this.diagramId) === id) this.resetBlank();
            this.toast("Diagram deleted.");
            this.onDeleted(id);
          } catch (err) {
            this.toast(err.message || "Failed to delete diagram.", true);
          }
        });
      });
    }

    loadDiagramObject(d) {
      this.diagramId = d.id;
      this.history = [];
      this.objects = Array.isArray(d.objects) ? d.objects.map((o, idx) => this.normalizeLocalObj(o, idx)) : [];
      this.selectedId = null;
      this.populateMetadata(d);
      this.setTool("select");
      this.render();
      this.renderSavedList();
    }

    populateMetadata(d) {
      if (this.titleInput) this.titleInput.value = d.title || "Concept Diagram";
      if (this.typeSelect && d.diagram_type) this.typeSelect.value = d.diagram_type;
      if (this.attachNoteSelect) this.attachNoteSelect.value = d.attached_note_id ? String(d.attached_note_id) : "";
      if (this.timestampInput) {
        if (d.timestamp_label) {
          this.timestampInput.value = d.timestamp_label;
        } else if (d.timestamp_sec !== null && d.timestamp_sec !== undefined && Number.isFinite(Number(d.timestamp_sec))) {
          this.timestampInput.value = this.formatTimestamp(Number(d.timestamp_sec));
        } else {
          this.timestampInput.value = "";
        }
      }
    }

    resetBlank(defaultSec = null) {
      this.diagramId = null;
      this.history = [];
      this.objects = [];
      this.selectedId = null;
      this.connectFromId = null;
      if (this.titleInput) this.titleInput.value = "Lecture Concept Diagram";
      if (this.typeSelect) this.typeSelect.value = "concept_map";
      if (this.attachNoteSelect) this.attachNoteSelect.value = "";
      if (this.timestampInput) {
        const resolved =
          defaultSec !== null && defaultSec !== undefined && Number.isFinite(Number(defaultSec))
            ? Number(defaultSec)
            : Number(this.getAudioTimeSec() || 0);
        this.timestampInput.value = resolved > 0 ? this.formatTimestamp(resolved) : "00:00";
      }
      this.setTool("select");
      this.render();
      this.renderSavedList();
    }

    setTool(tool) {
      this.activeTool = tool;
      this.connectFromId = null;
      document.querySelectorAll("#diagramToolButtons .tool-btn").forEach((b) => {
        const isActive = b.dataset.tool === tool;
        b.classList.toggle("active", isActive);
        b.setAttribute("aria-pressed", isActive ? "true" : "false");
      });
      const labelMap = {
        select: "Select / Move",
        rect: "Rectangle",
        square: "Square",
        circle: "Circle",
        ellipse: "Ellipse",
        diamond: "Decision Diamond",
        arrow: "Arrow",
        line: "Line",
        connect: "Connect Shapes",
        text: "Text Label",
        freehand: "Freehand Pen",
      };
      if (this.toolBadge) {
        this.toolBadge.textContent = `Active Tool: ${labelMap[tool] || tool}`;
        this.toolBadge.classList.toggle("badge-success", tool !== "select");
        this.toolBadge.classList.toggle("badge-neutral", tool === "select");
      }
      const deselectBtn = document.getElementById("deselectToolBtn");
      if (deselectBtn) {
        deselectBtn.disabled = tool === "select";
      }
      if (this.svg) {
        this.svg.style.cursor = tool === "select" ? "default" : "crosshair";
      }
      if (this.hint) {
        if (tool === "select") {
          this.hint.textContent = "Select, drag shapes, use bottom-right corner handle to resize, or double-click to edit text.";
        } else if (tool === "connect") {
          this.hint.textContent = "Connect mode stays active: click source then target shape. Hold Esc or click Return to Select when done.";
        } else if (tool === "freehand") {
          this.hint.textContent = "Freehand Draw stays active: drag repeatedly to sketch multiple strokes. Press Esc to return to Select.";
        } else {
          this.hint.textContent = `Draw mode (${labelMap[tool] || tool}) stays active for multiple shapes: draw on empty canvas (or Shift+drag over objects); click existing shapes to move. Press Esc to deselect.`;
        }
      }
    }

    nextId() {
      return `obj_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
    }

    normalizeLocalObj(raw, idx = 0) {
      const x = Number(raw.x ?? 40);
      const y = Number(raw.y ?? 40);
      const w = Math.max(12, Number(raw.w ?? raw.width ?? 150));
      const h = Math.max(12, Number(raw.h ?? raw.height ?? 74));
      return {
        id: String(raw.id || this.nextId()),
        type: String(raw.type || "rect"),
        x,
        y,
        w,
        h,
        x2: Number(raw.x2 ?? x + w),
        y2: Number(raw.y2 ?? y),
        from_id: String(raw.from_id || ""),
        to_id: String(raw.to_id || ""),
        fill: String(raw.fill || (raw.type === "highlight" ? "#fef08a" : "#eff6ff")),
        stroke: String(raw.stroke || "#1e3a5f"),
        stroke_width: Number(raw.stroke_width ?? 2),
        text_color: String(raw.text_color || "#0f172a"),
        font_size: Number(raw.font_size ?? 14),
        rx: Number(raw.rx ?? (raw.type === "rounded_rect" || raw.type === "callout" ? 10 : 4)),
        opacity: Number(raw.opacity ?? (raw.type === "highlight" ? 0.38 : 1)),
        text: String(raw.text ?? ""),
        callout_kind: String(raw.callout_kind || "Quick Tip"),
        z_index: Number(raw.z_index ?? idx),
        rotation: Number(raw.rotation ?? 0),
        points: Array.isArray(raw.points) ? raw.points : [],
      };
    }

    alignShapes(mode) {
      const shapes = this.objects.filter((o) => !["line", "arrow", "connector", "freehand"].includes(o.type));
      if (shapes.length < 2) return this.toast("Add at least 2 shapes to align.");
      this.pushHistory();
      if (mode === "left") {
        const minX = Math.min(...shapes.map((s) => s.x));
        shapes.forEach((s) => { s.x = minX; });
      } else if (mode === "center") {
        const avgCx = shapes.reduce((acc, s) => acc + s.x + s.w / 2, 0) / shapes.length;
        shapes.forEach((s) => { s.x = Math.round(avgCx - s.w / 2); });
      } else if (mode === "top") {
        const minY = Math.min(...shapes.map((s) => s.y));
        shapes.forEach((s) => { s.y = minY; });
      }
      this.render();
    }

    makeDefaultObject(type, x, y, w = 160, h = 78) {
      const palette = {
        rect: ["#ffffff", "#1e3a5f"],
        rounded_rect: ["#eff6ff", "#1d4ed8"],
        square: ["#f8fafc", "#0f4c81"],
        circle: ["#f5f3ff", "#6d28d9"],
        ellipse: ["#f0fdfa", "#0f766e"],
        diamond: ["#fefce8", "#a16207"],
        highlight: ["#fef08a", "#eab308"],
        textbox: ["#ffffff", "#475569"],
        label: ["#ffffff", "#1e3a5f"],
        callout: ["#ecfdf5", "#047857"],
        line: ["#ffffff", "#1e3a5f"],
        arrow: ["#ffffff", "#1e3a5f"],
        freehand: ["#ffffff", "#0f4c81"],
      };
      const [fill, stroke] = palette[type] || ["#ffffff", "#1e3a5f"];
      const side = type === "square" ? Math.max(w, h) : null;
      return {
        id: this.nextId(),
        type,
        x: Math.round(x),
        y: Math.round(y),
        w: side ? Math.round(side) : Math.round(w),
        h: side ? Math.round(side) : Math.round(h),
        x2: Math.round(x + w),
        y2: Math.round(y),
        from_id: "",
        to_id: "",
        fill,
        stroke,
        stroke_width: type === "freehand" || type === "arrow" || type === "line" ? 2.5 : 2,
        text_color: "#0f172a",
        font_size: 14,
        rx: type === "rounded_rect" || type === "callout" ? 10 : 4,
        opacity: type === "highlight" ? 0.38 : 1,
        text: type === "textbox" ? "Editable note box" : type === "label" ? "Label" : type === "arrow" || type === "line" || type === "freehand" || type === "highlight" ? "" : "Concept",
        callout_kind: "Quick Tip",
        z_index: this.objects.length ? Math.max(...this.objects.map((o) => o.z_index || 0)) + 1 : 0,
        points: [],
      };
    }

    pushHistory() {
      this.history.push(JSON.stringify(this.objects));
      if (this.history.length > 40) this.history.shift();
    }

    undo() {
      if (!this.history.length) {
        this.toast("Nothing left to undo.");
        return;
      }
      this.objects = JSON.parse(this.history.pop());
      if (this.selectedId && !this.objects.some((o) => o.id === this.selectedId)) {
        this.selectedId = null;
      }
      this.render();
    }

    getSelected() {
      return this.objects.find((o) => o.id === this.selectedId) || null;
    }

    deleteSelected() {
      if (!this.selectedId) return;
      this.pushHistory();
      const targetId = this.selectedId;
      this.objects = this.objects.filter((o) => o.id !== targetId);
      for (const o of this.objects) {
        if (o.from_id === targetId) o.from_id = "";
        if (o.to_id === targetId) o.to_id = "";
      }
      this.selectedId = null;
      this.render();
    }

    clientToSvg(e) {
      if (!this.svg) return { x: 0, y: 0 };
      const rect = this.svg.getBoundingClientRect();
      const vb = this.svg.viewBox.baseVal;
      const sx = (e.clientX - rect.left) * ((vb.width || 920) / Math.max(1, rect.width));
      const sy = (e.clientY - rect.top) * ((vb.height || 460) / Math.max(1, rect.height));
      return {
        x: Math.max(0, Math.min(vb.width || 920, Math.round(sx))),
        y: Math.max(0, Math.min(vb.height || 460, Math.round(sy))),
      };
    }

    findTopShapeAtTarget(target) {
      const group = target.closest("[data-obj-id]");
      if (!group) return null;
      return this.objects.find((o) => o.id === group.dataset.objId) || null;
    }

    onPointerDown(e) {
      if (e.button !== 0) return;
      const pt = this.clientToSvg(e);

      const handleEl = e.target.closest("[data-handle]");
      if (handleEl && this.selectedId) {
        const obj = this.getSelected();
        if (obj) {
          this.pushHistory();
          this.dragState = {
            mode: "handle",
            handle: handleEl.dataset.handle,
            obj,
            startPt: pt,
            orig: JSON.parse(JSON.stringify(obj)),
          };
          return;
        }
      }

      if (this.activeTool === "connect") {
        const hit = this.findTopShapeAtTarget(e.target);
        if (!hit || ["line", "arrow", "connector", "freehand"].includes(hit.type)) {
          this.toast("Click a shape box/circle/diamond to connect.");
          return;
        }
        if (!this.connectFromId) {
          this.connectFromId = hit.id;
          this.selectedId = hit.id;
          if (this.hint) this.hint.textContent = `Source "${hit.text || hit.id}" selected. Now click the target shape.`;
          this.render();
        } else if (this.connectFromId !== hit.id) {
          this.pushHistory();
          const conn = this.makeDefaultObject("arrow", 0, 0, 100, 10);
          conn.from_id = this.connectFromId;
          conn.to_id = hit.id;
          conn.text = "";
          this.objects.push(conn);
          this.connectFromId = null;
          this.selectedId = conn.id;
          this.render();
        }
        return;
      }

      if (this.activeTool === "freehand") {
        this.pushHistory();
        const obj = this.makeDefaultObject("freehand", pt.x, pt.y, 40, 40);
        obj.points = [[pt.x, pt.y]];
        this.objects.push(obj);
        this.selectedId = obj.id;
        this.dragState = { mode: "freehand", obj };
        this.render();
        return;
      }

      if (this.activeTool !== "select") {
        const hit = this.findTopShapeAtTarget(e.target);
        if (hit && !e.shiftKey) {
          this.selectedId = hit.id;
          this.pushHistory();
          this.dragState = {
            mode: "move",
            obj: hit,
            startPt: pt,
            orig: JSON.parse(JSON.stringify(hit)),
            moved: false,
          };
          this.render();
          return;
        }
      }

      if (this.activeTool === "select") {
        const hit = this.findTopShapeAtTarget(e.target);
        if (hit) {
          this.selectedId = hit.id;
          this.pushHistory();
          this.dragState = {
            mode: "move",
            obj: hit,
            startPt: pt,
            orig: JSON.parse(JSON.stringify(hit)),
            moved: false,
          };
          this.render();
        } else {
          this.selectedId = null;
          this.render();
        }
        return;
      }

      this.pushHistory();
      const obj = this.makeDefaultObject(this.activeTool, pt.x, pt.y, 12, 12);
      if (this.activeTool === "line" || this.activeTool === "arrow") {
        obj.x2 = pt.x + 1;
        obj.y2 = pt.y + 1;
      }
      this.objects.push(obj);
      this.selectedId = obj.id;
      this.dragState = {
        mode: "create",
        tool: this.activeTool,
        obj,
        startPt: pt,
      };
      this.render();
    }

    onPointerMove(e) {
      if (!this.dragState) return;
      const pt = this.clientToSvg(e);
      const st = this.dragState;
      const obj = st.obj;

      if (st.mode === "freehand") {
        const pts = obj.points || [];
        const last = pts[pts.length - 1];
        if (!last || Math.hypot(pt.x - last[0], pt.y - last[1]) >= 3) {
          pts.push([pt.x, pt.y]);
          this.renderCanvasOnly();
        }
        return;
      }

      if (st.mode === "move") {
        const dx = pt.x - st.startPt.x;
        const dy = pt.y - st.startPt.y;
        if (Math.abs(dx) > 1 || Math.abs(dy) > 1) st.moved = true;
        if (obj.type === "freehand" && Array.isArray(st.orig.points)) {
          obj.points = st.orig.points.map(([px, py]) => [px + dx, py + dy]);
        } else {
          obj.x = Math.round(st.orig.x + dx);
          obj.y = Math.round(st.orig.y + dy);
          if (obj.type === "line" || obj.type === "arrow" || obj.type === "connector") {
            obj.x2 = Math.round(st.orig.x2 + dx);
            obj.y2 = Math.round(st.orig.y2 + dy);
          }
        }
        this.renderCanvasOnly();
        return;
      }

      if (st.mode === "handle") {
        if (st.handle === "se") {
          obj.w = Math.max(24, Math.round(pt.x - obj.x));
          obj.h = Math.max(20, Math.round(pt.y - obj.y));
          if (obj.type === "square") {
            const side = Math.max(obj.w, obj.h);
            obj.w = side;
            obj.h = side;
          }
        } else if (st.handle === "start") {
          obj.x = pt.x;
          obj.y = pt.y;
        } else if (st.handle === "end") {
          obj.x2 = pt.x;
          obj.y2 = pt.y;
        }
        this.renderCanvasOnly();
        return;
      }

      if (st.mode === "create") {
        if (st.tool === "line" || st.tool === "arrow") {
          obj.x2 = pt.x;
          obj.y2 = pt.y;
        } else {
          const x = Math.min(st.startPt.x, pt.x);
          const y = Math.min(st.startPt.y, pt.y);
          let w = Math.max(20, Math.abs(pt.x - st.startPt.x));
          let h = Math.max(20, Math.abs(pt.y - st.startPt.y));
          if (st.tool === "square") {
            const side = Math.max(w, h);
            w = side;
            h = side;
          }
          obj.x = x;
          obj.y = y;
          obj.w = w;
          obj.h = h;
        }
        this.renderCanvasOnly();
      }
    }

    onPointerUp() {
      if (!this.dragState) return;
      const st = this.dragState;
      this.dragState = null;

      if (st.mode === "move" && !st.moved) {
        this.history.pop();
      }
      if (st.mode === "create") {
        const obj = st.obj;
        if ((obj.type === "line" || obj.type === "arrow") && Math.hypot(obj.x2 - obj.x, obj.y2 - obj.y) < 12) {
          obj.x2 = obj.x + 150;
          obj.y2 = obj.y;
        } else if (!["line", "arrow", "freehand"].includes(obj.type) && obj.w < 28 && obj.h < 28) {
          obj.w = obj.type === "square" ? 96 : obj.type === "circle" ? 110 : 165;
          obj.h = obj.type === "square" ? 96 : obj.type === "circle" ? 110 : 76;
        }
      } else if (st.mode === "freehand") {
        if ((st.obj.points || []).length < 2) {
          this.objects = this.objects.filter((o) => o.id !== st.obj.id);
          this.selectedId = null;
        }
      }
      this.render();
    }

    resolveEndpoints(o, byId) {
      const src = byId.get(o.from_id);
      const dst = byId.get(o.to_id);
      if (!src || !dst) return [o.x, o.y, o.x2, o.y2];
      const sx = src.x + src.w / 2;
      const sy = src.y + src.h / 2;
      const dx = dst.x + dst.w / 2;
      const dy = dst.y + dst.h / 2;
      const ang = Math.atan2(dy - sy, dx - sx);
      const edgePt = (shape, theta) => {
        const hw = shape.w / 2;
        const hh = shape.h / 2;
        const cx = shape.x + hw;
        const cy = shape.y + hh;
        const ct = Math.cos(theta);
        const st = Math.sin(theta);
        const sxScale = Math.abs(ct) > 1e-6 ? Math.abs(hw / ct) : 1e9;
        const syScale = Math.abs(st) > 1e-6 ? Math.abs(hh / st) : 1e9;
        const t = Math.min(sxScale, syScale);
        return [Math.round(cx + ct * t), Math.round(cy + st * t)];
      };
      const [x1, y1] = edgePt(src, ang);
      const [x2, y2] = edgePt(dst, ang + Math.PI);
      return [x1, y1, x2, y2];
    }

    render() {
      this.renderCanvasOnly();
      this.renderInspector();
    }

    renderCanvasOnly() {
      if (!this.svg) return;
      this.svg.innerHTML = "";

      const defs = svgEl("defs");
      const marker = svgEl("marker", {
        id: "canvasArrowHead",
        markerWidth: 10,
        markerHeight: 7,
        refX: 9,
        refY: 3.5,
        orient: "auto",
      });
      marker.appendChild(svgEl("polygon", { points: "0 0, 10 3.5, 0 7", fill: "#1e3a5f" }));
      defs.appendChild(marker);

      const gridPattern = svgEl("pattern", { id: "ltGrid", width: 24, height: 24, patternUnits: "userSpaceOnUse" });
      gridPattern.appendChild(svgEl("path", { d: "M 24 0 L 0 0 0 24", fill: "none", stroke: "#f1f5f9", "stroke-width": 1 }));
      defs.appendChild(gridPattern);
      this.svg.appendChild(defs);

      this.svg.appendChild(svgEl("rect", { x: 0, y: 0, width: 920, height: 460, fill: "url(#ltGrid)" }));

      const byId = new Map(this.objects.map((o) => [o.id, o]));

      for (const o of this.objects) {
        const gAttrs = { "data-obj-id": o.id, style: "cursor:move;" };
        const rot = Number(o.rotation || 0);
        if (Math.abs(rot) > 0.01 && !["line", "arrow", "connector", "freehand"].includes(o.type)) {
          gAttrs.transform = `rotate(${rot} ${o.x + o.w / 2} ${o.y + o.h / 2})`;
        }
        const g = svgEl("g", gAttrs);
        const t = o.type;

        if (t === "rect" || t === "rounded_rect" || t === "square") {
          const rx = t === "rounded_rect" ? o.rx : Math.min(6, o.rx || 4);
          g.appendChild(
            svgEl("rect", {
              x: o.x, y: o.y, width: o.w, height: o.h, rx,
              fill: o.fill, stroke: o.stroke, "stroke-width": o.stroke_width, opacity: o.opacity,
            })
          );
          this.appendCenteredText(g, o.text, o.x + o.w / 2, o.y + o.h / 2, o.w, o.font_size, o.text_color);
        } else if (t === "highlight") {
          g.appendChild(svgEl("rect", { x: o.x, y: o.y, width: o.w, height: o.h, rx: 6, fill: o.fill, stroke: "none", opacity: o.opacity || 0.38 }));
          this.appendCenteredText(g, o.text, o.x + o.w / 2, o.y + o.h / 2, o.w, o.font_size, o.text_color);
        } else if (t === "circle" || t === "ellipse") {
          const rx = t === "circle" ? Math.min(o.w, o.h) / 2 : o.w / 2;
          const ry = t === "circle" ? Math.min(o.w, o.h) / 2 : o.h / 2;
          g.appendChild(
            svgEl("ellipse", {
              cx: o.x + o.w / 2, cy: o.y + o.h / 2, rx, ry,
              fill: o.fill, stroke: o.stroke, "stroke-width": o.stroke_width, opacity: o.opacity,
            })
          );
          this.appendCenteredText(g, o.text, o.x + o.w / 2, o.y + o.h / 2, rx * 2, o.font_size, o.text_color);
        } else if (t === "diamond") {
          const cx = o.x + o.w / 2;
          const cy = o.y + o.h / 2;
          g.appendChild(
            svgEl("polygon", {
              points: `${cx},${o.y} ${o.x + o.w},${cy} ${cx},${o.y + o.h} ${o.x},${cy}`,
              fill: o.fill, stroke: o.stroke, "stroke-width": o.stroke_width, opacity: o.opacity,
            })
          );
          this.appendCenteredText(g, o.text, cx, cy, o.w * 0.72, o.font_size, o.text_color);
        } else if (t === "textbox" || t === "label") {
          g.appendChild(
            svgEl("rect", {
              x: o.x, y: o.y, width: o.w, height: o.h, rx: 4, fill: "transparent",
              stroke: t === "textbox" ? o.stroke : "none", "stroke-dasharray": t === "textbox" ? "4 3" : null, "stroke-width": 1,
            })
          );
          this.appendCenteredText(g, o.text, o.x + o.w / 2, o.y + o.h / 2, o.w, o.font_size, o.text_color);
        } else if (t === "callout") {
          const [bg, accent, badge] = CALLOUT_COLORS[o.callout_kind] || ["#ecfdf5", "#047857", "TIP"];
          g.appendChild(svgEl("rect", { x: o.x, y: o.y, width: o.w, height: o.h, rx: 8, fill: bg, stroke: accent, "stroke-width": 1.8 }));
          g.appendChild(svgEl("rect", { x: o.x, y: o.y, width: 6, height: o.h, rx: 3, fill: accent }));
          g.appendChild(svgEl("text", { x: o.x + 14, y: o.y + 18, fill: accent, "font-size": 11, "font-weight": 700 }, badge));
          const lines = wrapLines(o.text, Math.max(14, Math.floor((o.w - 24) / 7.2)));
          lines.slice(0, 5).forEach((ln, idx) => {
            g.appendChild(svgEl("text", { x: o.x + 14, y: o.y + 38 + idx * 17, fill: "#0f172a", "font-size": o.font_size }, ln));
          });
        } else if (t === "line" || t === "arrow" || t === "connector") {
          const [x1, y1, x2, y2] = this.resolveEndpoints(o, byId);
          g.appendChild(svgEl("line", { x1, y1, x2, y2, stroke: "transparent", "stroke-width": 14 }));
          g.appendChild(
            svgEl("line", {
              x1, y1, x2, y2, stroke: o.stroke, "stroke-width": Math.max(1.5, o.stroke_width),
              "marker-end": t === "arrow" || t === "connector" ? "url(#canvasArrowHead)" : null,
            })
          );
          if ((o.text || "").trim()) {
            g.appendChild(svgEl("text", { x: (x1 + x2) / 2, y: (y1 + y2) / 2 - 10, "text-anchor": "middle", fill: o.text_color, "font-size": Math.max(11, o.font_size - 1) }, o.text));
          }
        } else if (t === "freehand" && Array.isArray(o.points) && o.points.length) {
          const pts = o.points.map(([px, py]) => `${px},${py}`).join(" ");
          g.appendChild(svgEl("polyline", { points: pts, fill: "none", stroke: "transparent", "stroke-width": 14 }));
          g.appendChild(
            svgEl("polyline", {
              points: pts, fill: "none", stroke: o.stroke, "stroke-width": Math.max(1.5, o.stroke_width),
              "stroke-linecap": "round", "stroke-linejoin": "round", opacity: o.opacity,
            })
          );
        }

        if (o.id === this.selectedId || o.id === this.connectFromId) {
          const color = o.id === this.connectFromId ? "#7c3aed" : "#0ea5e9";
          if (t === "line" || t === "arrow" || t === "connector") {
            const [x1, y1, x2, y2] = this.resolveEndpoints(o, byId);
            if (!o.from_id && !o.to_id) {
              g.appendChild(svgEl("circle", { cx: x1, cy: y1, r: 6, fill: "#ffffff", stroke: color, "stroke-width": 2, "data-handle": "start", style: "cursor:pointer;" }));
              g.appendChild(svgEl("circle", { cx: x2, cy: y2, r: 6, fill: "#ffffff", stroke: color, "stroke-width": 2, "data-handle": "end", style: "cursor:pointer;" }));
            }
          } else if (t !== "freehand") {
            g.appendChild(svgEl("rect", { x: o.x - 4, y: o.y - 4, width: o.w + 8, height: o.h + 8, fill: "none", stroke: color, "stroke-width": 1.5, "stroke-dasharray": "4 3" }));
            g.appendChild(svgEl("rect", { x: o.x + o.w - 4, y: o.y + o.h - 4, width: 10, height: 10, rx: 2, fill: color, stroke: "#ffffff", "stroke-width": 1.5, "data-handle": "se", style: "cursor:nwse-resize;" }));
          }
        }
        this.svg.appendChild(g);
      }
    }

    appendCenteredText(g, text, cx, cy, width, fontSize, color) {
      if (!String(text || "").trim()) return;
      const maxChars = Math.max(8, Math.floor((width - 16) / Math.max(6, fontSize * 0.56)));
      const lines = wrapLines(text, maxChars);
      const lineH = fontSize * 1.28;
      const startY = cy - ((lines.length - 1) * lineH) / 2;
      lines.forEach((ln, idx) => {
        g.appendChild(
          svgEl(
            "text",
            {
              x: cx, y: startY + idx * lineH, "text-anchor": "middle", "dominant-baseline": "central",
              fill: color || "#0f172a", "font-size": fontSize,
            },
            ln
          )
        );
      });
    }

    renderInspector() {
      const obj = this.getSelected();
      if (!obj) {
        if (this.inspectorEmpty) this.inspectorEmpty.hidden = false;
        if (this.inspectorFields) this.inspectorFields.hidden = true;
        return;
      }
      if (this.inspectorEmpty) this.inspectorEmpty.hidden = true;
      if (this.inspectorFields) this.inspectorFields.hidden = false;
      if (this.objTextInput) this.objTextInput.value = obj.text || "";
      if (this.objCalloutWrap) this.objCalloutWrap.hidden = obj.type !== "callout";
      if (this.objCalloutKindSelect && obj.type === "callout") this.objCalloutKindSelect.value = obj.callout_kind || "Quick Tip";
      if (this.objFillInput) this.objFillInput.value = /^#[0-9a-f]{6}$/i.test(obj.fill) ? obj.fill : "#eff6ff";
      if (this.objStrokeInput) this.objStrokeInput.value = /^#[0-9a-f]{6}$/i.test(obj.stroke) ? obj.stroke : "#1e3a5f";
      if (this.objStrokeWidthInput) this.objStrokeWidthInput.value = obj.stroke_width ?? 2;
      if (this.objFontSizeInput) this.objFontSizeInput.value = obj.font_size ?? 14;
      if (this.objWidthInput) this.objWidthInput.value = Math.round(obj.w || 140);
      if (this.objHeightInput) this.objHeightInput.value = Math.round(obj.h || 72);
      if (this.objRotationInput) this.objRotationInput.value = Number(obj.rotation || 0);
    }

    async saveCurrentDiagram() {
      if (!this.lectureId) {
        this.toast("Select or process a lecture first.", true);
        return;
      }
      if (this.isSaving) {
        return;
      }
      this.isSaving = true;
      if (this.saveBtn) this.saveBtn.disabled = true;
      const attachedId = this.attachNoteSelect?.value ? Number(this.attachNoteSelect.value) : null;
      const parsedTs = this.parseTimestamp(this.timestampInput?.value);
      const payload = {
        title: (this.titleInput?.value || "Concept Diagram").trim() || "Concept Diagram",
        diagram_type: this.typeSelect?.value || "concept_map",
        attached_note_id: attachedId,
        placement_mode: attachedId ? "attached" : "standalone",
        timestamp_sec: parsedTs.sec,
        timestamp_label: parsedTs.label,
        width: 920,
        height: 460,
        objects: this.objects,
      };
      try {
        const res = this.diagramId
          ? await this.api(`/api/diagrams/${this.diagramId}`, { method: "PATCH", body: JSON.stringify(payload) })
          : await this.api(`/api/lectures/${this.lectureId}/diagrams`, { method: "POST", body: JSON.stringify(payload) });
        const saved = res.diagram || res;
        this.diagramId = saved.id;
        if (this.timestampInput && saved.timestamp_label) {
          this.timestampInput.value = saved.timestamp_label;
        }
        this.toast("Diagram saved into lecture notes and export pipeline.");
        this.onSaved(saved);
      } catch (err) {
        this.toast(err.message || "Could not save diagram.", true);
      } finally {
        this.isSaving = false;
        if (this.saveBtn) this.saveBtn.disabled = false;
      }
    }
  }

  window.LexiTraceDiagramEditor = LexiTraceDiagramEditor;
})();
