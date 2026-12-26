# LexiTrace Version History

## `v0.0.1` — Version Zero (Initial Public Repository & Application Foundation)

Early working research-to-application release establishing the repository structure, empirical research phases, and first study-notes web application.

### Research Foundations Preserved
- **Phase 1 — Baseline Pipeline (`Phase1_Baseline/`):** Frozen sequential CPU baseline combining Faster-Whisper `large-v3`, `google/flan-t5-base`, and `facebook/nllb-200-distilled-600M` on calibration lecture `L01`.
- **Phase 2 — Pilot, Stage A Calibration & Stage B Screening (`Phase2_Pilot/`, `Phase2_Calibration/`, `Phase2_StageB/`):**
  - `MCIF-ST` 5-talk methodological pilot establishing audio-anchored concept tracking.
  - Stage A 4-condition audit (`65` concepts across `35` chunks on MIT `6.0002` L04) comparing `flan-t5-base`, `flan-t5-large`, `bart-large-cnn`, and `Qwen2.5-1.5B-Instruct`.
  - Stage B multi-lecture comparative screening (`49` concepts across `112` chunks in 4 MIT OCW courses) with blinded dual-rater Cohen's kappa and human adjudication, selecting `Qwen/Qwen2.5-1.5B-Instruct` for Stage C.
- **Phase 3 — Stage C Corpus Acquisition & Evaluation Infrastructure (`Phase2_StageC/`):**
  - Permanent 30-lecture + 1-reserve MIT OCW CC BY-NC-SA 4.0 acquisition manifest and targeted multimodal QA (`C23`, `C28`, `C_RES_01`).
  - v1/v2 structural and Unicode-aware Devanagari telemetry audits across `1,266` chunks.
  - Independent concept inventory templates (`315` draft concepts + multimodal review validation), multi-stage error provenance schema, and evaluation unit tests.

### Web Application (`app/`)
- **Two-Step Lecture Intake:** Upload media or inspect permitted public URLs, configure target note count (`5`, `10`, `15`, `20`, or custom `1–50`), primary language, template, and diagram auto-suggestion before processing.
- **Note-by-Note Workspace:** Navigation rail (`Note 1..N`) with add, rename, duplicate, split, reorder, soft-delete/restore, rich `contenteditable` editing (tables, formulas, callouts, highlights), autosave, and collapsible audio-linked transcript drawer.
- **Integrated SVG Diagram Studio:** Note-attached vector diagram editor (shapes, arrows, callouts, templates, rotation, alignment) plus Accept/Edit/Reject controls for AI-suggested diagrams.
- **Single-Language Live Preview & Export:** Real-time active-note preview pane, server-rendered full document preview with TOC and RTL Urdu support, Chromium headless PDF export, and Markdown/TXT/JSON downloads with export history.
- **Execution Modes:** Supports local GPU/CPU inference, remote Google Colab T4 worker (`LexiTrace_Colab_T4_Worker_v2.ipynb`), and deterministic `sample_stub` mode.

### Known `v0.0.1` Limitations
- Generated study notes remain rough drafts that still require human review and manual refinement; filler/greetings/administrative speech are not yet reliably filtered out.
- Mathematical notation, numerical accuracy, diagram auto-generation/placement, and multilingual study-note fluency remain active future improvement targets.
