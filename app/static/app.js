(function () {
  "use strict";

  const LANG_META = {
    en: { name: "English", dir: "ltr", flag: "EN" },
    hi: { name: "Hindi", dir: "ltr", flag: "हिन्दी" },
    ur: { name: "Urdu", dir: "rtl", flag: "اردو" },
    kn: { name: "Kannada", dir: "ltr", flag: "ಕನ್ನಡ" },
    ta: { name: "Tamil", dir: "ltr", flag: "தமிழ்" },
    ml: { name: "Malayalam", dir: "ltr", flag: "മലയാളം" },
  };

  const state = {
    system: null,
    hardware: null,
    lectures: [],
    currentLectureId: null,
    bundle: null,
    activeNoteId: null,
    activeDocLanguage: "en",
    pollTimer: null,
    showDeleted: false,
    focusedEditorEl: null,
    autosaveTimers: {},
    unsavedDrafts: {},
    diagramEditor: null,
    searchQuery: "",
    courseFilter: "",
    previewHidden: false,
    previewExpanded: false,
    previewScope: "note",
    targetNoteCountMode: "auto",
    pendingIntake: null,
    selectedImageFigure: null,
    authRequired: false,
    currentUser: null,
    authMode: "login",
    aiProviderStatus: null,
  };

  const el = (id) => document.getElementById(id);

  function esc(str) {
    return String(str ?? "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));
  }

  function showToast(msg, isError = false) {
    const t = el("toast");
    if (!t) return;
    t.textContent = msg;
    t.className = "toast show" + (isError ? " error" : "");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => {
      t.className = "toast";
    }, 3600);
  }

  async function api(url, opts = {}) {
    const headers = opts.body instanceof FormData ? {} : { "Content-Type": "application/json" };
    const res = await fetch(url, {
      credentials: "same-origin",
      ...opts,
      headers: { ...headers, ...(opts.headers || {}) },
    });
    const text = await res.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { error: text || res.statusText };
    }
    if (!res.ok) {
      if (res.status === 401 && data.auth_required) {
        state.currentUser = null;
        updateAuthUi();
        openAuthModal("login");
      }
      throw new Error(data.error || data.message || `Request failed (${res.status})`);
    }
    return data;
  }

  function fmtSec(sec) {
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    const hrs = Math.floor(s / 3600);
    const mins = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    if (hrs > 0) return `${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
    return `${String(mins).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  }

  function friendlyJobStatus(rawStatus) {
    const map = {
      queued: "Queued",
      media_retrieval: "Fetching Source",
      audio_extraction: "Preparing Audio",
      asr_transcription: "Transcribing",
      transcript_reliability: "Checking Transcript",
      english_summarisation: "Organising Topics",
      concept_integrity: "Generating Study Notes",
      translation_hi_ur: "Translating",
      translation_quality: "Finalising",
      completed: "Ready",
      failed: "Needs Attention",
    };
    return map[rawStatus] || rawStatus || "Ready";
  }

  function draftKey(lectureId, noteId) {
    return `${lectureId}:${noteId}`;
  }

  function getSelectedTargetNoteCount() {
    if (state.targetNoteCountMode === "auto") {
      return "auto";
    }
    if (state.targetNoteCountMode === "custom") {
      const raw = Number(el("customNoteCountInput")?.value || 8);
      if (Number.isFinite(raw)) return Math.max(1, Math.min(50, Math.round(raw)));
      return 8;
    }
    const val = Number(state.targetNoteCountMode || 5);
    return Number.isFinite(val) ? Math.max(1, Math.min(50, val)) : 5;
  }

  function resetIntakeWizard() {
    state.pendingIntake = null;
    if (el("intakeSourceStep")) el("intakeSourceStep").hidden = false;
    if (el("intakeConfigStep")) el("intakeConfigStep").hidden = true;
    if (el("selectedFileLabel")) el("selectedFileLabel").textContent = "Supported: MP4, MP3, WAV, M4A, WebM";
    if (el("uploadFile")) el("uploadFile").value = "";
    if (el("uploadTitle")) el("uploadTitle").value = "";
    if (el("urlInput")) el("urlInput").value = "";
    if (el("urlTitle")) el("urlTitle").value = "";
    if (el("urlInspectResult")) el("urlInspectResult").hidden = true;
  }

  function showNewLectureScreen() {
    state.currentLectureId = null;
    state.activeNoteId = null;
    resetIntakeWizard();
    if (el("newLectureScreen")) el("newLectureScreen").hidden = false;
    if (el("lectureWorkspace")) el("lectureWorkspace").hidden = true;
    if (el("transcriptDrawer")) el("transcriptDrawer").hidden = true;
    renderLectureList();
  }

  function seekAudio(seconds) {
    const drawer = el("transcriptDrawer");
    if (drawer) drawer.hidden = false;
    const player = el("lectureAudioPlayer");
    if (!player || !player.src) {
      showToast("Opened supporting transcript drawer.");
      return;
    }
    player.currentTime = Math.max(0, Number(seconds) || 0);
    player.play().catch(() => {});
  }

  async function loadSystemInfo() {
    try {
      const [sys, hw] = await Promise.all([api("/api/system"), api("/api/hardware")]);
      state.system = sys;
      state.hardware = hw.hardware || hw;

      const banner = el("systemBanner");
      if (banner) {
        const mode = sys.backend_mode || "sample_stub";
        const devLabel = sys.execution_plan?.device_label;
        banner.textContent = devLabel
          ? devLabel
          : sys.is_real_model_inference
          ? "AI Ready"
          : mode === "sample_stub"
          ? "Interactive Demo Mode"
          : `Mode: ${mode}`;
      }
      const pdfBadge = el("pdfStatusBadge");
      const pdfInfo = sys.pdf_renderer || {};
      if (pdfBadge) {
        pdfBadge.textContent = pdfInfo.available ? "PDF Export Ready" : "PDF Unavailable";
      }
      renderHardwareDiagnostics(state.hardware, sys.execution_plan || hw.execution_plan || null);
    } catch {
    }
  }

  function renderHardwareDiagnostics(hw = {}, execPlan = null) {
    const body = el("hardwareDiagnosticsBody");
    if (!body) return;
    const pkgs = hw.packages || {};
    const warnings = Array.isArray(hw.warnings) ? hw.warnings : [];
    const gpuLine = hw.cuda_available
      ? `${esc(hw.gpu_name)} (${hw.free_vram_gib > 0 ? `${hw.free_vram_gib} free / ` : ""}${hw.vram_gib} GiB VRAM, CTranslate2 CUDA=${hw.ct2_cuda_devices ?? 0})`
      : "None detected (CPU / Remote Colab Worker / Cloud API supported)";
    const activeLine = execPlan?.device_label
      ? `<div><strong>Active Processing Device:</strong> ${esc(execPlan.device_label)}${execPlan.reason ? ` — <span class="muted">${esc(execPlan.reason)}</span>` : ""}</div>`
      : "";
    body.innerHTML = `
      ${activeLine}
      <div><strong>Platform:</strong> ${esc(hw.platform || "Unknown")} (${esc(hw.cpu_cores ?? "-")} cores, ${esc(hw.avail_ram_gib ?? "?")} / ${esc(hw.total_ram_gib ?? "?")} GiB RAM)</div>
      <div><strong>GPU:</strong> ${gpuLine}</div>
      <div><strong>Local AI Packages:</strong> torch=${Boolean(pkgs.torch)}, faster-whisper=${Boolean(pkgs.faster_whisper)}, transformers=${Boolean(pkgs.transformers)}</div>
      ${warnings.length ? `<div class="muted" style="margin-top:4px;">${warnings.map(esc).join(" ")}</div>` : ""}
    `;
  }

  async function loadWorkerConfig() {
    try {
      const cfg = await api("/api/worker/config");
      if (el("workerBackendMode")) el("workerBackendMode").value = cfg.backend_mode || "sample_stub";
      if (el("workerUrlInput")) el("workerUrlInput").value = cfg.worker_url || "";
      if (el("workerTokenInput")) {
        el("workerTokenInput").value = "";
        el("workerTokenInput").placeholder = cfg.has_worker_token
          ? "Token configured in runtime memory (enter new token to replace)"
          : "Optional Bearer token";
      }
      if (el("llmProviderSelect")) el("llmProviderSelect").value = cfg.llm_provider || "none";
      if (el("llmModelInput")) el("llmModelInput").value = cfg.llm_model || "";
      if (el("llmIncludeSupplements")) el("llmIncludeSupplements").checked = Boolean(cfg.llm_include_optional_supplements);
      if (el("llmApiKeyInput")) {
        el("llmApiKeyInput").value = "";
        el("llmApiKeyInput").placeholder = cfg.has_llm_api_key
          ? "API key active in server memory (enter new key to replace)"
          : "Optional API key (kept in server memory)";
      }
    } catch {
    }
  }

  async function refreshLectures(selectId = null) {
    const res = await api("/api/lectures");
    state.lectures = res.lectures || [];
    populateCourseFilter();
    renderLectureList();

    if (selectId && state.lectures.some((l) => Number(l.id) === Number(selectId))) {
      await openLecture(selectId);
    } else if (state.currentLectureId && state.lectures.some((l) => Number(l.id) === Number(state.currentLectureId))) {
      await openLecture(state.currentLectureId);
    } else if (!state.lectures.length) {
      showNewLectureScreen();
    }
  }

  function populateCourseFilter() {
    const sel = el("courseFilterSelect");
    if (!sel) return;
    const prev = sel.value;
    const courses = [...new Set(state.lectures.map((l) => l.course_tag || "General"))].sort();
    sel.innerHTML = `<option value="">All Courses</option>` + courses.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
    sel.value = courses.includes(prev) ? prev : "";
  }

  function renderLectureList() {
    const list = el("lectureList");
    if (!list) return;
    const q = state.searchQuery.trim().toLowerCase();
    const course = state.courseFilter;
    const filtered = state.lectures.filter((l) => {
      if (course && (l.course_tag || "General") !== course) return false;
      if (q) {
        const hay = `${l.title || ""} ${l.document_title || ""} ${l.course_tag || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (!filtered.length) {
      list.innerHTML = `<li class="muted small" style="padding:8px;">No matching lectures.</li>`;
      return;
    }

    list.innerHTML = filtered
      .map((l) => {
        const active = Number(l.id) === Number(state.currentLectureId) ? " active" : "";
        const st = l.latest_job?.status || l.retrieval_status || "completed";
        const pillCls = st === "completed" ? "badge-success" : st === "failed" ? "badge-danger" : "badge-amber";
        return `
          <li class="lecture-item${active}" data-lecture-id="${l.id}">
            <div class="lecture-item-top">
              <strong>${esc(l.document_title || l.title)}</strong>
              <span class="badge ${pillCls}">${esc(friendlyJobStatus(st))}</span>
            </div>
            <div class="muted small">${esc(l.course_tag || "General")} &middot; ${l.duration_sec ? fmtSec(l.duration_sec) : "Study Notes"}</div>
          </li>
        `;
      })
      .join("");

    list.querySelectorAll("[data-lecture-id]").forEach((node) => {
      node.addEventListener("click", () => openLecture(Number(node.dataset.lectureId)));
    });
  }

  async function flushPendingNoteSave(noteId) {
    if (!state.currentLectureId || !noteId) return;
    const key = draftKey(state.currentLectureId, noteId);
    if (state.autosaveTimers[key]) {
      clearTimeout(state.autosaveTimers[key]);
      delete state.autosaveTimers[key];
    }
    const draft = state.unsavedDrafts[key];
    if (!draft) return;
    const payload = {};
    if (draft.note_title !== undefined) payload.note_title = draft.note_title;
    if (draft.content_html !== undefined) payload.content_html = draft.content_html;
    if (!Object.keys(payload).length) return;
    try {
      const res = await api(`/api/notes/${noteId}`, { method: "PATCH", body: JSON.stringify(payload) });
      delete state.unsavedDrafts[key];
      syncLocalNoteRecord(res.note);
      if (el("autosaveStatus")) el("autosaveStatus").textContent = "All changes saved";
    } catch {
    }
  }

  function syncLocalNoteRecord(updatedNote) {
    if (!updatedNote || !state.bundle) return;
    const notes = state.bundle.notes || [];
    const idx = notes.findIndex((n) => Number(n.id) === Number(updatedNote.id));
    if (idx >= 0) notes[idx] = updatedNote;
  }

  async function openLecture(lectureId) {
    if (state.currentLectureId && Number(state.currentLectureId) !== Number(lectureId) && state.activeNoteId) {
      await flushPendingNoteSave(state.activeNoteId);
    }
    const isNewLecture = Number(state.currentLectureId) !== Number(lectureId);
    state.currentLectureId = Number(lectureId);
    renderLectureList();
    try {
      const inc = state.showDeleted ? "1" : "0";
      const data = await api(`/api/lectures/${lectureId}?include_deleted=${inc}`);
      state.bundle = data;
      if (isNewLecture) {
        state.activeDocLanguage = data.lecture.primary_language || "en";
        state.activeNoteId = null;
      }
      const notes = getVisibleNotes(data);
      if (!notes.some((n) => Number(n.id) === Number(state.activeNoteId))) {
        state.activeNoteId = notes.length ? Number(notes[0].id) : null;
      }
      renderWorkspace(data);
    } catch (err) {
      showToast(`Could not load lecture: ${err.message}`, true);
    }
  }

  function getVisibleNotes(data = state.bundle) {
    const notes = data?.notes || [];
    return notes.filter((n) => (state.showDeleted ? true : n.note_status !== "deleted"));
  }

  function updateJobPanel(job, lecture) {
    const panel = el("jobPanel");
    if (!panel) return;
    if (!job || job.status === "completed") {
      panel.hidden = true;
      clearTimeout(state.pollTimer);
      return;
    }
    panel.hidden = false;
    const status = job.status || "queued";
    if (el("jobStatusPill")) {
      el("jobStatusPill").textContent = friendlyJobStatus(status);
      el("jobStatusPill").className = "badge " + (status === "failed" ? "badge-danger" : "badge-amber");
    }
    const pct = Math.max(0, Math.min(100, Number(job.progress_pct ?? 0)));
    if (el("jobProgressPct")) el("jobProgressPct").textContent = `${pct}%`;
    if (el("jobProgressBar")) el("jobProgressBar").style.width = `${pct}%`;
    if (el("jobStageMsg")) el("jobStageMsg").textContent = job.stage_message || "Generating structured study notes...";

    const errBox = el("jobErrorBox");
    if (errBox) {
      if (job.error_message) {
        errBox.hidden = false;
        errBox.textContent = job.error_message;
      } else {
        errBox.hidden = true;
      }
    }
    if (el("retryJobBtn")) el("retryJobBtn").hidden = status !== "failed";

    clearTimeout(state.pollTimer);
    if (status !== "completed" && status !== "failed") {
      state.pollTimer = setTimeout(() => {
        if (Number(state.currentLectureId) === Number(lecture.id)) openLecture(lecture.id);
      }, 1500);
    }
  }

  function updatePreviewLayoutClasses() {
    const split = el("workspaceSplit");
    const pane = el("livePreviewPane");
    const toggleBtn = el("togglePreviewPaneBtn");
    const expandBtn = el("expandPreviewBtn");
    if (split) {
      split.classList.toggle("preview-hidden", state.previewHidden);
      split.classList.toggle("preview-expanded", !state.previewHidden && state.previewExpanded);
    }
    if (pane) pane.hidden = state.previewHidden;
    if (toggleBtn) toggleBtn.textContent = state.previewHidden ? "Show Preview" : "Hide Preview";
    if (expandBtn) expandBtn.textContent = state.previewExpanded ? "Standard" : "Expand";
  }

  function renderWorkspace(data) {
    const lecture = data.lecture;
    const notes = data.notes || [];
    const diagrams = data.diagrams || [];
    const visibleNotes = getVisibleNotes(data);
    const activeNotesCount = notes.filter((n) => n.note_status !== "deleted").length;

    if (el("newLectureScreen")) el("newLectureScreen").hidden = true;
    if (el("lectureWorkspace")) el("lectureWorkspace").hidden = false;

    if (el("wsCourse")) el("wsCourse").textContent = lecture.course_tag || "General";
    if (el("wsNoteCountPill")) {
      const targetStr = lecture.target_note_count > 0 ? ` / Target ${lecture.target_note_count}` : " · Auto Topics";
      el("wsNoteCountPill").textContent = `${activeNotesCount} Note${activeNotesCount === 1 ? "" : "s"}${targetStr}`;
    }
    if (el("wsSampleBadge")) el("wsSampleBadge").hidden = !lecture.is_sample_demo;
    if (el("wsTitle")) el("wsTitle").textContent = lecture.document_title || lecture.title || "Study Notes";
    if (el("wsFileMeta")) {
      const langName = LANG_META[state.activeDocLanguage]?.name || state.activeDocLanguage;
      el("wsFileMeta").textContent = `${fmtSec(lecture.duration_sec)} · Viewing in ${langName}`;
    }

    if (el("activeDocLanguage")) el("activeDocLanguage").value = state.activeDocLanguage;
    if (el("exportLangSelect")) el("exportLangSelect").value = state.activeDocLanguage;
    if (el("docTitleInput")) el("docTitleInput").value = lecture.document_title || lecture.title || "";
    if (el("transcriptDirtyBanner")) el("transcriptDirtyBanner").hidden = !lecture.transcript_dirty;

    const audioWrap = el("audioPlayerWrap");
    const audioPlayer = el("lectureAudioPlayer");
    if (audioWrap && audioPlayer) {
      if (lecture.normalized_audio_path || lecture.stored_media_path) {
        audioWrap.hidden = false;
        const targetSrc = `/api/lectures/${lecture.id}/media`;
        if (audioPlayer.getAttribute("src") !== targetSrc) audioPlayer.src = targetSrc;
      } else {
        audioWrap.hidden = true;
        audioPlayer.removeAttribute("src");
      }
    }

    updateJobPanel(data.latest_job, lecture);
    updatePreviewLayoutClasses();
    renderNoteRail(visibleNotes, diagrams);
    renderActiveNote(data, visibleNotes);
    renderLivePreview(data);
    renderSegments(data);
    renderExportHistory(lecture.export_history || []);

    if (state.diagramEditor) {
      state.diagramEditor.setLectureContext({ lectureId: lecture.id, notes, diagrams });
    }
  }

  function renderNoteRail(visibleNotes, diagrams) {
    const list = el("noteNavList");
    if (!list) return;
    if (!visibleNotes.length) {
      list.innerHTML = `<p class="muted small" style="padding:8px;">No study notes yet. Click <strong>+ Add Note</strong>.</p>`;
      return;
    }

    const activeOnlyIds = visibleNotes.filter((n) => n.note_status !== "deleted").map((n) => Number(n.id));

    list.innerHTML = visibleNotes
      .map((note, idx) => {
        const isDeleted = note.note_status === "deleted";
        const isSelected = Number(note.id) === Number(state.activeNoteId);
        const attachedCount = diagrams.filter(
          (d) => Number(d.attached_note_id) === Number(note.id) && d.suggestion_status !== "rejected"
        ).length;
        const activeIdx = activeOnlyIds.indexOf(Number(note.id));
        const noteNumLabel = isDeleted ? "Deleted" : `Note ${activeIdx + 1}`;
        return `
          <div class="note-nav-item${isSelected ? " active" : ""}${isDeleted ? " deleted" : ""}" data-select-note="${note.id}" role="button" tabindex="0">
            <div class="note-nav-top">
              <span class="badge ${isSelected ? "badge-amber" : "badge-neutral"}">${noteNumLabel}</span>
              <div class="row-actions" style="gap:3px;">
                ${attachedCount ? `<span class="badge badge-success" title="Attached diagrams">${attachedCount} diag</span>` : ""}
                ${note.needs_review ? `<span class="badge badge-warn" title="Transcript edited — review note">!</span>` : ""}
                ${
                  !isDeleted
                    ? `
                      <button type="button" class="btn-icon" data-rail-move="${note.id}" data-dir="up" title="Move Up" ${activeIdx <= 0 ? "disabled" : ""}>&uarr;</button>
                      <button type="button" class="btn-icon" data-rail-move="${note.id}" data-dir="down" title="Move Down" ${activeIdx < 0 || activeIdx >= activeOnlyIds.length - 1 ? "disabled" : ""}>&darr;</button>
                    `
                    : ""
                }
              </div>
            </div>
            <div style="font-size:13px;font-weight:600;line-height:1.3;">${esc(note.note_title || `Note ${idx + 1}`)}</div>
            <div class="muted small">${esc(note.timestamp_range || fmtSec(note.start_sec))}</div>
          </div>
        `;
      })
      .join("");

    list.querySelectorAll("[data-select-note]").forEach((card) => {
      card.addEventListener("click", async (e) => {
        if (e.target.closest("[data-rail-move]")) return;
        const nextId = Number(card.dataset.selectNote);
        if (Number(state.activeNoteId) === nextId) return;
        if (state.activeNoteId) await flushPendingNoteSave(state.activeNoteId);
        state.activeNoteId = nextId;
        const visible = getVisibleNotes();
        renderNoteRail(visible, state.bundle?.diagrams || []);
        renderActiveNote(state.bundle, visible);
        renderLivePreview(state.bundle);
      });
    });

    list.querySelectorAll("[data-rail-move]").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const id = Number(btn.dataset.railMove);
        const dir = btn.dataset.dir;
        const order = getVisibleNotes()
          .filter((n) => n.note_status !== "deleted")
          .map((n) => Number(n.id));
        const pos = order.indexOf(id);
        const swap = dir === "up" ? pos - 1 : pos + 1;
        if (pos < 0 || swap < 0 || swap >= order.length) return;
        [order[pos], order[swap]] = [order[swap], order[pos]];
        try {
          await api(`/api/lectures/${state.currentLectureId}/notes/reorder`, {
            method: "POST",
            body: JSON.stringify({ note_ids: order }),
          });
          await openLecture(state.currentLectureId);
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  function renderActiveNote(data, visibleNotes) {
    const container = el("activeNoteContainer");
    if (!container || !data) return;

    const note = visibleNotes.find((n) => Number(n.id) === Number(state.activeNoteId)) || visibleNotes[0];
    if (!note) {
      container.innerHTML = `<div class="active-note-card"><p class="muted" style="text-align:center;margin:28px 0;">Select a note on the left or click <strong>+ Add Note</strong> to start writing study notes.</p></div>`;
      return;
    }
    state.activeNoteId = Number(note.id);
    if (el("imageControlBar")) el("imageControlBar").hidden = true;
    state.selectedImageFigure = null;

    const isDeleted = note.note_status === "deleted";
    const activeIndex = visibleNotes.filter((n) => n.note_status !== "deleted").findIndex((n) => Number(n.id) === Number(note.id));
    const displayNum = activeIndex >= 0 ? `Note ${activeIndex + 1}` : "Deleted Note";

    const diagrams = (data.diagrams || []).filter(
      (d) => Number(d.attached_note_id) === Number(note.id) && d.suggestion_status !== "rejected"
    );

    const lang = state.activeDocLanguage || "en";
    const langMeta = LANG_META[lang] || { name: lang, dir: "ltr" };
    const trObj = lang !== "en" ? ((note.translations || {})[lang] || {}) : null;

    const dKey = draftKey(data.lecture.id, note.id);
    const savedDraft = state.unsavedDrafts[dKey] || null;
    const initialTitle = savedDraft?.note_title ?? note.note_title ?? displayNum;
    const initialHtml = savedDraft?.content_html ?? note.content_html ?? "";

    const translationBlock =
      lang !== "en"
        ? `
          <div class="section-tr-box">
            <div class="section-tr-head">
              <div class="row-actions wrap">
                <strong>${esc(langMeta.name)} Study Notes</strong>
                ${
                  trObj?.stale
                    ? `<span class="badge badge-warn">Outdated — English Edited</span>`
                    : trObj?.text
                    ? `<span class="badge badge-success">Synced</span>`
                    : `<span class="badge badge-neutral">Not Translated Yet</span>`
                }
                ${trObj?.user_edited ? `<span class="badge badge-amber">Edited &amp; Protected</span>` : ""}
              </div>
              <div class="row-actions wrap">
                <button type="button" class="btn btn-xs btn-secondary" data-retranslate="${note.id}" data-lang="${lang}">Translate Note</button>
                <button type="button" class="btn btn-xs btn-secondary" data-force-retranslate="${note.id}" data-lang="${lang}">Force Overwrite</button>
                <button type="button" class="btn btn-xs btn-primary" data-save-tr="${note.id}" data-lang="${lang}">Save ${esc(langMeta.name)}</button>
              </div>
            </div>
            <textarea
              class="tr-textarea ${langMeta.dir === "rtl" ? "rtl-text" : ""}"
              rows="6"
              dir="${langMeta.dir}"
              lang="${lang}"
              data-note-tr="${note.id}"
              placeholder="Click Translate Note or write your ${esc(langMeta.name)} study notes..."
            >${esc(trObj?.text || "")}</textarea>
          </div>
        `
        : "";

    const diagramsSection = `
      <div class="note-diagrams-box">
        <div class="note-diagrams-head">
          <div>
            <strong>Diagrams Attached to This Note (${diagrams.length})</strong>
            <span class="muted small"> &middot; Rendered inline inside this note and exported PDF</span>
          </div>
          <button type="button" class="btn btn-small btn-secondary" data-open-diag-for-note="${note.id}" ${isDeleted ? "disabled" : ""}>+ Create Diagram for Note</button>
        </div>
        ${
          diagrams.length
            ? diagrams
                .map((d) => {
                  const isSuggested = d.suggestion_status === "suggested";
                  return `
                    <div class="attached-diag-card${isSuggested ? " suggested" : ""}">
                      <div class="attached-diag-head">
                        <div class="row-actions wrap">
                          <strong>${esc(d.title)}</strong>
                          <span class="badge badge-neutral">${esc(d.diagram_type || "diagram")}</span>
                          ${isSuggested ? `<span class="badge badge-warn">AI Suggested</span>` : `<span class="badge badge-success">Attached</span>`}
                          ${
                            d.timestamp_label
                              ? `<button type="button" class="timestamp-pill" data-seek-sec="${Number(d.timestamp_sec || 0)}" title="Seek lecture audio to ${esc(d.timestamp_label)}">@ ${esc(d.timestamp_label)}</button>`
                              : ""
                          }
                        </div>
                        <div class="row-actions wrap">
                          ${
                            isSuggested
                              ? `<button type="button" class="btn btn-xs btn-primary" data-diag-decision="${d.id}" data-status="accepted">Accept</button>`
                              : ""
                          }
                          <button type="button" class="btn btn-xs btn-secondary" data-edit-attached-diag="${d.id}">Edit in Studio</button>
                          ${
                            isSuggested
                              ? `<button type="button" class="btn btn-xs btn-danger-outline" data-diag-decision="${d.id}" data-status="rejected">Reject</button>`
                              : `<button type="button" class="btn btn-xs btn-danger-outline" data-delete-diag="${d.id}">Remove</button>`
                          }
                        </div>
                      </div>
                      <div class="svg-wrap">${d.svg_snapshot || ""}</div>
                    </div>
                  `;
                })
                .join("")
            : `<p class="muted small" style="margin:2px 0;">No visual diagrams attached to this note yet. Click <strong>+ Create Diagram for Note</strong> to draw flowcharts, graphs, memory layouts, or callouts.</p>`
        }
      </div>
    `;

    container.innerHTML = `
      <article class="active-note-card ${isDeleted ? "deleted" : ""}" id="active-note-${note.id}" data-note-id="${note.id}">
        <div class="sec-header-row">
          <div class="sec-title-wrap">
            <input type="checkbox" data-note-select="${note.id}" ${note.is_selected ? "checked" : ""} ${isDeleted ? "disabled" : ""} title="Include in PDF export" />
            <span class="badge badge-amber">${esc(displayNum)}</span>
            <input type="text" class="sec-title-input" data-note-title="${note.id}" value="${esc(initialTitle)}" ${isDeleted ? "disabled" : ""} />
          </div>
          <div class="sec-controls">
            <span class="timestamp-pill" data-seek-sec="${note.start_sec}" title="Open transcript & jump audio">${esc(note.timestamp_range || fmtSec(note.start_sec))}</span>
            ${
              note.user_edited_en
                ? `<span class="badge badge-info">User Edited</span>`
                : `<span class="badge badge-neutral">Generated Draft</span>`
            }
            ${note.needs_review ? `<span class="badge badge-warn">Needs Review</span>` : ""}
            <button type="button" class="btn btn-xs btn-secondary" data-regen-note="${note.id}" ${isDeleted ? "disabled" : ""} title="Regenerate this note from supporting transcript">Regenerate</button>
            <button type="button" class="btn btn-xs btn-secondary" data-dup-note="${note.id}" ${isDeleted ? "disabled" : ""}>Duplicate</button>
            <button type="button" class="btn btn-xs btn-secondary" data-split-note="${note.id}" ${isDeleted ? "disabled" : ""}>Split</button>
            <button type="button" class="btn btn-xs btn-primary" data-save-note-html="${note.id}" ${isDeleted ? "disabled" : ""}>Save</button>
            ${
              isDeleted
                ? `<button type="button" class="btn btn-xs btn-primary" data-restore-note="${note.id}">Restore</button>`
                : `<button type="button" class="btn btn-xs btn-danger-outline" data-delete-note="${note.id}">Delete</button>`
            }
          </div>
        </div>

        <div class="provenance-legend">
          <strong>Provenance Key:</strong>
          <span class="prov-key-item"><span class="prov-swatch prov-lecture"></span>Worked Example</span>
          <span class="prov-key-item"><span class="prov-swatch prov-clarify"></span>AI Academic Clarification</span>
          <span class="prov-key-item"><span class="prov-swatch prov-answer"></span>Formula / Final Answer</span>
          <span class="prov-key-item"><span class="prov-swatch prov-warn"></span>ASR Uncertainty / Warning</span>
          <span class="prov-key-item"><span class="prov-swatch prov-correct"></span>Scientific / Math Check</span>
        </div>

        <div class="study-rich-body" contenteditable="${isDeleted ? "false" : "true"}" data-rich-note="${note.id}">${initialHtml}</div>

        ${translationBlock}
        ${diagramsSection}
        ${
          (() => {
            const standaloneList = (data.diagrams || []).filter(
              (d) => !d.attached_note_id && d.suggestion_status !== "rejected"
            );
            if (!standaloneList.length) return "";
            return `
              <div class="attached-diagrams-box standalone-diagrams-box">
                <div class="row-between wrap" style="margin-bottom:8px;">
                  <div>
                    <strong>Standalone Saved Lecture Diagrams (${standaloneList.length})</strong>
                    <span class="muted small">&middot; Click a timestamp to jump playback; included in PDF export.</span>
                  </div>
                </div>
                ${standaloneList
                  .map(
                    (d) => `
                  <div class="attached-diag-card">
                    <div class="attached-diag-head">
                      <div class="row-actions wrap">
                        <strong>${esc(d.title)}</strong>
                        <span class="badge badge-neutral">${esc(d.diagram_type || "diagram")}</span>
                        <span class="badge badge-amber">Standalone</span>
                        ${
                          d.timestamp_label
                            ? `<button type="button" class="timestamp-pill" data-seek-sec="${Number(d.timestamp_sec || 0)}" title="Seek lecture audio to ${esc(d.timestamp_label)}">@ ${esc(d.timestamp_label)}</button>`
                            : ""
                        }
                      </div>
                      <div class="row-actions wrap">
                        <button type="button" class="btn btn-xs btn-secondary" data-edit-standalone-diag="${d.id}">Edit Diagram</button>
                        <button type="button" class="btn btn-xs btn-danger" data-delete-diag="${d.id}">Delete</button>
                      </div>
                    </div>
                    <div class="attached-diag-svg">${d.svg_snapshot || ""}</div>
                  </div>
                `
                  )
                  .join("")}
              </div>
            `;
          })()
        }
      </article>
    `;

    wireActiveNoteHandlers(container, note, data.lecture.id);
    state.focusedEditorEl = container.querySelector(`[data-rich-note="${note.id}"]`);
  }

  function getCleanEditorHtml(bodyEl) {
    if (!bodyEl) return "";
    const clone = bodyEl.cloneNode(true);
    clone.querySelectorAll(".selected-img").forEach((n) => n.classList.remove("selected-img"));
    return clone.innerHTML;
  }

  async function uploadLectureImage(lectureId, fileOrBlob, filenameHint = "pasted_image.png") {
    const fd = new FormData();
    const fname = fileOrBlob?.name || filenameHint;
    fd.append("image", fileOrBlob, fname);
    const res = await fetch(`/api/lectures/${lectureId}/images`, { method: "POST", body: fd });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Image upload failed (${res.status})`);
    return data;
  }

  function clearSelectedImageFigure() {
    if (state.selectedImageFigure) {
      state.selectedImageFigure.classList.remove("selected-img");
      state.selectedImageFigure = null;
    }
    if (el("imageControlBar")) el("imageControlBar").hidden = true;
  }

  function selectNoteImageFigure(fig) {
    if (!fig) return clearSelectedImageFigure();
    document.querySelectorAll(".note-image-figure.selected-img").forEach((n) => {
      if (n !== fig) n.classList.remove("selected-img");
    });
    fig.classList.add("selected-img");
    state.selectedImageFigure = fig;
    const widthAttr = parseInt(fig.dataset.imgWidth || fig.style.width || "420", 10);
    const curPx = Number.isFinite(widthAttr) && widthAttr > 30 ? widthAttr : 420;
    if (el("imgWidthSlider") && !String(fig.style.width || "").endsWith("%")) {
      el("imgWidthSlider").value = String(Math.max(140, Math.min(760, curPx)));
    }
    if (el("imgWidthReadout")) {
      el("imgWidthReadout").textContent = fig.style.width || `${curPx}px`;
    }
    if (el("imageControlBar")) el("imageControlBar").hidden = false;
  }

  function insertImageFigureAtCaret(editorEl, url, altText = "Study diagram or screenshot", captionText = "Inserted figure") {
    if (!editorEl) return null;
    editorEl.focus();
    const fig = document.createElement("figure");
    fig.className = "note-image-figure align-center";
    fig.dataset.imgAlign = "center";
    fig.dataset.imgWidth = "420";
    fig.style.width = "420px";

    const img = document.createElement("img");
    img.src = url;
    img.alt = altText;
    img.style.width = "100%";
    img.style.height = "auto";
    fig.appendChild(img);

    const cap = document.createElement("figcaption");
    cap.textContent = captionText;
    fig.appendChild(cap);

    const spacer = document.createElement("p");
    spacer.innerHTML = "<br />";

    const sel = window.getSelection();
    let inserted = false;
    if (sel && sel.rangeCount > 0) {
      const range = sel.getRangeAt(0);
      if (editorEl.contains(range.commonAncestorContainer)) {
        let block = range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement;
        while (block && block.parentElement && block.parentElement !== editorEl) {
          block = block.parentElement;
        }
        if (block && block.parentElement === editorEl) {
          block.after(fig, spacer);
          inserted = true;
        } else {
          range.deleteContents();
          range.insertNode(spacer);
          range.insertNode(fig);
          inserted = true;
        }
      }
    }
    if (!inserted) {
      editorEl.appendChild(fig);
      editorEl.appendChild(spacer);
    }
    selectNoteImageFigure(fig);
    editorEl.dispatchEvent(new Event("input", { bubbles: true }));
    return fig;
  }

  function wireActiveNoteHandlers(container, note, lectureId) {
    const noteId = Number(note.id);
    const key = draftKey(lectureId, noteId);
    const titleEl = container.querySelector(`[data-note-title="${noteId}"]`);
    const bodyEl = container.querySelector(`[data-rich-note="${noteId}"]`);

    const scheduleAutosave = () => {
      const currentTitle = titleEl?.value?.trim() || note.note_title;
      const currentHtml = bodyEl ? getCleanEditorHtml(bodyEl) : note.content_html;
      state.unsavedDrafts[key] = { note_title: currentTitle, content_html: currentHtml };
      note.note_title = currentTitle;
      note.content_html = currentHtml;

      renderLivePreview(state.bundle);
      const navItem = document.querySelector(`[data-select-note="${noteId}"]`);
      if (navItem) {
        const titleNode = navItem.children[1];
        if (titleNode) titleNode.textContent = currentTitle;
      }

      if (el("autosaveStatus")) el("autosaveStatus").textContent = "Saving...";
      clearTimeout(state.autosaveTimers[key]);
      state.autosaveTimers[key] = setTimeout(async () => {
        try {
          const res = await api(`/api/notes/${noteId}`, {
            method: "PATCH",
            body: JSON.stringify({ note_title: currentTitle, content_html: currentHtml }),
          });
          delete state.unsavedDrafts[key];
          syncLocalNoteRecord(res.note);
          if (el("autosaveStatus")) el("autosaveStatus").textContent = "All changes saved";
          if (state.previewScope === "full") refreshFullPreviewFrame();
        } catch {
          if (el("autosaveStatus")) el("autosaveStatus").textContent = "Save pending";
        }
      }, 650);
    };

    titleEl?.addEventListener("input", scheduleAutosave);
    bodyEl?.addEventListener("focus", () => {
      state.focusedEditorEl = bodyEl;
    });
    bodyEl?.addEventListener("input", scheduleAutosave);
    bodyEl?.addEventListener("click", (e) => {
      const fig = e.target.closest(".note-image-figure");
      if (fig) {
        selectNoteImageFigure(fig);
        return;
      }
      if (e.target.tagName === "IMG") {
        const wrap = document.createElement("figure");
        wrap.className = "note-image-figure align-center";
        wrap.dataset.imgAlign = "center";
        wrap.dataset.imgWidth = "420";
        wrap.style.width = "420px";
        e.target.replaceWith(wrap);
        wrap.appendChild(e.target);
        e.target.style.width = "100%";
        e.target.style.height = "auto";
        selectNoteImageFigure(wrap);
        scheduleAutosave();
        return;
      }
      clearSelectedImageFigure();
    });
    bodyEl?.addEventListener("paste", async (e) => {
      const items = Array.from(e.clipboardData?.items || []);
      const imgItem = items.find((it) => it.type && it.type.startsWith("image/"));
      if (!imgItem) return;
      const blob = imgItem.getAsFile();
      if (!blob) return;
      e.preventDefault();
      try {
        showToast("Uploading pasted image...");
        const up = await uploadLectureImage(lectureId, blob, `paste_${Date.now()}.png`);
        insertImageFigureAtCaret(bodyEl, up.url, "Pasted study image", "Pasted note figure");
        showToast("Image pasted into study note.");
      } catch (err) {
        showToast(err.message || "Could not paste image.", true);
      }
    });

    container.querySelector(`[data-save-note-html="${noteId}"]`)?.addEventListener("click", async () => {
      clearTimeout(state.autosaveTimers[key]);
      const payload = {
        note_title: titleEl?.value?.trim() || note.note_title,
        content_html: bodyEl ? getCleanEditorHtml(bodyEl) : note.content_html,
      };
      try {
        await api(`/api/notes/${noteId}`, { method: "PATCH", body: JSON.stringify(payload) });
        delete state.unsavedDrafts[key];
        if (el("autosaveStatus")) el("autosaveStatus").textContent = "All changes saved";
        showToast("Study note saved.");
        await openLecture(lectureId);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    container.querySelector(`[data-note-select="${noteId}"]`)?.addEventListener("change", async (e) => {
      const checked = Boolean(e.target.checked);
      await api(`/api/notes/${noteId}`, { method: "PATCH", body: JSON.stringify({ is_selected: checked }) });
      note.is_selected = checked;
      showToast(checked ? "Included in PDF export." : "Excluded from PDF export.");
      renderLivePreview(state.bundle);
    });

    container.querySelectorAll("[data-seek-sec]").forEach((s) =>
      s.addEventListener("click", () => seekAudio(s.dataset.seekSec))
    );

    container.querySelector(`[data-regen-note="${noteId}"]`)?.addEventListener("click", async () => {
      try {
        await api(`/api/notes/${noteId}/regenerate`, { method: "POST", body: JSON.stringify({ force: false }) });
        delete state.unsavedDrafts[key];
        showToast("Note regenerated from supporting transcript.");
        await openLecture(lectureId);
      } catch (err) {
        if (String(err.message || "").toLowerCase().includes("protected")) {
          if (confirm("This note has manual edits. Regenerate and replace its English text? (Previous text is kept in revision history.)")) {
            await api(`/api/notes/${noteId}/regenerate`, { method: "POST", body: JSON.stringify({ force: true }) });
            delete state.unsavedDrafts[key];
            showToast("Note regenerated (previous version recorded in revision history).");
            await openLecture(lectureId);
          }
          return;
        }
        showToast(err.message, true);
      }
    });

    container.querySelector(`[data-dup-note="${noteId}"]`)?.addEventListener("click", async () => {
      await flushPendingNoteSave(noteId);
      try {
        const res = await api(`/api/notes/${noteId}/duplicate`, { method: "POST", body: JSON.stringify({}) });
        state.activeNoteId = Number(res.note?.id || noteId);
        showToast("Note duplicated.");
        await openLecture(lectureId);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    container.querySelector(`[data-split-note="${noteId}"]`)?.addEventListener("click", async () => {
      await flushPendingNoteSave(noteId);
      try {
        await api(`/api/notes/${noteId}/split`, { method: "POST", body: JSON.stringify({}) });
        showToast("Note split into two sections.");
        await openLecture(lectureId);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    container.querySelector(`[data-delete-note="${noteId}"]`)?.addEventListener("click", async () => {
      try {
        await api(`/api/notes/${noteId}`, { method: "DELETE" });
        showToast("Note moved to deleted view.");
        await openLecture(lectureId);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    container.querySelector(`[data-restore-note="${noteId}"]`)?.addEventListener("click", async () => {
      try {
        await api(`/api/notes/${noteId}/restore`, { method: "POST" });
        state.activeNoteId = noteId;
        showToast("Note restored.");
        await openLecture(lectureId);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    const trTextarea = container.querySelector(`[data-note-tr="${noteId}"]`);
    trTextarea?.addEventListener("input", () => {
      const lang = state.activeDocLanguage;
      if (lang && lang !== "en") {
        note.translations = note.translations || {};
        note.translations[lang] = { ...(note.translations[lang] || {}), text: trTextarea.value };
        renderLivePreview(state.bundle);
      }
    });

    container.querySelector(`[data-save-tr="${noteId}"]`)?.addEventListener("click", async (e) => {
      const lang = e.currentTarget.dataset.lang;
      const textVal = trTextarea?.value ?? "";
      await api(`/api/notes/${noteId}`, { method: "PATCH", body: JSON.stringify({ translations: { [lang]: textVal } }) });
      showToast(`Saved ${LANG_META[lang]?.name || lang} translation.`);
      await openLecture(lectureId);
    });

    const runRetranslate = async (lang, force) => {
      try {
        const res = await api(`/api/notes/${noteId}/retranslate`, {
          method: "POST",
          body: JSON.stringify({ targets: [lang], force }),
        });
        if (!force && (res.skipped_user_edited || []).includes(lang)) {
          showToast("Manual translation protected. Use Force Overwrite to replace it.");
        } else {
          showToast(`Updated ${LANG_META[lang]?.name || lang} note.`);
        }
        await openLecture(lectureId);
      } catch (err) {
        showToast(err.message, true);
      }
    };
    container.querySelector(`[data-retranslate="${noteId}"]`)?.addEventListener("click", (e) => runRetranslate(e.currentTarget.dataset.lang, false));
    container.querySelector(`[data-force-retranslate="${noteId}"]`)?.addEventListener("click", (e) => runRetranslate(e.currentTarget.dataset.lang, true));

    container.querySelector(`[data-open-diag-for-note="${noteId}"]`)?.addEventListener("click", () => {
      openDiagramStudioForNote(note, null);
    });

    container.querySelectorAll("[data-edit-attached-diag]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const d = (state.bundle?.diagrams || []).find((x) => Number(x.id) === Number(btn.dataset.editAttachedDiag));
        if (d) openDiagramStudioForNote(note, d);
      });
    });

    container.querySelectorAll("[data-diag-decision]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const diagId = Number(btn.dataset.diagDecision);
        const status = btn.dataset.status;
        try {
          await api(`/api/diagrams/${diagId}`, {
            method: "PATCH",
            body: JSON.stringify({ suggestion_status: status }),
          });
          showToast(status === "accepted" ? "Diagram accepted into note and PDF." : "Diagram suggestion dismissed.");
          await openLecture(lectureId);
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });

    container.querySelectorAll("[data-edit-standalone-diag]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const d = (state.bundle?.diagrams || []).find((x) => Number(x.id) === Number(btn.dataset.editStandaloneDiag));
        if (d) openDiagramStudioForNote(null, d);
      });
    });

    container.querySelectorAll("[data-seek-sec]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sec = Number(btn.dataset.seekSec || 0);
        if (Number.isFinite(sec) && sec >= 0) {
          seekAudio(sec);
        }
      });
    });

    container.querySelectorAll("[data-delete-diag]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const diagId = Number(btn.dataset.deleteDiag);
        try {
          await api(`/api/diagrams/${diagId}`, { method: "DELETE" });
          showToast("Diagram removed.");
          await openLecture(lectureId);
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  function openDiagramStudioForNote(note, diagramObj = null) {
    const modal = el("diagramStudioModal");
    if (!modal || !state.diagramEditor) return;
    if (diagramObj) {
      state.diagramEditor.loadDiagramObject(diagramObj);
      if (el("diagramModalHeading")) el("diagramModalHeading").textContent = `Edit Diagram: ${diagramObj.title || "Visual"}`;
      if (el("diagramBoundNoteBadge")) {
        const targetId = diagramObj.attached_note_id || note?.id;
        el("diagramBoundNoteBadge").textContent = targetId ? `Attached to ${note?.note_title || `Note #${targetId}`}` : "Standalone Visual";
      }
    } else {
      const playerSec = Number(el("lectureAudioPlayer")?.currentTime || 0);
      const defaultSec = playerSec > 0 ? playerSec : Number(note?.start_sec || 0);
      state.diagramEditor.resetBlank(defaultSec);
      if (el("diagramAttachNoteSelect") && note) el("diagramAttachNoteSelect").value = String(note.id);
      if (el("diagramModalHeading")) el("diagramModalHeading").textContent = "Diagram Studio";
      if (el("diagramBoundNoteBadge")) {
        el("diagramBoundNoteBadge").textContent = note ? `Attaching to: ${note.note_title || `Note #${note.id}`}` : "Standalone Visual";
      }
    }
    modal.hidden = false;
  }

  function renderLivePreview(data = state.bundle) {
    const surface = el("livePreviewSurface");
    const frame = el("fullDocumentPreviewFrame");
    if (!data || !surface || !frame) return;

    if (state.previewScope === "full") {
      surface.hidden = true;
      frame.hidden = false;
      refreshFullPreviewFrame();
      return;
    }

    surface.hidden = false;
    frame.hidden = true;

    const lecture = data.lecture;
    const visibleNotes = getVisibleNotes(data);
    const note = visibleNotes.find((n) => Number(n.id) === Number(state.activeNoteId)) || visibleNotes[0];
    if (!note) {
      surface.innerHTML = `<p class="muted small">Select or create a study note to inspect its live document layout.</p>`;
      return;
    }

    const activeIdx = visibleNotes.filter((n) => n.note_status !== "deleted").findIndex((n) => Number(n.id) === Number(note.id));
    const numPrefix = activeIdx >= 0 ? `${activeIdx + 1}. ` : "";
    const lang = state.activeDocLanguage || "en";
    const langMeta = LANG_META[lang] || { name: lang, dir: "ltr" };

    let bodyMarkup = note.content_html || `<p>${esc(note.english_note || "")}</p>`;
    if (lang !== "en") {
      const trText = (note.translations || {})[lang]?.text;
      bodyMarkup = trText
        ? `<div dir="${langMeta.dir}" lang="${lang}" class="${langMeta.dir === "rtl" ? "rtl-text" : ""}"><p>${esc(trText).replace(/\n/g, "<br/>")}</p></div>`
        : `<p class="muted small">Not translated into ${esc(langMeta.name)} yet — showing English layout below:</p>` + bodyMarkup;
    }

    const attached = (data.diagrams || []).filter(
      (d) => Number(d.attached_note_id) === Number(note.id) && d.suggestion_status !== "rejected"
    );
    const standalone = (data.diagrams || []).filter(
      (d) => !d.attached_note_id && d.suggestion_status !== "rejected"
    );
    const renderPreviewDiagCard = (d, extraTag = "") => {
      const tsTag = d.timestamp_label ? ` &middot; @ ${esc(d.timestamp_label)}` : "";
      const sugTag = d.suggestion_status === "suggested" ? " (Suggested)" : extraTag;
      return `
          <div style="border:1px solid #e7e5e4;border-radius:8px;padding:8px;margin-top:10px;background:#fffbeb;">
            <div style="font-size:12px;font-weight:700;color:#92400e;margin-bottom:4px;">Figure: ${esc(d.title)}${sugTag}${tsTag}</div>
            <div>${d.svg_snapshot || ""}</div>
          </div>
        `;
    };
    const diagHtml = attached.map((d) => renderPreviewDiagCard(d)).join("");
    const standaloneDiagHtml = standalone.length
      ? `<div style="margin-top:14px;border-top:1px dashed #d6d3d1;padding-top:10px;"><div class="muted small" style="font-weight:700;">Standalone Saved Diagrams</div>${standalone
          .map((d) => renderPreviewDiagCard(d, " (Standalone)"))
          .join("")}</div>`
      : "";

    surface.innerHTML = `
      <div class="preview-doc-header">
        <div class="preview-doc-kicker">LexiTrace Study Notebook &middot; ${esc(lecture.course_tag || "Course")} &middot; ${esc(langMeta.name)}</div>
        <h3 class="preview-doc-title">${esc(lecture.document_title || lecture.title || "Lecture Notes")}</h3>
        <div class="muted small">${note.is_selected ? "Included in PDF export" : "Excluded from selected-only PDF export"}</div>
      </div>
      <h4 class="preview-note-title">${esc(numPrefix + (note.note_title || "Study Note"))}</h4>
      <div class="study-body script-${esc(lang)}">${bodyMarkup}</div>
      ${diagHtml}
      ${standaloneDiagHtml}
    `;
  }

  function refreshFullPreviewFrame() {
    const frame = el("fullDocumentPreviewFrame");
    if (!frame || !state.currentLectureId) return;
    const lang = state.activeDocLanguage || "en";
    frame.src = `/api/lectures/${state.currentLectureId}/preview?selected_only=1&language=${encodeURIComponent(lang)}&_t=${Date.now()}`;
  }

  function refreshExportModalPreview() {
    const frame = el("docPreviewFrame");
    if (!frame || !state.currentLectureId) return;
    const sel = el("exportSelectedOnly")?.checked ? "1" : "0";
    const lang = el("exportLangSelect")?.value || state.activeDocLanguage || "en";
    frame.src = `/api/lectures/${state.currentLectureId}/preview?selected_only=${sel}&language=${encodeURIComponent(lang)}&_t=${Date.now()}`;
  }

  function renderExportHistory(history) {
    const list = el("exportHistoryList");
    if (!list) return;
    if (!Array.isArray(history) || !history.length) {
      list.innerHTML = `<span class="muted">No exports recorded yet.</span>`;
      return;
    }
    list.innerHTML = history
      .slice()
      .reverse()
      .slice(0, 6)
      .map(
        (item) => `
          <div style="padding:4px 0;border-bottom:1px solid #f5f5f4;">
            <strong>${esc(String(item.format || "").toUpperCase())}</strong> (${esc(item.language || "en")})
            &middot; ${esc((item.exported_at || "").slice(0, 19).replace("T", " "))}
          </div>
        `
      )
      .join("");
  }

  function renderSegments(data) {
    const container = el("segmentsContainer");
    if (!container) return;
    const segments = data.segments || [];
    if (!segments.length) {
      container.innerHTML = `<p class="muted small">Transcript segments are not ready yet.</p>`;
      return;
    }
    container.innerHTML = segments
      .map(
        (seg, idx) => `
          <div class="segment-card">
            <div class="row-actions" style="justify-content:space-between;">
              <strong class="small">Segment #${idx + 1}</strong>
              <span class="timestamp-pill" data-seek-seg="${seg.start_sec}">${fmtSec(seg.start_sec)} – ${fmtSec(seg.end_sec)}</span>
            </div>
            ${seg.needs_audio_check ? `<span class="badge badge-warn">${esc(seg.asr_uncertainty_flag || "Check Audio")}</span>` : ""}
            <textarea rows="3" data-seg-text="${seg.id}">${esc(seg.edited_text || seg.asr_text)}</textarea>
            <div class="row-actions" style="justify-content:space-between;">
              <div class="row-actions">
                <input type="number" step="0.5" min="0" value="${seg.start_sec}" style="width:60px;" data-seg-start="${seg.id}" />
                <input type="number" step="0.5" min="0" value="${seg.end_sec}" style="width:60px;" data-seg-end="${seg.id}" />
              </div>
              <div class="row-actions">
                <button type="button" class="btn btn-xs btn-secondary" data-reset-seg="${seg.id}">Reset</button>
                <button type="button" class="btn btn-xs btn-primary" data-save-seg="${seg.id}">Save</button>
              </div>
            </div>
          </div>
        `
      )
      .join("");

    container.querySelectorAll("[data-seek-seg]").forEach((s) =>
      s.addEventListener("click", () => seekAudio(s.dataset.seekSeg))
    );
    container.querySelectorAll("[data-save-seg]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const id = btn.dataset.saveSeg;
        const edited_text = container.querySelector(`[data-seg-text="${id}"]`)?.value ?? "";
        const start_sec = Number(container.querySelector(`[data-seg-start="${id}"]`)?.value);
        const end_sec = Number(container.querySelector(`[data-seg-end="${id}"]`)?.value);
        try {
          await api(`/api/segments/${id}`, { method: "PATCH", body: JSON.stringify({ edited_text, start_sec, end_sec }) });
          showToast("Transcript updated. Affected notes marked for review.");
          await openLecture(state.currentLectureId);
        } catch (err) {
          showToast(err.message, true);
        }
      })
    );
    container.querySelectorAll("[data-reset-seg]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        await api(`/api/segments/${btn.dataset.resetSeg}/reset`, { method: "POST" });
        showToast("Transcript segment reset.");
        await openLecture(state.currentLectureId);
      })
    );
  }

  function applyRichToolbarAction(action) {
    const editor = state.focusedEditorEl || document.querySelector("[data-rich-note]");
    if (!editor) return showToast("Open or click inside a note first.", true);
    editor.focus();
    action(editor);
    editor.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function bindGlobalEvents() {
    el("openNewLectureBtn")?.addEventListener("click", showNewLectureScreen);
    el("refreshLecturesBtn")?.addEventListener("click", () => refreshLectures());
    el("lectureSearchInput")?.addEventListener("input", (e) => {
      state.searchQuery = e.target.value || "";
      renderLectureList();
    });
    el("courseFilterSelect")?.addEventListener("change", (e) => {
      state.courseFilter = e.target.value || "";
      renderLectureList();
    });

    document.querySelectorAll(".intake-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll(".intake-tab").forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");
        const mode = tab.dataset.intake;
        if (el("uploadSourcePane")) el("uploadSourcePane").hidden = mode !== "upload";
        if (el("urlSourcePane")) el("urlSourcePane").hidden = mode !== "url";
      });
    });

    const dz = el("uploadDropzone");
    const fileInp = el("uploadFile");
    if (dz && fileInp) {
      dz.addEventListener("dragover", (e) => {
        e.preventDefault();
        dz.classList.add("dragover");
      });
      dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
      dz.addEventListener("drop", (e) => {
        e.preventDefault();
        dz.classList.remove("dragover");
        if (e.dataTransfer?.files?.length) {
          fileInp.files = e.dataTransfer.files;
          if (el("selectedFileLabel")) el("selectedFileLabel").textContent = `Selected: ${fileInp.files[0].name}`;
        }
      });
      fileInp.addEventListener("change", () => {
        if (fileInp.files?.length && el("selectedFileLabel")) {
          el("selectedFileLabel").textContent = `Selected: ${fileInp.files[0].name}`;
        }
      });
    }

    el("continueUploadBtn")?.addEventListener("click", () => {
      if (!fileInp?.files?.length) return showToast("Choose an audio or video file first.", true);
      const file = fileInp.files[0];
      const title = el("uploadTitle")?.value.trim() || file.name;
      const course = el("uploadCourse")?.value.trim() || "General";
      state.pendingIntake = { mode: "upload", file, title, course };
      if (el("selectedSourceSummary")) {
        el("selectedSourceSummary").textContent = `File: ${file.name} · Title: ${title} · Course: ${course}`;
      }
      if (el("intakeSourceStep")) el("intakeSourceStep").hidden = true;
      if (el("intakeConfigStep")) el("intakeConfigStep").hidden = false;
    });

    el("inspectUrlBtn")?.addEventListener("click", async () => {
      const url = el("urlInput")?.value.trim();
      if (!url) return showToast("Enter a lecture URL first.", true);
      try {
        const res = await api("/api/lectures/inspect-url", { method: "POST", body: JSON.stringify({ url }) });
        const box = el("urlInspectResult");
        if (box) {
          box.hidden = false;
          box.textContent = `${res.platform || "Link"}: ${res.accessibility_note || ""}`;
        }
      } catch (err) {
        showToast(err.message, true);
      }
    });

    el("continueUrlBtn")?.addEventListener("click", () => {
      const url = el("urlInput")?.value.trim();
      if (!url) return showToast("Enter a lecture URL first.", true);
      const rawTitle = el("urlTitle")?.value.trim() || "";
      const course = el("urlCourse")?.value.trim() || "General";
      state.pendingIntake = { mode: "url", url, title: rawTitle, course };
      if (el("selectedSourceSummary")) {
        const displayTitle = rawTitle || "Auto-detected from link";
        el("selectedSourceSummary").textContent = `URL: ${url} · Title: ${displayTitle} · Course: ${course}`;
      }
      if (el("intakeSourceStep")) el("intakeSourceStep").hidden = true;
      if (el("intakeConfigStep")) el("intakeConfigStep").hidden = false;
    });

    el("backToSourceBtn")?.addEventListener("click", () => {
      if (el("intakeConfigStep")) el("intakeConfigStep").hidden = true;
      if (el("intakeSourceStep")) el("intakeSourceStep").hidden = false;
    });

    el("noteCountChips")?.addEventListener("click", (e) => {
      const chip = e.target.closest(".count-chip");
      if (!chip) return;
      document.querySelectorAll("#noteCountChips .count-chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      state.targetNoteCountMode = chip.dataset.count || "auto";
      if (el("customNoteCountInput")) {
        el("customNoteCountInput").hidden = state.targetNoteCountMode !== "custom";
        if (state.targetNoteCountMode === "custom") el("customNoteCountInput").focus();
      }
    });

    el("confirmStartProcessingBtn")?.addEventListener("click", async () => {
      const pending = state.pendingIntake;
      if (!pending) return showToast("Choose a lecture source first.", true);
      const targetNoteCount = getSelectedTargetNoteCount();
      const primaryLang = el("intakePrimaryLang")?.value || "en";
      const templateKey = el("intakeTemplateSelect")?.value || "auto";
      const suggestDiagrams = Boolean(el("optSuggestDiagrams")?.checked);

      try {
        let res;
        if (pending.mode === "upload") {
          const storeBackend = state.system?.cloud_run?.storage_backend || state.system?.storage?.backend || "local";
          const isCloudStore = storeBackend === "gcs" || storeBackend === "s3";
          const needsSignedPut = isCloudStore || (pending.file?.size || 0) > 25 * 1024 * 1024;
          let usedSignedUpload = false;
          if (needsSignedPut) {
            const signInfo = await api("/api/lectures/upload-url", {
              method: "POST",
              body: JSON.stringify({
                filename: pending.file.name,
                content_type: pending.file.type || "application/octet-stream",
              }),
            });
            if ((signInfo.upload_mode === "gcs_signed_put" || signInfo.upload_mode === "s3_signed_put") && signInfo.signed_url) {
              const putResp = await fetch(signInfo.signed_url, {
                method: "PUT",
                headers: { "Content-Type": signInfo.content_type || "application/octet-stream" },
                body: pending.file,
              });
              if (!putResp.ok) {
                throw new Error(`Direct Cloud Storage upload failed (${putResp.status}).`);
              }
              res = await api("/api/lectures/upload-complete", {
                method: "POST",
                body: JSON.stringify({
                  object_key: signInfo.object_key,
                  filename: pending.file.name,
                  title: pending.title,
                  course_tag: pending.course,
                  file_size_bytes: pending.file.size || 0,
                  primary_language: primaryLang,
                  selected_languages: primaryLang === "en" ? ["en"] : ["en", primaryLang],
                  note_template: templateKey,
                  target_note_count: targetNoteCount,
                  processing_options: { suggest_diagrams: suggestDiagrams, target_note_count: targetNoteCount },
                }),
              });
              usedSignedUpload = true;
            }
          }
          if (!usedSignedUpload) {
            const fd = new FormData();
            fd.append("file", pending.file);
            fd.append("title", pending.title);
            fd.append("course_tag", pending.course);
            fd.append("primary_language", primaryLang);
            fd.append("selected_languages", primaryLang === "en" ? "en" : `en,${primaryLang}`);
            fd.append("note_template", templateKey);
            fd.append("target_note_count", String(targetNoteCount));
            fd.append("processing_options", JSON.stringify({ suggest_diagrams: suggestDiagrams, target_note_count: targetNoteCount }));
            res = await api("/api/lectures/upload", { method: "POST", body: fd });
          }
        } else {
          res = await api("/api/lectures/url", {
            method: "POST",
            body: JSON.stringify({
              url: pending.url,
              title: pending.title,
              course_tag: pending.course,
              primary_language: primaryLang,
              selected_languages: primaryLang === "en" ? ["en"] : ["en", primaryLang],
              note_template: templateKey,
              target_note_count: targetNoteCount,
              processing_options: { suggest_diagrams: suggestDiagrams, target_note_count: targetNoteCount },
            }),
          });
        }
        resetIntakeWizard();
        showToast(
          targetNoteCount === "auto"
            ? "Processing lecture into optimal topic-structured study notes..."
            : `Processing lecture into ${targetNoteCount} structured study notes...`
        );
        await refreshLectures(res.lecture_id);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    el("loadSampleBtn")?.addEventListener("click", async () => {
      const targetNoteCount = getSelectedTargetNoteCount();
      const primaryLang = el("intakePrimaryLang")?.value || "en";
      const templateKey = el("intakeTemplateSelect")?.value || "algorithm_notes";
      try {
        const res = await api("/api/lectures/sample", {
          method: "POST",
          body: JSON.stringify({
            primary_language: primaryLang,
            selected_languages: primaryLang === "en" ? ["en"] : ["en", primaryLang],
            note_template: templateKey,
            target_note_count: targetNoteCount,
          }),
        });
        showToast(
          targetNoteCount === "auto"
            ? "Loaded sample lecture (optimal topic notes)."
            : `Loaded sample lecture (${targetNoteCount} study notes).`
        );
        await refreshLectures(res.lecture_id);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    el("activeDocLanguage")?.addEventListener("change", (e) => {
      state.activeDocLanguage = e.target.value || "en";
      if (state.bundle) {
        renderWorkspace(state.bundle);
      }
    });

    el("translateDocBtn")?.addEventListener("click", async () => {
      if (!state.currentLectureId) return;
      const target = el("activeDocLanguage")?.value || "en";
      if (target === "en") return showToast("Select a target language (Hindi, Urdu, Kannada, Tamil, or Malayalam) first.");
      try {
        const res = await api(`/api/lectures/${state.currentLectureId}/translate`, {
          method: "POST",
          body: JSON.stringify({ target_language: target, force: false }),
        });
        state.activeDocLanguage = target;
        showToast(`Translated ${res.translated_count ?? 0} note(s) into ${LANG_META[target]?.name || target}.`);
        await openLecture(state.currentLectureId);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    el("addCustomNoteBtn")?.addEventListener("click", async () => {
      if (!state.currentLectureId) return;
      try {
        const nextNum = getVisibleNotes().filter((n) => n.note_status !== "deleted").length + 1;
        const res = await api(`/api/lectures/${state.currentLectureId}/notes`, {
          method: "POST",
          body: JSON.stringify({
            note_title: `Note ${nextNum}: Study Topic`,
            content_html: "<p>Write concise definitions, formulas, tables, or worked examples here.</p>",
          }),
        });
        state.activeNoteId = Number(res.note?.id || state.activeNoteId);
        showToast(`Added Note ${nextNum}.`);
        await openLecture(state.currentLectureId);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    el("showDeletedToggle")?.addEventListener("change", async (e) => {
      state.showDeleted = Boolean(e.target.checked);
      if (state.currentLectureId) await openLecture(state.currentLectureId);
    });

    el("togglePreviewPaneBtn")?.addEventListener("click", () => {
      state.previewHidden = !state.previewHidden;
      updatePreviewLayoutClasses();
    });
    el("collapsePreviewBtn")?.addEventListener("click", () => {
      state.previewHidden = true;
      updatePreviewLayoutClasses();
    });
    el("expandPreviewBtn")?.addEventListener("click", () => {
      state.previewHidden = false;
      state.previewExpanded = !state.previewExpanded;
      updatePreviewLayoutClasses();
    });
    el("livePreviewScope")?.addEventListener("change", (e) => {
      state.previewScope = e.target.value || "note";
      renderLivePreview(state.bundle);
    });

    el("toggleTranscriptBtn")?.addEventListener("click", () => {
      const d = el("transcriptDrawer");
      if (d) d.hidden = !d.hidden;
    });
    el("closeTranscriptDrawerBtn")?.addEventListener("click", () => {
      if (el("transcriptDrawer")) el("transcriptDrawer").hidden = true;
    });

    const regenHandler = async () => {
      if (!state.currentLectureId) return;
      const res = await api(`/api/lectures/${state.currentLectureId}/regenerate-notes`, { method: "POST" });
      showToast(`Updated ${res.regenerated_count ?? 0} unedited note(s); manual edits preserved.`);
      await openLecture(state.currentLectureId);
    };
    el("regenerateNotesBtn")?.addEventListener("click", regenHandler);
    el("regenerateNotesFromBannerBtn")?.addEventListener("click", regenHandler);

    document.querySelectorAll("#richToolbar [data-cmd]").forEach((btn) =>
      btn.addEventListener("click", () => applyRichToolbarAction(() => document.execCommand(btn.dataset.cmd, false)))
    );
    document.querySelectorAll("#richToolbar [data-block]").forEach((btn) =>
      btn.addEventListener("click", () => applyRichToolbarAction(() => document.execCommand("formatBlock", false, btn.dataset.block)))
    );
    el("toolHighlightBtn")?.addEventListener("click", () =>
      applyRichToolbarAction(() => {
        const sel = window.getSelection();
        if (!sel || !sel.rangeCount || sel.isCollapsed) return showToast("Select words in the note to highlight.");
        const mark = document.createElement("mark");
        mark.textContent = sel.toString();
        const range = sel.getRangeAt(0);
        range.deleteContents();
        range.insertNode(mark);
      })
    );
    el("toolInsertTableBtn")?.addEventListener("click", () =>
      applyRichToolbarAction(() =>
        document.execCommand(
          "insertHTML",
          false,
          '<table class="study-table"><thead><tr><th>Concept</th><th>Expression / Rule</th><th>Notes</th></tr></thead><tbody><tr><td>Case 1</td><td>—</td><td>Edit cell</td></tr><tr><td>Case 2</td><td>—</td><td>Edit cell</td></tr></tbody></table><p></p>'
        )
      )
    );
    el("toolAddRowBtn")?.addEventListener("click", () =>
      applyRichToolbarAction(() => {
        const node = window.getSelection()?.anchorNode;
        const tbl = (node?.nodeType === 1 ? node : node?.parentElement)?.closest("table");
        if (!tbl) return showToast("Place cursor inside a table first.", true);
        const body = tbl.tBodies[0] || tbl;
        const cols = tbl.rows[0]?.cells.length || 2;
        const tr = body.insertRow(-1);
        for (let i = 0; i < cols; i++) {
          const td = tr.insertCell(-1);
          td.textContent = "—";
        }
      })
    );
    el("toolAddColBtn")?.addEventListener("click", () =>
      applyRichToolbarAction(() => {
        const node = window.getSelection()?.anchorNode;
        const tbl = (node?.nodeType === 1 ? node : node?.parentElement)?.closest("table");
        if (!tbl) return showToast("Place cursor inside a table first.", true);
        Array.from(tbl.rows).forEach((row, rIdx) => {
          const cell = document.createElement(rIdx === 0 ? "th" : "td");
          cell.textContent = rIdx === 0 ? "Column" : "—";
          row.appendChild(cell);
        });
      })
    );
    el("toolInsertFormulaBtn")?.addEventListener("click", () =>
      applyRichToolbarAction(() =>
        document.execCommand("insertHTML", false, '<div class="formula-block"><strong>Formula:</strong> <code>f(x) = ...</code></div><p></p>')
      )
    );
    el("toolInsertImageBtn")?.addEventListener("click", () => {
      if (!state.currentLectureId) return showToast("Open a lecture note first.", true);
      el("noteImageUploadInput")?.click();
    });
    el("noteImageUploadInput")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      e.target.value = "";
      if (!file || !state.currentLectureId) return;
      const editor = state.focusedEditorEl || document.querySelector("[data-rich-note]");
      if (!editor) return showToast("Click inside a study note first.", true);
      try {
        showToast("Uploading image...");
        const up = await uploadLectureImage(state.currentLectureId, file, file.name);
        insertImageFigureAtCaret(editor, up.url, file.name, file.name.replace(/\.[^.]+$/, ""));
        showToast("Image inserted into study note.");
      } catch (err) {
        showToast(err.message || "Image upload failed.", true);
      }
    });
    const notifySelectedImgChanged = () => {
      const editor = state.selectedImageFigure?.closest("[data-rich-note]") || state.focusedEditorEl || document.querySelector("[data-rich-note]");
      if (editor) editor.dispatchEvent(new Event("input", { bubbles: true }));
    };
    el("imgWidthSlider")?.addEventListener("input", (e) => {
      const fig = state.selectedImageFigure;
      if (!fig) return;
      const px = Math.max(140, Math.min(760, Number(e.target.value || 420)));
      fig.style.width = `${px}px`;
      fig.dataset.imgWidth = String(px);
      if (el("imgWidthReadout")) el("imgWidthReadout").textContent = `${px}px`;
      notifySelectedImgChanged();
    });
    document.querySelectorAll("[data-img-size-pct]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const fig = state.selectedImageFigure;
        if (!fig) return;
        const pct = btn.dataset.imgSizePct || "60%";
        fig.style.width = pct;
        if (el("imgWidthReadout")) el("imgWidthReadout").textContent = pct;
        notifySelectedImgChanged();
      })
    );
    document.querySelectorAll("[data-img-align]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const fig = state.selectedImageFigure;
        if (!fig) return;
        const align = btn.dataset.imgAlign || "center";
        fig.classList.remove("align-left", "align-center", "align-right");
        fig.classList.add(`align-${align}`);
        fig.dataset.imgAlign = align;
        notifySelectedImgChanged();
      })
    );
    el("imgMoveUpBtn")?.addEventListener("click", () => {
      const fig = state.selectedImageFigure;
      const prev = fig?.previousElementSibling;
      if (!fig || !prev) return showToast("Image is already at the top of this note.");
      prev.before(fig);
      fig.scrollIntoView({ block: "nearest" });
      notifySelectedImgChanged();
    });
    el("imgMoveDownBtn")?.addEventListener("click", () => {
      const fig = state.selectedImageFigure;
      const next = fig?.nextElementSibling;
      if (!fig || !next) return showToast("Image is already at the bottom of this note.");
      next.after(fig);
      fig.scrollIntoView({ block: "nearest" });
      notifySelectedImgChanged();
    });
    el("imgReplaceBtn")?.addEventListener("click", () => {
      if (!state.selectedImageFigure || !state.currentLectureId) return;
      el("noteImageReplaceInput")?.click();
    });
    el("noteImageReplaceInput")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      e.target.value = "";
      const fig = state.selectedImageFigure;
      if (!file || !fig || !state.currentLectureId) return;
      try {
        const up = await uploadLectureImage(state.currentLectureId, file, file.name);
        const img = fig.querySelector("img");
        if (img) {
          img.src = up.url;
          img.alt = file.name;
        }
        notifySelectedImgChanged();
        showToast("Image replaced.");
      } catch (err) {
        showToast(err.message || "Could not replace image.", true);
      }
    });
    el("imgDeleteBtn")?.addEventListener("click", () => {
      const fig = state.selectedImageFigure;
      if (!fig) return;
      const editor = fig.closest("[data-rich-note]");
      fig.remove();
      clearSelectedImageFigure();
      if (editor) editor.dispatchEvent(new Event("input", { bubbles: true }));
      showToast("Image removed.");
    });
    el("imgDeselectBtn")?.addEventListener("click", clearSelectedImageFigure);
    el("toolInsertCalloutBtn")?.addEventListener("click", () => {
      const kind = el("toolbarCalloutType")?.value || "Quick Tip";
      const cls = ["Warning", "Important", "Common Mistake"].includes(kind)
        ? "callout-warn"
        : ["Exam Tip", "Solved Answer", "Final Answer", "Remember"].includes(kind)
        ? "callout-answer"
        : "callout-tip";
      applyRichToolbarAction(() =>
        document.execCommand("insertHTML", false, `<div class="callout-inline ${cls}"><strong>${esc(kind)}:</strong> Enter takeaway here.</div><p></p>`)
      );
    });

    el("closeDiagramModalBtn")?.addEventListener("click", () => {
      if (el("diagramStudioModal")) el("diagramStudioModal").hidden = true;
    });
    el("diagramAttachNoteSelect")?.addEventListener("change", () => {
      const nid = Number(el("diagramAttachNoteSelect")?.value || 0);
      const note = (state.bundle?.notes || []).find((n) => Number(n.id) === nid);
      if (el("diagramBoundNoteBadge")) {
        el("diagramBoundNoteBadge").textContent = note ? `Attached to: ${note.note_title}` : "Standalone Visual";
      }
    });

    el("openExportModalBtn")?.addEventListener("click", async () => {
      if (!state.currentLectureId) return;
      await flushPendingNoteSave(state.activeNoteId);
      if (el("docTitleInput") && state.bundle?.lecture) {
        el("docTitleInput").value = state.bundle.lecture.document_title || state.bundle.lecture.title || "";
      }
      if (el("exportLangSelect")) el("exportLangSelect").value = state.activeDocLanguage || "en";
      renderExportHistory(state.bundle?.lecture?.export_history || []);
      if (el("exportModal")) el("exportModal").hidden = false;
      refreshExportModalPreview();
    });
    el("closeExportModalBtn")?.addEventListener("click", () => {
      if (el("exportModal")) el("exportModal").hidden = true;
    });
    el("exportSelectedOnly")?.addEventListener("change", refreshExportModalPreview);
    el("exportLangSelect")?.addEventListener("change", refreshExportModalPreview);
    el("saveDocMetaBtn")?.addEventListener("click", async () => {
      if (!state.currentLectureId) return;
      const newTitle = el("docTitleInput")?.value.trim();
      await api(`/api/lectures/${state.currentLectureId}`, {
        method: "PATCH",
        body: JSON.stringify({ document_title: newTitle }),
      });
      showToast("Document title saved.");
      await openLecture(state.currentLectureId);
      refreshExportModalPreview();
    });

    document.querySelectorAll("[data-export]").forEach((btn) =>
      btn.addEventListener("click", () => {
        if (!state.currentLectureId) return showToast("Open a lecture first.", true);
        const fmt = btn.dataset.export;
        const sel = el("exportSelectedOnly")?.checked ? "1" : "0";
        const lang = el("exportLangSelect")?.value || state.activeDocLanguage || "en";
        window.location.href = `/api/lectures/${state.currentLectureId}/export?format=${encodeURIComponent(fmt)}&selected_only=${sel}&language=${encodeURIComponent(lang)}`;
        setTimeout(() => {
          if (state.currentLectureId) openLecture(state.currentLectureId);
        }, 1200);
      })
    );

    el("retryJobBtn")?.addEventListener("click", async () => {
      if (!state.currentLectureId) return;
      await api(`/api/lectures/${state.currentLectureId}/retry`, { method: "POST" });
      showToast("Retrying lecture processing.");
      await openLecture(state.currentLectureId);
    });
    el("deleteLectureBtn")?.addEventListener("click", async () => {
      if (!state.currentLectureId || !confirm("Delete this lecture and all its study notes?")) return;
      await api(`/api/lectures/${state.currentLectureId}`, { method: "DELETE" });
      showToast("Lecture deleted.");
      await refreshLectures();
    });

    el("openSettingsModalBtn")?.addEventListener("click", async () => {
      if (el("settingsModal")) el("settingsModal").hidden = false;
      await loadAiProviderStatus();
      await loadWorkerConfig();
    });
    el("closeSettingsModalBtn")?.addEventListener("click", () => {
      if (el("settingsModal")) el("settingsModal").hidden = true;
    });
    el("openAuthModalBtn")?.addEventListener("click", () => openAuthModal("login"));
    el("closeAuthModalBtn")?.addEventListener("click", () => {
      if (el("authModal")) el("authModal").hidden = true;
    });
    el("authTabLogin")?.addEventListener("click", () => openAuthModal("login"));
    el("authTabRegister")?.addEventListener("click", () => openAuthModal("register"));
    el("logoutBtn")?.addEventListener("click", async () => {
      try {
        await api("/api/auth/logout", { method: "POST" });
        state.currentUser = null;
        state.lectures = [];
        state.bundle = null;
        updateAuthUi();
        showNewLectureScreen();
        renderLectureList();
        await loadSystemInfo();
        await loadAiProviderStatus();
        showToast("Signed out.");
        if (state.authRequired) openAuthModal("login");
      } catch (err) {
        showToast(err.message, true);
      }
    });
    el("authForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = el("authErrorBox");
      if (errBox) errBox.hidden = true;
      const email = el("authEmailInput")?.value.trim() || "";
      const password = el("authPasswordInput")?.value || "";
      const displayName = el("authDisplayNameInput")?.value.trim() || "";
      const endpoint = state.authMode === "register" ? "/api/auth/register" : "/api/auth/login";
      try {
        const res = await api(endpoint, {
          method: "POST",
          body: JSON.stringify(
            state.authMode === "register"
              ? { email, password, display_name: displayName }
              : { email, password }
          ),
        });
        state.currentUser = res.user || null;
        if (el("authPasswordInput")) el("authPasswordInput").value = "";
        if (el("authModal")) el("authModal").hidden = true;
        updateAuthUi();
        await loadSystemInfo();
        await loadWorkerConfig();
        await loadAiProviderStatus();
        await refreshLectures();
        showToast(state.authMode === "register" ? "Account created and signed in." : "Signed in.");
      } catch (err) {
        if (errBox) {
          errBox.hidden = false;
          errBox.textContent = err.message;
        }
      }
    });
    el("saveByokBtn")?.addEventListener("click", async () => {
      const box = el("byokTestResult");
      if (box) box.hidden = true;
      const model = el("byokModelInput")?.value.trim() || "gemini-2.5-flash";
      const apiKey = el("byokApiKeyInput")?.value.trim() || "";
      try {
        const payload = { provider: "gemini", model };
        if (apiKey) payload.api_key = apiKey;
        const res = await api("/api/settings/ai-provider", {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        if (el("byokApiKeyInput")) el("byokApiKeyInput").value = "";
        renderAiProviderStatus(res);
        await loadSystemInfo();
        showToast("Your Gemini API key has been encrypted and saved.");
      } catch (err) {
        if (box) {
          box.hidden = false;
          box.textContent = err.message;
        }
        showToast(err.message, true);
      }
    });
    el("testByokBtn")?.addEventListener("click", async () => {
      const box = el("byokTestResult");
      const model = el("byokModelInput")?.value.trim() || "gemini-2.5-flash";
      const apiKey = el("byokApiKeyInput")?.value.trim() || "";
      try {
        const res = await api("/api/settings/ai-provider/test", {
          method: "POST",
          body: JSON.stringify({
            provider: "gemini",
            model,
            api_key: apiKey || undefined,
          }),
        });
        if (box) {
          box.hidden = false;
          box.textContent = `Connected to ${res.provider} (${res.model}) in ${res.latency_ms} ms.`;
        }
        showToast(`Gemini key verified (${res.model}).`);
      } catch (err) {
        if (box) {
          box.hidden = false;
          box.textContent = err.message;
        }
        showToast(err.message, true);
      }
    });
    el("removeByokBtn")?.addEventListener("click", async () => {
      const box = el("byokTestResult");
      if (box) box.hidden = true;
      try {
        const res = await api("/api/settings/ai-provider?provider=gemini", { method: "DELETE" });
        if (el("byokApiKeyInput")) el("byokApiKeyInput").value = "";
        renderAiProviderStatus(res);
        await loadSystemInfo();
        showToast("Your saved Gemini API key was removed.");
      } catch (err) {
        showToast(err.message, true);
      }
    });
    el("workerConfigForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const payload = {
        backend_mode: el("workerBackendMode")?.value || "sample_stub",
        worker_url: el("workerUrlInput")?.value.trim() || "",
        llm_provider: el("llmProviderSelect")?.value || "none",
        llm_model: el("llmModelInput")?.value.trim() || "",
        llm_include_optional_supplements: Boolean(el("llmIncludeSupplements")?.checked),
      };
      const tok = el("workerTokenInput")?.value.trim();
      if (tok) payload.worker_token = tok;
      const llmKey = el("llmApiKeyInput")?.value.trim();
      if (llmKey) payload.llm_api_key = llmKey;
      try {
        await api("/api/worker/config", { method: "POST", body: JSON.stringify(payload) });
        if (el("workerTokenInput")) el("workerTokenInput").value = "";
        if (el("llmApiKeyInput")) el("llmApiKeyInput").value = "";
        showToast("Settings saved.");
        await loadSystemInfo();
        await loadWorkerConfig();
      } catch (err) {
        showToast(err.message, true);
      }
    });
    el("testWorkerBtn")?.addEventListener("click", async () => {
      const box = el("workerHealthBox");
      const mode = el("workerBackendMode")?.value || "auto";
      const isRemoteMode = mode === "remote_worker" || mode === "colab_remote";
      const llmProv = el("llmProviderSelect")?.value || "none";
      const llmModel = el("llmModelInput")?.value.trim() || "";
      const llmKey = el("llmApiKeyInput")?.value.trim() || "";

      if (!isRemoteMode && llmProv === "none") {
        const msg = "Select an external LLM provider or a remote processing mode to test connection.";
        if (box) {
          box.hidden = false;
          box.textContent = msg;
        }
        return showToast(msg, true);
      }

      const results = {};
      try {
        if (llmProv !== "none") {
          const llmRes = await api("/api/llm/health", {
            method: "POST",
            body: JSON.stringify({
              llm_provider: llmProv,
              llm_model: llmModel || undefined,
              llm_api_key: llmKey || undefined,
            }),
          });
          results.llm = llmRes;
        }
        if (isRemoteMode) {
          const workerRes = await api("/api/worker/health", {
            method: "POST",
            body: JSON.stringify({
              worker_url: el("workerUrlInput")?.value.trim() || undefined,
              worker_token: el("workerTokenInput")?.value.trim() || undefined,
            }),
          });
          results.remote_worker = workerRes;
        }
        if (box) {
          box.hidden = false;
          box.textContent = JSON.stringify(llmProv !== "none" && !isRemoteMode ? results.llm : results, null, 2);
        }
        if (results.llm && results.remote_worker) {
          showToast(`LLM (${results.llm.model}) and remote worker connected.`);
        } else if (results.llm) {
          showToast(`${results.llm.provider.toUpperCase()} (${results.llm.model}) connected.`);
        } else {
          showToast("Remote worker connection healthy.");
        }
      } catch (err) {
        if (box) {
          box.hidden = false;
          box.textContent = err.message;
        }
        showToast(err.message, true);
      }
    });
  }

  function openAuthModal(mode = "login") {
    state.authMode = mode === "register" ? "register" : "login";
    if (el("authModalTitle")) el("authModalTitle").textContent = state.authMode === "register" ? "Create LexiTrace Account" : "Sign In to LexiTrace";
    if (el("authSubmitBtn")) el("authSubmitBtn").textContent = state.authMode === "register" ? "Create Account" : "Sign In";
    if (el("authDisplayNameWrap")) el("authDisplayNameWrap").hidden = state.authMode !== "register";
    if (el("authTabLogin")) el("authTabLogin").classList.toggle("active", state.authMode === "login");
    if (el("authTabRegister")) el("authTabRegister").classList.toggle("active", state.authMode === "register");
    if (el("authErrorBox")) el("authErrorBox").hidden = true;
    if (el("authModal")) el("authModal").hidden = false;
  }

  function updateAuthUi() {
    const user = state.currentUser;
    if (el("authUserPill")) {
      el("authUserPill").hidden = !user;
      if (user) el("authUserPill").textContent = user.display_name || user.email;
    }
    if (el("openAuthModalBtn")) el("openAuthModalBtn").hidden = Boolean(user);
    if (el("logoutBtn")) el("logoutBtn").hidden = !user;
    if (el("workerConfigDivider")) el("workerConfigDivider").hidden = Boolean(state.authRequired);
    if (el("workerConfigForm")) el("workerConfigForm").hidden = Boolean(state.authRequired);
  }

  async function loadAuthStatus() {
    try {
      const res = await api("/api/auth/me");
      state.authRequired = Boolean(res.auth_required);
      state.currentUser = res.user || null;
      updateAuthUi();
    } catch {
      updateAuthUi();
    }
  }

  function renderAiProviderStatus(status) {
    state.aiProviderStatus = status || null;
    const badge = el("byokStatusBadge");
    const summary = el("byokStatusSummary");
    const modelInput = el("byokModelInput");
    const removeBtn = el("removeByokBtn");
    const keyInput = el("byokApiKeyInput");
    const configured = Boolean(status?.configured);
    if (modelInput && status?.model) modelInput.value = status.model;
    if (badge) {
      badge.textContent = configured ? "Configured" : "Not Configured";
      badge.className = "badge " + (configured ? "badge-success" : "badge-warn");
    }
    if (removeBtn) removeBtn.disabled = !configured;
    if (keyInput) {
      keyInput.placeholder = configured
        ? "Personal key encrypted at rest (enter a new key to replace)"
        : "Enter your personal Gemini API key (AIza...)";
    }
    if (summary) {
      if (!state.currentUser && state.authRequired) {
        summary.textContent = "Sign in to save, test, update, or remove your personal encrypted Gemini API key.";
      } else if (configured) {
        summary.textContent = `Personal Gemini credential is encrypted at rest on the server (${status.model || "gemini-2.5-flash"}).`;
      } else if (status && status.encryption_ready === false) {
        summary.textContent = "Server credential encryption key (LEXITRACE_CREDENTIALS_ENCRYPTION_KEY) is not configured yet.";
      } else {
        summary.textContent = "No Gemini API key configured for your account yet. Add your own key below.";
      }
    }
  }

  async function loadAiProviderStatus() {
    try {
      const st = await api("/api/settings/ai-provider?provider=gemini");
      renderAiProviderStatus(st);
    } catch {
      renderAiProviderStatus({ provider: "gemini", model: "gemini-2.5-flash", configured: false });
    }
  }

  async function init() {
    state.diagramEditor = new window.LexiTraceDiagramEditor({
      api,
      toast: showToast,
      getAudioTimeSec: () => Number(el("lectureAudioPlayer")?.currentTime || 0),
      onSeekTimestamp: (sec) => {
        if (el("diagramStudioModal")) el("diagramStudioModal").hidden = true;
        seekAudio(sec);
      },
      onSaved: async () => {
        if (el("diagramStudioModal")) el("diagramStudioModal").hidden = true;
        if (state.currentLectureId) await openLecture(state.currentLectureId);
      },
      onDeleted: async () => {
        if (el("diagramStudioModal")) el("diagramStudioModal").hidden = true;
        if (state.currentLectureId) await openLecture(state.currentLectureId);
      },
    });
    bindGlobalEvents();
    await loadAuthStatus();
    await loadSystemInfo();
    await loadWorkerConfig();
    await loadAiProviderStatus();
    if (!state.authRequired || state.currentUser) {
      const urlLecId = Number(new URLSearchParams(window.location.search).get("lecture") || 0);
      await refreshLectures(urlLecId > 0 ? urlLecId : null);
    } else {
      openAuthModal("login");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
