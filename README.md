# LexiTrace

**Version:** `v0.0.1` — Version Zero

An AI-powered lecture-to-study-notes application that processes lectures and helps students create editable, structured study materials with diagrams and PDF export.

> **Early Release Notice (`v0.0.1`):** LexiTrace Version Zero is an early working release grounded in cross-lingual research experiments. Generated study notes still require quality improvements and human review. The AI pipeline does **not** yet reliably remove irrelevant lecture material (such as greetings, administrative announcements, or filler speech) or produce perfect, publication-ready notes without editing.

---

## 1. Project Overview

LexiTrace combines empirical cross-lingual pipeline research with a practical study-notes workspace. Its research tracks examine how technical definitions, equations, and numerical parameters degrade, distort, or disappear across **Automatic Speech Recognition (ASR)**, **summarisation**, and **machine translation**. Those findings inform the application design, where users upload recorded lectures, inspect structured study notes alongside timestamp-linked audio/transcripts, refine text and diagrams interactively, and export formatted study packets.

---

## 2. Current Capabilities (`v0.0.1`)

- **Two-Step Lecture Intake:** Upload local audio/video files (`MP4`, `MP3`, `WAV`, `M4A`, `WebM`) or submit permitted public media URLs (`yt-dlp` / direct HTTP retrieval with explicit rejection of private, gated, or DRM links). Before processing starts, choose the **target number of notes** (`5`, `10`, `15`, `20`, or Custom `1–50`), primary output language, structure template, and diagram auto-suggestion.
- **Note-by-Note Rich Workspace:**
  - Left note navigation rail with reordering (`Up`/`Down`), adding custom notes, duplicating, splitting, soft-deleting, and restoring.
  - Interactive `contenteditable` editor supporting headings, bulleted/numbered lists, inline highlights, dynamic tables (`+ Row` / `+ Col`), formula blocks, callout boxes (`Quick Tip`, `Important`, `Warning`, `Solved Answer`, etc.), and automatic in-session saving.
- **Integrated SVG Diagram Studio:** Create, edit, align, and rotate flowcharts, concept maps, trees, neural network schematics, and callouts attached directly to individual notes (`attached_note_id`), or Accept/Edit/Reject AI-suggested diagrams.
- **Live Document Preview & Single-Language Export:** Real-time preview pane switching between active-note preview and full-document preview, plus export to **PDF** (via headless Chromium/Edge), **Markdown**, **TXT**, and **JSON** with recorded export history.
- **Multilingual Notes & Stale-State Tracking:** Generates notes in one chosen primary language by default and allows optional per-note or whole-document translation without overwriting user-edited translations (`user_edited` protection and `stale` flags when source English changes).
- **Audio-Linked Transcript Drawer:** Timestamped ASR segments linked to lecture playback; editing transcript segments flags affected notes as `needs_review` without overwriting manual note edits.
- **Flexible Inference Routing:** Supports local CUDA GPU, local CPU (where RAM permits), authenticated remote Google Colab T4 HTTP worker (`app/colab_worker/`), and offline deterministic `sample_stub` mode for UI testing.

---

## 3. Technology Stack

| Layer | Technologies |
|---|---|
| **Backend & Persistence** | Python 3.11+, Flask 3, SQLite (`app/schema.sql`), Waitress (Windows WSGI) / Gunicorn (Linux WSGI) |
| **Frontend Workspace** | Vanilla JavaScript (`app/static/app.js`), SVG Canvas Studio (`app/static/diagram_editor.js`), CSS3, HTML5 |
| **Speech Recognition** | `Systran/faster-whisper-large-v3` (pinned revision `edaa852ec7e145841d8ffdb056a99866b5f0a478`) |
| **Study-Note Summarisation** | `Qwen/Qwen2.5-1.5B-Instruct` (pinned revision `989aa7980e4cf806f80c7fef2b1adb7bc71aa306`) |
| **Multilingual Translation** | `facebook/nllb-200-distilled-600M` (pinned revision `f8d333a098d19b4fd9a8b18f94170487ad3f821d`) |
| **Media & PDF Rendering** | FFmpeg (16 kHz mono WAV extraction), `yt-dlp` (public URLs), Headless Microsoft Edge / Google Chrome / Chromium (with WeasyPrint fallback) |

---

## 4. Architecture Overview

```text
User Media / Public URL
        |
        v
[Step 1 -> Step 2 Intake Config]  (Note count 1-50, Language, Template, Diagrams)
        |
        v
[Execution Router: app/services/hardware.py]
   |-- local_gpu / local_cpu
   |-- remote_worker (app/colab_worker/worker_server.py + LexiTrace_Colab_T4_Worker_v2.ipynb)
   '-- sample_stub (offline demo fixture)
        |
        v
[10-Stage Processing Pipeline: app/services/pipeline.py]
   Media Verification -> 16 kHz WAV -> ASR -> Transcript/Gap Risk Checks
   -> Study Section Synthesis (app/services/study_notes.py)
   -> Optional NLLB Translation -> Reliability & Numerical Guards
        |
        v
[Note-by-Note Workspace + Diagram Studio + Live Preview] -> [PDF / MD / TXT / JSON]
```

See [docs/architecture.md](docs/architecture.md) for module responsibilities and frozen specification parameters.

---

## 5. Supported Languages

| Language | Code | NLLB Target Code | Script / Direction |
|---|---|---|---|
| **English** | `en` | `eng_Latn` | Latin (LTR) |
| **Hindi** | `hi` | `hin_Deva` | Devanagari (LTR) |
| **Urdu** | `ur` | `urd_Arab` | Arabic (RTL) |
| **Kannada** | `kn` | `kan_Knda` | Kannada (LTR) |
| **Tamil** | `ta` | `tam_Taml` | Tamil (LTR) |
| **Malayalam** | `ml` | `mal_Mlym` | Malayalam (LTR) |

> Automatic note translation quality varies across technical terminology and scripts in `v0.0.1`; users should review translated equations and domain terms carefully.

---

## 6. Local Installation & Configuration

### Prerequisites
- Python `3.11+`
- `ffmpeg` available on `PATH` (for real audio/video extraction)
- Microsoft Edge, Google Chrome, or Chromium (for PDF export rendering)
- Optional: CUDA GPU (`>= 6 GiB` VRAM) or Google Colab T4 GPU session for running full Whisper + Qwen + NLLB inference remotely

### Setup Steps
1. Clone the repository:
   ```bash
   git clone https://github.com/syed102003/LexiTrace.git
   cd LexiTrace
   ```
2. Install web application dependencies:
   ```bash
   pip install -r app/requirements.txt
   ```
   *(Optional, for local CPU/GPU ML inference instead of Colab T4 worker / demo mode)*:
   ```bash
   pip install -r app/requirements-ml.txt
   ```
3. Copy the environment configuration template and set paths:
   ```bash
   cp app/.env.example .env
   ```
   Key environment variables (see [docs/deployment.md](docs/deployment.md) for full details):
   - `LEXITRACE_APPDATA_DIR`: Local SQLite DB, uploads, exports, and logs directory (never committed to Git).
   - `LEXITRACE_BACKEND_MODE`: `auto`, `local_gpu`, `local_cpu`, `remote_worker`, or `sample_stub`.
   - `LEXITRACE_WORKER_URL` / `LEXITRACE_WORKER_TOKEN`: Optional remote Colab T4 worker URL and Bearer token (kept in runtime memory only, never saved to SQLite or browser storage).
   - `HF_HOME` / `HF_HUB_CACHE`: Optional local Hugging Face cache directory.
   - `LEXITRACE_PDF_BROWSER`: Optional explicit browser executable path for headless PDF generation.

---

## 7. Application Launch

```bash
# Development Flask server
python app/run.py

# Windows WSGI server
waitress-serve --listen=127.0.0.1:5000 app.wsgi:application

# Linux / macOS WSGI server
gunicorn --bind 0.0.0.0:5000 --workers 2 --threads 4 --timeout 180 app.wsgi:application

# Docker Compose
cd app && docker compose up --build -d
```

Open `http://127.0.0.1:5000` in a browser. Verification tests can be run without downloading ML weights:
```bash
python -m unittest -v app/tests/test_app.py app/tests/test_research_benchmark.py app/tests/test_colab_worker.py app/tests/test_milestone4_full.py Phase2_StageC/scripts/test_stage_c_evaluation.py
```

---

## 8. Research Overview & External Artifacts

Existing phase directories are preserved verbatim so all frozen cross-references, scripts, and benchmark tests remain intact:

- **Phase 1 — Baseline Pipeline (`Phase1_Baseline/`):** Frozen sequential baseline (`Faster-Whisper large-v3` -> `google/flan-t5-base` -> `nllb-200-distilled-600M`), configuration, `L01` outputs, and baseline observations.
- **Phase 2 — Methodological Pilot, Stage A Calibration & Stage B Screening (`Phase2_Pilot/`, `Phase2_Calibration/`, `Phase2_StageB/`):**
  - `Phase2_Pilot/`: `MCIF-ST` 5-talk methodological pilot establishing audio-anchored concept tracking.
  - `Phase2_Calibration/`: Stage A single-lecture 4-condition audit (`65` concepts, `35` chunks on MIT `6.0002` L04) across `flan-t5-base`, `flan-t5-large`, `bart-large-cnn`, and `Qwen2.5-1.5B-Instruct`.
  - `Phase2_StageB/`: Stage B 4-lecture model screening (`49` concepts across `112` chunks) comparing `flan-t5-large` vs. `Qwen2.5-1.5B-Instruct` with blinded dual-rater Cohen's kappa and human adjudication, selecting `Qwen2.5-1.5B-Instruct`.
- **Phase 3 — Stage C Corpus Acquisition & Evaluation Infrastructure (`Phase2_StageC/`):**
  - Permanent 30-lecture + 1-reserve MIT OCW `CC BY-NC-SA 4.0` acquisition manifest (`stage_c_acquisition_manifest.json`) and targeted multimodal QA (`C23`, `C28`, `C_RES_01`).
  - v1/v2 structural and Unicode-aware Devanagari telemetry audits covering `1,266` chunks.
  - Independent draft/validated concept inventories (`315` concepts), multi-stage error provenance schema, human annotation templates, and evaluation unit tests.

### Excluded Research Media & Model Caches
Large lecture video/audio files (`.mp4`, `.wav`), extracted multimodal review clips/frames, SQLite databases, logs, and Hugging Face weight caches are excluded from Git.
- **Lecture source media:** Re-acquirable directly from the MIT OpenCourseWare / Internet Archive URLs recorded in `Phase2_StageB/stage_b_acquisition_manifest.json` and `Phase2_StageC/stage_c_acquisition_manifest.json`.
- **Model weights:** Downloaded automatically via Hugging Face Hub into `HF_HOME` / `HF_HUB_CACHE` at the pinned revisions in `app/services/frozen_spec.py`.

---

## 9. Known Version Zero (`v0.0.1`) Limitations

- Generated study notes are rough structured drafts and **require human review and editing** before studying or sharing.
- Spoken greetings, lecture logistics, course announcements, jokes, and repetitive remarks are **not yet reliably filtered out** from generated notes.
- Note explanations can remain overly brief, miss subtle mathematical conditions/signs, or carry forward ASR errors when audio is unclear.
- Auto-suggested diagrams provide structural scaffolds only and often require manual layout, relabelling, or rejection in Diagram Studio.
- Complex multi-line equations and dense tables can vary across browsers/PDF page breaks.
- Long CPU-only inference is impractical on consumer 16 GB laptops without a GPU or remote Colab T4 worker.

---

## 10. Future Development Roadmap

Planned improvements after Version Zero (`v0.0.1`):

1. Better identification of important lecture concepts.
2. Removing greetings, introductions, course announcements, and irrelevant spoken content.
3. Producing concise but sufficiently detailed explanations.
4. Better topic identification and note organisation.
5. Improved technical terminology and numerical accuracy.
6. Better diagram generation and placement.
7. Better PDF formatting and consistency.
8. Improved multilingual output.
9. Better application reliability and user experience.

---

## License

Released under the [MIT License](LICENSE). Research corpus references to MIT OpenCourseWare lectures retain their upstream `CC BY-NC-SA 4.0` attribution.
