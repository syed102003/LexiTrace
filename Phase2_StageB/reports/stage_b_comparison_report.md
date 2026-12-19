# Stage B Comparative Concept-Preservation Audit (`C2` vs. `C4`)

> **Epistemic Scope:** **Stage B Model-Selection / Development Set ONLY** (`N = 4` non-overlapping MIT OCW lectures, `112` identical `180`-word chunks, `N = 49` pre-locked technical concepts). These results are qualitative screening and feasibility evidence—**not** an independent validation set and **not** main-study findings.

---

## 1. Audited Conditions, Inputs & Artifacts

- **Candidate `C2` (`google/flan-t5-large`):** Local CPU (`Ryzen 5 4500U`, `float32`), `do_sample=False`, `num_beams=2`, `no_repeat_ngram_size=3`, `max_input_tokens=512`, `max_new_tokens=256`, Phase 1 prompt (`d5996e0c97`).
- **Candidate `C4` (`Qwen/Qwen2.5-1.5B-Instruct`):** Google Colab `Tesla T4` (`CUDA float16`), `do_sample=False` (greedy), `min_new_tokens=None`, `max_new_tokens=256`, `repetition_penalty=1.0`, ChatML prompt (`bf05deba60`).
- **Input Parity:** All `112` chunks (`B1`: `37`, `B2`: `34`, `B3`: `31`, `B4`: `10`) are verified `100%` identical between `C2` and `C4` against `asr_cuda_t4/asr.json` and `chunks_input.json`.
- **Deliverables:**
  - Pre-locked concept inventory (`49` concepts): [stage_b_concept_inventory.csv](file:///D:/LexiTrace/StageB/results/stage_b_concept_inventory.csv)
  - Concept-level paired audit (`49` rows): [stage_b_concept_audit.csv](file:///D:/LexiTrace/StageB/results/stage_b_concept_audit.csv)
  - Chunk-level audit (`112` rows): [stage_b_chunk_audit.csv](file:///D:/LexiTrace/StageB/results/stage_b_chunk_audit.csv)
  - Summary comparison table (`B1–B4` + `ALL`): [stage_b_comparison_summary.csv](file:///D:/LexiTrace/StageB/results/stage_b_comparison_summary.csv)
  - Blinded dual-rater sheet (`98` items, pending Rater 2): [stage_b_dual_rater_annotation_sheet.csv](file:///D:/LexiTrace/StageB/results/stage_b_dual_rater_annotation_sheet.csv)
  - Machine-readable bundle & key: [stage_b_comparison_audit.json](file:///D:/LexiTrace/StageB/results/stage_b_comparison_audit.json)
  - Audit script (with `compute_cohens_kappa()`): [audit_stage_b.py](file:///D:/LexiTrace/StageB/scripts/audit_stage_b.py)

---

## 2. Automated Telemetry (Separated From Quality & Confounded by Hardware)

| Lecture | Cond. | Hardware / Precision | Chunks | Inference Time | Model Load | Peak Memory | Output Words | Cap Hits | Short `<= 15w` | Heuristic Rep Flags | Incomplete Punct |
| :---: | :---: | :--- | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| **`B1`** | `C2` | CPU `fp32` | `37` | `1,011.19 s` | `14.376 s` *(shared)* | `3,585.77 MiB` RSS | `2,105` | `0` | `5` | `6` | `5` |
| **`B1`** | `C4` | T4 `fp16` | `37` | `69.70 s` | `99.004 s` *(shared)* | `2,993.80 MiB` GPU | `1,477` | `0` | `4` | `20` | `0` |
| **`B2`** | `C2` | CPU `fp32` | `34` | `1,120.56 s` | `14.376 s` *(shared)* | `3,204.35 MiB` RSS | `1,951` | `0` | `3` | `10` | `5` |
| **`B2`** | `C4` | T4 `fp16` | `34` | `62.83 s` | `99.004 s` *(shared)* | `2,994.99 MiB` GPU | `1,323` | `0` | `3` | `17` | `1` *(formula `Vᵀ`)* |
| **`B3`** | `C2` | CPU `fp32` | `31` | `1,260.21 s` | `14.376 s` *(shared)* | `3,145.19 MiB` RSS | `2,104` | `0` | `0` | `11` | `9` |
| **`B3`** | `C4` | T4 `fp16` | `31` | `65.61 s` | `99.004 s` *(shared)* | `2,992.77 MiB` GPU | `1,396` | `0` | `2` | `11` | `0` |
| **`B4`** | `C2` | CPU `fp32` | `10` | `197.37 s` | `14.376 s` *(shared)* | `3,120.92 MiB` RSS | `494` | `0` | `1` | `0` | `1` |
| **`B4`** | `C4` | T4 `fp16` | `10` | `20.14 s` | `99.004 s` *(shared)* | `2,993.41 MiB` GPU | `418` | `0` | `3` | `3` | `1` |
| **`ALL`** | **`C2`** | **CPU `fp32`** | **`112`** | **`3,589.33 s`** | **`14.376 s`** | **`3,585.77 MiB` RSS** | **`6,654`** | **`0`** | **`9`** | **`27`** | **`20`** |
| **`ALL`** | **`C4`** | **T4 `fp16`** | **`112`** | **`218.28 s`** | **`99.004 s`** | **`2,994.99 MiB` GPU** | **`4,614`** | **`0`** | **`12`** | **`51`** | **`2`** |

*Hardware caveat:* `C4` ran on Colab `Tesla T4` (`CUDA fp16`) because local CPU execution hit Windows commit limits (`WinError 1455` safety stop in Stage A), whereas `C2` ran locally on CPU (`Ryzen 5 4500U`, `fp32`). Runtime differences combine GPU vs. CPU hardware and precision with model speed, and C4 heuristic repetition flags reflect repeated technical terms (`x_1(n)`, `heuristic`, `matrix`), not decoder loops (`112/112` `natural_eos` in both conditions).

---

## 3. Human-Verified Concept Preservation (`N = 49` Locked Concepts)

All `49` technical concepts (`B1`: `13`, `B2`: `14`, `B3`: `12`, `B4`: `10`) were locked directly from `asr.json` source spans before inspecting any `C2` or `C4` output.

### Overall Aggregate (`N = 49` Concepts Across `B1–B4`)

| Outcome Category | `C2` (`flan-t5-large`) | `C4` (`Qwen2.5-1.5B-Instruct`) | Direction |
| :--- | :---: | :---: | :--- |
| **Accurately preserved** (`Preserved`) | **`10 / 49` (`20.41%`)** | `9 / 49` (`18.37%`) | `C2` slightly higher (`+2.04 pp`) |
| **Partially preserved** (`Partially_preserved`) | `20 / 49` (`40.82%`) | `19 / 49` (`38.78%`) | Nearly tied |
| **Combined Retained** (`Accurate + Partial`) | **`30 / 49` (`61.22%`)** | `28 / 49` (`57.14%`) | `C2` higher (`+4.08 pp`) |
| **Omitted** (`Omitted`) | `11 / 49` (`22.45%`) | **`7 / 49` (`14.29%`)** | `C4` omits less (`-8.16 pp`) |
| **Distorted** (`Distorted`) | **`8 / 49` (`16.33%`)** | `13 / 49` (`26.53%`) | **`C4` distorts substantially more (`+10.20 pp`)** |
| **Unsupported / hallucinated** (`Unsupported`) | **`0 / 49` (`0.00%`)** | `1 / 49` (`2.04%`) | `B4_C07` external algebra rule in `C4` |
| **Total Corrupt** (`Distorted + Unsupported`) | **`8 / 49` (`16.33%`)** | **`14 / 49` (`28.57%`)** | **`C2` safer by `12.24 pp`** |
| **Target Numerical / Symbolic Errors** *(tracked separately)* | **`4 / 49` (`8.16%`)** | **`6 / 49` (`12.24%`)** | `C4` higher error rate in `B2–B4` math |

### Per-Lecture Concept Breakdown

| Lecture | `N` | Cond. | Accurate | Partial | Retained (`Acc+Part`) | Omitted | Distorted | Unsupported | Numerical Errors |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`B1`** (`6.034` AI Search) | `13` | `C2` | `3` (`23.08%`) | `6` (`46.15%`) | **`9` (`69.23%`)** | `3` (`23.08%`) | **`1` (`7.69%`)** | `0` | `0` |
| **`B1`** (`6.034` AI Search) | `13` | `C4` | `4` (`30.77%`) | `3` (`23.08%`) | `7` (`53.85%`) | `2` (`15.38%`) | **`4` (`30.77%`)** | `0` | `0` |
| **`B2`** (`18.065` SVD) | `14` | `C2` | **`3` (`21.43%`)** | `7` (`50.00%`) | **`10` (`71.43%`)** | `1` (`7.14%`) | `3` (`21.43%`) | `0` | `2` |
| **`B2`** (`18.065` SVD) | `14` | `C4` | `1` (`7.14%`) | `6` (`42.86%`) | `7` (`50.00%`) | `2` (`14.29%`) | **`5` (`35.71%`)** | `0` | **`4`** |
| **`B3`** (`RES.6-008` DSP) | `12` | `C2` | **`4` (`33.33%`)** | `4` (`33.33%`) | `8` (`66.67%`) | `4` (`33.33%`) | **`0` (`0.00%`)** | `0` | `0` |
| **`B3`** (`RES.6-008` DSP) | `12` | `C4` | `2` (`16.67%`) | `7` (`58.33%`) | **`9` (`75.00%`)** | `1` (`8.33%`) | `2` (`16.67%`) | `0` | `1` |
| **`B4`** (`8.04` QM Linearity) | `10` | `C2` | `0` (`0.00%`) | `3` (`30.00%`) | `3` (`30.00%`) | `3` (`30.00%`) | `4` (`40.00%`) | `0` | `2` |
| **`B4`** (`8.04` QM Linearity) | `10` | `C4` | `2` (`20.00%`) | `3` (`30.00%`) | **`5` (`50.00%`)** | `2` (`20.00%`) | `2` (`20.00%`) | `1` | `1` |

---

## 4. Key Error Patterns & Domain Contrast (`Stage A` vs. `Stage B`)

1. **Why Stage B Reversed `C4`'s Stage A Lead:** On Stage A (`6.0002` L04, largely prose probability concepts), `C4` out-retained `C2` (`73.85%` vs `56.92%`) with fewer distortions (`10.77%` vs `15.38%`). Across `B1–B4`—where lectures rely heavily on algebraic notation, matrix dimensions, index arithmetic, and logical quantifiers—`C4`'s aggressive rewriting fractured mathematical truth (`28.57%` corrupt concepts, peaking at `35.71%` in `B2` SVD and `30.77%` in `B1` Search), whereas `C2`'s conservative extractive tendencies preserved `0` distortions in `B3` and lower total corruption (`16.33%`).
2. **Characteristic `C4` (`Qwen2.5-1.5B-Instruct`) Mathematical & Logical Failures:**
   - *Matrix & Dimension Corruption (`B2`):* Turned `A A^T` (`m x m`) into `A^T` with `"same eigenvalues as A"` (`B2_C04`); claimed `A^T A` is `"a diagonal matrix formed by the eigenvalues of A"` (`B2_C06`); wrote `"two eigenvalues and one parameter... totaling four"` (`B2_C10`); inverted `"larger SVD (r by r) has all zeros"` (`B2_C12`); claimed `"Eigenvectors are positive definite"` (`B2_C03`).
   - *Quantifier / Index Flips (`B1, B3, B4`):* Reversed `zero-length links` caveat into `"There are no zero distance links"` and called `B->C->E` shortest (`B1_C04`); conflated Case 1 (`27`) with Case 2 (`6`) (`B1_C10`); turned boxcar sum `1` over `6` points into `"extracted as 1, 2, 3, 4, 5, 6"` (`B3_C07`); inverted `"aperiodic convolution is the same as circular convolution"` (`B3_CH22` non-target chunk); misidentified linear operator `L` as `"an unknown l"` (`B4_C08`), inverted `+ (1/tau)u` into multiplying derivative by `1/tau` (`B4_C10`), and injected external textbook rule in `B4_C07` (`Unsupported`).
3. **Characteristic `C2` (`FLAN-T5-large`) Failures:**
   - *Beam/Trigram Equation Degeneration:* Emitted symbolic nonsense (`B2_CH10`: `"s = s * s + s"`, `B3_CH06`: `"x3, x4 of y1..y10"`, `B4_C08`: `"alpha alpha of u1 + beta beta of U2"`, `B4_C10`: `"d times du d tau"`), corrupted economy SVD shapes (`B2_C12`: `m x m`, `n x n`), and flipped `"Linearity is a theory of electromagnetism"` (`B4_C04`).
   - *Fragmentary Cuts & Verbatim Filler:* `20 / 112` incomplete sentences (`B3_CH00` `"the discrete ."`, `B4_CH00` `"quantum mechanic ."`), `9 / 112` `<= 15w` collapses, and uncondensed spoken banter.

---

## 5. Non-Gold ASR Caveats & Dual-Rater Agreement Status

- **ASR / VTT Uncertainty (`AUDIO_VERIFICATION_REQUIRED`):** Whisper ASR (`asr_cuda_t4`) introduced critical technical misrecognitions that **must** be verified against WAV playback rather than blamed on downstream summarisers, notably:
  - `B1` (`Ch 25–29`): `"immiscible heuristic"` for **admissible heuristic** (`VTT: "admissible"`); `Ch 31`: `"100 plus 100. That's equal to 101"` for `1 + 100 = 101`; `Ch 16`: `"is a short"` stutter (`C4` turned into `"short-time extensions"`).
  - `B2` (`Ch 25`): `"sigma 1 smaller than lambda 1"`.
  - `B3` (`Ch 02, 11, 13, 14, 17`): `"endpoint"` for **N-point** (`C4` repeatedly corrupted into `"endpoints"`); `Ch 17`: `"shorter than N or equal to N+M-1"`.
  - `B4` (`Ch 08–09`): `"lu dt equals 0"` and `"du d tau"` for `L u = 0` and `du/dt`.
- **Dual-Rater & Cohen's $\kappa$ Readiness:** A blinded, randomized `98`-item annotation sheet (`49 concepts × 2 anonymized models`, seed `42`) with Rater 1 labels pre-populated sits at [stage_b_dual_rater_annotation_sheet.csv](file:///D:/LexiTrace/StageB/results/stage_b_dual_rater_annotation_sheet.csv), paired with `compute_cohens_kappa()` inside [audit_stage_b.py](file:///D:/LexiTrace/StageB/scripts/audit_stage_b.py). **Rater 2 annotation is pending independent human scoring**, so $\kappa$ is reported as `null` (`pending_rater2`) rather than fabricated.

---

## 6. Screening Conclusion

Across `B1–B4` (`49` concepts, `112` chunks), **neither `C2` (`google/flan-t5-large`) nor `C4` (`Qwen/Qwen2.5-1.5B-Instruct`) is clean enough to freeze unconditionally for the 30-lecture main study**:
- Between the two tested models, **`C2` (`FLAN-T5-large`) achieved higher overall concept retention (`61.22%` vs. `57.14%`), slightly higher exact preservation (`20.41%` vs. `18.37%`), and nearly half the concept corruption rate (`16.33%` vs. `28.57%`)**—but remains weak on incomplete endings (`20/112`), symbol-copy corruption (`4` target math errors), and CPU latency (`~60 min` for `4` lectures).
- **`C4` (`Qwen2.5-1.5B-Instruct`) is cleaner in prose formatting (`2/112` missing punct) and faster on Colab T4, but its `28.57%` mathematical/logical distortion+hallucination rate on `B1–B3` makes it unsafe for math-heavy STEM lectures without upgrading model scale (`>= 3B/7B` on GPU) or tightening groundedness constraints.**
- **Recommended next step:** Complete independent Rater 2 annotation + Cohen's $\kappa$ adjudication on `stage_b_dual_rater_annotation_sheet.csv`, run the planned downstream `NLLB-200` Urdu check if needed to compare error propagation, or test a stronger grounded summariser candidate (`>= 3B` GPU instruct or chunk-aligned `bart-large-cnn`) before freezing Stage 2 for the 30-lecture corpus.
