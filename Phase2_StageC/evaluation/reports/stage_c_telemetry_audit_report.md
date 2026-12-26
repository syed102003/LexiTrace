# LexiTrace Stage C Read-Only Structural and Telemetry Audit Report

**Scope & Separation Principle:** Automated structural parity and surface telemetry across all 30 Stage C primary lectures (`C01`–`C30`, `1,266` chunks) stored in `G:\My Drive\LexiTrace_StageC\lectures`. Structural checks verify file completeness, byte-size parity, JSON validity, input hash consistency, and chunk alignment. Surface telemetry flags (short outputs, repetition heuristics, terminal punctuation, token caps) are strictly heuristic and **do not** measure semantic accuracy, technical concept preservation, or translation fidelity.

**Method:** Executed [audit_stage_c_telemetry.py](file:///C:/Users/user/OneDrive/Desktop/Project-p/Phase2_StageC/scripts/audit_stage_c_telemetry.py) read-only (`python Phase2_StageC/scripts/audit_stage_c_telemetry.py --lectures-root "G:\My Drive\LexiTrace_StageC\lectures" --out-dir Phase2_StageC/evaluation/reports`), plus read-only JSON field/generation-metadata verification without altering any frozen script, Drive file, or research methodology.

---

## 1. CLI Arguments Inspected

`audit_stage_c_telemetry.py` defines four CLI flags:
- `--lectures-root` (`Path`, default: `G:\My Drive\LexiTrace_StageC\lectures`)
- `--manifest` (`Path`, default: `C:\Users\user\OneDrive\Desktop\Project-p\Phase2_StageC\stage_c_acquisition_manifest.json`)
- `--out-dir` (`Path`, required)
- `--skip-media-stat` (boolean flag, omitted during audit so `source.mp4` byte sizes and `audio_16k_mono.wav` sizes were verified)

---

## 2. Structural & Provenance Audit Summary

| Check | Result |
|---|---|
| Primary lectures audited | `30 / 30` (`C01`–`C30`) |
| Structural pass rate | `30 / 30` PASS (`0` failed, `0` errors) |
| Total aligned chunks | `1,266` (`100%` chunk count and `index` parity across `chunks_input.json`, `summary_en.json`, `translation_hi.json`, `translation_ur.json`) |
| Media file parity | `30 / 30` `source.mp4` sizes match manifest `mp4_size_bytes`; `30 / 30` `audio_16k_mono.wav` $> 44$ bytes |
| Execution logs | `30 / 30` `execution_log.json` present with `status = "COMPLETED"` |
| Input hash & text parity | `0` top-level or per-chunk `inputs_sha256` mismatches; `0` `source_text` or `english_notes` mismatches |
| English summarisation model | `Qwen/Qwen2.5-1.5B-Instruct` @ `989aa7980e4cf806f80c7fef2b1adb7bc71aa306` (`prompt_hash = bf05deba60`) across all 30 lectures |
| Hindi translation model | `facebook/nllb-200-distilled-600M` @ `f8d333a098d19b4fd9a8b18f94170487ad3f821d` (`eng_Latn` → `hin_Deva`, `forced_bos_token_id = 256068`) |
| Urdu translation model | `facebook/nllb-200-distilled-600M` @ `f8d333a098d19b4fd9a8b18f94170487ad3f821d` (`eng_Latn` → `urd_Arab`, `forced_bos_token_id = 256190`) |

### Uniform JSON Key Schemas Verified Across All 30 Lectures
- `asr.json`: `duration`, `duration_after_vad`, `language`, `language_probability`, `segments`, `text`
- `chunks_input.json`: top-level `asr_text_sha256`, `chunk_words`, `chunks`, `inputs_sha256`; per-chunk `index`, `inputs_sha256`, `source_text`
- `summary_en.json`: top-level `chunks`, `inputs_sha256`, `model`, `prompt_hash`, `revision`; per-chunk `hit_max_new_tokens`, `index`, `input_tokens`, `inputs_sha256`, `natural_eos`, `notes`, `output_tokens`, `source_text`
- `translation_hi.json` / `translation_ur.json`: top-level `chunks`, `forced_bos_token_id`, `inputs_sha256`, `model`, `revision`, `source_language`, `target_language`; per-chunk `english_notes`, `hit_max_new_tokens`, `index`, `input_tokens`, `inputs_sha256`, `natural_eos`, `output_tokens`, `translation`

---

## 3. Corpus-Wide Surface Telemetry (`N = 1,266` Chunks)

| Metric | Source / ASR | English Summary (`summary_en`) | Hindi (`translation_hi`) | Urdu (`translation_ur`) |
|---|---:|---:|---:|---:|
| Total words | `225,807` | `47,679` | `57,572` | `62,315` |
| Empty chunks (`word_count == 0`) | `0` | `0` (`0.00%`) | `0` (`0.00%`) | `0` (`0.00%`) |
| Short chunks (`<= 15` words) | — | `146` (`11.53%`) | `99` (`7.82%`)\* | `88` (`6.95%`)\* |
| Repetition flag (`audit_stage_c_telemetry.py` `\w+`) | — | `32` (`2.53%`) | `325` (`25.67%`)\*\* | `41` (`3.24%`) |
| Repetition flag (whitespace tokens)\* | — | — | `35` (`2.76%`)\*\* | `48` (`3.79%`) |
| Missing terminal punctuation | — | `31` (`2.45%`) | `35` (`2.76%`)\* | `44` (`3.48%`)\* |
| Max input tokens observed\* | — | `451` | `272` | `272` |
| Max output tokens observed\* | — | `250` | `513` | `513` |
| Generation cap hits (`hit_max_new_tokens=True`, `natural_eos=False`)\* | — | `0` (`0.00%`) | `6` (`0.47%`) | `5` (`0.39%`) |

\* Supplementary read-only diagnostic computed directly from Drive JSONs because `audit_stage_c_telemetry.py` only emits English `short_le15w` and `missing_punct` columns in its CSVs and does not parse token-cap fields.  
\*\* See Section 6 regarding the Devanagari combining-mark `\w+` tokenization artifact in `audit_stage_c_telemetry.py`.

**Token-cap / non-EOS chunks identified (candidate decoding loops requiring close human check during annotation):**
- **Hindi (`6` chunks hitting `513` output tokens, `natural_eos=False`):** `C03` chunk `15`, `C07` chunk `10`, `C17` chunk `37`, `C18` chunk `30`, `C19` chunk `33`, `C30` chunk `17`.
- **Urdu (`5` chunks hitting `513` output tokens, `natural_eos=False`):** `C09` chunk `32`, `C20` chunk `21`, `C21` chunk `27`, `C24` chunk `5`, `C28` chunk `20`.
- **English (`0` chunks):** All `1,266` Qwen summaries terminated cleanly with `natural_eos=True` (`max_output_tokens = 250`, `max_input_tokens = 451`, zero input truncation).

**English chunks missing terminal punctuation (`31` total across 15 lectures):** `C02` (`3`), `C03` (`2`), `C04` (`5`), `C05` (`2`), `C06` (`1`), `C07` (`2`), `C08` (`1`), `C09` (`1`), `C12` (`1`), `C16` (`3`), `C17` (`3`), `C18` (`3`), `C19` (`1`), `C26` (`2`), `C29` (`1`).

---

## 4. Course-Level Aggregation (`k = 6` Courses, `5` Lectures per Course)

| Course | Domain Group | Lectures | Chunks | ASR / Source Words | EN Words | HI Words | UR Words | EN Short (`<=15w`) | EN Rep Flags | HI Rep (`\w+`) | UR Rep (`\w+`) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `6.0001` | CS & Data Science | 5 | 214 | 38,016 | 8,048 | 10,128 | 10,772 | 23 | 5 | 60 | 8 |
| `6.0002` | CS & Data Science | 5 | 189 | 33,701 | 7,085 | 8,991 | 9,631 | 21 | 2 | 35 | 6 |
| `6.041` | Mathematics & Theory | 5 | 200 | 35,625 | 7,626 | 8,380 | 9,228 | 23 | 4 | 52 | 5 |
| `18.404J` | Mathematics & Theory | 5 | 309 | 55,259 | 11,756 | 14,467 | 15,092 | 44 | 10 | 78 | 8 |
| `RES.6-007` | EE & Signal Processing | 5 | 165 | 29,471 | 6,141 | 7,027 | 8,539 | 11 | 6 | 51 | 6 |
| `6.003` | EE & Signal Processing | 5 | 189 | 33,735 | 7,023 | 8,579 | 9,053 | 24 | 5 | 49 | 8 |
| **Total** | **3 Domains** | **30** | **1,266** | **225,807** | **47,679** | **57,572** | **62,315** | **146** | **32** | **325** | **41** |

---

## 5. Per-Lecture Structural & Telemetry Results (`C01`–`C30`)

| Lecture | Course | Pass | Chunks | ASR Words | EN Words | EN Empty | EN Short (`<=15w`) | EN Rep | HI Words | HI Empty | HI Rep (`\w+`) | UR Words | UR Empty | UR Rep (`\w+`) | Exec Log |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `C01` | `6.0001` | `True` | 37 | 6,500 | 1,291 | 0 | 4 | 1 | 1,621 | 0 | 14 | 1,745 | 0 | 0 | `True` |
| `C02` | `6.0001` | `True` | 36 | 6,476 | 1,283 | 0 | 7 | 0 | 1,615 | 0 | 8 | 1,754 | 0 | 2 | `True` |
| `C03` | `6.0001` | `True` | 51 | 9,006 | 2,263 | 0 | 2 | 2 | 2,956 | 0 | 17 | 2,980 | 0 | 2 | `True` |
| `C04` | `6.0001` | `True` | 41 | 7,248 | 1,420 | 0 | 7 | 0 | 1,828 | 0 | 13 | 1,976 | 0 | 2 | `True` |
| `C05` | `6.0001` | `True` | 49 | 8,786 | 1,791 | 0 | 3 | 2 | 2,108 | 0 | 8 | 2,317 | 0 | 2 | `True` |
| `C06` | `6.0002` | `True` | 34 | 6,117 | 1,364 | 0 | 3 | 0 | 1,627 | 0 | 6 | 1,778 | 0 | 0 | `True` |
| `C07` | `6.0002` | `True` | 36 | 6,383 | 1,391 | 0 | 4 | 1 | 2,123 | 0 | 12 | 1,794 | 0 | 1 | `True` |
| `C08` | `6.0002` | `True` | 32 | 5,713 | 1,085 | 0 | 4 | 0 | 1,198 | 0 | 5 | 1,363 | 0 | 0 | `True` |
| `C09` | `6.0002` | `True` | 53 | 9,395 | 2,011 | 0 | 7 | 0 | 2,516 | 0 | 6 | 2,983 | 0 | 4 | `True` |
| `C10` | `6.0002` | `True` | 34 | 6,093 | 1,234 | 0 | 3 | 1 | 1,527 | 0 | 6 | 1,713 | 0 | 1 | `True` |
| `C11` | `6.041` | `True` | 36 | 6,476 | 1,132 | 0 | 10 | 1 | 1,266 | 0 | 9 | 1,373 | 0 | 1 | `True` |
| `C12` | `6.041` | `True` | 41 | 7,307 | 1,784 | 0 | 0 | 1 | 1,915 | 0 | 14 | 2,174 | 0 | 2 | `True` |
| `C13` | `6.041` | `True` | 40 | 7,069 | 1,438 | 0 | 4 | 0 | 1,548 | 0 | 5 | 1,689 | 0 | 0 | `True` |
| `C14` | `6.041` | `True` | 42 | 7,538 | 1,730 | 0 | 4 | 1 | 1,976 | 0 | 13 | 2,093 | 0 | 1 | `True` |
| `C15` | `6.041` | `True` | 41 | 7,235 | 1,542 | 0 | 5 | 1 | 1,675 | 0 | 11 | 1,899 | 0 | 1 | `True` |
| `C16` | `18.404J` | `True` | 57 | 10,094 | 2,220 | 0 | 7 | 2 | 2,601 | 0 | 17 | 2,852 | 0 | 2 | `True` |
| `C17` | `18.404J` | `True` | 62 | 11,152 | 2,355 | 0 | 9 | 1 | 3,005 | 0 | 23 | 3,036 | 0 | 1 | `True` |
| `C18` | `18.404J` | `True` | 60 | 10,733 | 2,339 | 0 | 4 | 1 | 3,031 | 0 | 9 | 3,024 | 0 | 0 | `True` |
| `C19` | `18.404J` | `True` | 65 | 11,587 | 2,516 | 0 | 12 | 6 | 3,158 | 0 | 17 | 3,272 | 0 | 5 | `True` |
| `C20` | `18.404J` | `True` | 65 | 11,693 | 2,326 | 0 | 12 | 0 | 2,672 | 0 | 12 | 2,908 | 0 | 0 | `True` |
| `C21` | `RES.6-007` | `True` | 36 | 6,432 | 1,524 | 0 | 2 | 2 | 1,707 | 0 | 9 | 2,244 | 0 | 2 | `True` |
| `C22` | `RES.6-007` | `True` | 34 | 6,119 | 1,031 | 0 | 4 | 1 | 1,088 | 0 | 6 | 1,170 | 0 | 0 | `True` |
| `C23` | `RES.6-007` | `True` | 29 | 5,109 | 1,076 | 0 | 4 | 0 | 1,241 | 0 | 13 | 1,393 | 0 | 0 | `True` |
| `C24` | `RES.6-007` | `True` | 35 | 6,291 | 1,171 | 0 | 1 | 3 | 1,471 | 0 | 13 | 2,029 | 0 | 4 | `True` |
| `C25` | `RES.6-007` | `True` | 31 | 5,520 | 1,339 | 0 | 0 | 0 | 1,520 | 0 | 10 | 1,703 | 0 | 0 | `True` |
| `C26` | `6.003` | `True` | 36 | 6,445 | 1,226 | 0 | 8 | 1 | 1,439 | 0 | 11 | 1,535 | 0 | 1 | `True` |
| `C27` | `6.003` | `True` | 38 | 6,762 | 1,377 | 0 | 4 | 1 | 1,530 | 0 | 9 | 1,676 | 0 | 2 | `True` |
| `C28` | `6.003` | `True` | 37 | 6,659 | 1,419 | 0 | 3 | 0 | 1,761 | 0 | 10 | 2,029 | 0 | 1 | `True` |
| `C29` | `6.003` | `True` | 40 | 7,173 | 1,687 | 0 | 3 | 2 | 1,904 | 0 | 10 | 2,088 | 0 | 3 | `True` |
| `C30` | `6.003` | `True` | 38 | 6,696 | 1,314 | 0 | 6 | 1 | 1,945 | 0 | 9 | 1,725 | 0 | 1 | `True` |

---

## 6. Documented Script-Assumption Mismatches & Telemetry Limitations

No structural assumptions failed against the actual Drive JSON layout (`30 / 30` lectures passed). However, inspection of the Drive outputs alongside `audit_stage_c_telemetry.py` surfaced two telemetry limitations (reported here rather than silently changing the frozen script mid-audit):

1. **Devanagari `\w+` Regex Token-Splitting Artifact (`translation_hi_rep_flag`):**  
   `detect_repetition_signal()` in [audit_stage_c_telemetry.py](file:///C:/Users/user/OneDrive/Desktop/Project-p/Phase2_StageC/scripts/audit_stage_c_telemetry.py#L17-L30) uses `WORD_RE = re.compile(r"\w+", re.UNICODE)`. In Python `re`, `\w` excludes Unicode combining marks (`Mn`/`Mc`), including Devanagari vowel matras (`ा`, `ि`, `ी`, `ु`, `े`, `ो`, `ं`, `्`). As verified on `C01` chunk `0` (`कंप्यूटर केवल वही करता है...`), `WORD_RE` splits Hindi words into consonant fragments (`['क', 'प', 'य', 'टर', 'क', 'वल', 'वह', ...]`), inflating `translation_hi_rep_flag` to `325 / 1,266` (`25.67%`). Under whitespace word splitting (`text.lower().split()`), only `35` Hindi chunks (`2.76%`) trigger the repetition heuristic — consistent with English (`32`, `2.53%`) and Urdu (`41` via `\w+`, `48` via whitespace). Meanwhile, genuine structural bullet parallelism (e.g., `C01` chunk `11`: `"Allowed to compare ... Not allowed to compare ..."`) also triggers the 4-gram heuristic cleanly without being a decoding loop.

2. **Additional Telemetry Fields in Drive JSONs Not Surfaced by `audit_stage_c_telemetry.py`:**  
   The Colab-generated `summary_en.json`, `translation_hi.json`, and `translation_ur.json` files include extra provenance and generation-telemetry keys (`hit_max_new_tokens`, `natural_eos`, `input_tokens`, `output_tokens`, per-chunk `inputs_sha256`, `model`, `revision`, `prompt_hash`, `forced_bos_token_id`) that `audit_stage_c_telemetry.py` does not record in its CSVs, and `audit_stage_c_telemetry.py` only logs `short_le15w` and `missing_punct` for English rather than Hindi/Urdu. Supplementary values for all of these were verified read-only and are reported in Section 3 above.

---

## 7. Saved Artifacts Under `Phase2_StageC/evaluation/reports/`

- [stage_c_telemetry_audit.json](file:///C:/Users/user/OneDrive/Desktop/Project-p/Phase2_StageC/evaluation/reports/stage_c_telemetry_audit.json) — Machine-readable lecture-level structural parity & telemetry bundle.
- [stage_c_lecture_telemetry.csv](file:///C:/Users/user/OneDrive/Desktop/Project-p/Phase2_StageC/evaluation/reports/stage_c_lecture_telemetry.csv) — Per-lecture (`30` rows) structural and surface summary metrics.
- [stage_c_chunk_telemetry.csv](file:///C:/Users/user/OneDrive/Desktop/Project-p/Phase2_StageC/evaluation/reports/stage_c_chunk_telemetry.csv) — Per-chunk (`1,266` rows) surface metrics.
- [stage_c_telemetry_audit_report.md](file:///C:/Users/user/OneDrive/Desktop/Project-p/Phase2_StageC/evaluation/reports/stage_c_telemetry_audit_report.md) — Narrative audit report documenting results, course/lecture breakdowns, and script-telemetry limitations.
