const state = {
  system: null,
  lectures: [],
  currentLectureId: null,
  currentData: null,
  pollTimer: null,
};

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => { el.hidden = true; }, 3400);
}

async function api(url, options = {}) {
  const res = await fetch(url, options);
  const contentType = res.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res;
  }
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

async function loadSystem() {
  state.system = await api("/api/system");
  const banner = document.getElementById("systemBanner");
  if (state.system.backend_mode === "colab_remote") {
    banner.textContent = state.system.worker_configured
      ? "COLAB_REMOTE — Connected Config Ready (Faster-Whisper + Qwen2.5-1.5B + NLLB-200 on T4)"
      : "COLAB_REMOTE — Worker URL / Token Missing (Configure before submitting)";
  } else {
    banner.textContent = "SAMPLE_STUB — Offline UI/Pipeline Demo (Real CUDA models inactive on local CPU)";
  }
  const modeSel = document.getElementById("workerBackendMode");
  const urlIn = document.getElementById("workerUrlInput");
  if (modeSel) modeSel.value = state.system.backend_mode;
  if (urlIn && state.system.worker_url) urlIn.value = state.system.worker_url;
  renderArchitecturePanel();
}

function renderArchitecturePanel() {
  const panel = document.getElementById("architecturePanel");
  if (!state.system) return;
  const s = state.system;
  const stackRows = Object.entries(s.target_frozen_stack)
    .map(([k, v]) => `<li><strong>${escapeHtml(k)}:</strong> ${escapeHtml(v)}</li>`)
    .join("");
  const adapterRows = (s.source_adapters || [])
    .map(a => `<li><code>${escapeHtml(a.id)}</code> (<strong>${escapeHtml(a.platform)}</strong>): ${escapeHtml(a.notes)}</li>`)
    .join("");
  const stageRows = (s.pipeline_stages || [])
    .map(st => `<li>Stage ${st.stage_num}: <code>${escapeHtml(st.key)}</code> &mdash; ${escapeHtml(st.label)}</li>`)
    .join("");
  panel.innerHTML = `
    <h2>10-Stage Architecture, Replaceable Interfaces &amp; Source Adapters</h2>
    <p class="disclaimer">${escapeHtml(s.hardware_notice)}</p>
    <p><strong>AppData Storage:</strong> <code>${escapeHtml(s.appdata_root)}</code></p>
    <div>
      <strong>Source Intake Adapters (Decoupled from Inference):</strong>
      <ul>${adapterRows}</ul>
    </div>
    <div>
      <strong>10 Distinct Processing Stages:</strong>
      <ol>${stageRows}</ol>
    </div>
    <div>
      <strong>Frozen Research Reference Stack (Target Integration):</strong>
      <ul>${stackRows}</ul>
    </div>
    <p class="hint">All automated flags carry <code>classification_type="heuristic_warning"</code> and remain distinct from user/benchmark <code>confirmed_error</code> verification.</p>
  `;
}

async function refreshLectures(selectId = null) {
  const data = await api("/api/lectures");
  state.lectures = data.lectures || [];
  renderLectureList();
  if (selectId !== null) {
    await openLecture(selectId);
  } else if (state.currentLectureId && state.lectures.some(l => l.id === state.currentLectureId)) {
    await openLecture(state.currentLectureId);
  }
}

function renderLectureList() {
  const list = document.getElementById("lectureList");
  if (!state.lectures.length) {
    list.innerHTML = `<li class="empty-state">No lectures yet. Upload audio/video, paste a permitted link, or load the Sample Test Lecture.</li>`;
    return;
  }
  list.innerHTML = state.lectures.map(l => {
    const active = l.id === state.currentLectureId ? "active" : "";
    const jobStatus = l.latest_job ? l.latest_job.status : "unknown";
    const badge = l.is_sample_demo
      ? `<span class="pill pill-warning">SAMPLE</span>`
      : `<span class="pill pill-neutral">${escapeHtml(l.source_platform || l.media_type)}</span>`;
    return `
      <li class="lecture-item ${active}" data-lecture-id="${l.id}">
        <div class="lecture-item-title">${escapeHtml(l.title)}</div>
        <div class="lecture-item-meta">
          ${badge}
          <span>${escapeHtml(l.course_tag)}</span>
          <span>&bull; ${l.active_note_count} notes</span>
          <span>&bull; ${escapeHtml(jobStatus)}</span>
        </div>
      </li>
    `;
  }).join("");

  list.querySelectorAll(".lecture-item").forEach(el => {
    el.addEventListener("click", () => openLecture(Number(el.dataset.lectureId)));
  });
}

async function openLecture(lectureId) {
  state.currentLectureId = lectureId;
  renderLectureList();
  const includeDeleted = document.getElementById("showDeletedToggle").checked ? "1" : "0";
  const data = await api(`/api/lectures/${lectureId}?include_deleted=${includeDeleted}`);
  state.currentData = data;

  document.getElementById("emptyWorkspace").hidden = true;
  document.getElementById("lectureWorkspace").hidden = false;

  const lec = data.lecture;
  document.getElementById("wsTitle").textContent = lec.title;
  document.getElementById("wsCourse").textContent = lec.course_tag;
  document.getElementById("wsPlatformBadge").textContent = `${lec.intake_mode} • ${lec.source_platform}`;
  document.getElementById("wsSampleBadge").hidden = !lec.is_sample_demo;
  const modeBadge = document.getElementById("wsBackendBadge");
  const isReal = Boolean(lec.stage_telemetry?.is_real_inference);
  modeBadge.textContent = isReal ? `${lec.backend_mode} (REAL T4)` : lec.backend_mode;
  const durTxt = lec.duration_sec ? `${lec.duration_sec.toFixed(1)}s` : "duration pending";
  document.getElementById("wsFileMeta").textContent = `${lec.source_filename} (${durTxt})`;

  const urlEl = document.getElementById("wsSourceUrl");
  if (lec.normalized_url || lec.source_url) {
    urlEl.textContent = `Source URL: ${lec.normalized_url || lec.source_url} (${lec.retrieval_status})`;
    urlEl.hidden = false;
  } else {
    urlEl.hidden = true;
  }

  const disc = lec.retrieval_error
    ? `Retrieval error (${lec.retrieval_status}): ${lec.retrieval_error}`
    : (lec.notes_disclaimer || "");
  document.getElementById("wsDisclaimer").textContent = disc;
  document.getElementById("wsDisclaimer").hidden = !disc;

  document.getElementById("tabNotesCount").textContent = data.notes.length;
  document.getElementById("tabSegsCount").textContent = data.segments.length;

  renderNotes(data.notes);
  renderSegments(data.segments, lec.stage_telemetry?.speech_gap_audit);

  if (data.latest_job && !["completed", "failed", "interrupted"].includes(data.latest_job.status)) {
    startJobPolling(data.latest_job.id, lectureId);
  }
}

function renderNotes(notes) {
  const container = document.getElementById("notesContainer");
  if (!notes.length) {
    container.innerHTML = `<div class="panel empty-state">No active notes generated for this lecture. Check Job Progress if retrieval failed or wait for completion.</div>`;
    return;
  }

  const provOptions = state.system?.provenance_labels || ["None_Flagged"];
  const verStates = state.system?.verification_states || ["unreviewed_heuristic", "confirmed_error", "user_verified_accurate"];

  container.innerHTML = notes.map(n => {
    const deletedCls = n.note_status === "deleted" ? "deleted" : "";
    const riskBadges = (n.risk_flags || []).map(f => {
      const cls = f.severity === "warning" ? "pill-warning" : "pill-info";
      return `<span class="pill ${cls}" title="${escapeHtml(f.message)}">[Heuristic] ${escapeHtml(f.stage)}: ${escapeHtml(f.code)}</span>`;
    }).join("");

    const provSelect = provOptions.map(p => `<option value="${escapeHtml(p)}" ${n.error_provenance === p ? "selected" : ""}>${escapeHtml(p)}</option>`).join("");
    const verSelect = verStates.map(v => `<option value="${escapeHtml(v)}" ${n.verification_state === v ? "selected" : ""}>${escapeHtml(v)}</option>`).join("");

    const hiMet = n.translation_metrics?.hi || {};
    const urMet = n.translation_metrics?.ur || {};
    const hiMetaTxt = hiMet.word_count !== undefined ? `${hiMet.word_count}w${hiMet.potential_truncation ? " • CAP_HIT" : ""}` : "";
    const urMetaTxt = urMet.word_count !== undefined ? `${urMet.word_count}w${urMet.potential_truncation ? " • CAP_HIT" : ""}` : "";

    const actionButtons = n.note_status === "deleted"
      ? `<button type="button" class="btn btn-small btn-secondary" data-restore="${n.id}">Restore Note</button>
         <button type="button" class="btn btn-small btn-danger-outline" data-hard-delete="${n.id}">Purge Permanently</button>`
      : `<button type="button" class="btn btn-small btn-outline" data-retranslate-both="${n.id}">Retranslate Both</button>
         <button type="button" class="btn btn-small btn-danger-outline" data-delete="${n.id}">Delete</button>`;

    return `
      <article class="note-card ${deletedCls}" data-note-id="${n.id}">
        <div class="note-card-head">
          <div class="toolbar-group">
            <label class="checkbox-inline">
              <input type="checkbox" class="note-select-cb" data-select-note="${n.id}" ${n.is_selected ? "checked" : ""} ${n.note_status === "deleted" ? "disabled" : ""} />
              <strong>Note ${n.chunk_index + 1}</strong>
            </label>
            <span class="pill pill-neutral">${escapeHtml(n.timestamp_range || "00:00:00")}</span>
            ${n.note_status === "deleted" ? `<span class="pill pill-danger">DELETED</span>` : ""}
          </div>
          <div class="toolbar-group">
            <label class="checkbox-inline">
              <span>Status:</span>
              <select class="ver-select" data-ver-note="${n.id}">${verSelect}</select>
            </label>
            <label class="checkbox-inline">
              <span>Provenance:</span>
              <select class="prov-select" data-prov-note="${n.id}">${provSelect}</select>
            </label>
            ${actionButtons}
          </div>
        </div>

        ${riskBadges ? `<div class="risk-strip">${riskBadges}</div>` : ""}

        <details class="source-drawer">
          <summary>Source ASR Excerpt (Chunk ${n.chunk_index} &bull; Segments ${escapeHtml(n.source_segment_ids)})</summary>
          <p>${escapeHtml(n.source_asr_excerpt)}</p>
        </details>

        <div class="note-grid">
          <div class="lang-pane">
            <div class="lang-pane-head">
              <span>English Note ${n.user_edited_en ? '<span class="pill pill-info">Edited</span>' : ""}</span>
              <button type="button" class="btn btn-small btn-primary" data-save-en="${n.id}">Save EN</button>
            </div>
            <textarea class="en-input" data-en-input="${n.id}">${escapeHtml(n.english_note)}</textarea>
          </div>

          <div class="lang-pane">
            <div class="lang-pane-head">
              <span>Hindi (hin_Deva) ${hiMetaTxt ? `<span class="muted">(${escapeHtml(hiMetaTxt)})</span>` : ""} ${n.translation_stale_hi ? '<span class="pill pill-danger">Stale</span>' : ""}</span>
              <div class="lang-actions">
                <button type="button" class="btn btn-small" data-retranslate-hi="${n.id}">Retranslate HI</button>
                <button type="button" class="btn btn-small btn-outline" data-save-hi="${n.id}">Save HI</button>
              </div>
            </div>
            <textarea class="hindi-box" lang="hi" data-hi-input="${n.id}">${escapeHtml(n.hindi_translation)}</textarea>
          </div>

          <div class="lang-pane">
            <div class="lang-pane-head">
              <span>Urdu (urd_Arab &bull; RTL) ${urMetaTxt ? `<span class="muted">(${escapeHtml(urMetaTxt)})</span>` : ""} ${n.translation_stale_ur ? '<span class="pill pill-danger">Stale</span>' : ""}</span>
              <div class="lang-actions">
                <button type="button" class="btn btn-small" data-retranslate-ur="${n.id}">Retranslate UR</button>
                <button type="button" class="btn btn-small btn-outline" data-save-ur="${n.id}">Save UR</button>
              </div>
            </div>
            <textarea class="rtl-box" dir="rtl" lang="ur" data-ur-input="${n.id}">${escapeHtml(n.urdu_translation)}</textarea>
          </div>
        </div>
      </article>
    `;
  }).join("");

  container.querySelectorAll("[data-select-note]").forEach(cb => {
    cb.addEventListener("change", () => patchNote(Number(cb.dataset.selectNote), { is_selected: cb.checked }, "Selection updated"));
  });
  container.querySelectorAll("[data-prov-note]").forEach(sel => {
    sel.addEventListener("change", () => patchNote(Number(sel.dataset.provNote), { error_provenance: sel.value }, "Error provenance saved"));
  });
  container.querySelectorAll("[data-ver-note]").forEach(sel => {
    sel.addEventListener("change", () => patchNote(Number(sel.dataset.verNote), { verification_state: sel.value }, "Verification state updated"));
  });
  container.querySelectorAll("[data-save-en]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = Number(btn.dataset.saveEn);
      const val = container.querySelector(`[data-en-input="${id}"]`).value;
      patchNote(id, { english_note: val }, "English note saved (HI/UR marked stale)");
    });
  });
  container.querySelectorAll("[data-save-hi]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = Number(btn.dataset.saveHi);
      patchNote(id, { hindi_translation: container.querySelector(`[data-hi-input="${id}"]`).value }, "Hindi translation saved");
    });
  });
  container.querySelectorAll("[data-save-ur]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = Number(btn.dataset.saveUr);
      patchNote(id, { urdu_translation: container.querySelector(`[data-ur-input="${id}"]`).value }, "Urdu translation saved");
    });
  });
  container.querySelectorAll("[data-retranslate-hi]").forEach(btn => btn.addEventListener("click", () => retranslateNote(Number(btn.dataset.retranslateHi), ["hi"])));
  container.querySelectorAll("[data-retranslate-ur]").forEach(btn => btn.addEventListener("click", () => retranslateNote(Number(btn.dataset.retranslateUr), ["ur"])));
  container.querySelectorAll("[data-retranslate-both]").forEach(btn => btn.addEventListener("click", () => retranslateNote(Number(btn.dataset.retranslateBoth), ["hi", "ur"])));
  container.querySelectorAll("[data-delete]").forEach(btn => btn.addEventListener("click", async () => {
    await api(`/api/notes/${Number(btn.dataset.delete)}`, { method: "DELETE" });
    showToast("Note moved to deleted");
    await openLecture(state.currentLectureId);
  }));
  container.querySelectorAll("[data-restore]").forEach(btn => btn.addEventListener("click", async () => {
    await api(`/api/notes/${Number(btn.dataset.restore)}/restore`, { method: "POST" });
    showToast("Note restored");
    await openLecture(state.currentLectureId);
  }));
  container.querySelectorAll("[data-hard-delete]").forEach(btn => btn.addEventListener("click", async () => {
    await api(`/api/notes/${Number(btn.dataset.hardDelete)}?hard=1`, { method: "DELETE" });
    showToast("Note permanently deleted");
    await openLecture(state.currentLectureId);
  }));
}

async function patchNote(noteId, payload, msg) {
  try {
    await api(`/api/notes/${noteId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showToast(msg);
    await refreshLectures(state.currentLectureId);
  } catch (err) {
    showToast(err.message);
  }
}

async function retranslateNote(noteId, targets) {
  try {
    await api(`/api/notes/${noteId}/retranslate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ targets }),
    });
    showToast(`Retranslated (${targets.join(", ").toUpperCase()})`);
    await openLecture(state.currentLectureId);
  } catch (err) {
    showToast(err.message);
  }
}

function renderSegments(segments, gapAudit = null) {
  const covBanner = document.getElementById("speechCoverageBanner");
  if (gapAudit?.coverage_disclaimer) {
    covBanner.innerHTML = `<p class="hint"><strong>Speech Coverage Note:</strong> ${escapeHtml(gapAudit.coverage_disclaimer)} (Audible inter-segment gaps detected: ${gapAudit.gap_count || 0})</p>`;
  }
  const container = document.getElementById("segmentsContainer");
  if (!segments.length) {
    container.innerHTML = `<div class="panel empty-state">No transcript segments yet.</div>`;
    return;
  }
  const flags = state.system?.asr_uncertainty_labels || ["Clean"];
  container.innerHTML = segments.map(s => {
    const opts = flags.map(f => `<option value="${escapeHtml(f)}" ${s.asr_uncertainty_flag === f ? "selected" : ""}>${escapeHtml(f)}</option>`).join("");
    const flagCls = s.asr_uncertainty_flag === "Clean" ? "pill-neutral" : "pill-warning";
    return `
      <div class="panel">
        <div class="note-card-head">
          <div class="toolbar-group">
            <strong>Segment ${s.segment_index + 1} (Chunk ${s.chunk_index})</strong>
            <span class="pill pill-info">${escapeHtml(s.timestamp_label)}</span>
            <span class="pill ${flagCls}">${escapeHtml(s.asr_uncertainty_flag)}</span>
          </div>
          <div class="toolbar-group">
            <select data-seg-flag="${s.id}">${opts}</select>
            <label class="checkbox-inline">
              <input type="checkbox" data-seg-check="${s.id}" ${s.needs_audio_check ? "checked" : ""} />
              <span>Needs audio check</span>
            </label>
            <button type="button" class="btn btn-small btn-primary" data-save-seg="${s.id}">Save Correction</button>
          </div>
        </div>
        ${s.uncertainty_detail ? `<p class="hint">${escapeHtml(s.uncertainty_detail)}</p>` : ""}
        <details class="source-drawer">
          <summary>Raw Unedited ASR Text</summary>
          <p>${escapeHtml(s.asr_text)}</p>
        </details>
        <textarea data-seg-text="${s.id}">${escapeHtml(s.edited_text)}</textarea>
      </div>
    `;
  }).join("");

  container.querySelectorAll("[data-save-seg]").forEach(btn => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.saveSeg);
      const edited_text = container.querySelector(`[data-seg-text="${id}"]`).value;
      const asr_uncertainty_flag = container.querySelector(`[data-seg-flag="${id}"]`).value;
      const needs_audio_check = container.querySelector(`[data-seg-check="${id}"]`).checked;
      await api(`/api/segments/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ edited_text, asr_uncertainty_flag, needs_audio_check }),
      });
      showToast("Transcript segment saved");
      await openLecture(state.currentLectureId);
    });
  });
}

function startJobPolling(jobId, lectureId) {
  clearInterval(state.pollTimer);
  const panel = document.getElementById("jobPanel");
  const errBox = document.getElementById("jobErrorBox");
  panel.hidden = false;
  errBox.hidden = true;

  const pollOnce = async () => {
    const data = await api(`/api/jobs/${jobId}`);
    const j = data.job;
    document.getElementById("jobStatusPill").textContent = `${j.status} (${j.current_stage_num || 1}/10)`;
    document.getElementById("jobProgressPct").textContent = `${j.progress_pct}%`;
    document.getElementById("jobProgressBar").style.width = `${j.progress_pct}%`;
    document.getElementById("jobStageMsg").textContent = j.stage_message || "";
    if (j.error_message) {
      errBox.textContent = j.error_message;
      errBox.hidden = false;
    }
    if (["completed", "failed", "interrupted"].includes(j.status)) {
      clearInterval(state.pollTimer);
      if (j.status === "completed") {
        showToast("10-stage job completed");
      } else if (j.status === "interrupted") {
        showToast("Colab worker disconnected — job marked interrupted cleanly");
      } else {
        showToast("Job stopped with intake or worker error");
      }
      await refreshLectures(lectureId);
    }
  };

  pollOnce();
  state.pollTimer = setInterval(pollOnce, 400);
}

document.querySelectorAll(".intake-tab").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".intake-tab").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    const mode = btn.dataset.intake;
    document.getElementById("uploadForm").hidden = mode !== "upload";
    document.getElementById("urlForm").hidden = mode !== "url";
  });
});

document.getElementById("inspectUrlBtn").addEventListener("click", async () => {
  const url = document.getElementById("urlInput").value.trim();
  const box = document.getElementById("urlInspectResult");
  try {
    const res = await api("/api/lectures/inspect-url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    box.hidden = false;
    box.textContent = `[${res.platform} • ${res.adapter_id}] ${res.is_supported && res.is_permitted_attempt ? "PERMITTED: " : "UNSUPPORTED / RESTRICTED: "}${res.accessibility_note}`;
  } catch (err) {
    box.hidden = false;
    box.textContent = err.message;
  }
});

document.getElementById("urlForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const box = document.getElementById("urlInspectResult");
  const btn = document.getElementById("submitUrlBtn");
  btn.disabled = true;
  try {
    const res = await api("/api/lectures/url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: document.getElementById("urlInput").value.trim(),
        title: document.getElementById("urlTitle").value.trim(),
        course_tag: document.getElementById("urlCourse").value.trim() || "General",
      }),
    });
    box.hidden = true;
    showToast(`URL queued via ${res.platform} adapter`);
    document.getElementById("urlForm").reset();
    document.getElementById("urlCourse").value = "General";
    await refreshLectures(res.lecture_id);
    startJobPolling(res.job_id, res.lecture_id);
  } catch (err) {
    box.hidden = false;
    box.textContent = err.message;
    showToast(err.message);
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("uploadForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fileInput = document.getElementById("uploadFile");
  if (!fileInput.files.length) return;
  const fd = new FormData();
  fd.append("file", fileInput.files[0]);
  fd.append("title", document.getElementById("uploadTitle").value);
  fd.append("course_tag", document.getElementById("uploadCourse").value);
  const btn = document.getElementById("uploadBtn");
  btn.disabled = true;
  try {
    const res = await api("/api/lectures/upload", { method: "POST", body: fd });
    showToast(`Uploaded '${res.title}' (10-stage job queued)`);
    document.getElementById("uploadForm").reset();
    document.getElementById("uploadCourse").value = "General";
    await refreshLectures(res.lecture_id);
    startJobPolling(res.job_id, res.lecture_id);
  } catch (err) {
    showToast(err.message);
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("loadSampleBtn").addEventListener("click", async () => {
  try {
    const res = await api("/api/lectures/sample", { method: "POST" });
    showToast("Sample test lecture loaded");
    await refreshLectures(res.lecture_id);
  } catch (err) {
    showToast(err.message);
  }
});

document.getElementById("testWorkerBtn").addEventListener("click", async () => {
  const box = document.getElementById("workerHealthBox");
  const worker_url = document.getElementById("workerUrlInput").value.trim();
  const worker_token = document.getElementById("workerTokenInput").value.trim();
  box.hidden = false;
  box.textContent = "Probing Colab worker /health...";
  try {
    const data = await api("/api/worker/health", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ worker_url, worker_token }),
    });
    const hw = data.health?.hardware || {};
    box.textContent = `ONLINE: gpu=${data.health?.gpu_available ? hw.gpu_name || "CUDA" : "CPU"} | ASR+Qwen+NLLB revisions verified.`;
  } catch (err) {
    box.textContent = `WORKER DISCONNECTED / ERROR: ${err.message}`;
  }
});

document.getElementById("workerConfigForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const box = document.getElementById("workerHealthBox");
  const backend_mode = document.getElementById("workerBackendMode").value;
  const worker_url = document.getElementById("workerUrlInput").value.trim();
  const worker_token = document.getElementById("workerTokenInput").value.trim();
  try {
    const payload = { backend_mode, worker_url };
    if (worker_token) payload.worker_token = worker_token;
    await api("/api/worker/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    box.hidden = false;
    box.textContent = `Saved runtime mode: ${backend_mode}`;
    await loadSystem();
    showToast(`Backend mode updated to ${backend_mode}`);
  } catch (err) {
    box.hidden = false;
    box.textContent = err.message;
    showToast(err.message);
  }
});

document.getElementById("refreshLecturesBtn").addEventListener("click", () => refreshLectures());
document.getElementById("showDeletedToggle").addEventListener("change", () => {
  if (state.currentLectureId) openLecture(state.currentLectureId);
});

document.getElementById("selectAllBtn").addEventListener("click", async () => {
  if (!state.currentLectureId) return;
  await api(`/api/lectures/${state.currentLectureId}/notes/selection`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ select_all: true }),
  });
  await refreshLectures(state.currentLectureId);
});

document.getElementById("deselectAllBtn").addEventListener("click", async () => {
  if (!state.currentLectureId) return;
  await api(`/api/lectures/${state.currentLectureId}/notes/selection`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ select_all: false }),
  });
  await refreshLectures(state.currentLectureId);
});

document.querySelectorAll("[data-export]").forEach(btn => {
  btn.addEventListener("click", () => {
    if (!state.currentLectureId) return;
    const fmt = btn.dataset.export;
    const selOnly = document.getElementById("exportSelectedOnly").checked ? "1" : "0";
    window.location.href = `/api/lectures/${state.currentLectureId}/export?format=${fmt}&selected_only=${selOnly}`;
  });
});

document.getElementById("deleteLectureBtn").addEventListener("click", async () => {
  if (!state.currentLectureId) return;
  await api(`/api/lectures/${state.currentLectureId}`, { method: "DELETE" });
  state.currentLectureId = null;
  document.getElementById("lectureWorkspace").hidden = true;
  document.getElementById("emptyWorkspace").hidden = false;
  showToast("Lecture deleted");
  await refreshLectures();
});

document.querySelectorAll(".tab").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
    btn.classList.add("active");
    const target = btn.dataset.tab;
    document.getElementById("tabNotes").hidden = target !== "notes";
    document.getElementById("tabTranscript").hidden = target !== "transcript";
    document.getElementById("tabArchitecture").hidden = target !== "architecture";
  });
});

(async () => {
  await loadSystem();
  await refreshLectures();
})();
