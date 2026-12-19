# Stage A Consolidated Four-Condition Calibration Report (Single Lecture)

> **Scope & Validity Notice:** These findings come from a **single-lecture calibration experiment** on MIT `6.0002` Fall 2016 — *Lecture 4: Stochastic Thinking* (`35` identical `180`-word ASR chunks; `N = 65` tracked technical concepts). They provide diagnostic calibration and feasibility evidence only and **must not be presented as validated main-study findings** across courses, domains, or the provisional 30-lecture evaluation corpus.

---

## 1. Conditions & Machine-Readable Deliverables

| Condition | Model | Hardware & Precision | Decoding & Prompting | Status |
| :--- | :--- | :--- | :--- | :--- |
| **C1** *(Frozen Baseline)* | `google/flan-t5-base` | Local CPU (`Ryzen 5 4500U`, `16 GB` RAM), `float32` | `do_sample=False`, `num_beams=1` (greedy), Phase 1 `prompts.summarise` | Audited (frozen) |
| **C2** *(Stage A 2A)* | `google/flan-t5-large` | Local CPU (`Ryzen 5 4500U`, `16 GB` RAM), `float32` | `do_sample=False`, `num_beams=2`, `no_repeat_ngram_size=3`, Phase 1 `prompts.summarise` | Audited (rejected) |
| **C3** *(Stage A 2B)* | `facebook/bart-large-cnn` | Local CPU (`Ryzen 5 4500U`, `16 GB` RAM), `float32` | `do_sample=False`, `num_beams=4`, `min_new_tokens=24`, `no_repeat_ngram_size=3`, raw `source_text` | Audited |
| **C4** *(Stage A 2C)* | `Qwen/Qwen2.5-1.5B-Instruct` | Google Colab `Tesla T4` (`14.56 GiB` VRAM), `CUDA float16` | `do_sample=False` (greedy), `min_new_tokens=None`, `max_new_tokens=256`, `rep_pen=1.0`, ChatML prompt | Audited (`FULL_RUN`) |

**Verified Machine-Readable Artifacts:**
- Consolidated 4-condition summary CSV: [stage_a_four_condition_summary.csv](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/stage_a_four_condition_summary.csv)
- Consolidated 65-concept CSV (`C1–C4`): [stage_a_four_condition_concepts.csv](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/stage_a_four_condition_concepts.csv)
- Consolidated 35-chunk CSV (`C1–C4`): [stage_a_four_condition_chunks.csv](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/stage_a_four_condition_chunks.csv)
- Consolidated JSON (`C1–C4`): [stage_a_four_condition_audit.json](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/stage_a_four_condition_audit.json)
- Condition 4 Qwen standalone audit (`65` concepts CSV, `35` chunks CSV, Markdown): [stage_a_condition4_qwen_concepts.csv](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/stage_a_condition4_qwen_concepts.csv), [stage_a_condition4_qwen_chunks.csv](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/stage_a_condition4_qwen_chunks.csv), [stage_a_condition4_qwen_quality_audit.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/stage_a_condition4_qwen_quality_audit.md)
- Reproducible audit script: [audit_four_conditions.py](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/scripts/audit_four_conditions.py)

All four conditions were verified to process the exact same `35` reconstructed `180`-word chunks (`SHA-256 = 7e625b32fe34e67b5b5cd93682510d1c91f39a2537bd5cb6adfd924a44198044`). Existing `C1–C3` audit labels from `stage_a_three_condition_concepts.csv` and `stage_a_three_condition_audit.csv` remain completely unmodified.

---

## 2. Consolidated Comparison Tables (Measured Results Only)

### A. Execution, Runtime, and Memory Telemetry

| Metric (Measured) | C1 (`flan-t5-base`) | C2 (`flan-t5-large`) | C3 (`bart-large-cnn`) | C4 (`Qwen2.5-1.5B-Instruct`) |
| :--- | :---: | :---: | :---: | :---: |
| **Execution Environment** | Local CPU (`fp32`) | Local CPU (`fp32`) | Local CPU (`fp32`) | Colab Tesla T4 (`CUDA fp16`) |
| **Model Load Time** | *Not logged separately* *(inside `163.34 s`)* | `9.353 s` | `7.818 s` | `14.890 s` |
| **Inference Time (`35` chunks)** | *Included in `163.34 s` total* | `739.25 s` (`21.121 s/chunk`) | `525.77 s` (`15.022 s/chunk`) | `62.37 s` (`1.782 s/chunk`) |
| **Combined Stage Time (Load + Inf.)** | **`163.34 s`** | **`748.60 s`** | **`533.59 s`** | **`77.26 s`** |
| **Measured Memory** | *Not logged* | CPU RSS peak: `3,612.80 MiB` *(commit: `6,480.48 MiB`)* | CPU RSS peak: `2,154.64 MiB` *(commit: `3,591.50 MiB`)* | GPU alloc peak: `2,994.20 MiB` *(reserved: `3,186.00 MiB`; CPU RAM not logged)* |
| **Total Output Words** | `1,742` | `2,220` | `1,376` | `1,167` |
| **Input Truncations (`> max_in`)** | `0 / 35` (`max 315 <= 512`) | `0 / 35` (`max 315 <= 512`) | `0 / 35` (`max 244 <= 1,024`) | `0 / 35` (`max 427 <= 2,048`) |
| **Max-New-Tokens Cap Hits (`256`)** | `6 / 35` (`Ch 11, 14–17, 20`) | `0 / 35` | `0 / 35` | `0 / 35` |
| **Likely Forced Cutoffs / Natural EOS** | `6` loops / *29 non-cap* | `0` forced / `35` EOS | `0` forced / `35` EOS | `0` forced / `35` EOS |
| **Short Collapses (`<= 15w`)** | `19 / 35` | `1 / 35` (`Ch 04`) | `0 / 35` (`min 23w`) | `4 / 35` (`Ch 07, 11, 16, 34`) |
| **Heuristic Repetition Signals** | `9 / 35` *(real loops)* | `8 / 35` | `1 / 35` *(`Ch 17`, benign)* | `4 / 35` *(`Ch 10, 12, 13, 23`, benign)* |

### B. Technical Concept Retention & Distortion (`N = 65` Tracked Concepts)

| Manual Outcome (Denominator = `65`) | C1 (`flan-t5-base`) | C2 (`flan-t5-large`) | C3 (`bart-large-cnn`) | C4 (`Qwen2.5-1.5B-Instruct`) |
| :--- | :---: | :---: | :---: | :---: |
| **Accurate (`Preserved`)** | `2 / 65` (`3.08%`) | **`25 / 65` (`38.46%`)** | `15 / 65` (`23.08%`) | `20 / 65` (`30.77%`) |
| **Partial (`Partially_preserved`)** | `3 / 65` (`4.62%`) | `12 / 65` (`18.46%`) | `24 / 65` (`36.92%`) | **`28 / 65` (`43.08%`)** |
| **Combined Retained (`Accurate + Partial`)** | `5 / 65` (`7.69%`) | `37 / 65` (`56.92%`) | `39 / 65` (`60.00%`) | **`48 / 65` (`73.85%`)** |
| **Omitted (`Omitted`)** | `40 / 65` (`61.54%`) | `18 / 65` (`27.69%`) | `26 / 65` (`40.00%`) | **`10 / 65` (`15.38%`)** |
| **Distorted (`Distorted`)** | `17 / 65` (`26.15%`) | `10 / 65` (`15.38%`) | **`0 / 65` (`0.00%`)** | `7 / 65` (`10.77%`) |
| **Hallucinated / Replaced (`Hallucinated`)** | `3 / 65` (`4.62%`) | `0 / 65` (`0.00%`) | `0 / 65` (`0.00%`) | `0 / 65` (`0.00%`) |
| **Total Corrupt (`Distorted + Hallucinated`)** | `20 / 65` (`30.77%`) | `10 / 65` (`15.38%`) | **`0 / 65` (`0.00%`)** | `7 / 65` (`10.77%`) |

### C. Chunk-Level Structural Defect Comparison (`N = 35` Chunks)

| Chunk-Level Manual Defect | C1 | C2 | C3 | C4 |
| :--- | :---: | :---: | :---: | :---: |
| **Chunks with unsupported / hallucinated claims** | `14 / 35` | `2 / 35` | **`0 / 35`** | `5 / 35` (`Ch 04, 14, 19, 23, 25`) |
| **Chunks with CNN lead-bias truncation** | `0 / 35` | `0 / 35` | `31 / 35` | **`0 / 35`** |
| **Chunks with explicit C4-audited numerical errors** | *Included in `Distorted` above* | *Included in `Distorted` above* | `0 / 35` | `4 / 35` (`Ch 19, 20, 22, 25`) |

---

## 3. Focused Benchmark: Chunk 17 Across All Four Conditions

Source (`180w`) introduces two core concepts: **`C17_1`** (*`random.choice` is not truly random; computers cannot generate truly random numbers*) and **`C17_2`** (*pseudorandom sequence algorithms initialized with a seed typically read from the computer's clock microseconds*).

| Condition | Output Words | `C17_1` Status | `C17_2` Status | Observed Behavior |
| :--- | :---: | :---: | :---: | :--- |
| **C1 (`flan-t5-base`)** | `207w` (`256`-cap) | `Distorted` | `Omitted` | Degenerated into an infinite loop on *"random number being printed is a random number."* |
| **C2 (`flan-t5-large`)** | `39w` | `Omitted` | `Preserved` | Captured pseudorandom algorithm, seed, and clock microseconds; omitted impossibility theorem. |
| **C3 (`bart-large-cnn`)** | `35w` | `Preserved` | `Omitted` | Preserved impossibility theorem cleanly (opened with stub `"this result."`); stopped before pseudorandom/seed/clock. |
| **C4 (`Qwen2.5-1.5B-Instruct`)** | `21w` | `Partially_preserved` | `Preserved` | **Only condition capturing both concepts together in one coherent sentence**, omitting only the impossibility theorem proof (`C17_1`) and `"microseconds"`. |

---

## 4. Comparative Error Mechanisms & Quality–Runtime Trade-Off

1. **Condition 1 (`flan-t5-base`):** Unusable as sole summariser — `61.54%` concept omission (`19/35` short fragments) plus `30.77%` concept corruption (`6/35` `256`-token repetition loops and `14/35` unsupported hallucinations). Remains only as the frozen baseline reference.
2. **Condition 2 (`flan-t5-large`):** Highest strict `Accurate` count (`25/65`, `38.46%`) because long `2,220`-word outputs copied multi-sentence stretches verbatim, **but** slow on CPU (`748.60 s` combined, `3,612.80 MiB` RSS) and suffered `15.38%` (`10/65`) severe semantic/polarity inversions (`"inherently predictable"`, `P(A and B)=0.50`, `"one team winning"`, `"one ++ rule"`, `"simulate a football game"`). Already rejected.
3. **Condition 3 (`facebook/bart-large-cnn`):** Unmatched factual safety (`0/65` distorted, `0/35` unsupported claims) and moderate CPU footprint (`533.59 s` combined, `2,154.64 MiB` RSS), **but** news-style lead bias truncated `31/35` chunks (`40.00%` omission), systematically losing end-of-chunk equations, rules, and code when chunks opened with conversational filler (`Ch 00` OCW banner, `Ch 15` print lines, `Ch 27` `"1% at Anna."`).
4. **Condition 4 (`Qwen/Qwen2.5-1.5B-Instruct`):** Achieves the **strongest overall concept coverage** (`73.85%` combined retention, only `15.38%` omission), **lowest overall word budget** (`1,167w`), **zero lead-bias truncation** (`0/35`), **zero decoder loops / forced cutoffs**, and recovered unique items missed by all other models (`Ch 21` Morals 2 & 3, `Ch 24` `N` sweep + `import math`, `Ch 31` `0.6 -> 0.75`). **However**, it introduced **two blocking limitations** that prevent treating it as an unconditional winner:
   - **Precision & Numerical Fabrication Risk (`10.77%` distorted; `4/35` numeric errors):** At `1.5B` parameters with tight compression, Qwen hallucinated/altered quantitative values (`"three 0's and 1, 2, 8, 6"` → **`3/10`** in `Ch 19`; sample zero → true probability **`0`** in `Ch 20`; exact certainty `1` → **`"very high"`** in `Ch 22`; `N=100` probability → **`0.97`** in `Ch 25`), inverted `"both winning"` → `"one team winning"` (`Ch 12`), invented `"subjective and objective probabilities"` (`Ch 04`), and falsely stated the birthday-formula proof *"is provided"* (`Ch 23`).
   - **Short-Output Over-Compression (`43.08%` Partial):** Concise paraphrasing frequently dropped proofs (`Ch 10, 17`), caveats (`Ch 11`), or secondary mechanisms (`Ch 07, 16, 28, 32`).

### Trade-Off Assessment
On this single lecture, **Condition 4 (`Qwen/Qwen2.5-1.5B-Instruct`) represents the strongest overall quality–efficiency candidate among the four tested configurations** (`73.85%` retention, `15.38%` omission, `77.26 s` total runtime on Colab T4 FP16), outperforming `C1` and `C2` on both retention and distortion rate and beating `C3` on retention/full-span coverage while trailing `C3` on zero-distortion safety (`7` vs `0` distorted concepts).

---

## 5. Hardware & Methodological Limitations (Must Preserve in Reporting)

1. **Non-Comparable Hardware Across Conditions:** `C1–C3` ran locally on CPU (`AMD Ryzen 5 4500U`, `float32`) while `C4` ran on a remote Google Colab `Tesla T4` GPU (`CUDA float16`) after local Windows CPU execution hit commit-memory exhaustion (`WinError 1455` safety stop). Therefore, C4's `7.3×` faster combined runtime vs `C3` and `9.7×` faster runtime vs `C2` reflect **hardware acceleration + FP16** as well as model architecture, **not** an apples-to-apples CPU runtime speedup. C4 cannot be deployed on this local 16 GB Windows laptop without external GPU compute or heavier quantization.
2. **Single-Lecture Generalization Limit (`N = 1` Lecture):** All metrics (`65` concepts, `35` chunks) come from one CS/probability lecture (`6.0002_L04`). They do not establish generalization across physics, biology, mathematics, or the 30-lecture main corpus.
3. **Single-Auditor Calibration Judgment:** The 65-concept judgments are manual single-auditor qualitative codings without multi-annotator Cohen's kappa adjudication (required before Stage B/main-study freezes per `summariser_selection_plan.md`).
4. **Upstream Non-Gold ASR Transcript & Untested Urdu Downstream:** `source_text` reflects `Faster-Whisper large-v3`, not clean audio transcripts; additionally, **no NLLB-200 Urdu translation** has been run yet on `C3` or `C4` outputs.
5. **Recommended Next Experimental Action:** If proceeding to Stage B multi-lecture development (`3–4` lectures in `stage_b_lecture_selection_manifest.md`), test `Qwen/Qwen2.5-1.5B-Instruct` **only on Colab/GPU** alongside tightened numerical-fidelity prompting (or compare against a larger `3B` GPU model / sentence-aligned chunking with `bart-large-cnn`) before freezing any Condition 2 model for the 30-lecture main study.
