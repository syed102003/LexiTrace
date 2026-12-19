# Stage A Condition 4 Quality Audit: `Qwen/Qwen2.5-1.5B-Instruct`

**Calibration Scope:** **Single-lecture calibration results ONLY** — MIT `6.0002` Fall 2016, *Lecture 4: Stochastic Thinking* (`35` identical `180`-word chunks; `N = 65` tracked technical concepts). These findings are diagnostic calibration evidence and **must not be presented as validated main-study findings**.

**Audited Files (Verified Read-Only):**
- **Outputs:** `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\6.0002_L04\cond4_qwen25_1_5b_instruct\summary_en.json`
- **Execution Log:** `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\cond4_qwen25_1_5b_instruct_log.json`
- **Source Archive:** `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\cond4_qwen25_results.zip`
- **Machine-Readable Audit Artifacts:**
  - Concept-level CSV (`65` rows): [stage_a_condition4_qwen_concepts.csv](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/stage_a_condition4_qwen_concepts.csv)
  - Chunk-level CSV (`35` rows): [stage_a_condition4_qwen_chunks.csv](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/stage_a_condition4_qwen_chunks.csv)
  - Audit generator script: [audit_four_conditions.py](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/scripts/audit_four_conditions.py)

---

## 1. Execution & Input Parity Verification

| Verification Check | Verified Result |
| :--- | :--- |
| **Execution Mode & Status** | `FULL_RUN` / `COMPLETED_SUMMARISE_ONLY` (`translation_enabled = false`) |
| **Hardware & Precision** | Google Colab `Tesla T4` (`14.56 GiB` VRAM), `CUDA`, `torch.float16` (`FP16`) |
| **Chunk Count & Ordering** | `35 / 35` chunks (`0`–`34`), zero missing/empty summaries |
| **Source Parity (`asr.json` & C1)** | `100%` exact `source_text` match across all `35` chunks |
| **Input `SHA-256` Check** | `7e625b32fe34e67b5b5cd93682510d1c91f39a2537bd5cb6adfd924a44198044` (exact match) |
| **Prompt & Decoding** | `qwen_chat_template_system_user` (`prompt_hash = bf05deba60`); `do_sample=False`, `min_new_tokens=null`, `max_new_tokens=256`, `repetition_penalty=1.0` |
| **Model Load Time / Inference Time** | `14.89 s` load + `62.37 s` inference (`77.26 s` combined; `1.782 s/chunk` mean inference) |
| **GPU VRAM (Measured)** | After load: `2,945.28 MiB` allocated (`3,134.00 MiB` reserved); Peak: `2,994.20 MiB` allocated (`3,186.00 MiB` reserved) |
| **CPU Host RAM** | Not separately logged inside Colab execution log |
| **Input / Output Token Telemetry** | `0 / 35` truncated (`max 427 <= 2,048`; `13,746` total input tokens); `1,496` generated tokens (`13`–`115` per chunk); `35 / 35` `natural_eos`; `0 / 35` cap hits or forced cutoffs |
| **Automated Warning Flags (Not Accuracy)** | `4 / 35` heuristic repetition signals (`Ch 10, 12, 13, 23`); `4 / 35` short `<= 15w` (`Ch 7, 11, 16, 34`); `0 / 35` missing terminal punctuation; `0` runtime warnings |

---

## 2. Methodological Separation: Automated Flags vs. Concept Accuracy

Automated heuristics **did not predict** Condition 4's real factual failures:
- **Repetition flags (`4 / 35`: Chunks `10, 12, 13, 23`):** All `4` were benign repeated domain phrases (`"probability of an event"`, `"probability of one team winning"`, `"probability of"`, `"two people"` / `"formula"`), **not** decoder loops.
- **Short collapses `<= 15w` (`4 / 35`: Chunks `07, 11, 16, 34`):** Chunk `34` (`10w`) accurately summarized a `23w` closing remark. Chunks `07` (`14w`), `11` (`13w`), and `16` (`14w`) were genuine over-compression failures that stripped worked examples (`testRoll`, `P(A and B)=0.2`) and loop architecture (`outer/inner loop`).
- **Silent high-risk failures missed by heuristics:** Condition 4's worst mathematical and conceptual distortions (`Ch 19`, `Ch 20`, `Ch 22`, `Ch 25`, `Ch 04`, `Ch 14`) had **`0` repetition flags, `0` cap hits, `0` incomplete endings, and `natural_eos = True`**.

---

## 3. Manual Concept-Level Audit (`N = 65` Reference Concepts)

Evaluated strictly against the frozen reference concepts and definitions in `stage_a_three_condition_concepts.csv` (without modifying C1–C3):

| Accuracy Category | Reference CSV Status | Count (`N = 65`) | Percentage |
| :--- | :--- | :---: | :---: |
| **Accurate** | `Preserved` | **`20 / 65`** | **`30.77%`** |
| **Partial** | `Partially_preserved` | **`28 / 65`** | **`43.08%`** |
| *Combined Retained (Accurate + Partial)* | `Preserved + Partially_preserved` | *`48 / 65`* | *`73.85%`* |
| **Omitted** | `Omitted` | **`10 / 65`** | **`15.38%`** |
| **Distorted** | `Distorted` | **`7 / 65`** | **`10.77%`** |
| **Hallucinated / Replaced** | `Hallucinated` | **`0 / 65`** | **`0.00%`** |
| *Total Corrupt (Distorted + Hallucinated)* | `Distorted + Hallucinated` | *`7 / 65`* | *`10.77%`* |

### Distorted Concepts Breakdown (`7 / 65`)
1. **`C04_1` (Ch `04`):** Invents external concepts (*"difference between subjective and objective probabilities"*, *"subjective nature of the decision"*), misframes shaken covered coins as *"will land heads or tails"*, projects subjective reasoning onto ASR `"Indians fan"`, and drops `HH/TT/HT` outcomes.
2. **`C12_2` (Ch `12`):** Changes *"both winning"* (`7/8 * 6/8`) into *"probability of one team winning a game"* and omits the multiplication.
3. **`C14_2` (Ch `14`):** Falsely claims the die code *"simulates rolling a die multiple times to check for independent events"* (the lecture simulates dice simply because dice are easier than football) and drops `goal = five ones`, length `5`, `1,000` trials.
4. **`C19_2` (Ch `19`):** **Severe numerical error** — converts *"three 0's and 1, 2, 8, 6"* (`0.0001286`) into **`"a true probability of 3/10"`** (`0.3`, off by `~2,333×`).
5. **`C20_1` (Ch `20`):** Conflates the `1,000`-trial sample estimate with true probability (*"The probability of getting 5, 1's in a sequence is 0"*), erasing the core *actual vs. sample probability* distinction.
6. **`C22_2` (Ch `22`):** Weakens mathematical certainty (probability **`1`** for `n = 367` people by the Pigeonhole Principle) to **`"is very high"`** and drops the pigeonhole principle.
7. **`C25_1` (Ch `25`):** **Numerical hallucination** — retains `0.11` for `N = 10`, but fabricates **`"0.97"`** for `100` people (source states sample `1` vs. actual `.9999...`).

### Omitted Concepts Breakdown (`10 / 65`)
- `C02_1` (Ch `02`): `6.0002` divergence from functional CS determinism.
- `C05_2` (Ch `05`): `stochastic process` definition.
- `C07_3` (Ch `07`): `testRoll(n=5)` and five-1s query (`14w` short summary).
- `C09_2` (Ch `09`): Equiprobability of specific `5`-roll sequences (`5,3,4,2,1` vs `1,1,1,1,1`).
- `C11_2` (Ch `11`): Worked example `P(A)=0.5, P(B)=0.4 -> 0.2` (`13w` short summary).
- `C16_1` (Ch `16`): Outer/inner Monte Carlo loop pattern & division (`14w` short summary).
- `C19_1` (Ch `19`): Multi-seed debugging practice with `random.seed`.
- `C25_2` (Ch `25`): Parameter extension from `k = 2` to `k = 3` shared birthdays.
- `C28_2` (Ch `28`): Obstetrician holiday labor-induction hypothesis (replaced with *"due to specific reasons"*).
- `C33_1` (Ch `33`): George Box maxim (*"all models are wrong, but some are useful"*, ASR `"George Bach"`).

---

## 4. Chunk-Level Error Analysis (`N = 35` Chunks)

| Chunk-Level Manual Error Dimension | Count (`N = 35`) | Affected Chunks |
| :--- | :---: | :--- |
| **Numerical errors / misrepresentations** | **`4 / 35` (`11.43%`)** | `Ch 19` (`3/10`), `Ch 20` (prob=`0`), `Ch 22` (`1` → `"very high"`), `Ch 25` (`0.97`) |
| **Hallucinations / unsupported claims** | **`5 / 35` (`14.29%`)** | `Ch 04` (subjective/objective), `Ch 14` (check independence), `Ch 19` (`3/10`), `Ch 23` (proof *"is provided"*), `Ch 25` (`0.97`) |
| **Conceptual / causal / framing distortions** | **`10 / 35` (`28.57%`)** | `Ch 00, 04, 12, 14, 19, 20, 22, 23, 25, 27` |
| **Missing technical explanation / detail** | **`31 / 35` (`88.57%`)** | All except `Ch 08, 15, 21, 34` (reflects concise `1,167`-word style dropping proofs, examples, or caveats) |
| **Lead-bias truncation** | **`0 / 35` (`0.00%`)** | None (processes full `180`-word span, unlike BART `31/35`) |

Notable additional chunk-level observations:
- **Chunk `23` contradiction:** Correctly preserves `1 - P(no two share)` and `1..366` range (omitting `366!`, `numPeople`, `numSame`), but falsely asserts *"The proof of the formula's accuracy is provided"* when the lecturer explicitly skips it (*"you can trust me"*).
- **Chunk `27` causal slip:** States *"Changing the code from two to three results in invalid syntax"* (mixing up the parameter edit with a real-time typing typo) and drops `n = 100` for `0.99` vs `0.63`.
- **Where Qwen outperformed C1–C3 cleanly:** Recovered all `3` morals in **Chunk `21`** (`31w`), captured `N = 10, 20, 40, 100` + `import math` in **Chunk `24`**, preserved the `0.6 -> 0.75` empirical shift in **Chunk `31`**, summarized the full trial loop + division concisely in **Chunk `15`** (`16w`), and cleanly ignored ASR defects in **Chunk `00`** (dropped phantom `"created by a man named Oedipus"`), **Chunk `06`** (fixed `"report"` → `"import random"`), and **Chunk `15`** (skipped `"betweenbed"`).

---

## 5. ASR Non-Gold Provenance Caveats

- All evaluations compare Condition 4 against `asr.json` `source_text` (`Faster-Whisper large-v3`). Known ASR defects remain annotated separately (`Ch 00` Oedipus insertion, `Ch 06` `"report"`, `Ch 15` `"betweenbed"`, `Ch 24` `"hints"`, `Ch 27` `"Anna"`, `Ch 29` dropped TA remark, `Ch 33` `"George Bach"`) alongside unverified spans (`AUDIO_VERIFICATION_REQUIRED` such as `"801"`, `"Indians fan"`, `"6041"`, `"3, 0 is 1, 2"`, `"6-triple-0-1-600"`).
- Qwen avoided repeating ASR `"created by a man named Oedipus"`, `"report random"`, and `"betweenbed"`, silently corrected `"every effect is a cause"` (`Ch 02`) to `"every effect has a cause"`, and skipped `"George Bach"` (`Ch 33`), though it retained `"Indians fan"` (`Ch 04`) and reinterpreted `"three 0's and 1, 2, 8, 6"` (`Ch 19`) disastrously as `"3/10"`.
