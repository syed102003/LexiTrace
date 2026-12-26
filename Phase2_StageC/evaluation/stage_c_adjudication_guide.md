# LexiTrace Stage C — Human Adjudication Guide (`12`-Lecture Stratified IRR Subset)

## 1. Purpose & Integrity Rules
This guide governs human adjudication of all inter-rater disagreements between **Rater 1** (30-lecture primary annotator) and **Rater 2** (independent blinded rater across the `12` stratified IRR lectures: `2` per course across `6` MIT OCW courses).

**Mandatory Preservation Rules:**
1. **Never overwrite** `rater1_*`, `rater2_*`, `source_text`, `summary_text`, `translation_hi_text`, or `translation_ur_text`.
2. Populate **only** `adjudicated_*` fields (`adjudicated_summary_status` through `adjudicated_notes`) for rows listed in the disagreement sheet exported by `compute_stage_c_irr.py`.
3. Retain original pre-adjudication IRR metrics (`Cohen's kappa`, raw % agreement, confusion matrices) alongside the final consolidated post-adjudication dataset.

---

## 2. Standard Adjudication Decision Rules

1. **English `summary_status` Granularity (`Preserved` vs `Partially_preserved` vs `Omitted`):**
   - Check whether the omitted detail is an **essential component/condition/mechanism** of `target_concept` (`Partially_preserved`) versus harmless stylistic detail (`Preserved`). Bare keyword mentions remain `Omitted`.
2. **Self-Corrections & Flagged ASR Spans (`ASR_VERIFICATION_REQUIRED`):**
   - Inspect `audio_16k_mono.wav` at `audio_timestamp` before adjudicating suspected ASR defects. If `Qwen2.5-1.5B-Instruct` echoed a flagged ASR token faithfully without worsening it, do not mark `summary_status = Distorted`; record the defect in `asr_status` and `error_origin_stage = ASR`.
3. **Locked Symbolic + Numeric Rule (`adjudicated_summary_numerical_error`):**
   - Mark `True` for **both** concrete value/bound corruptions **and** symbolic/algebraic role swaps, numerator/denominator inversions, or scalar/matrix type errors (consistent with consolidated Stage B adjudication).
4. **Hindi & Urdu Decoupling (`translation_fidelity` vs `end_to_end_correctness`):**
   - Verify Hindi (`hin_Deva`) and Urdu (`urd_Arab`) independently against `summary_text` first (`E -> T`): if `summary_text` stated a distorted claim and `T` rendered that distortion accurately, adjudicate `translation_fidelity = Faithful`, `end_to_end_correctness = Distorted_Meaning`, `error_origin_stage = Summarisation`, `is_propagated = True`.
   - Use `adjudicated_hi_trans_num_polarity_error = True` / `adjudicated_ur_trans_num_polarity_error = True` strictly for arithmetic, operator, or negation/polarity errors **introduced or worsened at translation (`E -> T`)**.
5. **Adjudication Notes Requirement:**
   - Every adjudicated row must record concise verbatim evidence from `source_text`, `summary_text`, `translation_hi_text`/`translation_ur_text`, or verified audio playback in `adjudicated_notes`.
