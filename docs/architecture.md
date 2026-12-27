# LexiTrace Architecture Overview (`Version 2`)

LexiTrace separates empirical cross-lingual pipeline research from the interactive study-notes web application so frozen experimental baselines remain reproducible while the application evolves safely.

## 1. Repository Layout Mapped to Project Phases

| Logical Stage | Directory | Purpose |
|---|---|---|
| **Phase 1 — Baseline Research** | `Phase1_Baseline/` | Frozen baseline ASR (`faster-whisper large-v3`) -> summarisation (`google/flan-t5-base`) -> Urdu translation (`nllb-200-distilled-600M`), YAML config, `L01` outputs, and baseline observations |
| **Phase 2 — Pilot, Calibration & Screening** | `Phase2_Pilot/`, `Phase2_Calibration/`, `Phase2_StageB/` | `MCIF-ST` 5-talk methodological pilot, Stage A single-lecture 4-condition audit (`C1`–`C4` on MIT `6.0002` L04), and Stage B 4-lecture dual-rater screening (`B1`–`B4`, `C2` vs. `C4`) |
| **Phase 3 — Stage C Corpus & Evaluation** | `Phase2_StageC/` | Held-out 30-lecture + 1-reserve MIT OCW acquisition manifest, targeted multimodal QA, v1/v2 telemetry audits (`1,266` chunks), independent concept inventories (`315` draft concepts), evaluation rubrics, and tests |
| **Application (`Version 2`)** | `app/` | Flask study-notes web workspace, rich notebook editor, persistent-tool SVG Diagram Studio with timestamps, numerical verification, embedded-font PDF exporter, LLM/Colab T4 execution router, and 38 automated tests |
| **Documentation** | `docs/` | Complete user manual (`USER_GUIDE.md`), verified screenshots (`assets/`), architecture overview, deployment guide, and version history |

## 2. Application Architecture (`app/`)

```text
  Lecture Upload / Public URL (YouTube, Google Drive, OCW, Direct Media)
                                |
                                v
               Intake & Config Wizard (Step 1 -> Step 2)
      [Source Verification + Auto / Fixed Note Count (1-50),
       Language, Structure Template, AI Diagram Auto-Suggestion]
                                |
                                v
                 Execution Plan Router (app/services/hardware.py)
       [local_gpu  |  remote_worker / colab_remote (Colab T4 HTTP)  |  local_cpu  |  sample_stub]
                                |
                                v
                10-Stage Background Pipeline (app/services/pipeline.py)
      Media Retrieval -> 16 kHz Mono WAV -> Faster-Whisper ASR -> Transcript Hygiene & Gap Checks
      -> Study-Note Synthesis (External LLM API [Gemini/Claude/OpenAI] or Local Academic Synthesizer)
      -> Diagram Planner (app/services/diagrams.py) + AST Calculation Verifier (app/services/study_notes.py)
      -> Optional NLLB-200 Translation -> Reliability & Provenance Guards (app/services/guards.py)
                                |
                                v
               Note-Centric Workspace & Persistence (SQLite WAL: app/schema.sql)
     [Note Rail <-> Rich Notebook Editor + Pasted Images <-> Diagram Studio (Timestamps) <-> Live Preview]
                                |
                                v
       Single-Language Document Preview & Export (app/services/pdf_exporter.py)
      [Headless Chromium/Edge PDF with Embedded Caveat/Kalam TTF + Consolas + Noto RTL, MD, TXT, JSON]
```

## 3. Core Database Schema & Reliability

Defined in [`app/schema.sql`](../app/schema.sql) with non-destructive migrations in [`app/db.py`](../app/db.py):
- `lectures`, `processing_jobs`, `transcript_segments`, `lecture_notes`, `lecture_diagrams` (including `timestamp_sec` and `timestamp_label`), and `app_settings`.
- Connections enforce `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, and `PRAGMA busy_timeout = 5000`.
- Startup runs `recover_interrupted_jobs()` inside [`app/__init__.py`](../app/__init__.py) so active jobs interrupted by server shutdown cleanly transition to `interrupted` for user retry.

## 4. Frozen Research Pipeline Specification

Canonical frozen research constants remain isolated in [`app/services/frozen_spec.py`](../app/services/frozen_spec.py):
- **ASR:** `Systran/faster-whisper-large-v3` (revision `edaa852ec7e145841d8ffdb056a99866b5f0a478`)
- **Summarisation:** `Qwen/Qwen2.5-1.5B-Instruct` (revision `989aa7980e4cf806f80c7fef2b1adb7bc71aa306`, prompt hash `bf05deba60`, `180`-word chunking, `max_input_tokens=2048`, `max_new_tokens=256`, `do_sample=False`, `repetition_penalty=1.0`)
- **Translation:** `facebook/nllb-200-distilled-600M` (revision `f8d333a098d19b4fd9a8b18f94170487ad3f821d`)
