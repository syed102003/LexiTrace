# Stage C Reference Concept Inventory — Independent Multimodal Validation Report

**Status:** `PRE-LOCK VALIDATION COMPLETE — INVENTORIES REMAIN UNLOCKED`  
**Evaluation Integrity Compliance:** Zero inspection of `summary_en.json`, `translation_hi.json`, or `translation_ur.json`. All original CSV/MD files in `Phase2_StageC/evaluation/concept_inventory/drafts/` are preserved completely untouched.

## 1. Methodological Summary

Because Stage C measures **ASR accuracy** (`asr_status`) as well as downstream summarisation and translation, ASR transcripts cannot serve as sole ground truth:
1. **Targeted Audio Verification (`131` unresolved + `10` prior WAV clips + `29` clean-ASR spot-checks):** Extracted `124` short `.wav` clips from `audio_16k_mono.wav` (`+ 10` prior clips) and inspected them via audio reading (`read_file`, exposing `00:00-00:37` segments per clip).
2. **Video Frame Verification (`70` keyframes from `source.mp4`):** Extracted `source.mp4` frames at concept midpoint timestamps for all visual/slide/blackboard-deictic unresolved concepts.
3. **Independent ASR-Omission Scan (`30` lectures):** Computed RMS acoustic energy across all inter-segment gaps `>= 8.0s` in `audio_16k_mono.wav` relative to speech baseline and listened to all `23` audible gap clips.
4. **Duplication & Granularity Audit (`315` concepts):** Checked within-lecture, cross-lecture, statement-length, evidence-length, and importance calibration consistency.

## 2. Independent Verification Breakdown Across All `315` Concepts

| Independent Verification Status | Count | % of 315 | Interpretation |
|---|---:|---:|---|
| `Unchecked_Clean_ASR_Candidate` | 145 | 46.03% | See per-concept CSV |
| `Requires_Human_Review_Ambiguous_or_Illegible` | 85 | 26.98% | See per-concept CSV |
| `Verified_Audio_Exact` | 24 | 7.62% | See per-concept CSV |
| `Verified_Video_Slide_or_Board` | 23 | 7.30% | See per-concept CSV |
| `Verified_Audio_and_Video` | 20 | 6.35% | See per-concept CSV |
| `Verified_Audio_Corrected_ASR` | 14 | 4.44% | See per-concept CSV |
| `Verified_Audio_Speaker_Slip` | 4 | 1.27% | See per-concept CSV |

### Human Review Priority Summary

- **`P1_Human_Audio_or_Video_Required`:** `85` concepts (WAV `00:37` cutoff occurred before the disputed utterance, OR `source.mp4` frame was occluded/low-resolution/washed-out — **explicitly kept unverified** in `stage_c_human_review_queue.csv`).
- **`P2_Apply_or_Confirm_Source_Correction`:** `81` concepts (concrete audio/video discrepancy or equation improvement directly observed; awaiting human approval before modifying/locking).
- **`P3_Spot_or_Full_Audio_Signoff`:** `145` `Clean_ASR_Candidate` concepts outside the `29`-lecture audio spot-check (kept explicitly `Unchecked_Clean_ASR_Candidate` so ASR coherence is never conflated with independent verification).
- **`Resolved_Ready_For_Human_Lock_Review`:** `4` concepts independently verified exact by WAV audio and/or legible `source.mp4` frame.

## 3. Clean-ASR Spot-Check & ASR-vs-Speaker Attribution Findings

- Out of **`29` `Clean_ASR_Candidate` spot-checks** (`1` per lecture for `29` lectures with clean candidates; `C19` had `0` clean candidates):
  - Zero clean spot-check concepts exhibited major semantic ASR falsification in the audible clip windows inspected (while `2` spot-check clips — `C27_C01` and `C29_C01` — missed the target speech window and were placed in P1 human review).
- **Critical attribution corrections caught directly by WAV/MP4 inspection (do NOT misattribute to speaker):**
  - `C20_C10` (`18.404J L24`): ASR transcribed `'the polynomials have to be the same'`, whereas WAV audio directly confirms the lecturer said **`'They have to be different polynomials'`** — an ASR semantic polarity inversion!
  - `C16_C01` (`18.404J L03`): Audio proves the 5x repeated sentence in Chunk 5 was a Whisper decoding loop, NOT spoken by the lecturer.
  - `C12_C07` (`6.041 L08`): Audio confirms clean speech `'the density is the derivative of the CDF'` (ASR inserted phantom `'of the density.'`).
  - `C19_C05` (`18.404J L19`): `source.mp4` frame recovers the exact QBF omitted from speech: $\phi = \exists x\,\forall y\,[(x \lor y) \land (\bar{x} \lor \bar{y})]$.
  - `C30_C11` (`6.003 L23`): `source.mp4` slide specifies AM band `540–1600 kHz` (`106` channels, $T_{\max} \approx 0.3\,\mu\text{s}$), resolving spoken/ASR omission of factor of 2.
  - `C26_C03` & `C26_C08` (`6.003 L03`): Slides verify exact equations `(1 - 0.7R)(1 - 0.9R)Y = X` and Fibonacci functional `1/(1 - R - R^2)`.

## 4. Potential ASR-Omitted Concepts (`audio_16k_mono.wav` Gap Audit)

Across all `30` lectures (`23` audible gap clips `>= 8.0s` inspected via WAV):
- **Confirmed unmic'd student technical explanations completely absent from `asr.json`:**
  1. **`C29` (`6.003 L18`, `03:41.5-04:00.7`):** Floor student gives full high-pass $|\text{zero}|/|\text{pole}|$ magnitude-ratio derivation as $\omega \to \infty$; Whisper dropped the entire student turn cleanly.
  2. **`C28` (`6.003 L13`, `10:49.9-11:10.0`):** Floor student explains mass/gain ($K, M$) scaling effects under weight changes (`1/8` to `1/8000`); completely dropped from `asr.json`.
  3. **`C27` (`6.003 L08`, `41:12.3-41:27.7`):** Student asks whether convolution of same-sided functions starts at $t=0$; dropped from `asr.json`.
- **Non-speech gaps confirmed harmless:** `C28` `83.0s` gap (`violin/string resonance demo`), `C22` bell tones, `C23`/`C25` MIT OCW intro music, `C05` step clicks, and silent board-writing pauses.
- **Limitations of automated gap scan:** Short pauses `< 8.0s` (e.g., rapid back-and-forth student questions in high-VAD-drop lectures `C26` `18.81%`, `C27` `14.66%`, `C28` `14.32%`, `C06` `14.06%`, `C07` `11.91%`, `C10` `11.68%`) require human listening to rule out brief unmic'd turns.

## 5. Duplication, Title Coverage & Granularity Audit (`315` Concepts)

- **Statement duplication:** `0` within-lecture concept statement pairs had `SequenceMatcher >= 0.65`, and `0` cross-lecture pairs within the same course exceeded `>= 0.72` name similarity.
- **Distinct high-similarity name pairs (`4`):** `C08_C01`/`C08_C02` (Simple Random vs. Stratified Sampling), `C17_C03`/`C17_C06` (Cantor Reals vs. $A_{TM}$ Diagonalization), `C18_C01`/`C18_C03` (`P` vs. `NP`), `C19_C01`/`C19_C02` (GG Forced Win vs. Trace) — all `4` verified conceptually distinct.
- **Same-chunk co-occurrence (`2`):** `C02_C05` & `C02_C06` share Chunk `18`; `C27_C01` & `C27_C06` share Chunk `19` (cleanly separable principles/examples).
- **Importance & granularity skew noted for calibration:** `C01` (`10/10` Core) and `C09` (`12/12` Core) marked zero concepts `Supporting`, whereas `C23` had `6 Core / 5 Supporting`; mean `source_evidence` excerpt length varies from `53–76w` (`RES.6-007`/`6.003`/`18.404J`) to `148–169w` (`6.0002`/`6.041`). Standardizing Core vs. Supporting thresholds is recommended prior to locking.

## 6. Per-Lecture Validation Table (`C01`–`C30`)

| ID | Course | Draft Total | Audio Exact | Audio ASR Error | Audio Slip | Video Slide/Board | Audio+Video | P1 Human Review Needed | Unchecked Clean ASR | VAD Dropped |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `C01` | `6.0001` | 10 | 0 | 0 | 0 | 2 | 0 | 4 | 4 | 8.47% |
| `C02` | `6.0001` | 10 | 0 | 0 | 0 | 0 | 0 | 2 | 8 | 6.64% |
| `C03` | `6.0001` | 10 | 0 | 1 | 1 | 0 | 0 | 1 | 7 | 3.19% |
| `C04` | `6.0001` | 10 | 1 | 0 | 0 | 0 | 0 | 2 | 7 | 7.55% |
| `C05` | `6.0001` | 10 | 1 | 1 | 0 | 0 | 0 | 1 | 7 | 4.62% |
| `C06` | `6.0002` | 11 | 0 | 0 | 0 | 0 | 0 | 6 | 5 | 14.06% |
| `C07` | `6.0002` | 11 | 0 | 0 | 0 | 0 | 0 | 5 | 6 | 11.91% |
| `C08` | `6.0002` | 12 | 0 | 0 | 0 | 0 | 0 | 2 | 10 | 8.1% |
| `C09` | `6.0002` | 12 | 0 | 0 | 1 | 0 | 0 | 4 | 7 | 1.54% |
| `C10` | `6.0002` | 12 | 0 | 1 | 0 | 0 | 0 | 5 | 6 | 11.68% |
| `C11` | `6.041` | 11 | 1 | 0 | 0 | 5 | 2 | 3 | 0 | 3.33% |
| `C12` | `6.041` | 11 | 3 | 0 | 0 | 1 | 2 | 0 | 5 | 1.28% |
| `C13` | `6.041` | 11 | 2 | 0 | 0 | 1 | 0 | 2 | 6 | 4.95% |
| `C14` | `6.041` | 11 | 2 | 1 | 0 | 4 | 0 | 2 | 2 | 3.21% |
| `C15` | `6.041` | 11 | 3 | 0 | 0 | 0 | 2 | 2 | 4 | 0.75% |
| `C16` | `18.404J` | 10 | 0 | 0 | 0 | 1 | 0 | 5 | 4 | 3.24% |
| `C17` | `18.404J` | 10 | 1 | 1 | 0 | 0 | 0 | 5 | 3 | 3.98% |
| `C18` | `18.404J` | 10 | 1 | 1 | 0 | 0 | 0 | 2 | 6 | 3.61% |
| `C19` | `18.404J` | 10 | 0 | 1 | 1 | 1 | 3 | 4 | 0 | 4.01% |
| `C20` | `18.404J` | 10 | 1 | 0 | 0 | 0 | 2 | 2 | 5 | 6.45% |
| `C21` | `RES.6-007` | 10 | 1 | 0 | 1 | 0 | 3 | 2 | 3 | 3.79% |
| `C22` | `RES.6-007` | 10 | 1 | 1 | 0 | 3 | 1 | 3 | 1 | 3.94% |
| `C23` | `RES.6-007` | 11 | 1 | 1 | 0 | 0 | 0 | 2 | 7 | 3.85% |
| `C24` | `RES.6-007` | 10 | 1 | 1 | 0 | 0 | 0 | 1 | 7 | 2.31% |
| `C25` | `RES.6-007` | 10 | 1 | 1 | 0 | 0 | 1 | 3 | 4 | 2.98% |
| `C26` | `6.003` | 10 | 1 | 0 | 0 | 2 | 1 | 5 | 1 | 18.81% |
| `C27` | `6.003` | 10 | 0 | 1 | 0 | 1 | 1 | 4 | 3 | 14.66% |
| `C28` | `6.003` | 10 | 1 | 0 | 0 | 1 | 0 | 3 | 5 | 14.32% |
| `C29` | `6.003` | 10 | 0 | 1 | 0 | 1 | 0 | 2 | 6 | 10.54% |
| `C30` | `6.003` | 11 | 1 | 1 | 0 | 0 | 2 | 1 | 6 | 10.06% |

## 7. Explicit Scope Requiring Human Inspection Prior to Locking

1. **Audio clip-window / uncaptured-utterance items (`52` P1 concepts):** Because WAV `read_file` exposed only `00:00-00:37` of multi-chunk ranges (`~70-150s`), human reviewers must listen to the remainder (`00:37-end`) of these concept timestamps.
2. **Visual / occluded / blurry / off-slide video items (`33` P1 concepts):** Chalk writing, overhead transparencies, or lecturer-occluded equations in 300k MP4 frames (`C11_C03`, `C11_C05`, `C14_C09`, `C22_C02`, `C25_C01`, `C27_C08`, `C28_C09`, etc.) require human inspection of full video or official MIT OCW lecture notes/PDFs.
3. **`145` Unchecked `Clean_ASR_Candidate` concepts:** Explicitly labeled `Unchecked_Clean_ASR_Candidate` (P3) until human spot/full audio sign-off prior to locking.
