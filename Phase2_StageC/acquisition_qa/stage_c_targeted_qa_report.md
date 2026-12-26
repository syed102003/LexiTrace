# LexiTrace Stage C Targeted Pre-Acquisition QA Report

- **Date:** `2026-12-20`
- **Scope:** Targeted pre-acquisition QA of `C23` (`RES.6-007 L14`), `C_RES_01` (`RES.6-007 L15`), and `C28` (`6.003 L13`) prior to acquiring the remaining `27` manifest lectures.
- **Preservation Confirmed:** `stage_c_acquisition_manifest.json`, `design_b_30_audit.json`, `lexitrace_pipeline_freeze_v1.md`, `Phase1_Baseline/`, Stage A, and Stage B remain completely untouched; `27` remaining Stage C lectures were not downloaded.

---

## 1. Download, Integrity & Audio Decode Verification

Original MP4, VTT, transcript PDF, and slide PDF assets were downloaded to `D:\LexiTrace\StageC\<slug>\source\` and decoded to `16 kHz` mono 16-bit PCM WAV under `D:\LexiTrace\StageC\<slug>\working\audio.wav`:

| Entry | Role | Course & Lecture | MP4 Bytes (Match Manifest) | MP4 `SHA-256` | Video / Audio Streams | WAV Duration (`Drift`) | `ffmpeg` Full Decode (MP4 / WAV) | Overall RMS / Peak / Clipping | `< -50 dBFS` Silence | Active Speech (`>= -40 dBFS`) |
| :--- | :--- | :--- | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **`C23`** | `primary` | `RES.6-007 L14` (*Demonstration of Amplitude Modulation*) | `82,951,682` (`true`) | `550b15adc579770a87a25420dabdddd86fd4e66124fd85e8c81ffc7ede4ab782` | `h264` `464×352` / `aac` `48 kHz` stereo (`82.1 kbps`) | `2143.381 s` (`35.72 min`, `0.000 s`) | `exit 0` / `exit 0` (`stderr=""`) | `-27.79` / `-7.04` dBFS / `0` clipped | `1.73%` (`37/2144 s`) | `96.41%` |
| **`C_RES_01`** | `reserve` | `RES.6-007 L15` (*Discrete-Time Modulation*) | `99,687,369` (`true`) | `c289bf6f2e3b0b5646b8b87e2bf015b3ff1f05be3da4b1b06c9614c67b2f8f30` | `h264` `464×352` / `aac` `48 kHz` stereo (`82.3 kbps`) | `2575.893 s` (`42.93 min`, `0.000 s`) | `exit 0` / `exit 0` (`stderr=""`) | `-28.95` / `-7.04` dBFS / `0` clipped | `3.57%` (`92/2576 s`) | `92.62%` |
| **`C28`** | `primary` | `6.003 L13` (*CT Feedback and Control, Part 2*) | `112,467,439` (`true`) | `9cb63a9797b7a49ffea3c076fdeb30f11c953e0473d148766b2cc2bb0b30a2fc` | `h264` `480×360` / `aac` `48 kHz` stereo (`80.0 kbps`) | `2928.000 s` (`48.80 min`, `0.000 s`) | `exit 0` / `exit 0` (`stderr=""`) | `-20.06` / `-3.16` dBFS / `0` clipped | `11.95%` (`350/2928 s`) | `84.56%` |

- **Three-point audio verification (`0–60 s`, `mid-60 s`, `last-60 s`):** All three WAVs show normal speech levels across beginning, middle, and end (`C23`: `-31.17 / -30.75 / -30.14 dBFS`; `C_RES_01`: `-29.81 / -31.29 / -34.31 dBFS`; `C28`: `-34.55 / -22.47 / -43.54 dBFS` including trailing classroom silence after closing remarks).
- **Result:** All three audio tracks pass full decode integrity and acoustic readiness for Faster-Whisper (`large-v3`).

---

## 2. Targeted Visual & Audio Section Findings

### 2.1 `C23` (`RES.6-007 L14`) vs. Reserve `C_RES_01` (`RES.6-007 L15`)
- **Hardware-demo visual inspection ([`C23_t0428s_000708.jpg`](frames/C23_t0428s_000708.jpg), [`C23_t1286s_002126.jpg`](frames/C23_t1286s_002126.jpg), [`C23_t1714s_002834.jpg`](frames/C23_t1714s_002834.jpg)):**
  - `C23` alternates between Alan Oppenheim's overhead projector diagrams and a split-screen oscilloscope (time domain) + spectrum analyzer (frequency domain) operated with co-presenter `SANDY HILL:` (`219` demo/visual VTT cues across `691` cues).
  - Direct VTT inspection confirms **`0` `[INAUDIBLE]` cues** and only brief non-speech audio playback spans (`00:19:19–00:19:42`: `[HIGH-PITCHED WHISTLE]`, `(SUNG) A.`, `[HISSING]`; `00:32:09`: `[RADIO FEEDBACK]`).
  - **Substantive verbalization:** Even during oscilloscope/spectrum demos, Oppenheim and Hill state the quantitative and conceptual content aloud (e.g., `500 Hz` sine wave, `1 ms/cm`, FM spectral line spreading when varying frequency rapidly, odd harmonics of a square wave, superheterodyne AM receiver RF → IF stage → envelope detector, carrier power vs. detector simplicity). Only localized pointer phrases (`"this line is the cursor line"`, `"these two leads"`) depend on video frames.
- **Comparison with `C_RES_01` ([`C_RES_01_t0901s_001501.jpg`](frames/C_RES_01_t0901s_001501.jpg)):**
  - `C_RES_01` (`42.93 min`, `5,087` spoken words) is a single-speaker (`PROFESSOR:`) studio lecture with `0` `[INAUDIBLE]` tags and `0` non-speech playback events.
- **Decision on `C23` vs `C_RES_01`:** **Keep `C23` (`RES.6-007 L14`) as `primary` and `C_RES_01` (`L15`) as `reserve`.** There is no audio corruption or silent-demo failure forcing a role swap; `C23` provides valid verbal technical concepts alongside minor non-speech audio cues that should simply be noted during concept selection and ASR boundary review.

### 2.2 `C28` (`6.003 L13` — Classroom Levitation Demo & Floor Speech)
- **Visual & acoustic profile ([`C28_t1464s_002424.jpg`](frames/C28_t1464s_002424.jpg), [`C28_t2016s_003336.jpg`](frames/C28_t2016s_003336.jpg), [`C28_t2096s_003456.jpg`](frames/C28_t2096s_003456.jpg)):**
  - Slides and main derivations by `DENNIS FREEMAN:` are recorded cleanly via lapel mic (`-22.47 dBFS` mid-lecture).
  - The `11.95%` (`350 s`) `< -50 dBFS` count reflects real classroom breaks rather than audio drop-outs: `27:25–27:54` (`29 s` student discussion pause), `43:03–43:35` (`31 s` neighbor discussion + inverted-pendulum setup), `44:58–45:11` (`13 s` pendulum adjustment), and end-of-class silence after `48:00`.
- **Specific issues that can affect ASR or concept evaluation:**
  1. **`[MUSIC PLAYING]` span (`00:17:44–00:19:05`, `~81 s`):** Audio playback demonstrating feedback distortion across `k = 2, 4, 8, 16`. Non-speech musical audio occurs here and must be treated as non-verbal playback during ASR review (Freeman states the quantitative `k` settings and distortion thesis immediately before and after).
  2. **Unmic'd floor & co-presenter turns (`12` VTT cues containing `13` `[INAUDIBLE]` tokens):** `AUDIENCE:` (`8` cues / `9` tokens across `38` audience turns, mean `-31.5` to `-56.73 dBFS`) and `LORENZO:` (`16` cues at `00:33:31–00:47:17`, with `3` `[INAUDIBLE]` cues at `00:44:45–00:45:46` measuring `-48.14` to `-53.51 dBFS` off-mic), plus `1` brief Freeman `[INAUDIBLE]` at `00:31:56`. Freeman routinely repeats or answers key points on his lapel mic (`"Complex poles, but didn't I stabilize them?"`, `"Throw it away, absolutely"`, inverted pendulum linearization $\sin\theta \approx \theta$), keeping all core control concepts audible.

---

## 3. Final Suitability Conclusion

| Entry | Suitability for Stage C | Action Required |
| :--- | :--- | :--- |
| **`C23` (`RES.6-007 L14`)** | **Suitable (Primary Retained)** | No swap needed; note `19:19–19:42` & `32:09` audio-effect playback cues and anchor concepts to verbally articulated RF/IF/modulation explanations. |
| **`C_RES_01` (`RES.6-007 L15`)** | **Suitable (Reserve Retained)** | Verified clean studio backup; keep unused unless later Stage C ASR execution reveals an unexpected defect on `C23`. |
| **`C28` (`6.003 L13`)** | **Suitable (Primary Retained)** | Valid classroom stress case; note the `17:44–19:05` `[MUSIC PLAYING]` demo and quiet unmic'd `AUDIENCE`/`LORENZO` turns when auditing ASR and extracting concepts. |

**Artifact Index (`Phase2_StageC/acquisition_qa/`):**
- [downloaded_sources.json](downloaded_sources.json) · [stage_c_targeted_qa_results.json](stage_c_targeted_qa_results.json)
- [C23_visual_demo_cues.json](vtt_sections/C23_visual_demo_cues.json) · [C_RES_01_visual_demo_cues.json](vtt_sections/C_RES_01_visual_demo_cues.json) · [C28_flagged_sections.json](vtt_sections/C28_flagged_sections.json) · [bracket_and_silence_timeline.json](vtt_sections/bracket_and_silence_timeline.json)
- Sampled keyframes in `frames/` (`13` JPEGs)
