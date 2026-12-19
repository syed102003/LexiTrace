# Comparative Quality Audit: Condition 1 vs. Condition 2 vs. Condition 3 (BART-large-CNN)
**Lecture:** MIT `6.0002` Fall 2016 — *Lecture 4: Stochastic Thinking* (`35` identical `180`-word chunks from `asr.json`)  
**Audited Outputs (Read-Only):**
- **Condition 1:** `results\6.0002_L04\asr_natural\summary_en.json` (`google/flan-t5-base`, frozen greedy baseline, `prompts.summarise`)
- **Condition 2:** `results\6.0002_L04\cond2_flan_t5_large_b2_nr3\summary_en.json` (`google/flan-t5-large`, `num_beams=2, no_repeat_ngram_size=3`, `prompts.summarise`)
- **Condition 3:** `results\6.0002_L04\cond3_bart_large_cnn\summary_en.json` (`facebook/bart-large-cnn`, `num_beams=4, min_new_tokens=24, max_new_tokens=256, no_repeat_ngram_size=3, length_penalty=1.0, early_stopping=True`, raw `source_text`)
- **Reproducible Machine-Readable Artifacts:**
  - Chunk & concept JSON: `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\stage_a_three_condition_audit.json`
  - 35-chunk comparison CSV: `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\stage_a_three_condition_audit.csv`
  - 65-concept evidence CSV: `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\stage_a_three_condition_concepts.csv`
  - Generator script: `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\scripts\audit_three_conditions.py`

---

## 1. Methodological Separation: Automated Telemetry vs. Manual Judgments & ASR Caveats

To avoid conflating software telemetry with factual note quality, this audit strictly separates:
1. **Automated Execution & Heuristic Telemetry:** Exact word counts, token counts, generation-cap hits, forced cutoffs, EOS presence, short collapses (`<= 15w`), missing terminal punctuation, and heuristic n-gram repetition signals loaded verbatim from execution logs.
2. **Manual Concept-Level Judgments:** Direct inspection of all `35` `source_text` chunks and all `105` generated summaries (`35 × 3` conditions), tracking **`N = 65` explicitly defined technical concepts** (`C00_1`–`C34_1`: definitions, distinctions, mathematical rules/formulas, worked numeric examples, code designs, and causal arguments) across five mutually exclusive per-concept outcomes (`Preserved`, `Partially_preserved`, `Omitted`, `Distorted`, `Hallucinated` [concept replaced]), plus separate chunk-level flags for unsupported additions and lead-bias truncation.
3. **ASR Source Non-Gold Qualification:** `source_text` is the upstream `Faster-Whisper large-v3` transcript (`asr.json`), **not ground-truth audio**. Previously verified WAV-clip findings from `calibration_audit_report.md` (`8` discrepancy cases across `9` clips) and unverified spans (`AUDIO_VERIFICATION_REQUIRED`, e.g., `"801"`, `"Indians fan"`, `"test role"`/`"6041"`, `"3, 0 is 1, 2"`, `"6-triple-0-1-600"`) are flagged explicitly so ASR hallucinations (such as Chunk `00`'s `"Oedipus rex is a tree..."` or Chunk `15`'s `"betweenbed"`) are never treated as true lecture facts.

---

## 2. Aggregate Condition Comparison

### A. Automated Telemetry Summary (Not Factual Quality)

| Metric (Automated Logs) | Condition 1 (`flan-t5-base`) | Condition 2 (`flan-t5-large`) | Condition 3 (`bart-large-cnn`) |
| :--- | :---: | :---: | :---: |
| **Runtime (`35` chunks, CPU)** | `163.34 s` | `739.25 s` | `525.77 s` |
| **Peak Subprocess RSS** | *Not logged in C1* | `3,612.80 MiB` | `2,154.64 MiB` |
| **Total Output Words** | `1,742` | `2,220` | `1,376` |
| **Input Truncations (`> max_in`)** | `0 / 35` (`max 315 <= 512`) | `0 / 35` (`max 315 <= 512`) | `0 / 35` (`max 244 <= 1,024`) |
| **Generation-Cap Hits** | **`6 / 35`** (`11, 14–17, 20`) | `0 / 35` | `0 / 35` |
| **Forced Cutoffs / Natural EOS** | `6` loops at `256` cap | `0` forced (`4` missing punct.) | `0` forced (`35/35` `natural_eos`, `0` missing punct.) |
| **Short Collapses (`<= 15w`)** | `19 / 35` *(audited in C1 report)* | `1 / 35` (`Ch 04`) | `0 / 35` (`min 23w`) |
| **Heuristic Repetition Signals** | `9 / 35` loops *(audited)* | `8 / 35` (`11, 13–16, 23, 24, 30`) | `1 / 35` (`Ch 17` — benign; see Sec. 5) |

### B. Manual Technical-Concept Comparison (`Denominator N = 65 Concepts Across 35 Chunks`)

| Manual Audit Outcome (Denominator = `65` Concepts) | Condition 1 (`flan-t5-base`) | Condition 2 (`flan-t5-large`) | Condition 3 (`bart-large-cnn`) |
| :--- | :---: | :---: | :---: |
| **Preserved accurately** | **`2 / 65` (`3.08%`)** | **`25 / 65` (`38.46%`)** | `15 / 65` (`23.08%`) |
| **Partially preserved** | `3 / 65` (`4.62%`) | `12 / 65` (`18.46%`) | **`24 / 65` (`36.92%`)** |
| **Combined retained (`Preserved + Partial`)** | `5 / 65` (`7.69%`) | `37 / 65` (`56.92%`) | `39 / 65` (`60.00%`) |
| **Omitted** | **`40 / 65` (`61.54%`)** | **`18 / 65` (`27.69%`)** | **`26 / 65` (`40.00%`)** |
| **Distorted** | **`17 / 65` (`26.15%`)** | **`10 / 65` (`15.38%`)** | **`0 / 65` (`0.00%`)** |
| **Hallucinated / Replaced concept** | `3 / 65` (`4.62%`) | `0 / 65` (`0.00%`) | `0 / 65` (`0.00%`) |
| **Total Corrupt (`Distorted + Hallucinated`)** | **`20 / 65` (`30.77%`)** | **`10 / 65` (`15.38%`)** | **`0 / 65` (`0.00%`)** |

**Chunk-Level Structural Behavior (`N = 35` Chunks, Manual Inspection):**
- **Chunks containing hallucinated/unsupported claims:** Condition 1 = **`14 / 35`**, Condition 2 = **`2 / 35`** (`Ch 13` `"one ++ rule"`, `Ch 14` `"simulate a football game"`/`"add a third"`), Condition 3 = **`0 / 35`**.
- **Condition 3 CNN Lead-Bias Truncation (`C3`):** **`31 / 35` chunks (`88.6%`)** extracted primarily the opening `2–3` sentences of the chunk and dropped substantive content occurring in the second half (`1,376` total words vs `2,220` in Condition 2).

---

## 3. Interpretive Error Analysis (Why Conditions Fail Differently)

1. **Condition 1 (`flan-t5-base`) — Catastrophic Under-Generation & Loop Collapse:**
   - Fails simultaneously by collapsing to `<= 15`-word fragments (`61.54%` concept omission) and entering `256`-token repetition loops (`Ch 11, 14–17, 20`) or outright hallucinations (`Ch 05`, `Ch 15` 9-step list, `Ch 29` `"58 people"`, `Ch 34` 4-step list), yielding only `3.08%` clean concept preservation.
2. **Condition 2 (`flan-t5-large`, `b2_nr3`) — High Coverage Bought With Factual Corruptions & Verbatim Filler:**
   - Achieved the highest full concept preservation (`38.46%`) and lowest omission (`27.69%`) because it synthesized across the *full span* of 180-word chunks.
   - **Critical failing:** `15.38%` (`10/65`) of concepts were distorted — including dangerous polarity/math inversions (`Ch 05` `"unpredictable"` → `"predictable"`, `Ch 11` `P(A and B) = 0.50`, `Ch 12` `"one team winning"`, `Ch 13` `"one ++ rule"`, `Ch 14` football simulation + `"add a third"`, `Ch 23` `"if they all have the same birthday"`), uncritical propagation of Chunk `00`'s ASR Oedipus hallucination, `Ch 04`'s `"Indians fan"` reversal, and `4` mid-clause incomplete endings (`Ch 09, 11, 20, 27`).
3. **Condition 3 (`facebook/bart-large-cnn`) — Zero Fabrication, Severe CNN Lead-Bias Omission:**
   - **Strengths:** **`0.00%` (`0/65`) concept distortion and `0/35` hallucinated chunks.** Where BART's opening window aligned with the concept (`Ch 03` Copenhagen Doctrine, `Ch 05` non-determinism logic, `Ch 10` `[0, 1]` bounds proof, `Ch 11` multiplicative law + independence rule, `Ch 14` bogus-answer warning, `Ch 16` estimated vs actual, `Ch 22` birthday problem, `Ch 24` `sameDate` logic, `Ch 30` `146`/`112` counts, `Ch 32` descriptive vs prescriptive), it produced clean, truthful prose without Condition 2's inversions or Condition 1's loops.
   - **Core Weaknesses (`40.00%` omitted, `36.92%` partial):**
     1. **Shorter summaries systematically lose late-chunk technical payoffs:** Trained on news articles with inverted-pyramid lead structure, BART extracted only the first `2–3` sentences across `31/35` chunks, leaving `40.00%` of technical concepts out entirely and another `36.92%` as incomplete setups (`Partially_preserved`):
        - **Chunk `00`:** Extracted the 28-word **MIT OCW Creative Commons donation banner** and omitted 100% of Grimson/family trees.
        - **Chunk `02`:** Dropped **Newtonian mechanics / causal determinism** completely.
        - **Chunk `05`:** Preserved `"inherently unpredictable"` without Condition 2's inversion, yet stopped before **`predictive non-determinism`** and **`stochastic process`**.
        - **Chunk `06`:** Dropped both the **underdetermined vs stochastic die distinction** and **Python `import random`**.
        - **Chunk `09` & `10`:** Dropped **`1 / 6^5`** (`Ch 09`) and the **`1 - p` complement rule** (`Ch 10`).
        - **Chunk `12` & `14`:** Dropped the **Patriots/Broncos `7/8 * 6/8` example** (`Ch 12`) and the entire **die simulation setup (`goal`, length `5`, `1,000` trials)** (`Ch 14`).
        - **Chunk `15`:** Collapsed to conversational meta-lines (`"Some text as to what I'm going to print..."`), omitting all trial-loop variables and checks.
        - **Chunk `22` & `23`:** Dropped **`Pigeonhole principle` (`n=367`)** (`Ch 22`) and **`1 - fraction` / `366!` / `1..366`** (`Ch 23`).
        - **Chunk `25`, `26`, `27`:** Dropped **`k=2 -> 3` simulation ease** (`Ch 25`), the **disjuncts explanation** (`Ch 26`), and **`0.99` vs `0.63` at `n=100`** (`Ch 27` copied `"Why do I have invalid syntax? Pardon? 1% at Anna."` instead!).
        - **Chunk `30`, `31`, `33`:** Dropped **`4×` empirical date weighting** (`Ch 30`), **`~0.6 -> 0.75` shift** (`Ch 31`), and **intermediate results / what-if refinement / Box maxim** (`Ch 33`).
     2. **Boundary wrap fragments:** Arbitrary `180`-word splitting caused BART's lead extracts to begin mid-sentence or mid-phrase (`"was captured..."` in Ch. `01`, `"turned it..."` in Ch. `04`, `"and 1s..."` in Ch. `09`, `"matter of counting..."` in Ch. `10`, `"8. Still not quite..."` in Ch. `21`, `"Day is not so common either..."` in Ch. `29`, `"start in the next lecture..."` in Ch. `34`).
     3. **Classroom banter vulnerability:** Because BART ignores semantic importance outside lead sentences, chunks opening with logistics or live-coding glitches (`Ch 00` OCW banner, `Ch 01` song, `Ch 15` print lines, `Ch 27` `"1% at Anna."`) lose nearly all educational value.

---

## 4. Concrete Side-by-Side Examples

1. **Where Condition 3 Fixes Condition 2 (`Ch 11` Multiplicative Law & `Ch 05` Polarity):**
   - **Ch `11`:** `C1` merged Chunk `10` (`"not happening"`) into a `256`-cap loop; `C2` distorted `P(A and B)` from `0.2` to `0.50` and cut mid-clause (`"only holds if"`); **`C3`** cleanly extracted `"When events are independent of each other, the probability of all of the events occurring is equal to the product of the probabilities of each of them. This is the most common rule. We have to be careful about it, however, in that it only holds if the events are actually independent."`
   - **Ch `05`:** `C2` inverted `"treat it as inherently unpredictable"` → `"inherently predictable"`; **`C3`** kept `"treat it as inherently unpredictable"` accurately (though dropping the later `stochastic process` definition).
2. **Where Shorter BART Output Loses Critical Concepts (`Ch 27` & `Ch 14`):**
   - **Ch `27`:** Source introduces `n=100` simulation results `0.99` (2-sharing) vs `0.63` (3-sharing) and why simulation makes hard probability shifts trivial. `C2` retained the 2- vs 3-sharing simulation contrast (dropping numbers and ending `"to get"`), whereas **`C3` copied only the opening syntax-debugging interruption (`"...Why do I have invalid syntax? Pardon? 1% at Anna. Oh, that's not a good line."`), losing 100% of the chunk's mathematical lesson.**
   - **Ch `14`:** Source transitions from `"third versus one"` non-independence to Python dice simulation (`goal = five ones`, length `5`, `1,000` trials). **`C3` stopped at `"probability of the Broncos are not independent"`, missing the entire simulation transition (`C2` kept the simulation parameters but hallucinated `"simulate a football game"`).**

---

## 5. Dedicated Focus Audit: Chunk 17

- **Source Text Concepts (`180w`):** Explains why `random.choice` repeatedly yielded `0` (PowerPoint duplicate slide + randomness question), proves **`C17_1`:** *`random.choice` is not truly random; computers cannot generate truly random numbers*, and defines **`C17_2`:** *`pseudorandom` sequence algorithms initialized with a `seed` typically read from the computer `clock`'s microseconds*.
- **Condition Outputs Compared:**
  - **Condition 1 (`207w`, `256`-cap hit):** Infinite loop `"The probability of a random number being printed is a random number."` (`C17_1` Distorted, `C17_2` Omitted).
  - **Condition 2 (`39w`):** `"Notes: The algorithm that generates the next number in a sequence is called a pseudorandom algorithm. It starts that algorithm with a seed. Most computers have a clock that, say, keeps track of the number of microseconds since January."` (`C17_1` Omitted, **`C17_2` Preserved cleanly**).
  - **Condition 3 (`35w`, `natural_eos`, `45` tokens):** `"this result. Random.choice is not actually random. In fact, nothing we can do in a computer is actually Random. You can prove that it's impossible to build a computer that actually generates truly random numbers."` (**`C17_1` Preserved**, **`C17_2` Omitted**).
- **Automated Flag vs. Manual Reality in Chunk 17:**
  - Condition 3's single automated heuristic repetition flag (`repetition_flagged_chunks: [17]`, `max_3gram_occurrences: 2`) came strictly from lowercase regex matching `"is actually random"` twice (`"Random.choice is not actually random"` and `"nothing we can do in a computer is actually Random"`). **This is NOT decoder degeneration.**
  - Manually, however, Chunk 17 still fails completeness: it starts with the dangling wrap fragment `"this result."` and omits the entire second half of the pedagogical mechanism (**pseudorandom algorithm, seed, and clock microseconds**) — neatly splitting the chunk's two core concepts between Condition 2 (`C17_2` only) and Condition 3 (`C17_1` only).

---

## 6. Recommendation on BART Advancement

**Recommendation: Do NOT advance `facebook/bart-large-cnn` (`Condition 3` as configured with raw `180`-word ASR chunks) directly into Stage B or run NLLB translation on its current outputs; instead, test Candidate `2C` (`Qwen/Qwen2.5-1.5B-Instruct`) next in Stage A.**

**Evidence-Based Justification:**
1. **Why BART cannot pass Stage A as currently configured:** Under `chunk_words=180`, BART's CNN lead bias caused `40.00%` (`26/65`) technical concept omission and left another `36.92%` (`24/65`) only partially framed (`Ch 00` OCW header only, `Ch 02, 05, 06, 09, 10, 12, 14, 15, 17, 22, 23, 27, 30, 31, 33` missing core rules/formulas/numbers), while opening `~15+` chunks with ungrammatical wrap fragments. This fails Stage A's Concept Retention gate.
2. **Why BART's diagnostic signal still matters scientifically:** BART proved that **`0%` factual distortion (`0/65`) and `0%` hallucinations (`0/35` chunks)** are achievable on these ASR chunks with CPU-feasible weights (`~1.52 GiB`, `525.77 s`, `2.15 GiB` peak RSS) — establishing that Condition 1 & Condition 2's hallucinations/polarity flips were model-family/decoding defects rather than inevitable ASR noise.
3. **Recommended next experimental step (prior to reconsidering BART with sentence-aware/macro chunking):**
   - Proceed to Stage A feasibility & isolated runner evaluation of **Candidate `2C` (`Qwen/Qwen2.5-1.5B-Instruct`)** on the exact same `35` `6.0002 L04` chunks (since an instruction-tuned causal LM with 32K context can write faithful full-chunk bullet notes without `bart-large-cnn`'s news lead bias and without `flan-t5-large`'s trigram-blocking numeric drift).
   - Keep BART cached on `D:` as a potential secondary baseline/reference or revisit `bart-large-cnn` only if Stage 2 later tests sentence-aligned / larger-window chunks (`e.g., 400–600` words) after `Qwen2.5-1.5B-Instruct` is screened.
