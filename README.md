# LexiTrace

**Cross-Lingual Lecture Research & Academic Study-Note Platform (`Version 2`)**

**Documentation: [User Guide](docs/USER_GUIDE.md) | [Architecture](docs/architecture.md) | [Deployment](docs/deployment.md) | [Free Render Guide](docs/deployment_render.md) | [Version History](docs/version_history.md)**

LexiTrace is a research-grounded software system and empirical study investigating **how technical concepts, mathematical expressions, numerical examples, and logical qualifications degrade or change** as educational lectures pass through Automatic Speech Recognition (ASR), transcript cleaning, study-note synthesis, visual diagramming, and multilingual translation (`English`, `Hindi`, `Urdu`, and regional Indic scripts).

Rather than presenting unverified AI summaries as authoritative lecture records, LexiTrace tracks provenance across stages, enforces deterministic verification on arithmetic examples, visually separates lecture content from AI-generated explanations and corrections, and gives students and researchers an interactive, notebook-style editor with vector diagrams and embedded-font PDF export.

---

## 1. Research Motivation, Problem Statement & Objectives

### Problem Statement
Long-form university lectures encode technical concepts simultaneously across spoken definitions, algebraic equations, board derivations, numerical examples, and qualifying caveats (e.g., preconditions, edge cases, or speaker oversimplifications). When lectures pass sequentially through **ASR -> text segmentation -> LLM summarisation -> neural machine translation**, errors cascade silently:

1. **Acoustic & ASR Inversion:** Speech recognition can distort domain terminology (e.g., *"admissible heuristic"* -> *"immiscible heuristic"*), alter numeric factors, omit unmic'd student questions, or emit repetition loops.
2. **Summarisation Over-Compression & Lead Bias:** Generic summarisers drop mathematical conditions, invert quantifiers (*both* vs *one*), collapse technical explanations into shallow labels, or fabricate unstated numerical answers.
3. **Multilingual Terminology Drift & Tokenisation Artifacts:** Neural translation can mistranslate polysemous technical terms (e.g., CS *"function"*, *"argument"*, *"random"*) behind fluent target-language prose, while naive whitespace/regex metrics misclassify Devanagari combining marks as repetition loops.

### Research Objectives
1. **Measure concept preservation systematically** across ASR, summarisation, and translation using audio-anchored concept inventories and dual-rater evaluation (`MCIF-ST` pilot, Stage A, Stage B, Stage C).
2. **Separate surface telemetry from human semantic judgments**, avoiding false equivalence between output length/punctuation heuristics and factual accuracy.
3. **Translate empirical failure modes into concrete software safeguards** inside a practical lecture-to-study-notes workspace—without exposing private/internal evaluation datasets as preloaded user content.

---

## 2. Empirical Research Methodology

LexiTrace's experimental pipeline is organised into isolated, reproducible phases preserved in this repository:

| Phase / Stage | Directory | Scope & Sample | Verified Role & Findings in Repository |
|---|---|---|---|
| **Phase 1 — Baseline** | [`Phase1_Baseline/`](Phase1_Baseline/) | Calibration lecture `L01` (`Faster-Whisper large-v3` -> `FLAN-T5-base` -> `NLLB-200 distilled-600M`) | Frozen sequential CPU baseline establishing repetition-loop caps and concept omissions. |
| **Phase 2 — Pilot (`MCIF-ST`)** | [`Phase2_Pilot/`](Phase2_Pilot/) | 5 technical talks | Methodological pilot introducing audio-anchored, multi-stage concept tracking taxonomy. |
| **Stage A — Single-Lecture 4-Condition Audit** | [`Phase2_Calibration/`](Phase2_Calibration/reports/stage_a_four_condition_comparison_report.md) | MIT `6.0002` L04 (*Stochastic Thinking*, `35` chunks, `N = 65` tracked concepts) | Diagnostic screening across `C1` (`flan-t5-base`), `C2` (`flan-t5-large`), `C3` (`bart-large-cnn`), and `C4` (`Qwen2.5-1.5B-Instruct`). |
| **Stage B — Multi-Lecture Model Screening** | [`Phase2_StageB/`](Phase2_StageB/reports/stage_b_comparison_report.md) | 4 disjoint MIT OCW lectures (`B1` `6.034`, `B2` `18.065`, `B3` `RES.6-008`, `B4` `8.04`; `112` chunks, `N = 49` pre-locked concepts) | Dual-rater comparative audit (`C2` vs `C4`) with blinded evaluation and adjudication. |
| **Stage C — 30-Lecture Evaluation Infrastructure** | [`Phase2_StageC/`](Phase2_StageC/evaluation/reports/stage_c_telemetry_audit_report_v2.md) | 30 primary MIT OCW `CC BY-NC-SA 4.0` lectures + 1 reserve (`1,266` aligned chunks; `315` draft concepts) | Corpus manifest, targeted multimodal QA, v2 Unicode-aware Devanagari telemetry audit, and dual-rater evaluation schema (held strictly separate from web app). |

### Measured Findings from Stage A & Stage B Reports

- **Stage A (`N = 65` concepts, `MIT 6.0002` L04, diagnostic only):**
  - `C1` (`google/flan-t5-base`, CPU `fp32`): `7.69%` retained (`2` Accurate + `3` Partial), `61.54%` Omitted, `30.77%` Corrupt (`26.15%` Distorted + `4.62%` Hallucinated), `6/35` `256`-token repetition loops.
  - `C2` (`google/flan-t5-large`, CPU `fp32`): `56.92%` retained (`25` Accurate + `12` Partial), `27.69%` Omitted, `15.38%` Distorted; `748.60 s` CPU runtime (`3,612.80 MiB` RSS).
  - `C3` (`facebook/bart-large-cnn`, CPU `fp32`): `60.00%` retained (`15` Accurate + `24` Partial), `40.00%` Omitted, `0.00%` Distorted, `31/35` news-style lead-bias truncations.
  - `C4` (`Qwen/Qwen2.5-1.5B-Instruct`, Colab T4 `fp16`): `73.85%` retained (`20` Accurate + `28` Partial), `15.38%` Omitted, `10.77%` Distorted (`4/35` numerical errors); `77.26 s` total GPU stage time (`2,994.20 MiB` VRAM).
- **Stage B (`N = 49` pre-locked concepts across `B1–B4`, development screening):**
  - Across mathematics- and matrix-heavy STEM lectures (`B1–B4`), `C2` (`flan-t5-large`) retained `61.22%` (`10` Accurate + `20` Partial) with `16.33%` total corruption, whereas `C4` (`Qwen2.5-1.5B-Instruct`) retained `57.14%` (`9` Accurate + `19` Partial) with `28.57%` distortion/unsupported rate (`6/49` numerical/symbolic errors), highlighting that small `1.5B` models still require external LLM synthesis (`>=` reasoning capacity) or deterministic verification on mathematical derivations.
- **Stage C v2 Telemetry Correction (`N = 1,266` chunks):**
  - Passing all `30` primary lectures (`0` structural failures), correcting `re.compile(r"\w+")` to preserve Devanagari combining marks (`Mn`/`Mc`) reduced spurious Hindi repetition flags from `325 / 1,266` (`25.67%`, legacy unreliable) to `33 / 1,266` (`2.61%`).

> **Scope & Validity Boundary:** Stage A and Stage B are model-selection and calibration studies, and Stage C concept-level semantic annotation / educational efficacy testing remains ongoing. **LexiTrace has not yet been validated in a controlled educational intervention study as improving student learning outcomes.**

---

## 3. System Architecture (`Version 2`)

```mermaid
flowchart LR
    A[User Media / Public URL<br/>MP4, WAV, MP3, YouTube, Direct URL] --> B[2-Step Intake & Verification<br/>app/services/sources.py]
    B --> C{Hardware & Mode Router<br/>app/services/hardware.py}
    C -->|Local CUDA / CPU| D[Local Frozen Models<br/>app/services/local_pipeline.py]
    C -->|Colab T4 Worker| E[Authenticated HTTP Worker<br/>app/colab_worker/worker_server.py]
    C -->|No GPU / Demo| F[Deterministic Stub Mode<br/>app/services/stub_providers.py]
    D & E & F --> G[16 kHz Audio + Faster-Whisper large-v3<br/>Transcript Cleaning & ASR Risk Guards]
    G --> H{Study-Note Synthesis Engine<br/>app/services/study_notes.py}
    H -->|Configured Provider| I[External LLM API<br/>Gemini / Claude / OpenAI]
    H -->|Offline Fallback| J[Local Academic Synthesizer]
    I & J --> K[Diagram Planner + AST Math Verifier<br/>Provenance & Clarification Tagging]
    K --> L[Optional NLLB-200 Translation<br/>EN, HI, UR, KN, TA, ML]
    L --> M[(SQLite / Postgres / Firestore<br/>+ Disk or S3 / Backblaze B2)]
    M --> N[Interactive Academic Workspace<br/>Note Editor + Diagram Studio + Live Preview]
    N --> O[Embedded-Font Notebook PDF / MD / TXT / JSON<br/>Chromium or WeasyPrint + Caveat/Kalam/Noto]
```

See [`docs/architecture.md`](docs/architecture.md) for detailed module responsibilities and pinned specification hashes.

---

## 4. How Research Findings Informed Software Engineering

1. **Transcript Cleaning & Non-Destructive Source Tracking (`app/services/guards.py`, `app/services/study_notes.py`):** Spoken greetings, channel CTAs, and administrative housekeeping are stripped before study-note generation, while raw ASR timestamps remain inspectable in the collapsible **Transcript & Audio** drawer. Editing the transcript marks dependent notes as `Needs Review` (`transcript_dirty`) without overwriting user edits.
2. **Explicit Provenance Separation (`Provenance Key`):** Every study note visibly separates **Lecture Worked Examples** (`Worked Lecture Example (From Transcript)`), **AI-Generated Practice Problems** (`Worked Practice Example (AI-Generated)`), **AI Academic Clarifications** (`Academic Clarification:`), **Scientific Corrections** (`Scientific Correction:` — qualifying speaker exaggerations), and **ASR Uncertainty Notices** (`Note on ASR Uncertainty:`).
3. **Numerical Calculation Verification & Relevance Guard:** Equations inside worked examples are checked deterministically via Python `ast` arithmetic evaluation (`_verify_worked_example_calculations`), flagging mismatches transparently (`Calculation Verification Warning:`), while purely conceptual/qualitative topics are guarded against forced toy arithmetic.
4. **Translation Stale-State & User Lock (`user_edited`):** User-edited translations are protected from automatic overwrites; modifying English source notes marks translations stale until explicitly retranslated.
5. **Corpus Separation:** The 30-lecture Stage C corpus is strictly excluded from application seed data—never preloaded as user demo content.

---

## 5. Key Version 2 Application Features

| Component | Implementation Highlights |
|---|---|
| **Two-Step Academic Intake** | Local upload (`MP4`, `MKV`, `WEBM`, `MOV`, `WAV`, `MP3`, `M4A`, `OGG`, `FLAC`) or permitted public URL (`yt-dlp` / HTTP with private/DRM rejection); configurable `Auto (Optimal Topics)` or fixed note counts (`1–50`), language, and structure template. |
| **Rich Notebook Study Workspace** | Note rail (add, reorder, duplicate, split, soft-delete, restore), `contenteditable` notebook editor (headings, highlights, dynamic tables, formulas, typed callouts, `Ctrl+V` / upload images with resize/align/reposition), and real-time single-note / full-document preview. |
| **Diagram Studio with Persistent Tools & Timestamps** | Persistent drawing tool selection across consecutive shapes (`Rectangle`, `Rounded`, `Square`, `Circle`, `Ellipse`, `Diamond`, `Arrow`, `Line`, `Connect A -> B`, `Text Box`, `Freehand`, `Esc` / **Deselect Tool**), `Time: MM:SS` + **Sync** from lecture playback, duplicate-save protection, clickable `@ MM:SS` audio seeking, and PDF export inclusion for both attached and standalone saved diagrams. |
| **Embedded Handwriting PDF Export** | Self-contained `@font-face` base64 embedding of bundled SIL-OFL fonts ([`Caveat-Variable.ttf`](app/static/fonts/Caveat-Variable.ttf), [`Kalam-Regular.ttf`](app/static/fonts/Kalam-Regular.ttf), [`Kalam-Bold.ttf`](app/static/fonts/Kalam-Bold.ttf)) verified inside exported PDF `/FontFile2` streams, monospace `Consolas` math blocks, Devanagari rendering, and Urdu RTL (`dir="rtl"`) export via headless Chromium/Edge with low-RAM `WeasyPrint` fallback (`LEXITRACE_PDF_BACKEND=weasyprint`). |
| **Multi-Backend Persistence & BYOK Security** | Supports SQLite (`WAL` + `busy_timeout`), PostgreSQL ([`app/postgres_db.py`](app/postgres_db.py)), and Firestore ([`app/firestore_db.py`](app/firestore_db.py)); local disk or S3/Backblaze B2 presigned uploads ([`app/services/storage.py`](app/services/storage.py)); per-user authentication (`LEXITRACE_REQUIRE_AUTH=1`) with AES-256-GCM BYOK credential encryption at rest ([`app/services/credentials.py`](app/services/credentials.py), [`app/services/crypto.py`](app/services/crypto.py)); and startup job recovery (`recover_interrupted_jobs` with **Retry** support). |
| **Hardware Resilience** | GPU VRAM checks, CUDA OOM CPU fallback, and active device reporting in [`app/services/hardware.py`](app/services/hardware.py) and [`app/services/local_pipeline.py`](app/services/local_pipeline.py). |

| Workspace | Diagram Studio |
|---|---|
| ![Study Workspace](docs/assets/02_study_workspace.png) | ![Diagram Studio](docs/assets/03_diagram_studio.png) |

---

## 6. Technology Stack & Supported Languages

- **Backend & Server:** Python `3.11+`, Flask `3+`, SQLite (`WAL`) / PostgreSQL / Firestore, local disk or S3-compatible object storage (Backblaze B2), Gunicorn (Linux/Docker, single-worker multi-threaded for shared in-memory job tracking), Waitress (Windows).
- **Frontend:** Vanilla JavaScript ([`app.js`](app/static/app.js), [`diagram_editor.js`](app/static/diagram_editor.js)), CSS3, HTML5 (`contenteditable` + SVG vector canvas).
- **Inference & Providers:**
  - Frozen local/Colab research pipeline (`app/services/frozen_spec.py`): `Systran/faster-whisper-large-v3`, `Qwen/Qwen2.5-1.5B-Instruct`, `facebook/nllb-200-distilled-600M`.
  - Optional external synthesis APIs: Google Gemini (`gemini-2.5-flash` etc.), Anthropic Claude, OpenAI.
- **Media & Export:** FFmpeg (`16 kHz` mono PCM WAV), `yt-dlp`, headless Chrome/Edge/Chromium (`--print-to-pdf`), and `WeasyPrint` (low-RAM PDF backend).
- **Languages Supported:** English (`en` / `eng_Latn`), Hindi (`hi` / `hin_Deva`), Urdu (`ur` / `urd_Arab`, RTL), Kannada (`kn` / `kan_Knda`), Tamil (`ta` / `tam_Taml`), Malayalam (`ml` / `mal_Mlym`).

---

## 7. Quick Start & Installation

For complete step-by-step usage instructions, see **[`docs/USER_GUIDE.md`](docs/USER_GUIDE.md)**.

### 1. Clone & Install
```bash
git clone https://github.com/syed102003/LexiTrace.git
cd LexiTrace
pip install -r app/requirements.txt
```
*(Optional — only if running Whisper/Qwen/NLLB locally on GPU/CPU rather than Colab T4 worker or external LLM + demo mode:)*
```bash
pip install -r app/requirements-ml.txt
```

### 2. Configure Environment
```bash
cp app/.env.example .env
```
Configure `LEXITRACE_APPDATA_DIR` (runtime SQLite database, uploads, exports, logs), `LEXITRACE_SECRET_KEY`, and optionally `LEXITRACE_BACKEND_MODE`, `LEXITRACE_LLM_*`, and `LEXITRACE_WORKER_*`. **Never commit `.env` or API keys.**

### 3. Run Locally
```bash
# Development server
python app/run.py

# Production Linux WSGI (single worker, multi-threaded)
gunicorn --bind 0.0.0.0:5000 --workers 1 --threads 8 --timeout 300 app.wsgi:application

# Production Windows WSGI
waitress-serve --listen=127.0.0.1:5000 app.wsgi:application
```
Open `http://127.0.0.1:5000`.

---

## 8. Automated Testing

Run the automated test suite (`51` unit tests across `8` modules in `app/tests/`, passing without downloading ML model weights; set `LEXITRACE_VERIFY_REAL_PDF=1` where Edge/Chrome is installed to verify real `/FontFile2` PDF byte embedding):

```bash
# Standard test suite (51 tests across 8 modules: app, BYOK auth, Cloud Run, Colab worker, hardware/OOM fallback, Render, study notes, benchmark guards)
python -m unittest discover -s app/tests -v

# Real PDF export & embedded font stream verification
LEXITRACE_VERIFY_REAL_PDF=1 python -m unittest discover -s app/tests -v

# Research Stage C evaluation schema/telemetry tests (4 tests)
python -m unittest -v Phase2_StageC/scripts/test_stage_c_evaluation.py
```

---

## 9. Deployment Architecture

See [`docs/deployment.md`](docs/deployment.md), [`docs/deployment_render.md`](docs/deployment_render.md), [`app/Dockerfile`](app/Dockerfile), [`app/docker-compose.yml`](app/docker-compose.yml), and [`render.yaml`](render.yaml).

- **Free Render Deployment (No Persistent Disk):** [`render.yaml`](render.yaml) deploys `lexitrace-v2` on Render Free (`512 MB` RAM) using Neon Free PostgreSQL (`LEXITRACE_DB_BACKEND=postgres`), private Backblaze B2 S3-compatible presigned storage, `WeasyPrint` PDF export (`LEXITRACE_PDF_BACKEND=weasyprint`), and per-user BYOK Gemini keys (`LEXITRACE_REQUIRE_AUTH=1`, `LEXITRACE_ALLOW_SHARED_LLM_FALLBACK=0`). See [`docs/deployment_render.md`](docs/deployment_render.md).
- **Docker / Persistent Disk Deployment:** Self-hosted SQLite + local media deployments store uploads, saved diagrams, notes, and exports under `LEXITRACE_APPDATA_DIR=/data/AppData` and **must** attach a persistent volume rather than relying on ephemeral container storage.
- **Heavy Audio / ML Worker Offload:** Full Whisper `large-v3` + NLLB/Qwen inference requires a CUDA GPU (`>= 6 GiB` VRAM) or remote Google Colab T4 session via [`app/colab_worker/LexiTrace_Colab_T4_Worker_v2.ipynb`](app/colab_worker/LexiTrace_Colab_T4_Worker_v2.ipynb), with automatic VRAM checks and CUDA OOM CPU fallback for local execution.

---

## 10. Known Limitations & Future Research

- **ASR Accuracy & Slide/Board Context:** Whisper ASR cannot see visual slides or handwritten chalkboard equations; unstated slide equations must still be verified against video or pasted via `Ctrl+V` into notes.
- **Model Scale Trade-offs:** Local `1.5B` summarisers still exhibit mathematical distortion on dense STEM derivations unless paired with external reasoning LLMs and deterministic calculation checks.
- **Multilingual Technical Fluency:** Machine-translated scientific terminology in Hindi, Urdu, and South Indian scripts can still shift meaning or split inline English notation, requiring human review.
- **Ongoing Research:** Full human dual-rater semantic evaluation of the 30-lecture Stage C corpus and formal student learning-outcome studies remain future work.

---

## 11. License & Citation

- **Software License:** Released under the [MIT License](LICENSE).
- **Bundled Fonts:** `Caveat` and `Kalam` fonts under [`app/static/fonts/OFL.txt`](app/static/fonts/OFL.txt) are licensed under the SIL Open Font License `1.1`.
- **Upstream Course Materials:** Research manifests referencing MIT OpenCourseWare lectures preserve upstream `CC BY-NC-SA 4.0` attribution.

If citing LexiTrace in academic work:
```bibtex
@software{syed_lexitrace_v2,
  author = {Syed, Abdul Manan},
  title = {LexiTrace: Cross-Lingual Lecture Concept Tracking and Academic Study-Note System},
  year = {2026},
  url = {https://github.com/syed102003/LexiTrace}
}
```
