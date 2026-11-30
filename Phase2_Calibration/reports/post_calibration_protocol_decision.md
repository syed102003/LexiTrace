# LexiTrace Post-Calibration Protocol Decision Memo
**Date:** 2026-11-30  
**Scope:** Governance and experimental protocol decision following long-lecture diagnostic calibration on **MIT `6.0002` Fall 2016 — *Lecture 4: Stochastic Thinking*** (`D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\`)  
**Upstream Evidence:** [calibration_audit_report.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/calibration_audit_report.md), [audit_correction_log.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/audit_correction_log.md), [calibration_execution_log.json](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/calibration_execution_log.json)  
**Decision Status:** **Main Study Held — Preliminary Screening & Separate Validation Required (Summariser Selection Provisional)**

---

## 1. Executive Decision

Do **not** launch downloads or pipeline runs for the provisional `30`-lecture MIT OCW main study under unmodified `Phase1_Baseline` alone, and do **not** treat the `6.0002` L04 calibration lecture as sufficient to validate a replacement summariser. Instead:
1. **Preserve `Phase1_Baseline/` completely frozen** as the unmodified **Condition 1 (Reference Baseline)**.
2. **Treat `6.0002` L04 strictly as a single diagnostic calibration case, not an independent validation set.** Passing screening checks on this lecture alone cannot validate or establish general suitability of any summariser.
3. **Require a two-stage gate before selecting Condition 2 for the main study:** (a) pass the six **preliminary screening criteria** on diagnostic case `6.0002` L04 (after documented model-rationale and offline/resource feasibility verification), **and** (b) verify performance on a **small, separate validation set of lectures** that is disjoint from `Phase2_Pilot`, disjoint from the main-study evaluation set, and never used to report main-study results.
4. **Keep summariser selection provisional:** Because a separate validation set is **not yet available**, **summariser selection remains strictly provisional**, and Condition 2 is not yet selected for main-study execution.
5. **Keep the `~30`-lecture main-study sample provisional** and **strictly separated** from `Phase2_Pilot`, diagnostic calibration (`6.0002` L04), and any future validation set.

---

## 2. Diagnostic Calibration Scope vs. Validation Limits

### 2.1 Established by Diagnostic Calibration (`N = 1` Case, `49.82 min` / `35` Chunks)
- **End-to-end offline execution & CPU runtime profile:** Frozen `Phase1_Baseline` (`Faster-Whisper large-v3` CPU `int8`, `google/flan-t5-base` `chunk_words=180`, `facebook/nllb-200-distilled-600M` `eng_Latn -> urd_Arab`) completed offline from `D:\LexiTrace\LexiTraceCache` in `8,249.07 s` total (`7,593.99 s` ASR [`2.54× RT`], `163.34 s` summarisation, `491.74 s` Urdu translation).
- **No input-token truncation bottleneck:** Exact token logging confirmed `0/35` truncated inputs in both summarisation (`74–315 <= 512` tokens) and translation (`4–278 <= 512` tokens).
- **Concrete ASR failure modes observed:** Direct WAV playback across `9` clip files (`8` distinct discrepancy cases) verified genuine Whisper errors (`"Oedipus rex is a tree..."` hallucination in Ch. `0`, `"betweenbed"` insertion in Ch. `15`, `"report"` for `"import"` in Ch. `6`, dropped off-mic audience remark in Ch. `29`, `"George Bach"` for `"George Box"` in Ch. `33`), alongside spoken-slip/homophone nuances (`Ch. 24` spoken `"hints"`, `Ch. 7` `"testRoll"`, `Ch. 27` `"One percent? Anna?"`).
- **Dominant bottleneck is greedy `google/flan-t5-base` (`do_sample=False`):** Across `35` chunks, `19/35` collapsed to `<= 15` words (`2–25` output tokens without hitting `max_new_tokens=256`), `9/35` suffered repetition loops (`6` at the `256`-token cap [`11, 14, 15, 16, 17, 20`] plus `3` below cap [`28, 30, 34`]), hallucinations/inversions recurred throughout, and `Chunk 23` emitted a semantic distortion (`circular wording`). Downstream `NLLB-200` hit `max_new_tokens=512` on `3/35` chunks (`11, 14, 16`) strictly from upstream English loop cascades, introduced standalone Urdu CS/polysemy errors (`function -> تقریب`, `argument -> دلیل`, `random -> بے ترتیب`, `die -> مرنے`, `random walk -> بے ترتیب چلنے`), and masked upstream summary errors behind fluent Urdu prose.

### 2.2 Epistemic Limits (Not Established)
- **Diagnostic case only — NOT an independent validation set:** `MIT 6.0002 Fall 2016 — Lecture 4` is a single STEM/CS diagnostic calibration case (`N = 1`). Any tuning, prompt exploration, or screening conducted against it risks overfitting to one lecture's domain, transcript cadence, and speaker profile; **it cannot serve as independent validation**.
- **Cannot validate general summariser suitability:** Passing checks on `6.0002` L04 alone **must not be described as validating or establishing general suitability** of a candidate summariser across disciplines, lecturers, acoustics, or chunk structures.
- **No formal ASR WER or quantitative MT score:** `0.9526` `difflib.SequenceMatcher` token similarity (`6,031` VTT vs `6,186` ASR tokens) against non-gold OCW accessibility captions is strictly an informal discrepancy screen — not WER and not ASR accuracy.
- **No multi-rater rubric / IAA:** Qualitative findings reflect a single-auditor inspection (`IAA = N/A`).

---

## 3. Protocol Decisions

### 3.1 Baseline Preservation & Provisional Two-Condition Architecture
- `Phase1_Baseline/` and `Phase2_Pilot/` remain **frozen and untouched** so methodological provenance and pilot comparability are preserved.
- In any future main study, the frozen `Phase1_Baseline` pipeline stays intact as **Condition 1 (Reference Baseline)** rather than being silently patched in place.
- Rather than scaling a known collapsing summariser across `~30` lectures (`~75+` CPU hours of ASR alone) only to evaluate unusable notes, LexiTrace plans to pair Condition 1 with a **second candidate summarisation condition (Condition 2)**.
- **Condition 2 is NOT yet selected:** No replacement summariser model or decoding setup is selected in this memo, and **until a separate validation set is available and evaluated, summariser selection remains strictly provisional**.

### 3.2 Preliminary Screening Criteria & Separate Validation Requirement

Selecting Condition 2 for the main study requires **two sequential gates**, preceded by a documented model-rationale and resource-feasibility check (parameter count, license, offline `D:\LexiTrace\LexiTraceCache` compatibility, CPU/RAM runtime budget, and determinism):

#### Stage A — Preliminary Screening on Diagnostic Case (`6.0002` L04)
The six metrics below serve strictly as **preliminary screening criteria** on the diagnostic calibration lecture (`6.0002` L04) to filter out visibly broken candidates early. **Passing all six preliminary criteria on `6.0002` L04 alone does NOT validate or establish general suitability of a summariser:**

| Preliminary Screening Criterion | Observable Screening Threshold (`6.0002` L04) | Baseline Calibration Comparison (`Phase1_Baseline`) |
| :--- | :--- | :--- |
| **1. Repetition-loop elimination** | **`0/35` chunks** enter decoder repetition loops (`0` generation-cap loops and `0` below-cap phrase loops). | Failed (`9/35` loops: `6` hitting `max_new_tokens=256`, `3` below cap) |
| **2. Hallucination / fabrication control** | **`0/35` chunks** invent non-existent procedural steps, flip numeric parameters, or fabricate assertions ungrounded in `ASR_SRC`. | Failed (e.g., 9-step list Ch. `15`, 4-step teaser Ch. `34`, wrong `58` count Ch. `29`, param flips Ch. `11, 26`) |
| **3. Technical concept retention** | Core concepts, definitions, formulas, and code examples present in each chunk's `ASR_SRC` are retained across substantive chunks; **`0` unmotivated `<= 15`-word semantic collapses** on dense technical segments. | Failed (`19/35` short collapses `<= 15w`, dropping stochastic process, `1-p`, `1/6^5`, independence counterexample, Box maxim) |
| **4. Input & output token-budget headroom** | **`0/35` truncated inputs** (`input_truncated = False`) and **`0/35` forced generation-cap mid-sentence cutoffs** (`hit_max_new_tokens = False`) at verified budget settings. | Input OK (`0/35`); Output failed (`6/35` cap hits driven by loops) |
| **5. Downstream NLLB-200 stability** | **`0/35` upstream-triggered NLLB repetition loops or `512`-cap hits**, and generated English notes remain syntactically well-formed below NLLB's `512`-token input ceiling. | Failed (`3/35` cap hits at `513` tok; `3/35` below-cap cascades on `15, 17, 20`) |
| **6. Offline & hardware feasibility** | Verified offline loading strictly from `D:\LexiTrace\LexiTraceCache` with measured CPU/GPU runtime compatible with multi-lecture budgets and `D:` disk headroom. | Passed offline/CPU budget (`163.34 s` sum) |

*(Note: Downstream NLLB-200 terminology polysemy — e.g., `function`, `argument`, `random`, `die` — must also be tracked explicitly as a separate stage variable rather than conflated with summariser behavior.)*

#### Stage B — Mandatory Separate Validation Set (Required Before Selecting Condition 2)
Before selecting Condition 2 for the main study, any candidate that passes Stage A preliminary screening on `6.0002` L04 must be evaluated on a **small, separate validation set of lectures** satisfying **all three isolation conditions**:
1. **Not part of `Phase2_Pilot`:** Excluded entirely from `MCIF-ST` pilot data.
2. **Not part of the main-study evaluation set:** Disjoint from the `~30` main-study MIT OCW evaluation lectures.
3. **Not used to report main-study results:** Results from the separate validation set govern pre-study model selection only and are never pooled into or reported as main-study outcome figures.

**Provisional Selection Status:** A separate validation set meeting these three criteria is **not yet available**. Accordingly, **summariser selection remains strictly provisional**, and no candidate model may be treated as validated or finalized for main-study execution until Stage B completes.

### 3.3 Provisional Sample Size & Strict Corpus Partitioning
- **Provisional `~30`-lecture target:** The 30-lecture MIT OCW target remains **provisional** until Stage A + Stage B finish and per-lecture total compute/storage cost is verified against `D:` free space.
- **Strict four-way partition across study stages (zero data leakage):**
  1. **Pilot partition (`Phase2_Pilot`):** `MCIF-ST` remains strictly methodological pilot data.
  2. **Diagnostic calibration partition (`6.0002` L04):** `MIT 6.0002 Fall 2016 — Lecture 4: Stochastic Thinking` (`D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\`) serves strictly as a single diagnostic calibration case (excluded from the `30` provisional main-study lectures and never used as an independent validation set or pooled into main-study results).
  3. **Separate validation partition (to be assembled before Condition 2 selection):** A small held-out set of lectures outside `Phase2_Pilot` and outside the main-study evaluation set, used solely to confirm Condition 2 suitability and never included in reported main-study results. *(Not yet available; summariser selection remains provisional until established and evaluated.)*
  4. **Main-study evaluation partition (`~30` lectures):** The provisional `30` selected MIT OCW lectures remain untouched (no downloads, no ASR/summarisation/translation runs, and no silent alterations to the selection/reserve list or the documented `RES.6-007` L14/L15 note).

---

## 4. Immediate Next Steps (Prior to Any Main-Study Execution)

1. **Candidate feasibility review (provisional):** Document candidate summarisation models/decoding configurations, licenses, offline `D:\LexiTrace\LexiTraceCache` storage footprints, and CPU runtime expectations without locking in a choice prematurely.
2. **Stage A preliminary screening on diagnostic case (`6.0002` L04):** Test provisional candidate(s) on `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\working\6.0002_L04\` against all six preliminary screening criteria, keeping `Phase1_Baseline/` and `results\6.0002_L04\asr_natural\` untouched.
3. **Assemble and evaluate a separate validation set (Stage B):** Identify and process a small, independent validation set disjoint from `Phase2_Pilot` and the main-study evaluation set before making a non-provisional Condition 2 selection (meanwhile keeping main-study corpus untouched).
4. **Protocol freeze:** Freeze Condition 1 (Reference Baseline), validated Condition 2, NLLB tracking, and formal annotation rubric only after Stage B confirms suitability.
