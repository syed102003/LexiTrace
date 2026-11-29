# LexiTrace — Phase 2 MCIF-ST Methodological Pilot Results Report

**Project:** *LexiTrace: Tracking Technical Concepts Through ASR, Summarisation and Translation in Cross-Lingual Lectures*  
**Date:** 2026-11-29  
**Scope & Guardrails:** 5-talk `FBK-MT/MCIF-ST` methodological pilot (`28.63 min` audio, `55` blind-selected concepts). Frozen `Phase1_Baseline/` remains **completely unmodified**; `0` MIT OCW main-study lectures were downloaded or processed; no multi-annotator IAA or statistical validation is claimed.

---

## Executive Readiness Decision

> [!IMPORTANT]
> **Recommendation: `NEEDS_REVISION_AND_CALIBRATION` (Do NOT launch `N = 30` MIT OCW main-study acquisition or annotation yet.)**
>
> **Summary Rationale:** While the end-to-end annotation schema successfully isolated upstream ASR/summarisation failures from NLLB translation errors across `55/55` concepts, **three hard readiness triggers from `pilot_planning_report.md` Section 7 failed or exposed structural bottlenecks:**
> 1. **CPU ASR Infeasibility (`~4.10x RT`):** Frozen `Faster-Whisper large-v3` on CPU (`int8`, `beam_size=5`, `word_timestamps=True`) averaged **`4.096x` real-time** across the 4 timed talks — projecting to **`109.12 CPU hours` (~4.55 continuous days)** just for ASR on `26.64 hours` of MIT OCW audio.
> 2. **FLAN-T5 `chunk_words: 180` Pipeline Collapse (`80.0%` loss/distortion before translation):** `google/flan-t5-base` with `chunk_words=180` omitted (`34/55`) or distorted (`10/55`) **`44/55` (`80.0%`)** of pre-selected concepts — leaving only **`2/55` (`3.6%`)** end-to-end `Correct` in Urdu and drowning downstream NLLB evaluation in empty/corrupted inputs.
> 3. **Unmeasured Dual-Annotator Reliability & Long-Lecture Calibration Gap:** This pilot pass was executed by a single rater (`IAA = N/A`), with `31/55` concept anchors relying on adjacent-context spot-checks rather than direct per-segment audio clips (`24/55` directly clip-verified), and short `4.6–7.1 min` ACL talks did not test `40–85 min` MIT OCW chunking (`33–61` chunks/lecture) or human stopwatch time.
>
> **Recommended Next Gate:** Revise the Phase 2 protocol (Section 6 below), run a **1-lecture MIT OCW tooling/runtime/IAA calibration check** (including GPU vs CPU verification and documented Phase 2 summarisation condition comparison alongside frozen Phase 1), and then finalize `N = 30`.

---

## 1. Observed Execution Results (Pipeline, Preprocessing & Infrastructure)

All factual outputs below come directly from immutable pilot data in `Phase2_Pilot/data/original/`, working prep logs in `Phase2_Pilot/data/working/`, pipeline JSON outputs in `Phase2_Pilot/results/`, and computed metrics in [pilot_metrics_summary.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/annotations/pilot_metrics_summary.json).

### 1.1 Pilot Talks Processed (`5/5` Complete Across All Pipeline Stages)

| `talk_id` | WAV Duration (`LONG_AUDIO`) | Segments (`en.txt` / `yaml`) | Prep Normalization / Flags | `asr.json` (`Whisper large-v3`) | `summary_en.json` (`flan-t5-base`) | `translation_ur.json` (`nllb-600M`) |
| :--- | :---: | :---: | :--- | :---: | :---: | :---: |
| `myfXyntFYL` | `277.03 s` (`4.62 min`) | `37` | Outer `"` + `""` unescaped | Complete (`19:08:41`) | Complete (`19:10:24`) | Complete (`19:13:32`) |
| `OiqEWDVtWk` | `299.00 s` (`4.98 min`) | `30` | Outer `"` + `""` unescaped | Complete (`19:30:41`) | Complete (`19:31:32`) | Complete (`20:55:56`) |
| `JhbtCwcsWY` | `357.54 s` (`5.96 min`) | `39` | Dual speaker flagged (`spk=15`) | Complete (`19:52:30`) | Complete (`19:52:49`) | Complete (`20:56:51`) |
| `vrydRuOXbT` | `358.27 s` (`5.97 min`) | `43` | Unwrapped baseline | Complete (`20:21:23`) | Complete (`20:21:35`) | Complete (`20:57:17`) |
| `rxrToXvRyM` | `425.81 s` (`7.10 min`) | `52` | Outer `"` + `40` `""` pairs unescaped | Complete (`20:54:13`) | Complete (`20:54:25`) | Complete (`20:57:47`) |
| **Total** | **`1,717.65 s` (`28.63 min`)** | **`201`** | **`71` log entries (`22` CSV fixes, `60` flagged)** | **`5/5` Complete** | **`5/5` Complete** | **`5/5` Complete** |

- **Step 1 File Preparation ([step1_prepare_files.py](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/scripts/step1_prepare_files.py)):** Preserved `Phase2_Pilot/data/original/` untouched (`en.txt`, `audio-segments.yaml`, `5` WAVs, `5` ACL PDFs). Logged `71` entries in [normalization_changelog.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/data/working/normalization_changelog.json) (`22` mechanical CSV-quote unescaping operations across segments; `60` flagged segments retained verbatim without silent correction; `60` sliced WAV clips generated in `Phase2_Pilot/data/working/audio_clips/`).
- **Step 2 Audio Clip Audit ([audio_verification_log.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/data/working/audio_verification_log.json)):** **`33` flagged audio clips** were directly listened to and logged:
  - **`23` Accurate** (including `6` minor surface notes: L2 phrasing, cleaned false-start, speaker transition, minor disfluency/hesitation/syntax tweaks)
  - **`9` Inaccurate** (`7` lexical/semantic errors such as `myfXyntFYL_0006` `"transition"`, `myfXyntFYL_0018` `"several short promptings"`, `myfXyntFYL_0026` `"so"`, `myfXyntFYL_0032` `"made"` vs *"omitted"*, `vrydRuOXbT_0003` `"Karen Fences"`, `vrydRuOXbT_0007` repeated `"an acceptable"` vs *"unacceptable"*, `vrydRuOXbT_0036` `"print"` vs *"trend"*; `1` spelling error `OiqEWDVtWk_0000` `"Foundazione"`; `1` fast-speech elision `OiqEWDVtWk_0023` `"pre-translation"` vs *"speech translation"*)
  - **`1` Uncertain / Disputed** (`JhbtCwcsWY_0001`: compressed syllable sounding ambiguous between *"text identification"* and *"text simplification"*, disambiguated only via segments `0003–0004` + ACL PDF).

### 1.2 Frozen Phase 1 Baseline Infrastructure Issues Encountered (No Phase 1 Files Modified)

To execute frozen `Phase1_Baseline` configuration (`Phase1_Baseline/config/config.yaml`: `faster-whisper large-v3` on `cpu`/`int8`/`beam_size=5`/`vad_filter=True`/`word_timestamps=True`, `google/flan-t5-base` with `chunk_words=180`/`max_input_tokens=512`/`max_new_tokens=256`, `facebook/nllb-200-distilled-600M` `eng_Latn -> urd_Arab`) into `Phase2_Pilot/results/` via wrapper [run_phase1_pilot.py](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/scripts/run_phase1_pilot.py), **two real infrastructure issues required manual wrapper intervention:**
1. **`pipeline.ROOT` Hardcoding Bug:** `Phase1_Baseline/code/pipeline.py` computes relative paths via `path.relative_to(ROOT)` inside `save_json()` / `load_json()`. Redirecting `DATA_ROOT` and `RESULTS_ROOT` without also monkey-patching `pipeline.ROOT` crashed with `ValueError`.
2. **Split Offline HuggingFace Cache Roots:** On the local workstation, `Systran/faster-whisper-large-v3` and `google/flan-t5-base` resided in `C:\Users\user\.cache\huggingface\hub`, whereas `facebook/nllb-200-distilled-600M` resided in `D:\LexiTrace\LexiTraceCache\hub` (while `D:\` held a 0-byte `.incomplete` Faster-Whisper blob that caused an initial download hang). Running with `HF_HUB_OFFLINE=1` required splitting `--stages asr summarise` (`C:\...`) and `--stages translate` (`D:\...`).

---

## 2. Measured Pipeline Runtimes & Feasibility Metrics (Observed vs Unmeasured)

### 2.1 Measured Compute Runtimes ([runtime_log_asr_natural.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/results/runtime_log_asr_natural.json))

All runs executed in CPU mode (`torch` CPU environment; `cuda: False`).

| `talk_id` | Audio Duration | ASR (`large-v3`, CPU `int8`) | ASR RTF (`×RT`) | Summarise (`flan-t5-base`) | Translate (`nllb-600M`) | Total Timed |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `myfXyntFYL` | `277.03 s` (`4.62m`) | *Not isolated in log*\* | *N/A*\* | *Not isolated in log*\* | `25.34 s` | `25.34 s` *(translate only logged)* |
| `OiqEWDVtWk` | `299.00 s` (`4.98m`) | `968.50 s` (`16.14m`) | **`3.24x`** | `50.05 s` | `88.92 s` | `1,107.47 s` (`18.46m`) |
| `JhbtCwcsWY` | `357.54 s` (`5.96m`) | `1,259.54 s` (`20.99m`) | **`3.52x`** | `18.71 s` | `55.89 s` | `1,334.14 s` (`22.24m`) |
| `vrydRuOXbT` | `358.27 s` (`5.97m`) | `1,714.78 s` (`28.58m`) | **`4.79x`** | `11.47 s` | `25.79 s` | `1,752.04 s` (`29.20m`) |
| `rxrToXvRyM` | `425.81 s` (`7.10m`) | `1,957.85 s` (`32.63m`) | **`4.60x`** | `12.15 s` | `29.77 s` | `1,999.77 s` (`33.33m`) |
| **Aggregate** | **`1,440.62 s` (4 timed ASR)** | **`5,900.67 s` (`98.34m`)** | **`4.096x`** | **Mean `23.09 s`** *(4 talks)* | **Mean `45.14 s`** *(5 talks)* | `18.46 – 33.33 min/talk` |

*\*Note on `myfXyntFYL`: Initial ASR & summarisation ran prior to wiring `perf_counter()` into `runtime_log_asr_natural.json` (`asr.json` written `19:08:41`, `summary_en.json` written `19:10:24`, delta `103 s`; exact ASR wall-clock duration was not captured in the JSON log and is therefore excluded from RTF averages).*

- **CPU Projection to Provisional `N = 30` MIT OCW Main Study (`26.64 hours`):** At the observed `4.096x` CPU real-time factor (`5,900.67 s / 1,440.62 s`), `26.64 hours` of lecture audio projects to **`109.12 CPU hours` (~4.55 continuous days)** strictly for ASR, before counting retries, summaries, or translation. Contrast FLAN-T5 (`~11–50 s/talk`) and NLLB (`~25–89 s/talk`), which scale to `<1 hour` total even on CPU.

### 2.2 Human Labor & Inter-Annotator Timing Status

| Feasibility Dimension | Status in Pilot | Observed Record / Gap |
| :--- | :--- | :--- |
| Blind concept inventory size | **Measured** | **`55` concepts** (`11` per talk across `5` talks; target `8–15/talk`) in [concept_selection_blind.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/annotations/concept_selection_blind.json) |
| Direct clip verification coverage | **Measured** | `33` flagged WAV clips listened (`24/55` target concept anchors directly audio-verified; `31/55` unverified directly in clip audit) |
| Prep / Verification / Annotation wall-clock timing | **Not separately stopwatch-timed** | File timestamps span `18:51:59` (`step1_prepare_files.py`) to `21:01:34` (`pilot_concept_trajectories.json`) interleaved with `~105 min` of background inference; isolated human-rater `minutes per audio-minute` (`×RT`) for MIT OCW `40–85 min` lectures was **not** captured in this AI-assisted single pass |
| Inter-Annotator Agreement (`IAA` / $\kappa$) | **Not Measured (`N/A`)** | Single-rater pass only; Section 7's `>= 80%` dual-annotator pass gate remains untested |

---

## 3. Concept Trajectory Results Across `A → R → S → E → U` (Human Judgments)

> **Epistemic Tag:** All classifications in [pilot_concept_trajectories.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/annotations/pilot_concept_trajectories.json) reflect **single-rater human/analytical judgments** (`IAA = N/A`) tracing the `55` blind-locked concepts selected prior to inspecting `S`, `E`, or `U`. All aggregate figures below were computed programmatically by [summarize_pilot_metrics.py](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/scripts/summarize_pilot_metrics.py).

### 3.1 Overall Concept Inventory & Stage Preservation (`N = 55`)

- **Composition:** `42` `Technical` (`76.4%`) vs `13` `Ordinary` control (`23.6%`); `31` `Critical` (`56.4%`) vs `24` `Supporting` (`43.6%`).
- **Stage `R` (Cleaned `MCIF-ST` Draft vs Audio):** `51/55` `Preserved` (`92.7%`), `1/55` `Partial` (`1.8%`), `3/55` `Distorted` (`5.5%` — notably `myfXyntFYL_C04` `"transition"`, `myfXyntFYL_C08` `"several short promptings"`, `JhbtCwcsWY_C01` `"text identification"`, plus `myfXyntFYL_C10` adjacent segment `0032` `"made in translation"`).
- **Stage `S` (`Faster-Whisper large-v3` vs Audio):** `39/55` `Preserved` (`70.9%`), `16/55` `Distorted` (`29.1%`).
- **Stage `E` (`google/flan-t5-base` Summary vs `S`):** **`34/55` `Omitted` (`61.8%`)**, **`10/55` `Distorted` (`18.2%`)**, `6/55` `Partial` (`10.9%`), **`5/55` `Preserved` (`9.1%`)**. (`80.0%` lost or corrupted at summarisation alone.)
- **Stage `U` (`facebook/nllb-200-distilled-600M` Urdu End-to-End Correctness `A → U`):** **`2/55` `Correct` (`3.6%`)**, `1/55` `Partially_Correct` (`1.8%`), `16/55` `Distorted` (`29.1%`), **`36/55` `Omitted` (`65.5%`)** (`34` omitted in `E` + `2` severe truncations `myfXyntFYL_C03` and `vrydRuOXbT_C11`).

### 3.2 Per-Talk Concept Breakdown

| `talk_id` | Total (Tech / Ord) | Crit / Supp | Audio-Verified Anchors | ASR `S` (`Pres` / `Dist`) | Summary `E` (`Pres` / `Part` / `Dist` / `Omit`) | Urdu `A→U` (`Corr` / `Part` / `Dist` / `Omit`) | Propagated Failures |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `myfXyntFYL` | `11` (`9` / `2`) | `6` / `5` | `5/11` | `6` / `5` | `1` / `1` / `2` / `7` | `0` / `0` / `3` / `8` | `3` |
| `OiqEWDVtWk` | `11` (`8` / `3`) | `7` / `4` | `4/11` | `6` / `5` | `2` / `1` / `2` / `6` | `1` / `1` / `3` / `6` | `3` |
| `JhbtCwcsWY` | `11` (`8` / `3`) | `7` / `4` | `6/11` | `8` / `3` | `1` / `0` / `2` / `8` | `1` / `0` / `2` / `8` | `2` |
| `vrydRuOXbT` | `11` (`9` / `2`) | `5` / `6` | `4/11` | `10` / `1` | `1` / `3` / `1` / `6` | `0` / `0` / `4` / `7` | `3` |
| `rxrToXvRyM` | `11` (`8` / `3`) | `6` / `5` | `5/11` | `9` / `2` | `0` / `1` / `3` / `7` | `0` / `0` / `4` / `7` | `4` |
| **Total** | **`55` (`42` / `13`)** | **`31` / `24`** | **`24/55`** | **`39` / `16`** | **`5` / `6` / `10` / `34`** | **`2` / `1` / `16` / `36`** | **`15`** |

### 3.3 Technical vs Ordinary & Critical vs Supporting Asymmetry

- **Sharp Technical Vulnerability at ASR:** Across Stage `S` (`Faster-Whisper`), **`16/42` (`38.1%`)** of `Technical` concepts were distorted vs **`0/13` (`0.0%`)** of `Ordinary` control concepts (`26/42` vs `13/13` preserved). Similarly, `Critical` concepts suffered higher ASR distortion (`12/31` = `38.7%`) than `Supporting` concepts (`4/24` = `16.7%`).
- **Downstream Equalization by Summarisation Destruction:** Once FLAN-T5 `chunk_words=180` ran, both groups collapsed at `E` and `U`: only `1/42` Technical concepts (`JhbtCwcsWY_C01`) and `1/13` Ordinary concepts (`OiqEWDVtWk_C08`, plus `1/13` `Partially_Correct` `OiqEWDVtWk_C11`) survived end-to-end as `Correct` in Urdu.

### 3.4 Separation of Translation Fidelity (`E → U`) vs End-to-End Correctness (`A → U`)

Across the **`21` concepts** that were non-omitted in English summary `E`:

| Translation Fidelity (`E → U`) | Count (`/21`) | End-to-End Outcome (`A → U`) Breakdown |
| :--- | :---: | :--- |
| **`Faithful`** | **`12` (`57.1%`)** | Only **`2` `Correct`** (`OiqEWDVtWk_C08`, `JhbtCwcsWY_C01`); **`8` `Distorted`** + **`2` `Omitted/Severe Loss`** (`10/12 = 83.3%` propagated upstream errors!) |
| **`Mistranslated`** | `4` (`19.0%`) | `4` `Distorted` (`vrydRuOXbT_C01`, `C04`, `C07`, `C09`) |
| **`Distorted`** *(calque/sense)* | `3` (`14.3%`) | `3` `Distorted` (`myfXyntFYL_C07`, `OiqEWDVtWk_C06`, `JhbtCwcsWY_C10`) |
| **`Terminology_Drift`** | `2` (`9.5%`) | `1` `Partially_Correct` (`OiqEWDVtWk_C11`), `1` `Distorted` (`JhbtCwcsWY_C09`) |

- **Normalized Primary Error Origin (`N = 55`):** `Summarisation_Only`: **`30` (`54.5%`)** · `Multiple_Compounded`: **`17` (`30.9%`)** · `Translation_Only`: **`4` (`7.3%`)** · `ASR_Only (Propagated)`: **`2` (`3.6%`)** · `Ref_Draft_Only (Recovered by Pipeline)`: **`1` (`1.8%`)** · `None (No Error)`: **`1` (`1.8%`)**.
- **Propagated Error Count:** **`15/55` (`27.3%`)** overall (`15/21` = **`71.4%`** of surviving non-omitted concepts); **`10` concepts** exhibited the signature LexiTrace divergence (**`Translation Fidelity = Faithful`** while **`End-to-End Correctness = Distorted` or `Omitted`**: `myfXyntFYL_C03`, `myfXyntFYL_C10`, `myfXyntFYL_C11`, `OiqEWDVtWk_C09`, `OiqEWDVtWk_C10`, `vrydRuOXbT_C11`, `rxrToXvRyM_C03`, `rxrToXvRyM_C05`, `rxrToXvRyM_C08`, `rxrToXvRyM_C09`).

---

## 4. Concrete Verified Concept Trajectory Examples

1. **Pure Summarisation Polarity Inversion Propagated Faithfully (`myfXyntFYL_C10` — audio-verified `0030`/`0032`):**
   - `A` (audio): *"MQM framework... fluency of PaLM is comparable... most common errors are omission errors... omitted in the translation."* (`R` had minor `"made"` in `0032`)
   - `S` (`Faster-Whisper`): Corrupted `"MQM framework"` $\to$ `"email analysis ... in the WMT evaluations"` and `"omitted"` $\to$ `"animated"`, but kept `"omission errors"` & `"accuracy"`.
   - `E` (`FLAN-T5` Chunk 2): **Inverted speaker's claim to `"omissions are not a problem."`**
   - `U` (`NLLB`): **`"کمی کا کوئی مسئلہ نہیں ہے."`** (*"There is no problem of deficiency/omission."* — `Translation Fidelity = Faithful`, `End-to-End = Distorted_Meaning`, `is_propagated = True`.)
2. **ASR Homophone $\to$ Summary Copy $\to$ Literal Urdu Calque (`OiqEWDVtWk_C09`):**
   - `A` / `R`: `"popular strategies ... Wait-k strategy and the Local Agreement"`
   - `S`: Corrupted `"Wait-k"` $\to$ **`"weight-key"`** and `"popular"` $\to$ `"proper"`.
   - `E`: Verbatim copy (`"proper strategies ... weight-key strategy and the local agreement"`).
   - `U`: **`"مناسب حکمت عملی ... وزن کی کلید کی حکمت عملی اور مقامی معاہدے"`** (`"وزن کی کلید"` = *key of weight*; `Translation Fidelity = Faithful`, `End-to-End = Distorted_Meaning`, `Origin = ASR`).
3. **ASR CamelCase Split + NLLB Compositional Calque (`JhbtCwcsWY_C09` — audio-verified `0030`):**
   - `A` / `R`: `"best automatic alignment method ... MASSalign"`
   - `S` $\to$ `E`: Lowercased & split `MASSalign` $\to$ **`"mass align"`** (propagated verbatim in Chunk 3).
   - `U`: **`"بڑے پیمانے پر سیدھ کا طریقہ"`** (*"large-scale alignment method"* — double compounding across ASR + NLLB).
4. **ASR Recovering `MCIF-ST` Draft Error End-to-End (`JhbtCwcsWY_C01` — audio-verified `0001` Uncertain clip):**
   - `R` (`MCIF-ST` draft): Erroneously wrote `"German text identification"`.
   - `S` $\to$ `E` $\to$ `U`: `Faster-Whisper` recovered **`"German text simplification"`** (`dPLAIN`), FLAN-T5 preserved it cleanly (`Chunk 0`), and NLLB translated accurately (`"dPLAIN corpus ایک نیا corpus ہے جو جرمن متن کو دستاویز اور جملے کی سطح پر آسان بنانے کے لئے ہے."` — one of only `2/55` end-to-end `Correct` trajectories!).
5. **Pure NLLB Technical Polysemy Failure on Clean Upstream `S/E` (`vrydRuOXbT_C09` — audio-verified `0032` & `myfXyntFYL_C07`):**
   - `vrydRuOXbT_C09`: Clean `"match the structure of the sentence"` in `A/R/S/E` became **`"سزا کی ساخت"`** (*"structure of judicial punishment"*) in `U` (`sentence` sense collision).
   - `myfXyntFYL_C07`: Clean `"five-shot prompting strategy"` became **`"پانچ شاٹ کے لئے ایک حوصلہ افزائی کی حکمت عملی"`** (*encouragement/motivation strategy* for `prompting`).
   - Similarly, `vrydRuOXbT_C01` dropped `"robust"` completely (`"سیاق و سباق کے مطابق نہیں ہوتے"` = *"not always according to context"*), and `vrydRuOXbT_C04` turned `"longer sequences"` into **`"طویل سیکنڈز"`** (*long seconds*).
6. **FLAN-T5 `180`-Word Chunk-Split Truncation & Hallucination (`vrydRuOXbT_C11`, `JhbtCwcsWY_C05`/`C08`, `rxrToXvRyM_C03`/`C08`/`C09`):**
   - `vrydRuOXbT_C11`: `180`-word cut split `"...for more details of | our experiments thank you for listening"`, producing bullet **`"- Our experiments thank you for listening"`** $\to$ Urdu `"- ہمارے تجربات آپ کو سننے کے لئے شکریہ"`.
   - `JhbtCwcsWY`: `180`-word cut split `"D-Plane | API"` across Chunks 1/2, producing Chunk 2 note **`"API corpus, and we have a lot of rephrasings."`**
   - `rxrToXvRyM_C03`: Whisper `"GPT-4"` $\to$ **`"GPLM"`** triggered FLAN-T5 hallucination **`"GPLM are a way to measure the number of people in a group."`**
   - `rxrToXvRyM_C08`: Clean comparison (`human-written` wider than `generated`) **entity-swapped** in Chunk 3 (`"generated personas have a much wider distribution ... than the human written ones"`).
   - `rxrToXvRyM_C09`: FLAN-T5 Chunk 4 invented unattested quote **`"The word \"stylized\"..."`** (`"اسٹیلیزڈ"` in Urdu), dropping `tropicalism`/`Latina`/`Asian`/`submissive`.
   - Plus **Whisper decoding anomalies** observed in `asr.json`: repetition loop in `OiqEWDVtWk` (`"training a model with a very high latency"` repeated) and garbled hallucination in `vrydRuOXbT` (`"Therefore, weSon of each, these two tables are considered more or less favorable meaning for ESPP,"`).

---

## 5. Observed Annotation Difficulties, Unverified Cases & Limitations

### 5.1 Annotation & Schema Edge Cases Encountered
1. **Multi-Stage Overlapping Origin Labels:** When ASR distorts an acronym/span (`OiqEWDVtWk_C05` `EDAtt` $\to$ `ADAT`) and FLAN-T5 then *omits* that entire sentence, attribution splits between `ASR` (would have propagated) and `Summarisation` (actually dropped). Raw string labels created 29 fine-grained origin strings before normalization; standardized hierarchical tags (`Primary_Blocker` + `Upstream_Degradation`) are needed.
2. **Partial Preservation / Fragment Leakage Across Chunks:** `OiqEWDVtWk_C07` dropped `BLEU/Average Lagging/CAAL` from Chunk 2, while Chunk 3 retained `"computational-aware time"` ($\to$ Urdu `"کمپیوٹیشنل ذہین وقت"` = *computational intelligent time*). Annotators need explicit tie-breaking rules for when peripheral echoes count as `Omitted` vs `Partial`.
3. **Extractive Copying vs Abstractive Failure in `flan-t5-base`:** Because FLAN-T5 alternates between extreme 2-word collapse (`"Machine translation."`) and near-verbatim `150`-word regurgitation (`OiqEWDVtWk` Chunks 1/3, `JhbtCwcsWY` Chunk 3), `summary_status` needs to distinguish *verbatim copy leakage* from genuine *abstractive synthesis*.
4. **Dual Speaker Under Single Metadata ID (`JhbtCwcsWY`):** Segment `0024` switches from Regina Stodden to Omar (`188.31 s`) under `speaker_id: 15`, requiring segment-level speaker awareness during audit.
5. **Unexplained `Phase1` Anomalies Requiring Slide/Audio Context:** Deictic expressions (`"example on the right"`, `"orange dotted line"`) remain unverifiable visually without downloading parent `FBK-MT/MCIF` `.mp4` slide videos.

### 5.2 Explicitly Unverified / Unresolved Items
- **`31/55` (`56.4%`) Concept Anchor Segments Without Direct Individual Clip Playback:** Only segments flagged during Step 1 normalization/audit were clipped and listened to directly (`33` clips logged in `audio_verification_log.json`, covering `24/55` concept anchors); the remaining `31` unflagged anchor segments assume agreement between unflagged `MCIF-ST` draft `R` and Whisper `S` or adjacent clip context.
- **`1` Audio Segment Remains Phonically Disputed (`JhbtCwcsWY_0001`):** Articulation in audio clip `0001` is compressed and required context (`0003–0004`) + PDF confirmation (`"text simplification"` vs draft `"text identification"`).
- **`myfXyntFYL` Initial ASR/Summary Timing Missing From `runtime_log_asr_natural.json`:** Excluded from `4.096x` RTF average rather than backfilling unmeasured estimates.
- **No `IAA` or Human Timing Benchmarks:** Zero dual-annotator passes or human-rater stopwatch timings exist yet.
- **Short-Talk vs Long-Lecture Scaling Gap:** `MCIF-ST` talks (`4.6–7.1 min`, `4–7` chunks) do not verify annotator fatigue, blackboard deictics, audience noise, or `33–61` chunk chains expected across `40–85 min` MIT OCW STEM lectures (`~221,891` words total if `N=30`).

---

## 6. Proposed Protocol Changes Before Main Study (`MIT OCW`)

Keep `Phase1_Baseline/` **frozen as the historical baseline reference**, and adopt the following Phase 2 protocol updates before downloading the `30` provisional MIT OCW lectures:

1. **Mandatory GPU (`cuda`) Compute Check / Execution Path:** `4.096x` CPU ASR (`~109 CPU hours` for `26.64 h`) is a severe bottleneck. Verify CUDA/GPU availability (local or institutional GPU) and log both `Phase1_Baseline`-compatible Whisper hyperparameters on GPU (establishing parity check on 1 talk) and exact RTF before launching `30` lectures.
2. **Add a Documented Phase 2 Sentence-Aware Summarisation Condition Alongside Frozen Baseline:** `google/flan-t5-base` + `chunk_words=180` caused `80.0%` omission/distortion before translation, severing clause boundaries (`D-Plane | API`, `...of | our experiments`). **Do not overwrite `Phase1_Baseline/`**, but define a documented Phase 2 comparison condition (e.g., sentence-boundary chunking + stronger long-context instruction/LLM summariser or hierarchical map-reduce, plus oracle clean-transcript summarization `R_verified -> E -> U` on a stratified subset) so downstream Urdu translation receives meaningful technical propositions instead of 80% omissions.
3. **Standardize Two-Tier Verification & Annotation Taxonomy for MIT OCW:**
   - Because MIT OCW captions (`English` human-edited transcripts + downloadable PDF lecture notes/slides) differ from `MCIF-ST` agency drafts, mandate **audio verification of all flagged/divergent spans (`S != R_ocw`) plus `100%` targeted audio listening for every selected concept anchor segment** (eliminating unclipped assumptions), while restricting full-lecture verbatim WER transcription to a stratified subset (e.g., `1` lecture per course = `6/30`).
   - Enforce standardized closed-set labels in [pilot_concept_trajectories.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/annotations/pilot_concept_trajectories.json): structured `error_origin_stage` enum (`None | Ref_Draft | ASR | Summarisation | Translation | Compound_Multiple`) + secondary `upstream_degradation_flags` list so script aggregation requires zero manual regex normalization.
   - Add an **Urdu Technical Transliteration & Sense Rubric** clarifying how English acronyms (`LLM`, `EDAtt`, `mBART`) vs compositional English phrases (`weight-key`, `mass align`, `sentence` vs *سزا*) are scored for `translation_fidelity` vs `end_to_end_correctness`.
4. **Fix Engineering Hygiene in Phase 2 Runner Scripts:** Patch path handling in the Phase 2 runner cleanly (`ROOT`, unified `HF_HOME` cache verification with non-zero blob check) and capture `perf_counter()` timings deterministically for every stage (`asr`, `summarise`, `translate`).
5. **1-Lecture MIT OCW Calibration + Dual-Annotator IAA Gate Before `N = 30`:** Before acquiring all `30` MIT OCW lectures, run **1 representative long MIT OCW lecture** (`~50 min`, e.g., `6.003` or `18.404J`) through (a) dual independent concept selection & `A→R→S→E→U` tagging (`>= 80%` raw agreement gate per `pilot_planning_report.md` Sec. 7), and (b) explicit stopwatch logging of audio verification (`min/audio-min`) and concept annotation labor to confirm whether `N = 30` fits the research team's realistic human labor budget.

---

## Artifact Index (Generated in `Phase2_Pilot/`)

- Plan: [pilot_planning_report.md](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/pilot_planning_report.md)
- Prep & Audio Audit: [step1_prepare_files.py](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/scripts/step1_prepare_files.py), [normalization_changelog.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/data/working/normalization_changelog.json), [audio_verification_log.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/data/working/audio_verification_log.json)
- Pipeline Wrapper & Runtime Log: [run_phase1_pilot.py](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/scripts/run_phase1_pilot.py), [runtime_log_asr_natural.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/results/runtime_log_asr_natural.json)
- Concept Selection & Trajectories: [concept_selection_blind.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/annotations/concept_selection_blind.json), [pilot_concept_trajectories.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/annotations/pilot_concept_trajectories.json)
- Metrics Validator & Output: [summarize_pilot_metrics.py](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/scripts/summarize_pilot_metrics.py), [pilot_metrics_summary.json](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/annotations/pilot_metrics_summary.json)
- This Report: [pilot_results_report.md](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/pilot_results_report.md)
