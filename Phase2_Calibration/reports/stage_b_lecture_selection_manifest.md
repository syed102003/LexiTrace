# LexiTrace Stage B Model-Selection/Development Set — Lecture Selection Manifest
**Date:** 2026-11-30  
**Target Role:** Stage B **`model-selection/development set`** (`N = 4` lectures) per [summariser_selection_plan.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/summariser_selection_plan.md) and [post_calibration_protocol_decision.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/post_calibration_protocol_decision.md)  
**Epistemic Status:** **Model Selection & Qualitative Screening Only — NOT an Independent Validation Set and NOT Held-Out Main-Study Evaluation Data**  
**Acquisition Status:** **Metadata-Only Lock — Zero Media Files Downloaded and Zero Pipelines Executed**

---

## 1. Corpus Partition & Verified Exclusion Audit

All four selected Stage B lectures were programmatically cross-checked against every existing LexiTrace partition to guarantee **zero data leakage**:

| Partition | Excluded Scope | Overlap with Selected Stage B (`B1–B4`) |
| :--- | :--- | :---: |
| **`Phase2_Pilot` (`MCIF-ST`)** | `5` ACL 2023 talks (`myfXyntFYL`, `OiqEWDVtWk`, `JhbtCwcsWY`, `vrydRuOXbT`, `rxrToXvRyM`) | **`0` overlaps** (different institution, corpus, speakers, domains) |
| **Diagnostic Calibration (`Stage A`)** | `MIT 6.0002 (Fall 2016)` — *Lecture 4: Stochastic Thinking* | **`0` overlaps** (different course and lecturer) |
| **Planned Main-Study Evaluation (`~30` MIT OCW)** | All `30` provisional main-study lectures (`+ 1` `RES.6-007` L14/L15 audit entry) & `20` main-study reserves across **`6.0001`, `6.0002`, `6.041`, `18.404J`, `RES.6-007`, and `6.003`** | **`0` lecture overlaps & `0` course/instructor overlaps** (`6.034`, `18.065`, `RES.6-008`, `8.04` are completely outside the `6` main-study courses) |

---

## 2. Selected Stage B Lecture Manifest (`B1–B4`)

All resource pages, `.mp4` streams, `.vtt` caption files, and `.pdf` transcripts were verified live via HTTP (`200 OK`) on **2026-11-30** (`HEAD` checks on MP4/VTT/PDF; lightweight VTT metadata inspection only — zero MP4 downloads).

### Overview Comparison Matrix

| ID | Course & Lecture | Technical Domain | Instructor & Speaking Style | Duration (`VTT end`) | VTT Cues / Words | Stress & Caption Profile |
| :---: | :--- | :--- | :--- | :---: | :---: | :--- |
| **`B1`** | **MIT `6.034` (Fall 2010)** — *Lecture 5: Search: Optimal, Branch and Bound, A\** | CS / AI & Graph Search Algorithms | **Patrick Winston** — Fast classroom chalk lecture + Q&A (`PROFESSOR:`, `AUDIENCE:`) | `48.38 min` (`00:48:22.990`) | `845` cues / `6,592` w | Procedural traces, numeric edge costs, `5` `[INAUDIBLE]` floor turns, editorial caption artifacts (`"auto bond"`, `"sightly"`) |
| **`B2`** | **MIT `18.065` (Spring 2018)** — *Lecture 6: Singular Value Decomposition (SVD)* | Mathematics / Applied Linear Algebra & ML | **Gilbert Strang** — Conversational elliptical chalk derivation (`PROFESSOR:`, `AUDIENCE:`, `ANNOUNCER:`) | `53.57 min` (`00:53:34.000`) | `834` cues / `5,964` w | Dense matrix equations written silently & referenced deictically (`"this guy"`); VTT mishearing (`"It's a metric"` for *symmetric*) |
| **`B3`** | **MIT `RES.6-008` (Spring 2011)** — *Lecture 10: Circular Convolution* | Electrical Engineering / Digital Signal Processing | **Alan Oppenheim** — Deliberate studio instructional chalk (`PROFESSOR:` only) | `43.25 min` (`00:43:15.080`) | `666` cues / `5,458` w | Clean studio caption baseline (`0` `[INAUDIBLE]`), legacy studio recording, symbolic indexing (`((m))_N`, periodic convolution) |
| **`B4`** | **MIT `8.04` (Spring 2016)** — *Lecture 1 (Part 1): Quantum mechanics as a framework. Defining linearity* | Physics / Quantum Mechanics Foundations | **Barton Zwiebach** — Rapid L2-accented (Spanish) theoretical board lecture (`PROFESSOR:` only) | **`17.82 min`** (`00:17:49.010`) | `233` cues / `1,727` w | Deliberate short-lecture contrast (~`10` chunks), L2 accent, `2` `[? ... ?]` uncertain transcriber guesses + typo (`"others,m"`) |
| **Total** | **`4` MIT OCW Courses** (`0` overlap w/ main study) | **CS/AI · Math/ML · EE/DSP · Physics** | **`4` distinct instructors & acoustic environments** | **`163.02 min` (`2.72 h`)** | **`2,578` cues / `19,741` w** | Spans `17.8–53.6 min`, studio vs live Q&A, native vs L2 accent, clean vs noisy/uncertain captions |

---

## 3. Detailed Per-Lecture Specifications & Content Rationale

### `B1` — MIT `6.034` (Fall 2010): *Lecture 5: Search: Optimal, Branch and Bound, A\**
- **Course Title & Department:** *Artificial Intelligence* — Electrical Engineering & Computer Science
- **Official Resource Page (`HTTP 200`):** [lecture-5-search-optimal-branch-and-bound-a](https://ocw.mit.edu/courses/6-034-artificial-intelligence-fall-2010/resources/lecture-5-search-optimal-branch-and-bound-a/)
- **Verified Media (`HEAD 200`, `video/mp4`):** [MIT6_034F10_lec05_300k.mp4](http://www.archive.org/download/MIT6.034F10/MIT6_034F10_lec05_300k.mp4) (`175,570,075` bytes / `167.44 MiB`)
- **Verified Accessibility Captions (`HEAD 200`, `text/vtt`):** [gGQ-vAmdAOI.vtt](https://ocw.mit.edu/courses/6-034-artificial-intelligence-fall-2010/c7730e2ca4d75a189880041c6cc4a682_gGQ-vAmdAOI.vtt) (`60,283` bytes; `845` cues; `6,592` spoken-line words; end `00:48:22.990`)
- **Verified Transcript PDF (`HEAD 200`, `application/pdf`):** [gGQ-vAmdAOI.pdf](https://ocw.mit.edu/courses/6-034-artificial-intelligence-fall-2010/3c419a58126d8c55a9417664b1437dc2_gGQ-vAmdAOI.pdf) (`71,479` bytes)
- **License:** `https://creativecommons.org/licenses/by-nc-sa/4.0/` (`CC BY-NC-SA 4.0`)
- **Substantive Technical Content:**
  - *Definitions & terminology:* heuristic distance ("as the crow flies"), admissible heuristic, consistency (triangle inequality), extended list, dead-end trapping in beam/hill-climbing search.
  - *Algorithms & procedures:* systematic algorithmic comparison among plain Branch and Bound, Branch and Bound + Extended List, Branch and Bound + Admissible Heuristic, and full $A^*$, including queue-ordering and termination conditions.
  - *Numerical examples & causal reasoning:* worked shortest-path graph traces (`S -> A/B/C/D -> E -> G`) tracking accumulated path lengths vs. heuristic lower bounds and explaining *why* suboptimal paths fail without admissibility or extended-list pruning.
- **Difficulty & Caption Stress Value:** Tests `chunk_words=180` across rapid classroom cadence (`~136` wpm overall with brisk interactive bursts), `5` `[INAUDIBLE]` audience exchanges (`AUDIENCE:`), and verified accessibility-caption errors (`"auto bond"` for *Autobahn*, `"sightly"` for *slightly*), verifying whether candidate summarisers preserve exact algorithmic invariants instead of fabricating generic search steps (`Ch. 15` bug seen in `Phase1_Baseline`).

---

### `B2` — MIT `18.065` (Spring 2018): *Lecture 6: Singular Value Decomposition (SVD)*
- **Course Title & Department:** *Matrix Methods in Data Analysis, Signal Processing, and Machine Learning* — Mathematics
- **Official Resource Page (`HTTP 200`):** [lecture-6-singular-value-decomposition-svd](https://ocw.mit.edu/courses/18-065-matrix-methods-in-data-analysis-signal-processing-and-machine-learning-spring-2018/resources/lecture-6-singular-value-decomposition-svd/)
- **Verified Media (`HEAD 200`, `video/mp4`):** [MIT18_065S18_Lecture06_300k.mp4](https://archive.org/download/MIT18.065S18/MIT18_065S18_Lecture06_300k.mp4) (`124,948,233` bytes / `119.16 MiB`)
- **Verified Accessibility Captions (`HEAD 200`, `text/vtt`):** [rYz83XPxiZo.vtt](https://ocw.mit.edu/courses/18-065-matrix-methods-in-data-analysis-signal-processing-and-machine-learning-spring-2018/cbdda6e124ef5ddcb284b3eaa7329669_rYz83XPxiZo.vtt) (`56,419` bytes; `834` cues; `5,964` spoken-line words; end `00:53:34.000`)
- **Verified Transcript PDF (`HEAD 200`, `application/pdf`):** [rYz83XPxiZo.pdf](https://ocw.mit.edu/courses/18-065-matrix-methods-in-data-analysis-signal-processing-and-machine-learning-spring-2018/e6d220ed61ce3b1ebe002c67e04b63dd_rYz83XPxiZo.pdf) (`55,971` bytes)
- **License:** `https://creativecommons.org/licenses/by-nc-sa/4.0/` (`CC BY-NC-SA 4.0`)
- **Substantive Technical Content:**
  - *Definitions & terminology:* rectangular $m \times n$ matrix factorization, positive semidefinite matrices ($A^T A$, $A A^T$), orthogonal eigenvector bases ($U$, $V$), singular values ($\sigma_i \ge 0$), rank-$r$ approximation.
  - *Equations & mathematical reasoning:* proof of why $Ax = \lambda x$ fails for rectangular/defective matrices, spectral factorization $A^T A = V \Lambda V^T$, square-root relation $\sigma_i = \sqrt{\lambda_i}$, equality of nonzero eigenvalues between $A^T A$ ($n \times n$) and $A A^T$ ($m \times m$).
  - *Numerical examples & geometric reasoning:* explicit matrix dimension checks (`m by n`, `n by m`), rank-1 / rank-2 numerical worked examples, and unit-circle-to-ellipse geometric interpretation.
- **Difficulty & Caption Stress Value:** Gilbert Strang's famously elliptical chalkboard speech (*"eigenvalues are... greater or equal to there"*, *"this guy"*) lacks full verbalization of board symbols, making greedy summarisers prone to vague fragments or hallucinated equations. Moreover, the VTT itself exhibits clear non-gold captioning errors (e.g., `"It's a metric"` instead of *"It's symmetric"*, `"N by m"` vs $m \times m$), strongly testing audio-anchored annotation discipline.

---

### `B3` — MIT `RES.6-008` (Spring 2011): *Lecture 10: Circular Convolution*
- **Course Title & Department:** *Digital Signal Processing* — Electrical Engineering & Computer Science
- **Official Resource Page (`HTTP 200`):** [lecture-10-circular-convolution](https://ocw.mit.edu/courses/res-6-008-digital-signal-processing-spring-2011/resources/lecture-10-circular-convolution/)
- **Verified Media (`HEAD 200`, `video/mp4`):** [MITRES6_008_lec10_300k.mp4](http://www.archive.org/download/MITRES.6-008/MITRES6_008_lec10_300k.mp4) (`99,862,599` bytes / `95.24 MiB`)
- **Verified Accessibility Captions (`HEAD 200`, `text/vtt`):** [KbfL3lVgag.vtt](https://ocw.mit.edu/courses/res-6-008-digital-signal-processing-spring-2011/87415cf3a4365a219a1156ad4870b3c8_KbfL3lVgag.vtt) (`50,402` bytes; `666` cues; `5,458` spoken-line words; end `00:43:15.080`)
- **Verified Transcript PDF (`HEAD 200`, `application/pdf`):** [KbfL3lVgag.pdf](https://ocw.mit.edu/courses/res-6-008-digital-signal-processing-spring-2011/74da8b6376d86b814939ec8ac479ab45_KbfL3lVgag.pdf) (`48,566` bytes)
- **License:** `https://creativecommons.org/licenses/by-nc-sa/4.0/` (`CC BY-NC-SA 4.0`)
- **Substantive Technical Content:**
  - *Definitions & terminology:* $N$-point circular convolution ($\textcircled{N}$), periodic extension $\tilde{x}[n]$, finite-length sequence support, discrete Fourier transform (DFT) multiplication property, zero-padding, aliasing/wrap-around overlap.
  - *Equations, procedures & causal explanation:* modulo-$N$ indexing $x((m))_N$, step-by-step causal mechanism explaining how periodic repetition + time-reversal/shift induces wrap-around, and exact procedure for implementing linear FIR convolution via DFT-based circular convolution without time-aliasing.
  - *Numerical reasoning:* concrete sequence length and zero-padding length bounds ($N \ge L_1 + L_2 - 1$) across worked index examples.
- **Difficulty & Caption Stress Value:** Legacy studio instructional recording with deliberate formal phrasing (`~126` wpm, `0` `[INAUDIBLE]`, `PROFESSOR:` only) — serving as an architectural and acoustic contrast to noisy classroom lectures (`B1`, `B2`) while testing heavy subscript/index terminology (`x1 tilde of m`, `modulo capital N`) prone to ASR/NLLB sense drift.

---

### `B4` — MIT `8.04` (Spring 2016): *Lecture 1 (Part 1): Quantum mechanics as a framework. Defining linearity*
- **Course Title & Department:** *Quantum Physics I* — Physics
- **Official Resource Page (`HTTP 200`):** [quantum-mechanics-as-a-framework](https://ocw.mit.edu/courses/8-04-quantum-physics-i-spring-2016/resources/quantum-mechanics-as-a-framework/)
- **Verified Media (`HEAD 200`, `video/mp4`):** [MIT8_04S16_lec01_s1_300k.mp4](https://archive.org/download/MIT8.04S16/MIT8_04S16_lec01_s1_300k.mp4) (`41,937,317` bytes / `39.99 MiB`)
- **Verified Accessibility Captions (`HEAD 200`, `text/vtt`):** [jANZxzetPaQ.vtt](https://ocw.mit.edu/courses/8-04-quantum-physics-i-spring-2016/51a8bd6f3ed655fc8dbd16661910d21c_jANZxzetPaQ.vtt) (`16,763` bytes; `233` cues; `1,727` spoken-line words; end `00:17:49.010`)
- **Verified Transcript PDF (`HEAD 200`, `application/pdf`):** [jANZxzetPaQ.pdf](https://ocw.mit.edu/courses/8-04-quantum-physics-i-spring-2016/05d9ae93346e82ce080953f6de2147d5_jANZxzetPaQ.pdf) (`23,754` bytes)
- **License:** `https://creativecommons.org/licenses/by-nc-sa/4.0/` (`CC BY-NC-SA 4.0`)
- **Substantive Technical Content:**
  - *Definitions & terminology:* dynamical variables, equations of motion (EOM), linear operators ($L$), superposition principle, plane-wave Maxwell solutions, historical constants/contributors (Planck, Einstein, Schrödinger, Heisenberg).
  - *Equations & causal explanation:* mathematical definition of linearity ($L(u + v) = L(u) + L(v)$, scaling $L(\alpha u) = \alpha L(u)$) contrasted with nonlinear classical dynamics, causal motivation for why linearity forces complex wavefunctions and quantum interference/entanglement.
  - *Numerical / historical anchors:* centenary chronology (`1900/1905/1925`), Maxwell plane-wave combination example, discrete list of 5 foundational quantum axioms/topics.
- **Difficulty & Caption Stress Value:** Deliberately adds (a) **short segment length** (`17.82 min` / `~10` chunks vs `~30–37` chunks in `B1–B3`), (b) **L2 English speech** (Peruvian Spanish accent) to test ASR phonetic sensitivity outside native MIT instructors, and (c) **visibly noisy/uncertain captions** containing `2` explicit transcriber uncertainty tags (`[? active ?]`, `[? on ?]`) and surface typo (`"others,m"`).

---

## 4. Screened Non-Selected Backup Candidates

Two additional non-overlapping MIT OCW lectures passed live HTTP (`200 OK`) checks and are documented solely as backups if any primary `B1–B4` asset encounters an unrecoverable audio corruption issue during acquisition:

1. **MIT `6.006` (Spring 2020) — *Lecture 13: Dijkstra's Algorithm*** (`Jason Ku`, `57.27 min`, `6,493` VTT words, `134,403,113` B / `128.18 MiB` MP4, `AUDIENCE:` Q&A, `CC BY-NC-SA 4.0`): [Resource Page](https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/resources/lecture-13-dijkstra/). Held as CS/Algorithms backup; `6.034` L05 (`B1`) was preferred for slightly shorter duration and classroom caption/inaudible challenge.
2. **MIT `7.016` (Fall 2018) — *Lecture 7: Replication*** (`Barbara Imperiali`, `51.44 min`, `6,994` VTT words, `122,540,901` B / `116.86 MiB` MP4, `inaud=4`, `CC BY-NC-SA 4.0`): [Resource Page](https://ocw.mit.edu/courses/7-016-introductory-biology-fall-2018/resources/lecture-7-replication/). Held as Life Sciences backup if biological terminology screening is needed alongside CS/Math/EE/Physics.

---

## 5. Feasibility Projection & Strict Next-Step Controls

- **Storage Footprint on `D:`:** Total MP4 size across `B1–B4` is `442,318,224` bytes (`421.83 MiB` / `< 0.5 GiB`), plus `~0.18 MB` VTT/PDF — negligible relative to the **`70.705 GiB`** free space on `D:\`.
- **CPU ASR Runtime Projection (`Ryzen 5 4500U`, `CUDA: False`):** Scaling from the measured frozen `Faster-Whisper large-v3` calibration rate (`2.54× RT` on `6.0002` L04), `163.02 min` of audio projects to roughly **`~6.9 hours` total CPU ASR** (`~45 min` for `B4`, `~1.8–2.3 h` each for `B1–B3`). Crucially, ASR runs **once per lecture** on `B1–B4`, after which all candidate summarisation models share the identical frozen `asr.json` files (per [summariser_selection_plan.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/summariser_selection_plan.md) Section `5.1`).
- **Pre-Download & Zero-Leakage Guardrails:**
  1. Do **not** download any Stage B media files or candidate summariser checkpoints until explicit acquisition authorization is given.
  2. Never treat Stage B (`B1–B4`) results as independent validation or unbiased main-study estimates.
  3. Lock the `8–15` target concepts per Stage B lecture from WAV audio + verified reference transcripts **prior** to running any candidate summarisation model (`Stage B` protocol freeze rule).
