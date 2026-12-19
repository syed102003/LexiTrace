# LexiTrace
### Tracking Technical Concepts Through ASR, Summarisation and Translation in Cross-Lingual Lectures

LexiTrace is a research-oriented project that investigates how technical concepts are preserved, altered, omitted, or mistranslated as educational lecture content passes through multiple language-processing stages.

The project focuses on the interaction between Automatic Speech Recognition (ASR), text summarisation, and machine translation, particularly in technical and educational contexts.

The broader goal is to understand how errors introduced at one stage affect the representation and understanding of technical concepts in subsequent stages, and to use these findings to develop a research-informed interactive lecture companion.

---

## 1. Motivation

Recorded lectures are an important source of educational content. However, transforming spoken lectures into concise notes in another language involves several potentially error-prone stages.

For example:

- ASR may incorrectly recognise technical terminology.
- Summarisation may omit or alter important technical concepts.
- Machine translation may mistranslate domain-specific expressions.
- Errors introduced in earlier stages may propagate through subsequent stages.

A transcript can have a relatively low overall word error rate while still containing errors that significantly affect the meaning of an important technical concept.

LexiTrace investigates this problem by examining concept-level changes throughout the processing pipeline rather than evaluating each component only in isolation.

---

## 2. Research Objectives

The primary objectives are:

1. Investigate the preservation of technical concepts across ASR, summarisation, and translation.
2. Study how different types of ASR errors affect downstream summaries and translations.
3. Examine whether summarisation preserves, removes, or recovers technical information.
4. Analyse how technical terminology changes during cross-lingual translation.
5. Identify concepts that are particularly vulnerable to information loss or semantic distortion.
6. Use research findings to inform the development of an interactive lecture companion.

---

## 3. System Architecture

The initial experimental pipeline follows three sequential stages:

```text
             Lecture Audio
                   |
                   v
       Automatic Speech Recognition
             Faster-Whisper
                   |
                   v
          English Transcript
                   |
                   v
             Summarisation
              FLAN-T5
                   |
                   v
            English Notes
                   |
                   v
           Machine Translation
                 NLLB
                   |
                   v
            Urdu Translation
```

Each stage produces structured outputs that can be inspected and used in subsequent experiments.

The initial implementation uses English lecture audio, generates English summaries, and translates the summaries into Urdu.

---

## 4. Research Methodology

The project is organised into four phases.

| Phase | Description | Status |
|---|---|---|
| Phase 1 | Baseline Pipeline Development | Completed |
| Phase 2 | Controlled Experiments and Concept Tracking | Planned |
| Phase 3 | Research-Informed Application Development | Planned |
| Phase 4 | Evaluation and Research Documentation | Planned |

### Phase 1 — Baseline Pipeline

Develop a working ASR → summarisation → translation pipeline.

The initial implementation establishes the experimental foundation and produces structured outputs for subsequent analysis.

### Phase 2 — Core Research

Investigate how technical concepts change across the processing pipeline.

Planned research activities include:

- Controlled ASR error injection.
- Comparison of technical and non-technical recognition errors.
- Concept preservation and omission analysis.
- Error propagation across summarisation and translation.
- Investigation of semantic distortion and potential information recovery.

### Phase 3 — Application Development

Develop an interactive lecture companion informed by the findings of the research.

Potential capabilities include:

- Lecture transcription and multilingual notes.
- Timestamp-linked lecture navigation.
- Editable notes.
- Translation and concept clarification.
- Identification of potentially unreliable technical concepts.

Application features will be guided by the research findings rather than developed independently of them.

### Phase 4 — Evaluation and Documentation

Conduct systematic evaluation and document the two complementary contributions:

1. The research contribution: analysis of technical-concept changes across language-processing stages.
2. The software contribution: development and evaluation of the interactive lecture companion.

---

## 5. Technologies and Models

| Component | Technology / Model |
|---|---|
| Programming Language | Python |
| Speech Recognition | Faster-Whisper — `large-v3` (`int8` CPU baseline; `float16` CUDA T4 in Stage B) |
| Summarisation (Baseline & Stage A/B Candidates) | `google/flan-t5-base` (C1), `google/flan-t5-large` (C2), `facebook/bart-large-cnn` (C3), `Qwen/Qwen2.5-1.5B-Instruct` (C4) |
| Machine Translation | `facebook/nllb-200-distilled-600M` |
| Deep Learning Framework | PyTorch |
| Model Framework | Hugging Face Transformers |
| Configuration | YAML / JSON |
| Experimental Outputs | JSON / CSV |
| Version Control | Git and GitHub |

The local baseline models run offline without paid inference APIs; GPU-intensive Stage A/B Qwen and Stage B ASR screening runs were executed cleanly on Google Colab Tesla T4 with bit-identical chunk verification.

**Note:** Model licences and usage restrictions must be checked before redistribution or commercial deployment.

---

## 6. Repository Structure

```text
LexiTrace/
│
├── README.md
├── LICENSE
├── requirements.txt
├── .gitignore
│
├── Phase1_Baseline/                 # Frozen baseline pipeline, L01 audio/outputs, observations
├── Phase2_Pilot/                    # MCIF-ST methodological pilot (5 ACL 2023 talks)
├── Phase2_Calibration/              # Stage A single-lecture calibration (MIT 6.0002 L04, C1-C4)
│   ├── reports/                     # Calibration audits, protocol decision, Stage B plans
│   ├── results/                     # Concept/chunk CSVs, JSON audits, logs, 6.0002_L04 summaries
│   ├── scripts/                     # Stage A runners, unit tests, 3- & 4-condition audit scripts
│   └── colab_condition4_qwen25/     # Isolated Colab T4 FP16 package for C4 (Qwen2.5-1.5B)
└── Phase2_StageB/                   # Stage B model screening (4 MIT OCW lectures B1-B4: C2 vs C4)
    ├── reports/                     # Stage B comparative concept-preservation report
    ├── results/                     # B1-B4 ASR/summary JSONs, 49-concept & 112-chunk CSVs/JSON, dual-rater sheet
    ├── scripts/                     # Stage B acquisition, chunk verification, C2 runner, audit & kappa tests
    ├── colab_stage_b/               # Colab T4 ASR + C4 Qwen execution notebook & config
    └── stage_b_acquisition_manifest.json
```

Raw media (`.mp4`, `.wav`), archive bundles (`.zip`), and model weights/caches remain stored externally outside Git version control.

---

## 7. Current Progress

**Completed Milestones:**
- **Phase 1 — Baseline Pipeline (Frozen):** End-to-end ASR (`Faster-Whisper large-v3`) → summarisation (`google/flan-t5-base`) → Urdu translation (`facebook/nllb-200-distilled-600M`) verified on `L01`.
- **Phase 2 — `MCIF-ST` Methodological Pilot:** Evaluated `5` scientific talks and established audio-anchored, concept-level trajectory tracking (`Phase2_Pilot/`).
- **Phase 2 Stage A — Single-Lecture Calibration (`MIT 6.0002` L04, `35` chunks, `65` concepts):** Audited Conditions `C1` (`flan-t5-base`), `C2` (`flan-t5-large`), `C3` (`bart-large-cnn`), and `C4` (`Qwen2.5-1.5B-Instruct`). Single-lecture results are diagnostic only (`Phase2_Calibration/reports/stage_a_four_condition_comparison_report.md`).
- **Phase 2 Stage B — Multi-Lecture Screening (`B1–B4`, `112` chunks, `49` locked concepts):** Screened `C2` (`flan-t5-large`) vs. `C4` (`Qwen2.5-1.5B-Instruct`) across AI search (`6.034`), SVD linear algebra (`18.065`), DSP (`RES.6-008`), and quantum physics (`8.04`). Neither candidate passed Stage B cleanly without further mitigation (`C2`: `61.22%` retained, `16.33%` corrupt; `C4`: `57.14%` retained, `28.57%` corrupt), and blind Rater 2 adjudication (`Cohen's kappa`) remains pending prior to main-study protocol freeze (`Phase2_StageB/reports/stage_b_comparison_report.md`).

**In Progress / Next Milestone:** Complete blind Rater 2 annotation on the Stage B `98`-item sheet, resolve Stage 2 Condition 2 selection/translation screening, and freeze the full protocol before beginning the held-out `30`-lecture main study.

---

## 8. Project Vision

LexiTrace aims to move beyond conventional pipeline-level evaluation by examining whether the technical meaning of educational content survives successive transformations.

Ultimately, the project seeks to connect empirical research on language-processing errors with practical tools that help learners identify, inspect, and understand potentially altered technical information.

---

## 9. Project Status

This repository is under active research development (`Phase1_Baseline/`, `Phase2_Pilot/`, `Phase2_Calibration/`, and `Phase2_StageB/` tracked; main `30`-lecture corpus not yet processed). Research experiments and systematic evaluation precede Phase 3 interactive companion development.