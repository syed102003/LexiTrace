# LexiTrace Phase 2 Stage C Acquisition Manifest Report

- **Created:** `2026-12-20`
- **Manifest File:** [stage_c_acquisition_manifest.json](../stage_c_acquisition_manifest.json)
- **Immutable Source Audit:** `design_b_30_audit.json` (`SHA-256: 978313268bbf73f2d7683c231f258260445a37b059591b6af45e14cf0491b597`)
- **Scope:** `30` primary lectures (`C01`–`C30`; `6` MIT OCW courses × `5` lectures, `10` per broad domain) + `1` reserve (`C_RES_01`: `RES.6-007 L15` backing `C23`: `RES.6-007 L14`)
- **Acquisition Status:** **Metadata-Only Lock — No Stage C Audio Downloaded or Processed**

## 1. Corpus Summary (Corrected `RES.6-007 L14` Primary Totals)

| Course | Domain Group | Primary (`n`) | Lecture IDs | Lectures | Duration (`min` / `h`) | VTT Words | MP4 Size (`MB`) |
| :--- | :--- | :-: | :--- | :--- | :-: | :-: | :-: |
| **`6.0001`** | CS & Data Science | 5 | `C01–C05` | `L2, L4, L6, L9, L12` | `228.28 m` (`3.80 h`) | `37,791` | `539.49` |
| **`6.0002`** | CS & Data Science | 5 | `C06–C10` | `L2, L5, L8, L11, L14` | `244.32 m` (`4.07 h`) | `33,295` | `571.13` |
| **`6.041`** | Mathematics & Theory | 5 | `C11–C15` | `L3, L8, L13, L18, L23` | `249.17 m` (`4.15 h`) | `35,243` | `575.03` |
| **`18.404J`** | Mathematics & Theory | 5 | `C16–C20` | `L3, L8, L14, L19, L24` | `388.22 m` (`6.47 h`) | `52,934` | `868.09` |
| **`RES.6-007`** | EE & Signal Processing | 5 | `C21–C25` | `L4, L9, L14, L19, L24` | `231.83 m` (`3.86 h`) | `28,449` | `536.90` |
| **`6.003`** | EE & Signal Processing | 5 | `C26–C30` | `L3, L8, L13, L18, L23` | `256.38 m` (`4.27 h`) | `34,179` | `591.51` |
| **TOTAL (Primary)** | **3 Domains (`10` each)** | **30** | **`C01`–`C30`** | **`6 × 5`** | **`1598.20 m` (`26.64 h`)** | **`221,891`** | **`3682.15` (`3.68 GB`)** |

### Domain Totals (`10` Primary Lectures per Domain)

| Domain Group | Courses | Primary (`n`) | Duration (`min` / `h`) | VTT Words | MP4 Size (`GB`) |
| :--- | :--- | :-: | :-: | :-: | :-: |
| **CS & Data Science** | `6.0001, 6.0002` | 10 | `472.60 m` (`7.88 h`) | `71,086` | `1.11 GB` |
| **Mathematics & Theory** | `18.404J, 6.041` | 10 | `637.38 m` (`10.62 h`) | `88,177` | `1.44 GB` |
| **EE & Signal Processing** | `6.003, RES.6-007` | 10 | `488.22 m` (`8.14 h`) | `62,628` | `1.13 GB` |

### Planning Arithmetic Correction & Reserve Specification

- **Corrected `RES.6-007` Row:** Prior planning notes mixed `L15` duration/words (`239.03 min` / `28,313` words) with `L14` MP4 size (`537.0 MB`). With **`RES.6-007 L14` (`C23`)** locked as primary, exact `RES.6-007` totals are **`231.83 min` (`3.86 h`)**, **`28,449` VTT words**, and **`536.90 MB`** (`231.83 + 256.38 = 488.22 min`, `28,449 + 34,179 = 62,628` words for EE & Signal Processing; `1,598.20 min` / `26.64 h`, `221,891` words, `3.68 GB` overall).
- **Reserve Entry (`C_RES_01`):** `RES.6-007 L15` (*Lecture 15: Discrete-Time Modulation*, `00:42:53`, `5,088` VTT words, `99.69 MB`) is designated `role: "reserve"` for `C23` (`RES.6-007 L14`). If activated, grand totals shift cleanly to `1605.40 min` (`26.76 h`), `221,755` words, and `3.70 GB`.

## 2. Full Lecture Registry (`30` Primary + `1` Reserve)

| ID | Role | Course | Lec | Title | Dur | Words | MP4 (`MB`) | License |
| :--- | :--- | :--- | :-: | :--- | :-: | :-: | :-: | :--- |
| `C01` | `primary` | `6.0001` | `L02` | Lecture 2: Branching and Iteration | `00:43:22` | `6,487` | `103.14` | `CC BY-NC-SA 4.0` |
| `C02` | `primary` | `6.0001` | `L04` | Lecture 4: Decomposition, Abstraction, and Functions | `00:41:00` | `6,353` | `97.24` | `CC BY-NC-SA 4.0` |
| `C03` | `primary` | `6.0001` | `L06` | Lecture 6: Recursion and Dictionaries | `00:48:13` | `8,958` | `113.03` | `CC BY-NC-SA 4.0` |
| `C04` | `primary` | `6.0001` | `L09` | Lecture 9: Python Classes and Inheritance | `00:47:19` | `7,212` | `111.45` | `CC BY-NC-SA 4.0` |
| `C05` | `primary` | `6.0001` | `L12` | Lecture 12: Searching and Sorting | `00:48:23` | `8,781` | `114.63` | `CC BY-NC-SA 4.0` |
| `C06` | `primary` | `6.0002` | `L02` | Lecture 2: Optimization Problems | `00:47:53` | `5,845` | `112.35` | `CC BY-NC-SA 4.0` |
| `C07` | `primary` | `6.0002` | `L05` | Lecture 5: Random Walks | `00:49:11` | `6,199` | `114.95` | `CC BY-NC-SA 4.0` |
| `C08` | `primary` | `6.0002` | `L08` | Lecture 8: Sampling and Standard Error | `00:46:37` | `5,661` | `108.67` | `CC BY-NC-SA 4.0` |
| `C09` | `primary` | `6.0002` | `L11` | Lecture 11: Introduction to Machine Learning | `00:51:22` | `9,587` | `120.83` | `CC BY-NC-SA 4.0` |
| `C10` | `primary` | `6.0002` | `L14` | Lecture 14: Classification and Statistical Sins | `00:49:16` | `6,003` | `114.33` | `CC BY-NC-SA 4.0` |
| `C11` | `primary` | `6.041` | `L03` | Lecture 3: Independence | `00:46:28` | `6,465` | `107.26` | `CC BY-NC-SA 4.0` |
| `C12` | `primary` | `6.041` | `L08` | Lecture 8: Continuous Random Variables | `00:50:28` | `7,246` | `116.44` | `CC BY-NC-SA 4.0` |
| `C13` | `primary` | `6.041` | `L13` | Lecture 13: Bernoulli Process | `00:50:56` | `6,975` | `117.54` | `CC BY-NC-SA 4.0` |
| `C14` | `primary` | `6.041` | `L18` | Lecture 18: Markov Chains III | `00:51:48` | `7,412` | `119.54` | `CC BY-NC-SA 4.0` |
| `C15` | `primary` | `6.041` | `L23` | Lecture 23: Classical Statistical Inference I | `00:49:30` | `7,145` | `114.25` | `CC BY-NC-SA 4.0` |
| `C16` | `primary` | `18.404J` | `L03` | Lecture 3: Regular Pumping Lemma, Finite Automata → Regular Expressions, CFGs | `01:09:48` | `9,920` | `156.92` | `CC BY-NC-SA 4.0` |
| `C17` | `primary` | `18.404J` | `L08` | Lecture 8: Undecidability | `01:16:48` | `10,996` | `171.84` | `CC BY-NC-SA 4.0` |
| `C18` | `primary` | `18.404J` | `L14` | Lecture 14: P and NP, SAT, Poly-Time Reducibility | `01:19:09` | `10,172` | `176.70` | `CC BY-NC-SA 4.0` |
| `C19` | `primary` | `18.404J` | `L19` | Lecture 19: Games, Generalized Geography | `01:19:26` | `10,741` | `178.22` | `CC BY-NC-SA 4.0` |
| `C20` | `primary` | `18.404J` | `L24` | Lecture 24: Probabilistic Computation (cont.) | `01:23:02` | `11,105` | `184.40` | `CC BY-NC-SA 4.0` |
| `C21` | `primary` | `RES.6-007` | `L04` | Lecture 4: Convolution | `00:52:13` | `5,769` | `120.69` | `CC BY-NC-SA 4.0` |
| `C22` | `primary` | `RES.6-007` | `L09` | Lecture 9: Fourier Transform Properties | `00:49:23` | `5,909` | `114.25` | `CC BY-NC-SA 4.0` |
| `C23` | `primary` | `RES.6-007` | `L14` | Lecture 14: Demonstration of Amplitude Modulation | `00:35:41` | `5,224` | `82.95` | `CC BY-NC-SA 4.0` |
| `C24` | `primary` | `RES.6-007` | `L19` | Lecture 19: Discrete-Time Sampling | `00:49:22` | `6,208` | `114.67` | `CC BY-NC-SA 4.0` |
| `C25` | `primary` | `RES.6-007` | `L24` | Lecture 24: Butterworth Filters | `00:45:11` | `5,339` | `104.35` | `CC BY-NC-SA 4.0` |
| `C26` | `primary` | `6.003` | `L03` | Lecture 3: Feedback, Poles, and Fundamental Modes | `00:51:16` | `6,516` | `118.16` | `CC BY-NC-SA 4.0` |
| `C27` | `primary` | `6.003` | `L08` | Lecture 8: Convolution | `00:53:37` | `6,642` | `123.78` | `CC BY-NC-SA 4.0` |
| `C28` | `primary` | `6.003` | `L13` | Lecture 13: Continuous-Time (CT) Feedback and Control, Part 2 | `00:48:42` | `6,996` | `112.47` | `CC BY-NC-SA 4.0` |
| `C29` | `primary` | `6.003` | `L18` | Lecture 18: Discrete-Time (DT) Fourier Representations | `00:51:37` | `7,356` | `119.17` | `CC BY-NC-SA 4.0` |
| `C30` | `primary` | `6.003` | `L23` | Lecture 23: Modulation, Part 1 | `00:51:11` | `6,669` | `117.93` | `CC BY-NC-SA 4.0` |
| `C_RES_01` | `reserve` | `RES.6-007` | `L15` | Lecture 15: Discrete-Time Modulation | `00:42:53` | `5,088` | `99.69` | `CC BY-NC-SA 4.0` |

## 3. Licensing, Provenance & Pre-Acquisition Notes

- **License:** All `31` entries carry **`CC BY-NC-SA 4.0`** (`https://creativecommons.org/licenses/by-nc-sa/4.0/`). Credit MIT OpenCourseWare and each course's faculty author(s), retain raw MP4/slides locally, and apply ShareAlike + Non-Commercial terms to distributed derived artifacts.
- **Transcript Provenance:** MIT OCW VTT captions and transcript PDFs are accessibility transcripts, **not** expert-verified gold references.
- **Pre-Verified Live HTTP Status (`2026-12-20`):** `155/155` URLs (`31` × resource page, MP4 `HEAD`, VTT, transcript PDF, paired slides PDF) returned `HTTP 200 OK` with `0` MP4 `Content-Length` mismatches.
- **Genuine Operational Items Before Running Stage C Corpus:** (1) full MP4 download, `ffmpeg` audio extraction, and 3-point audio QA (including `RES.6-007 L14` demo visual dependency vs `C_RES_01` and `6.003 L13` physical demo / `AUDIENCE: [INAUDIBLE]` floor turns); and (2) confirming target translation language(s) (`urd_Arab` only vs `ur/ks/hi/kn`) and Colab T4 vs local CPU execution for NLLB per `lexitrace_pipeline_freeze_v1.md` Section `5.4`.
