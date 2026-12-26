# LexiTrace Architecture Overview (`v0.0.1`)

LexiTrace separates empirical cross-lingual pipeline research from the interactive study-notes web application so frozen experimental baselines remain reproducible while application UX evolves independently.

## 1. Repository Layout Mapped to Project Phases

| Logical Stage | Directory | Purpose |
|---|---|---|
| **Phase 1 — Baseline Research** | `Phase1_Baseline/` | Frozen baseline ASR (`faster-whisper large-v3`) -> summarisation (`google/flan-t5-base`) -> Urdu translation (`nllb-200-distilled-600M`) implementation, YAML config, `L01` JSON outputs, and baseline observations |
| **Phase 2 — Pilot, Calibration & Screening** | `Phase2_Pilot/`, `Phase2_Calibration/`, `Phase2_StageB/` | `MCIF-ST` 5-talk methodological pilot, Stage A single-lecture 4-condition audit (`C1`–`C4` on MIT `6.0002` L04), and Stage B 4-lecture dual-rater screening (`B1`–`B4`, `C2` vs. `C4`, Cohen's kappa & adjudicated metrics) |
| **Phase 3 — Stage C Corpus & Evaluation** | `Phase2_StageC/` | Held-out 30-lecture MIT OCW acquisition manifest, targeted multimodal QA, v1/v2 telemetry audits (`1,266` chunks), independent concept inventories (`315` draft concepts), evaluation rubrics, IRR templates, and evaluation unit tests |
| **Application (`v0.0.1`)** | `app/` | Flask study-notes web workspace, note editor, SVG Diagram Studio, 6-language translation support, Chromium PDF exporter, hardware/Colab T4 execution router, and automated tests |
| **Documentation** | `docs/` | Architecture notes, deployment & runtime setup guide, and Version Zero changelog |

> Existing directory names (`Phase1_Baseline/`, `Phase2_Pilot/`, `Phase2_Calibration/`, `Phase2_StageB/`, `Phase2_StageC/`) are preserved intact so all frozen cross-references, Python imports, evaluation scripts, and benchmark tests run without breaking historical artifacts.

## 2. Application Architecture (`app/`)

```text
  Lecture Upload / Public URL (YouTube, Direct Media, OCW/Archive)
                                |
                                v
               Intake & Config Wizard (Step 1 -> Step 2)
      [Source Verification + Target Note Count (5/10/15/20/Custom),
       Language, Structure Template, AI Diagram Auto-Suggestion]
                                |
                                v
                 Execution Plan Router (app/services/hardware.py)
       [local_gpu  |  remote_worker (Colab T4 HTTP)  |  local_cpu  |  sample_stub]
                                |
                                v
                10-Stage Background Pipeline (app/services/pipeline.py)
      Media Retrieval -> 16 kHz Mono WAV -> Faster-Whisper ASR -> Transcript Audit
      -> Qwen2.5-1.5B Summarisation -> Study Section Synthesis (app/services/study_notes.py)
      -> Optional NLLB-200 Translation -> Reliability & Numerical Guards (app/services/guards.py)
                                |
                                v
               Note-Centric Workspace & Persistence (SQLite: app/schema.sql)
     [Note Rail <-> Rich Note Editor <-> Integrated SVG Diagram Studio <-> Live Preview]
                                |
                                v
       Single-Language Document Preview & Export (app/services/pdf_exporter.py)
             [Chromium/Edge Headless PDF, Markdown, TXT, JSON + Export History]
```

## 3. Frozen Research Pipeline Specification

Canonical production inference constants are pinned in `app/services/frozen_spec.py`:
- **ASR:** `Systran/faster-whisper-large-v3` (revision `edaa852ec7e145841d8ffdb056a99866b5f0a478`)
- **Summarisation:** `Qwen/Qwen2.5-1.5B-Instruct` (revision `989aa7980e4cf806f80c7fef2b1adb7bc71aa306`, prompt hash `bf05deba60`, `180`-word chunking, `max_input_tokens=2048`, `max_new_tokens=256`, `do_sample=False`, `repetition_penalty=1.0`)
- **Translation:** `facebook/nllb-200-distilled-600M` (revision `f8d333a098d19b4fd9a8b18f94170487ad3f821d`)
