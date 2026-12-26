# Stage C Draft Reference Concept Inventory — Summary Report

**Status:** `DRAFT (UNAPPROVED — NOT LOCKED)`  
**Strict Source Independence:** Derived exclusively from `asr.json` (+ chunk index alignment in `chunks_input.json`) and targeted read-only verification clips from `audio_16k_mono.wav`. Zero `summary_en.json`, `translation_hi.json`, or `translation_ur.json` outputs were accessed during concept selection.

## 1. Corpus Overview & Validation Checks

- **Lectures covered:** `30 / 30` (`C01`–`C30` across `6` courses)
- **Total draft concepts:** `315` (range per lecture: `10–12`; `0` lectures below target floor of `8`)
- **Verbatim ASR source verification:** `315 / 315` (`100.0%`) `source_evidence` strings verified as exact byte-for-byte substrings of the referenced `[Chunk XX]` ASR text without silent correction
- **Duplicate `concept_id` check:** `0` duplicates across all `315` concepts (`2` high lexical-similarity name pairs inspected in `C08` and `C18`, both verified conceptually distinct)
- **Importance split:** `259` `Core` | `56` `Supporting`
- **Audio verification breakdown:**
  - `Clean_ASR_Candidate`: `174`
  - `Audio_Verified_ASR_Error` (confirmed via `audio_16k_mono.wav` clips): `9`
  - `Audio_Verified_Speaker_Slip` (confirmed via `audio_16k_mono.wav` clip): `1`
  - `ASR_VERIFICATION_REQUIRED` (flagged phonetic/slip or visual/board dependencies awaiting human audio/video verification before lock): `131`

## 2. Course-Wise Distribution

| Course | Domain Group | Lectures | Total Concepts | Mean / Lecture | Core | Supporting | Clean ASR | Audio Verified (Error/Slip) | Pending `ASR_VERIFICATION_REQUIRED` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `6.0001` | CS & Data Science | 5 | 50 | 10.0 | 46 | 4 | 38 | 1 | 11 |
| `6.0002` | CS & Data Science | 5 | 58 | 11.6 | 48 | 10 | 39 | 1 | 18 |
| `6.041` | Mathematics & Theory | 5 | 55 | 11.0 | 47 | 8 | 22 | 1 | 32 |
| `18.404J` | Mathematics & Theory | 5 | 50 | 10.0 | 40 | 10 | 22 | 2 | 26 |
| `RES.6-007` | EE & Signal Processing | 5 | 51 | 10.2 | 40 | 11 | 27 | 2 | 22 |
| `6.003` | EE & Signal Processing | 5 | 51 | 10.2 | 38 | 13 | 26 | 3 | 22 |

## 3. Concept Counts per Lecture (`C01`–`C30`)

| Lecture ID | Course | Lecture Title | Total | Core | Supporting | Clean ASR | Audio Verified | Pending Review |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `C01` | `6.0001` | Lecture 2: Branching and Iteration | 10 | 10 | 0 | 5 | 0 | 5 |
| `C02` | `6.0001` | Lecture 4: Decomposition, Abstraction, and Functions | 10 | 9 | 1 | 9 | 0 | 1 |
| `C03` | `6.0001` | Lecture 6: Recursion and Dictionaries | 10 | 9 | 1 | 8 | 1 | 1 |
| `C04` | `6.0001` | Lecture 9: Python Classes and Inheritance | 10 | 9 | 1 | 8 | 0 | 2 |
| `C05` | `6.0001` | Lecture 12: Searching and Sorting | 10 | 9 | 1 | 8 | 0 | 2 |
| `C06` | `6.0002` | Lecture 2: Optimization Problems | 11 | 9 | 2 | 6 | 0 | 5 |
| `C07` | `6.0002` | Lecture 5: Random Walks | 11 | 7 | 4 | 7 | 0 | 4 |
| `C08` | `6.0002` | Lecture 8: Sampling and Standard Error | 12 | 11 | 1 | 11 | 0 | 1 |
| `C09` | `6.0002` | Lecture 11: Introduction to Machine Learning | 12 | 12 | 0 | 8 | 0 | 4 |
| `C10` | `6.0002` | Lecture 14: Classification and Statistical Sins | 12 | 9 | 3 | 7 | 1 | 4 |
| `C11` | `6.041` | Lecture 3: Independence | 11 | 9 | 2 | 1 | 0 | 10 |
| `C12` | `6.041` | Lecture 8: Continuous Random Variables | 11 | 10 | 1 | 6 | 0 | 5 |
| `C13` | `6.041` | Lecture 13: Bernoulli Process | 11 | 9 | 2 | 7 | 0 | 4 |
| `C14` | `6.041` | Lecture 18: Markov Chains III | 11 | 9 | 2 | 3 | 1 | 7 |
| `C15` | `6.041` | Lecture 23: Classical Statistical Inference I | 11 | 10 | 1 | 5 | 0 | 6 |
| `C16` | `18.404J` | Lecture 3: Regular Pumping Lemma, Finite Automata → Regular Expressions, CFGs | 10 | 8 | 2 | 5 | 0 | 5 |
| `C17` | `18.404J` | Lecture 8: Undecidability | 10 | 8 | 2 | 4 | 1 | 5 |
| `C18` | `18.404J` | Lecture 14: P and NP, SAT, Poly-Time Reducibility | 10 | 8 | 2 | 7 | 0 | 3 |
| `C19` | `18.404J` | Lecture 19: Games, Generalized Geography | 10 | 8 | 2 | 0 | 1 | 9 |
| `C20` | `18.404J` | Lecture 24: Probabilistic Computation (cont.) | 10 | 8 | 2 | 6 | 0 | 4 |
| `C21` | `RES.6-007` | Lecture 4: Convolution | 10 | 8 | 2 | 4 | 0 | 6 |
| `C22` | `RES.6-007` | Lecture 9: Fourier Transform Properties | 10 | 9 | 1 | 2 | 1 | 7 |
| `C23` | `RES.6-007` | Lecture 14: Demonstration of Amplitude Modulation | 11 | 6 | 5 | 8 | 0 | 3 |
| `C24` | `RES.6-007` | Lecture 19: Discrete-Time Sampling | 10 | 9 | 1 | 8 | 1 | 1 |
| `C25` | `RES.6-007` | Lecture 24: Butterworth Filters | 10 | 8 | 2 | 5 | 0 | 5 |
| `C26` | `6.003` | Lecture 3: Feedback, Poles, and Fundamental Modes | 10 | 8 | 2 | 2 | 0 | 8 |
| `C27` | `6.003` | Lecture 8: Convolution | 10 | 7 | 3 | 4 | 1 | 5 |
| `C28` | `6.003` | Lecture 13: Continuous-Time (CT) Feedback and Control, Part 2 | 10 | 8 | 2 | 6 | 0 | 4 |
| `C29` | `6.003` | Lecture 18: Discrete-Time (DT) Fourier Representations | 10 | 6 | 4 | 7 | 1 | 2 |
| `C30` | `6.003` | Lecture 23: Modulation, Part 1 | 11 | 9 | 2 | 7 | 1 | 3 |

## 4. Concept Category Distribution

- **Principle / Mechanism:** `71`
- **Algorithm / Procedure:** `46`
- **Definition:** `44`
- **Equation / Mathematical Relation:** `33`
- **Distinction / Comparison:** `32`
- **System / Property:** `24`
- **Causal Explanation:** `23`
- **Theorem / Bound:** `22`
- **Technical Example / Trace:** `20`
