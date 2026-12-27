# LexiTrace Research Verification Report

**Document Status:** `DRAFT — PENDING RESEARCHER REVIEW`  
**Project:** LexiTrace — *Tracking Technical Concepts Through ASR, Summarisation and Translation in Cross-Lingual Lectures*  
**Workspace Audited:** `c:\Users\user\OneDrive\Desktop\Project-p` (`HEAD` at inspection: `88d8560`) and `D:\LexiTrace\`  

---

## 1. Executive Summary of Audit Findings

A read-only audit of the LexiTrace repository, experimental manifests, annotation datasets, inter-rater reliability (IRR) outputs, pipeline freeze specifications, telemetry logs, and deployed application code establishes a clear boundary between **empirically completed stages** and **pending evaluation stages**:

- **Empirically Completed & Verified:**
  - **Phase 1 Baseline (`L01`):** Qualitative failure identification on an ~8-minute Andrew Ng *Gradient Descent* lecture using `Faster-Whisper large-v3` (`CPU int8`), `google/flan-t5-base`, and `facebook/nllb-200-distilled-600M`.
  - **Methodological Pilot (`MCIF-ST`):** Blind concept-level tracking (`N = 55` concepts across 5 scientific talks, `28.63 min`, `201` segments; `24/55` concepts audio-verified).
  - **Stage A Four-Condition Summarisation Screening (`MIT 6.0002 F16 L04`):** Controlled 35-chunk comparison (`N = 65` tracked concepts) across `C1` (`flan-t5-base`), `C2` (`flan-t5-large`), `C3` (`bart-large-cnn`), and `C4` (`Qwen2.5-1.5B-Instruct`).
  - **Stage B Multi-Lecture Model Selection (`B1–B4`):** 112 frozen 180-word chunks (`N = 49` audio-anchored concepts evaluated per model = `98` paired items), blinded dual-rater agreement (`seed=42`, $\kappa = 0.6652$ for status, $\kappa = 0.7361$ for numerical/symbolic error), and complete 26-item human adjudication resulting in selection of `Qwen/Qwen2.5-1.5B-Instruct`.
  - **Pipeline Freeze (`v1.1`) & Translation Smoke Tests:** Pinned Hugging Face commit SHAs (`edaa852ec7e145841d8ffdb056a99866b5f0a478`, `989aa7980e4cf806f80c7fef2b1adb7bc71aa306`, `f8d333a098d19b4fd9a8b18f94170487ad3f821d`), deterministic `bf05deba60` prompt hash, and 35-chunk English→Urdu (`250.38 s`, `1,496` words) and English→Hindi (`235.76 s`, `1,362` words) NLLB-200 operational smoke tests.
  - **Stage C Acquisition, Targeted QA & Automated Telemetry (`v2`):** `30` primary MIT OCW `CC BY-NC-SA 4.0` lectures (`1,598.21 min` / `26.64 h`, `221,891` VTT words, `3,682.15 MB` MP4) + `1` reserve (`C_RES_01`), structural pass across `30/30` lectures (`1,266` chunks, `225,807` ASR words, `47,679` EN, `57,572` HI, `62,315` UR words), and pre-lock independent multimodal validation (`315` draft concepts, `85` P1 human-review assets).
- **Pending / Incomplete Research Work (Must Be Reported as Future/Ongoing Work):**
  - Stage C human sign-off on `85` P1 review items, `81` P2 corrections, and `145` P3 clean-ASR spot-check extensions to lock the 30-lecture reference concept inventory.
  - Stage C primary-rater semantic annotation (`30` lectures × ASR, English, Hindi, Urdu), stratified 12-lecture second-rater IRR (`C03, C05, C08, C10, C13, C15, C18, C20, C23, C25, C28, C30`), human adjudication, and formal hypothesis testing (`analyze_stage_c_results.py`, `compute_stage_c_irr.py`). Currently all four annotation/adjudication templates under `Phase2_StageC/evaluation/templates/` contain `0` data rows.

---

## 2. Inventory of Inspected Materials & Access Boundaries

| Material / Location | Access Status | Key Role in Audit |
|---|---|---|
| `Phase1_Baseline/README.md`, `config/config.yaml`, `documentation/phase1_observations.md` | **Inspected (Readable)** | Phase 1 exploratory pipeline config and failure modes |
| `Phase2_Pilot/pilot_results_report.md`, `annotations/pilot_metrics_summary.json` | **Inspected (Readable)** | `MCIF-ST` 5-talk cascade metrics and error-origin attribution |
| `Phase2_Calibration/reports/*.md` (`calibration_audit_report.md`, `post_calibration_protocol_decision.md`, `stage_a_four_condition_comparison_report.md`, etc.) | **Inspected (Readable)** | Stage A `C1`–`C4` concept counts, runtimes, RAM/VRAM, and elimination criteria |
| `Phase2_StageB/reports/stage_b_comparison_report.md` | **Inspected (Readable)** | Pre-adjudication Rater 1 Stage B snapshot (identified stale relative to `D:\LexiTrace\StageB`) |
| `D:\LexiTrace\StageB\results\stage_b_consolidated_98_items.csv`, `stage_b_consolidated_evaluation_report.md`, `stage_b_interrater_reliability.json`, `stage_b_interrater_reliability_report.md` | **Inspected (Readable)** | Ground-truth consolidated Stage B dual-rater IRR and 26-item human adjudication |
| `D:\LexiTrace\Pipeline_Freeze\lexitrace_pipeline_freeze_v1.md`, `smoke_test_stage_a_qwen_nllb_hi/smoke_test_log.json`, `smoke_test_stage_a_qwen_nllb_ur/smoke_test_log.json` | **Inspected (Readable)** | Pinned Stage C commits, prompts, decoding params, historical missing-metadata audit |
| `Phase2_StageC/stage_c_acquisition_manifest.json`, `reports/stage_c_acquisition_manifest_report.md`, `acquisition_qa/stage_c_targeted_qa_report.md` | **Inspected (Readable)** | 30 primary + 1 reserve MIT OCW corpus specification and QA of `C23`, `C_RES_01`, `C28` |
| `Phase2_StageC/evaluation/` (`stage_c_evaluation_schema.json`, `stage_c_annotation_rubric.md`, `reports/stage_c_lecture_telemetry_v2.csv`, `reports/stage_c_telemetry_audit_report_v2.md`, `concept_inventory/validation/stage_c_independent_validation_report.md`, `templates/*.csv`) | **Inspected (Readable)** | Stage C schema, rubric, v2 Unicode-fixed telemetry, 315 draft concepts, empty annotation templates |
| `app/services/frozen_spec.py`, application audit of `app/` | **Inspected (Readable)** | Pinned inference constants and research-to-system safeguards |
| `G:\My Drive\LexiTrace_StageC\lectures` | **Inaccessible (`UnauthorizedAccessException`)** | Raw Stage C media and chunk JSON outputs on Google Drive could not be read inside terminal sandbox; verified only via checked-in v2 telemetry CSV/JSON and validation reports |

---

## 3. Verified Experimental Metrics Summary

### 3.1 Pilot Study (`MCIF-ST`, `N = 55` Blind-Locked Concepts, 5 Talks, `28.63` min, `201` Segments)
- **Composition:** `42` Technical, `13` Ordinary; `31` Critical, `24` Supporting (`24/55` concepts audio-verified).
- **Stage-wise Concept Survival:**
  - `R` (Cleaned Ref.): `51/55` Preserved (`92.7%`).
  - `S` (`Whisper large-v3` CPU, RTF `4.096x` on 4 timed talks): `39/55` Preserved (`70.9%`), `16/55` Distorted (`29.1%`). All `16` ASR distortions occurred on `Technical` concepts (`16/42 = 38.1%`) vs. `0/13` (`0.0%`) on `Ordinary` concepts.
  - `E` (`FLAN-T5-base` summary): `5/55` Preserved (`9.1%`), `6/55` Partial (`10.9%`), `10/55` Distorted (`18.2%`), `34/55` Omitted (`61.8%`).
  - `U` (`NLLB-200-600M` Urdu, `A → U`): `2/55` Correct (`3.6%`), `1/55` Partially Correct (`1.8%`), `16/55` Distorted (`29.1%`), `36/55` Omitted (`65.5%`).
- **Silent Error Propagation (`E → U`):** Across `21` non-omitted English summaries, `12/21` (`57.1%`) were translated `Faithful`ly into Urdu, yet `10` of those `12` failed end-to-end (`8` Distorted, `2` Severe Loss) due to upstream faults.
- **Primary Error Origins (`n = 55`):** `Summarisation_Only = 30` (`54.5%`), `Multiple_Compounded = 17` (`30.9%`), `Translation_Only = 4` (`7.3%`), `ASR_Only = 2` (`3.6%`), `Ref_Draft_Only = 1` (`1.8%`), `None = 1` (`1.8%`).

### 3.2 Stage A Screening (`MIT 6.0002 F16 L04`, `49.82 min`, `764` ASR Segments, `6,143` Words, `35` Chunks, `N = 65` Concepts)
- Reference input chunk SHA-256: `7e625b32fe34e67b5b5cd93682510d1c91f39a2537bd5cb6adfd924a44198044`.
- **`C1` (`google/flan-t5-base`, CPU `fp32`):** `2` Accurate (`3.08%`), `3` Partial (`4.62%`), `5/65` Retained (`7.69%`), `40` Omitted (`61.54%`), `17` Distorted (`26.15%`), `3` Hallucinated (`4.62%`); `19/35` short collapses `<=15` words, `6/35` `256`-token loops; runtime `163.34 s` (after `7,593.99 s` CPU ASR).
- **`C2` (`google/flan-t5-large`, CPU `fp32`, `num_beams=2, no_repeat_ngram_size=3`):** `25` Accurate (`38.46%`), `12` Partial (`18.46%`), `37/65` Retained (`56.92%`), `18` Omitted (`27.69%`), `10` Distorted (`15.38%`), `0` Hallucinated; runtime `748.60 s`, peak RSS `3,612.80 MiB`.
- **`C3` (`facebook/bart-large-cnn`, CPU `fp32`, `num_beams=4, no_repeat_ngram_size=3`):** `15` Accurate (`23.08%`), `24` Partial (`36.92%`), `39/65` Retained (`60.00%`), `26` Omitted (`40.00%`), `0` Distorted, `0` Hallucinated, but `31/35` chunks exhibited CNN/DailyMail lead-bias early truncation; runtime `533.59 s`, peak RSS `2,154.64 MiB`.
- **`C4` (`Qwen/Qwen2.5-1.5B-Instruct`, Colab T4 `fp16`, greedy `max_new_tokens=256`):** `20` Accurate (`30.77%`), `28` Partial (`43.08%`), `48/65` Retained (`73.85%`), `10` Omitted (`15.38%`), `7` Distorted (`10.77%`), `0` Hallucinated, `4/35` chunk numeric errors, `5/35` unsupported chunk claims; runtime `77.26 s`, peak GPU allocated `2,994.20 MiB`.

### 3.3 Stage B Multi-Lecture Model Selection (`B1–B4`, `112` Chunks, `N = 49` Concepts × 2 Models = `98` Items)
- **IRR (`98` paired items; Rater 1 human vs. Rater 2 blinded Claude, `seed=42` per-lecture randomization):**
  - Categorical status agreement: `74/98` raw (`75.51%`), $p_e = 0.268534$, unweighted $\kappa = 0.665196$ (`SE = 0.059387`, 95% CI `[0.5488, 0.7816]`). By lecture: `B1` $\kappa=0.6842$, `B2` $\kappa=0.5882$, `B3` $\kappa=0.5625$, `B4` $\kappa=0.8039$. By blinded label: `Model_Alpha` $\kappa=0.7287$ (`79.59%`), `Model_Beta` $\kappa=0.5984$ (`71.43%`).
  - Binary numerical/symbolic error agreement: `92/98` raw (`93.88%`), $p_e = 0.768013$, $\kappa = 0.736086$ (`SE = 0.104392`, 95% CI `[0.5315, 0.9407]`); all `6` disagreements were R1=`False`, R2=`True`.
- **Consolidated Post-Adjudication Results (`72` agreed + `26` human-adjudicated; verified directly from `stage_b_consolidated_98_items.csv`):**
  - **`C2` (`google/flan-t5-large`, CPU `3,589.33 s` inf.):** Retained `28/49` (`57.14%`: `8` Full `16.33%`, `20` Partial `40.82%`), Distorted `12/49` (`24.49%`), Omitted `9/49` (`18.37%`), Unsupported `0/49` (`0.00%`), Numerical/Symbolic Errors `9/49` (`18.37%`). Per-lecture retained: `B1: 9/13 (69.23%)`, `B2: 7/14 (50.00%)`, `B3: 9/12 (75.00%)`, `B4: 3/10 (30.00%)`.
  - **`C4` (`Qwen/Qwen2.5-1.5B-Instruct`, Colab T4 `218.28 s` inf.):** Retained `30/49` (`61.22%`: `7` Full `14.29%`, `23` Partial `46.94%`), Distorted `13/49` (`26.53%`), Omitted `5/49` (`10.20%`), Unsupported `1/49` (`2.04%`), Numerical/Symbolic Errors `7/49` (`14.29%`). Per-lecture retained: `B1: 8/13 (61.54%)`, `B2: 7/14 (50.00%)`, `B3: 9/12 (75.00%)`, `B4: 6/10 (60.00%)`.

### 3.4 Stage C Corpus, Telemetry v2, and Pre-Lock Validation (`30` Primary Lectures, `1,266` Chunks)
- **Acquisition Manifest (`stage_c_acquisition_manifest.json`):** `30` primary (`6` courses × `5`, `3` domains × `10`, `1,598.21` min, `221,891` VTT words, `3,682.15 MB` MP4) + `1` reserve (`C_RES_01` `RES.6-007 L15`).
- **Automated Telemetry (`v2`):** `30/30` structural pass; `225,807` ASR words; `47,679` EN words (`0/1266` cap hits, `146` `<=15w`, `32` rep flags); `57,572` HI words (`6/1266` cap hits, `99` `<=15w`, `33` Unicode-aware rep flags vs. `325` unreliable legacy ASCII `\w+` regex flags); `62,315` UR words (`5/1266` cap hits, `88` `<=15w`, `41` rep flags).
- **Pre-Lock Independent Validation (`315` Draft Concepts):** `145` (`46.03%`) `Unchecked_Clean_ASR_Candidate`, `85` (`26.98%`) `Requires_Human_Review_Ambiguous_or_Illegible` (`52` audio + `33` visual P1 assets), `81` `P2_Apply_or_Confirm_Source_Correction` (`24` Audio Exact, `23` Video Slide/Board, `20` Audio+Video, `14` Audio Corrected ASR, `4` Audio Speaker Slip = `85` total resolved categories across `P2` + `4` `Resolved_Ready_For_Human_Lock_Review`).

---

## 4. Methodological Inconsistencies & Limitations Identified

1. **Stale Pre-Adjudication Report in GitHub (`Phase2_StageB/reports/stage_b_comparison_report.md`):** The checked-in Markdown report reflects Rater 1's preliminary single-pass scoring (`C2: 61.22%` vs. `C4: 57.14%`) and states that Rater 2 annotations were not yet populated, whereas `D:\LexiTrace\StageB\results\stage_b_consolidated_98_items.csv` contains the completed blinded dual-rater IRR and 26-item human adjudication reversing the retention advantage to `C4` (`61.22%` vs. `57.14%`). Both the manuscript and this verification report use the consolidated adjudicated dataset and explicitly disclose the discrepancy.
2. **Stage B Second-Rater Identity:** Stage B Rater 2 was a blinded AI evaluator (Claude) paired with human Rater 1 and human adjudication on the `26` disagreements—not two independent human domain experts. Stage C addresses this by pre-registering human Rater 1 (`30` lectures) and an independent second rater on `12` stratified lectures.
3. **Unrecovered Stage B Runtime Metadata (`Pipeline_Freeze v1.1`):** Stage B Colab `faster-whisper`/`ctranslate2` library versions (`stage_b_asr_cuda_log.json`) and Stage B Qwen dynamic HF snapshot hash (`stage_b_qwen25_log.json`) were not captured in historical logs; all revisions and dependency versions were strictly pinned prior to Stage C execution.
4. **Cross-Hardware Runtime Comparison Caveat:** In Stage A and Stage B, `C1`/`C2`/`C3` executed on local CPU (`fp32`, Ryzen 5 4500U, 16 GB RAM) whereas `C4` (`Qwen2.5-1.5B-Instruct`) required Colab T4 GPU (`fp16`) after local Windows commit headroom proved insufficient (`Phase2_Calibration`). Speedups (`9.69x` in Stage A; `16.44x` in Stage B) therefore confound model architecture with hardware precision/acceleration.
5. **Prevalence-Driven Kappa Paradox in Sparse Categories:** Stage B `Unsupported` had only `R1=1, R2=3` (one-vs-rest $\kappa=0.4922$), and `B1` numerical error had `R1=0, R2=1` yielding $\kappa=0.0000$ despite `96.15%` raw agreement ($p_e = 96.15\%$).
6. **Language Scope Divergence Between Phase 1 YAML and Stage C:** `Phase1_Baseline/config/config.yaml` listed `ur`, `ks`, `hi`, and `kn`, whereas empirical evaluation and `LexiTrace v2.0.0` evaluate Hindi (`hin_Deva`) and Urdu (`urd_Arab`) only.
7. **Stage C Google Drive Sandbox Isolation:** Direct inspection of `G:\My Drive\LexiTrace_StageC\lectures` was blocked (`UnauthorizedAccessException`) in the terminal sandbox; Stage C corpus claims rely strictly on audited repository telemetry/validation files rather than direct re-reading of Drive JSONs.
8. **LexiTrace Application Gate Limitation:** Although `LexiTrace v2.0.0` implements post-hoc ASR segment editing (`transcript_dirty`, `needs_review`), note regeneration, `user_edited` translation guards, `ast` formula checking, and Provenance Keys, it does not implement an interactive pre-summarisation ASR verification pause gate prior to downstream note generation.

---

## 5. Academic Citation Verification Ledger

All citations included in the manuscript were individually verified via `search_web` during this audit:

| Citation Key | Verified Bibliographic Details | Verification Method |
|---|---|---|
| Radford et al. (2023) | *Robust Speech Recognition via Large-Scale Weak Supervision*, ICML 2023, PMLR Vol. 202, pp. 28492–28518 | `search_web` (verified) |
| Lewis et al. (2020) | Mike Lewis, Yinhan Liu, Naman Goyal, Marjan Ghazvininejad, Abdelrahman Mohamed, Omer Levy, Veselin Stoyanov, Luke Zettlemoyer, *BART: Denoising Sequence-to-Sequence Pre-training for Natural Language Generation, Translation, and Comprehension*, ACL 2020 | `search_web` (verified) |
| Chung et al. (2024) | Hyung Won Chung et al., *Scaling Instruction-Finetuned Language Models*, JMLR 2024, Vol. 25(70), pp. 1–53 (`arXiv:2210.11416`) | `search_web` (verified) |
| Yang et al. / Qwen Team (2024) | An Yang et al., *Qwen2.5 Technical Report*, `arXiv:2412.15115` (Dec 2024) | `search_web` (verified) |
| NLLB Team / Costa-jussà et al. (2024) | *Scaling neural machine translation to 200 languages*, *Nature*, Vol. 630, pp. 841–846 | `search_web` (verified) |
| Papi et al. (2025) | Sara Papi, Maike Züfle, Marco Gaido, Beatrice Savoldi, Danni Liu, Ioannis Douros, Luisa Bentivogli, Jan Niehues, *MCIF: Multimodal Crosslingual Instruction-Following Benchmark from Scientific Talks*, `arXiv:2507.19634` | `search_web` (verified) |
| Hernandez & Yang (2021) | Abner Hernandez & Seung Hee Yang, *Multimodal Corpus Analysis of Autoblog 2020: Lecture Videos in Machine Learning*, *SPECOM 2021*, Springer LNCS Vol. 12997, pp. 262–270 | `search_web` (verified) |
| Ruiz & Federico (2014) | Nick Ruiz & Marcello Federico, *Assessing the Impact of Speech Recognition Errors on Machine Translation Quality*, *Proceedings of AMTA 2014 (MT Researchers Track)*, pp. 261–274 (`2014.amta-researchers.20`) | `search_web` (verified) |
| Cohen (1960) | Jacob Cohen, *A Coefficient of Agreement for Nominal Scales*, *Educational and Psychological Measurement*, Vol. 20, pp. 37–46 | `search_web` (verified) |
| Landis & Koch (1977) | J. Richard Landis & Gary G. Koch, *The Measurement of Observer Agreement for Categorical Data*, *Biometrics*, Vol. 33(1), pp. 159–174 | `search_web` (verified) |
| McHugh (2012) | Mary L. McHugh, *Interrater reliability: the kappa statistic*, *Biochemia Medica*, Vol. 22(3), pp. 276–282 | `search_web` (verified) |
