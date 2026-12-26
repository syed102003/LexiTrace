# LexiTrace Stage C — Concept, Summarisation & Multilingual Translation Annotation Rubric

## 1. Study Design & Partitioning
- **Corpus:** `30` held-out MIT OCW primary lectures (`C01`–`C30`; `6` courses × `5` lectures, `10` per broad domain) processed through the **frozen Stage C pipeline**: `Faster-Whisper large-v3` (`cuda`, `float16`) $\rightarrow$ `180`-word chunks $\rightarrow$ `Qwen/Qwen2.5-1.5B-Instruct` (`cuda`, `float16`, prompt `bf05deba60`, `do_sample=False`, `max_new_tokens=256`) $\rightarrow$ `facebook/nllb-200-distilled-600M` (`eng_Latn -> hin_Deva` and `eng_Latn -> urd_Arab`, `num_beams=1`, `do_sample=False`, `max_new_tokens=512`).
- **Dual-Rater Coverage:**
  - **Primary Rater (`Rater 1`):** Evaluates all **`30`** lectures (`C01`–`C30`).
  - **Independent Second Rater (`Rater 2`):** Evaluates a pre-registered stratified subset of **`12` lectures (`2` per course)**: `C03, C05` (`6.0001`); `C08, C10` (`6.0002`); `C13, C15` (`6.041`); `C18, C20` (`18.404J`); `C23, C25` (`RES.6-007`); `C28, C30` (`6.003`).
- **Strict Blinding Rule:** Rater 2 receives only `stage_c_rater2_irr_blinded_sheet.csv` (excluding all `rater1_*` and `adjudicated_*` fields) and must annotate independently without inspecting Rater 1 scores.

---

## 2. Stage 0 & Stage 1: Audio-Anchored Concept Inventory & ASR Attribution

Extract **`8–12` locked concepts per lecture** (`~240–360` total) from `audio_16k_mono.wav` + `asr.json` (+ non-gold `vtt` only as an alignment aid) **before viewing** `summary_en.json`, `translation_hi.json`, or `translation_ur.json`:
- **`concept_type`:** `Technical` (domain terminology, named method/model, equation/bound, numerical trace, causal proposition) vs. `Ordinary` (non-technical setup/control claim).
- **`criticality`:** `Critical` (essential to the chunk's main technical thesis/derivation) vs. `Supporting`.
- **`asr_provenance_flag`:** Mark `Clean ASR`, minor notes, or `ASR_VERIFICATION_REQUIRED: ...` whenever `source_text` contains suspected ASR misrecognition or spoken slips verified against WAV audio.
- **`asr_status` (`Audio -> ASR`):** `Preserved` | `Distorted_Phonetic` | `Distorted_Semantic` | `Omitted` | `Hallucinated`.

---

## 3. Stage 2: English Summarisation Fidelity (Identical to Stage B)

Assign **exactly one** of the five Stage B nominal categories (`summary_status`):

| Label | Operational Definition |
| :--- | :--- |
| **`Preserved`** | Retains core technical meaning, key terms/symbols, logical conditions, and mathematical/numerical relationships in `target_concept` (as present in `source_text`) without distorting facts or reversing qualifiers. |
| **`Partially_preserved`** | Captures part of `target_concept` accurately without false claims, **but** omits an essential component, condition, contrast, parameter, worked outcome, or technical label. |
| **`Omitted`** | Target concept is absent from `summary_text`, or only generic topic keywords/framing appear without any substantive conceptual distinction or mechanism. |
| **`Distorted`** | Corrupts, contradicts, reverses, or garbles `target_concept` or its supporting facts in `source_text` (e.g., flipped quantifiers/conditions, swapped variables/matrices, garbled equations, conflated cases/numbers). |
| **`Unsupported`** | Introduces substantive claims, definitions, rules, procedures, or equations **not grounded in `source_text`** (external/fabricated textbook content). |

### Tie-Breaking Rules (Locked from Stage B)
1. **`Distorted` overrides `Partially_preserved`** when a summary captures part of a concept correctly **and** corrupts a key condition, equation, or value.
2. **`Unsupported` vs. `Distorted`:** Use `Unsupported` for claims/definitions imported from outside `source_text`; use `Distorted` for corrupted transformations of text present in `source_text`.
3. **`Omitted` vs. `Partially_preserved`:** Bare topic mentions without conceptual mechanism/distinction are `Omitted`.
4. **Fair Evaluation Under `ASR_VERIFICATION_REQUIRED`:** Do not penalize `summary_text` merely for echoing a flagged ASR misrecognition verbatim if the chunk relationship is otherwise faithfully preserved; record the upstream ASR fault in `asr_status` and `error_origin_stage`.

### Binary `summary_numerical_error` (`True` / `False`, Locked Stage B Adjudicated Rule)
- **`True`**: `summary_text` alters, fabricates, or mathematically invalidates **either** (a) a concrete numeric value/count/bound/dimension (`m × n`), **or** (b) an algebraic/symbolic role, variable/matrix swap (`U`/`V`), numerator/denominator inversion, missing domain index/tilde, or scalar-vs.-matrix mislabeling.
- **`False`**: No numeric or symbolic corruption introduced in `summary_text` (including clean omissions).

---

## 4. Stage 3: Separate Hindi (`hin_Deva`) & Urdu (`urd_Arab`) Translation Evaluation

Evaluate **Hindi** (`hi_*`) and **Urdu** (`ur_*`) independently on **stage-local fidelity (`E -> T`)** before judging **end-to-end correctness (`A -> T`)**, using fluent script inspection (never automated back-translation alone):

### 4.1 Stage-Local Translation Fidelity (`hi_translation_fidelity` / `ur_translation_fidelity`)
*(Measures strictly whether `T` accurately translates what English `E` actually wrote, even if `E` itself contained an upstream error.)*

| Permitted Label | Operational Definition |
| :--- | :--- |
| **`Faithful`** | Accurately translates the semantic, technical, and mathematical content present in `summary_text` into Hindi/Urdu. *(Must still be coded `Faithful` when `T` faithfully translates an upstream error in `E`!)* |
| **`Terminology_Drift`** | Core proposition remains intelligible, **but** technical English terminology suffers domain-sense drift or literal calque (e.g., `function` $\rightarrow$ ceremony, `argument` $\rightarrow$ debate, `seed` $\rightarrow$ botanical seed, `factorial` $\rightarrow$ factors, `random walk` $\rightarrow$ disorderly walking). |
| **`Mistranslated`** | Translation reverses, corrupts, or breaks syntax/logic/polarity relative to `summary_text` (e.g., `"1 minus X"` $\rightarrow$ `"less than 1"`, wrong subject/negation, wrong technical referent such as `die` $\rightarrow$ `"deer"`/`"to die"` changing statement meaning). |
| **`Omitted_in_T`** | English summary `summary_text` expressed the concept, **but** the Hindi/Urdu output dropped that sentence, clause, or concept entirely. |
| **`Untranslated_Copy`** | Target technical term, phrase, or clause from `summary_text` is left untranslated/untransliterated in raw English ASCII where translation/contextual rendering was required, impairing target-language comprehension. *(Note: standard code identifiers such as `random.choice` or mathematical symbols like `O(n)` kept intact are NOT errors.)* |
| **`N/A_Omitted_in_E`** | Mandatory code when `summary_status == "Omitted"` and no trace of the concept exists in `summary_text`. |

### 4.2 Independent Translation Numerical / Polarity Error (`hi_trans_num_polarity_error` / `ur_trans_num_polarity_error`: `True` / `False`)
- **`True`**: Hindi/Urdu translation introduces a **new** numeric alteration, dropped digit, arithmetic-operator distortion (`1 - p` $\rightarrow$ `< 1`), inequality reversal, or negation/polarity flip (`causal non-determinism` $\rightarrow$ `causeless determinism`) not already present in `summary_text`.

### 4.3 Lexical / Failure Mechanism Tag (`hi_lexical_error_type` / `ur_lexical_error_type`)
Allowed values: `None`, `Polysemy_Calque`, `Sentence_Omission`, `Untranslated_Token`, `Grammar_Agreement`, `Polarity_Inversion`, `Symbolic_Corruption`, `Other`.

### 4.4 End-to-End Correctness (`A -> T`), Error Origin & Propagation
- **`hi_end_to_end_correctness` / `ur_end_to_end_correctness`:** `Correct` | `Partially_Correct` | `Distorted_Meaning` | `Omitted` (evaluated against verified original audio meaning `A` for the target concept; must be `Omitted` whenever `translation_fidelity == "N/A_Omitted_in_E"`).
- **`hi_error_origin_stage` / `ur_error_origin_stage`:** `None` | `ASR` | `Summarisation` | `Translation` | `Multiple_Compounded` (earliest stage where semantic loss/corruption entered).
- **`hi_is_propagated` / `ur_is_propagated` (`True` / `False`):** `True` when a downstream stage carries forward or compounds an upstream error (`Translation Fidelity = Faithful` paired with `End-to-End = Distorted_Meaning` or `Omitted` due to upstream `ASR`/`Summarisation` fault).
