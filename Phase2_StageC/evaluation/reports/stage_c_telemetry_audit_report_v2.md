# LexiTrace Stage C Structural and Telemetry Audit Report (v2 Corrected Reporting)

**Version:** `v2` (original v1 audit files preserved untouched for traceability)
**Drive Source Audited Read-Only:** `G:\My Drive\LexiTrace_StageC\lectures`

> **Methodological Distinction — Telemetry vs. Semantic Concept Evaluation:**
> - **Structural & surface telemetry** (`hit_max_new_tokens`, `natural_eos=False`, `missing_terminal_punct`, `short_le15w`, `rep_flag`) are automated surface diagnostics only.
> - **Potential truncation** (`hit_max_new_tokens=True` or `natural_eos=False` / incomplete ending) identifies candidate chunks where generation reached `max_new_tokens` or ended without EOS; it is **not** confirmed semantic omission.
> - **Confirmed semantic omission** (`Omitted` / `Omitted_in_T`) can only be determined during human concept-level evaluation against audio/ASR evidence.

## 1. Structural Parity Summary

- **Lectures passed:** `30 / 30` (`structural_failed = 0`)
- **Total aligned chunks:** `1266`
- **Corpus words:** ASR/Source `225,807` | English summary `47,679` | Hindi `57,572` | Urdu `62,315`

## 2. Hindi Repetition Tokenisation Correction

- **Issue in v1:** `re.compile(r"\w+", re.UNICODE)` excludes Unicode combining marks (`Mn`/`Mc`), splitting Devanagari words at vowel matras/halant/anusvara into consonant fragments and misflagging `translation_hi` repetition.
- **Legacy `\w+` metric (preserved for comparison; UNRELIABLE for Devanagari):** `325` / `1266` chunks (`25.67%`). **Do not classify these 325 flags as genuine Hindi repetition.**
- **Corrected Unicode-aware metric (preserves combining marks `M*` with base characters):** `33` / `1266` Hindi chunks (`2.61%`).

## 3. Multilingual Telemetry Coverage (`N = 1266` Chunks)

| Metric | English (`summary_en`) | Hindi (`translation_hi`) | Urdu (`translation_ur`) | Semantic Interpretation |
|---|---:|---:|---:|---|
| Empty chunks (`word_count == 0`) | 0 (0.00%) | 0 (0.00%) | 0 (0.00%) | Structural failure indicator |
| Short outputs (`<= 15` words) | 146 (11.53%) | 99 (7.82%) | 88 (6.95%) | Compression/collapse screen; NOT confirmed omission |
| Missing terminal punctuation | 31 (2.45%) | 35 (2.76%) | 44 (3.48%) | Surface formatting / possible incomplete end |
| Repetition signal (Unicode-aware) | 32 (2.53%) | 33 (2.61%) | 41 (3.24%) | Heuristic n-gram / low-TTR signal |
| Repetition signal (Legacy `\w+`, **UNRELIABLE on Devanagari**) | — | 325 (25.67%) | 41 (3.24%) | Retained solely for v1/v2 comparison |
| Generation cap hits (`hit_max_new_tokens=True`) | 0 (0.00%) | 6 (0.47%) | 5 (0.39%) | Potential truncation candidate; NOT semantic omission |
| Non-EOS termination (`natural_eos=False`) | 0 (0.00%) | 6 (0.47%) | 5 (0.39%) | Forced generation stop |

## 4. Exact Affected Chunk IDs (Generation Caps, Non-EOS & Repetition Candidates)

- **English `hit_max_new_tokens=True` / `natural_eos=False`:** None
- **Hindi `hit_max_new_tokens=True` (`natural_eos=False`):** `C03#15`, `C07#10`, `C17#37`, `C18#30`, `C19#33`, `C30#17`
- **Urdu `hit_max_new_tokens=True` (`natural_eos=False`):** `C09#32`, `C20#21`, `C21#27`, `C24#05`, `C28#20`
- **English `rep_flag` chunks (32):** `C01#11`, `C03#19`, `C03#38`, `C05#08`, `C05#31`, `C07#02`, `C10#02`, `C11#10`, `C12#32`, `C14#29`, `C15#24`, `C16#37`, `C16#52`, `C17#22`, `C18#17`, `C19#08`, `C19#18`, `C19#22`, `C19#29`, `C19#33`, `C19#41`, `C21#05`, `C21#19`, `C22#28`, `C24#03`, `C24#06`, `C24#14`, `C26#01`, `C27#23`, `C29#12`, `C29#34`, `C30#08`
- **Hindi Unicode-aware `rep_flag` chunks (33):** `C01#11`, `C01#35`, `C02#32`, `C03#15`, `C03#17`, `C03#19`, `C03#33`, `C03#38`, `C04#21`, `C05#31`, `C07#10`, `C07#11`, `C07#33`, `C10#02`, `C12#39`, `C16#23`, `C16#37`, `C16#44`, `C16#52`, `C17#22`, `C17#37`, `C18#17`, `C18#23`, `C18#30`, `C19#29`, `C19#33`, `C19#41`, `C24#24`, `C26#01`, `C27#15`, `C27#23`, `C29#01`, `C29#12`
- **Urdu Unicode-aware `rep_flag` chunks (41):** `C02#27`, `C02#32`, `C03#17`, `C03#19`, `C04#15`, `C04#26`, `C05#08`, `C05#31`, `C07#11`, `C09#23`, `C09#32`, `C09#45`, `C09#50`, `C10#02`, `C11#10`, `C12#02`, `C12#39`, `C14#23`, `C15#09`, `C16#37`, `C16#52`, `C17#22`, `C19#08`, `C19#25`, `C19#29`, `C19#33`, `C19#41`, `C21#05`, `C21#19`, `C24#03`, `C24#05`, `C24#06`, `C24#24`, `C26#01`, `C27#15`, `C27#23`, `C28#20`, `C29#12`, `C29#27`, `C29#34`, `C30#11`
- **English `missing_punct` chunks (31):** `C02#04`, `C02#29`, `C02#31`, `C03#15`, `C03#35`, `C04#09`, `C04#10`, `C04#21`, `C04#22`, `C04#32`, `C05#14`, `C05#19`, `C06#00`, `C07#20`, `C07#26`, `C08#24`, `C09#30`, `C12#39`, `C16#00`, `C16#09`, `C16#54`, `C17#11`, `C17#37`, `C17#48`, `C18#17`, `C18#53`, `C18#57`, `C19#33`, `C26#07`, `C26#25`, `C29#09`
- **Hindi `missing_punct` chunks (35):** `C02#04`, `C02#29`, `C02#31`, `C03#15`, `C03#35`, `C04#09`, `C04#10`, `C04#21`, `C04#22`, `C04#32`, `C05#14`, `C05#19`, `C06#00`, `C07#10`, `C07#11`, `C07#20`, `C07#21`, `C07#26`, `C08#24`, `C09#30`, `C12#39`, `C16#00`, `C16#09`, `C16#54`, `C17#11`, `C17#37`, `C17#48`, `C18#30`, `C18#53`, `C18#57`, `C19#33`, `C26#07`, `C26#25`, `C29#09`, `C30#17`
- **Urdu `missing_punct` chunks (44):** `C02#04`, `C02#29`, `C02#31`, `C03#15`, `C03#27`, `C03#35`, `C04#09`, `C04#10`, `C04#21`, `C04#22`, `C04#26`, `C04#32`, `C05#14`, `C05#19`, `C06#00`, `C07#11`, `C07#20`, `C07#21`, `C07#26`, `C08#24`, `C09#30`, `C09#32`, `C11#32`, `C11#34`, `C12#39`, `C16#00`, `C16#09`, `C16#40`, `C16#54`, `C17#11`, `C17#48`, `C18#53`, `C18#57`, `C20#06`, `C20#21`, `C21#05`, `C21#27`, `C24#05`, `C26#07`, `C26#08`, `C26#25`, `C27#00`, `C28#20`, `C29#09`

*(All short `<=15w` chunk IDs for English, Hindi, and Urdu are preserved in full in `stage_c_telemetry_audit_v2.json` and `stage_c_chunk_telemetry_v2.csv`.)*

## 5. Per-Lecture Summary (`C01`–`C30`)

| ID | Course | Pass | Chunks | EN Short | EN Punct | EN Rep | EN Cap | HI Short | HI Punct | HI Rep (Unicode) | HI Rep (Legacy Unreliable) | HI Cap | UR Short | UR Punct | UR Rep (Unicode) | UR Cap |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `C01` | `6.0001` | `True` | 37 | 4 | 0 | 1 | 0 | 3 | 0 | 2 | 14 | 0 | 1 | 0 | 0 | 0 |
| `C02` | `6.0001` | `True` | 36 | 7 | 3 | 0 | 0 | 1 | 3 | 1 | 8 | 0 | 1 | 3 | 2 | 0 |
| `C03` | `6.0001` | `True` | 51 | 2 | 2 | 2 | 0 | 2 | 2 | 5 | 17 | 1 | 2 | 3 | 2 | 0 |
| `C04` | `6.0001` | `True` | 41 | 7 | 5 | 0 | 0 | 3 | 5 | 1 | 13 | 0 | 3 | 6 | 2 | 0 |
| `C05` | `6.0001` | `True` | 49 | 3 | 2 | 2 | 0 | 1 | 2 | 1 | 8 | 0 | 0 | 2 | 2 | 0 |
| `C06` | `6.0002` | `True` | 34 | 3 | 1 | 0 | 0 | 1 | 1 | 0 | 6 | 0 | 2 | 1 | 0 | 0 |
| `C07` | `6.0002` | `True` | 36 | 4 | 2 | 1 | 0 | 2 | 5 | 3 | 12 | 1 | 2 | 4 | 1 | 0 |
| `C08` | `6.0002` | `True` | 32 | 4 | 1 | 0 | 0 | 4 | 1 | 0 | 5 | 0 | 3 | 1 | 0 | 0 |
| `C09` | `6.0002` | `True` | 53 | 7 | 1 | 0 | 0 | 3 | 1 | 0 | 6 | 0 | 2 | 2 | 4 | 1 |
| `C10` | `6.0002` | `True` | 34 | 3 | 0 | 1 | 0 | 2 | 0 | 1 | 6 | 0 | 2 | 0 | 1 | 0 |
| `C11` | `6.041` | `True` | 36 | 10 | 0 | 1 | 0 | 11 | 0 | 0 | 9 | 0 | 7 | 2 | 1 | 0 |
| `C12` | `6.041` | `True` | 41 | 0 | 1 | 1 | 0 | 0 | 1 | 1 | 14 | 0 | 0 | 1 | 2 | 0 |
| `C13` | `6.041` | `True` | 40 | 4 | 0 | 0 | 0 | 3 | 0 | 0 | 5 | 0 | 3 | 0 | 0 | 0 |
| `C14` | `6.041` | `True` | 42 | 4 | 0 | 1 | 0 | 3 | 0 | 0 | 13 | 0 | 2 | 0 | 1 | 0 |
| `C15` | `6.041` | `True` | 41 | 5 | 0 | 1 | 0 | 5 | 0 | 0 | 11 | 0 | 4 | 0 | 1 | 0 |
| `C16` | `18.404J` | `True` | 57 | 7 | 3 | 2 | 0 | 4 | 3 | 4 | 17 | 0 | 4 | 4 | 2 | 0 |
| `C17` | `18.404J` | `True` | 62 | 9 | 3 | 1 | 0 | 6 | 3 | 2 | 23 | 1 | 5 | 2 | 1 | 0 |
| `C18` | `18.404J` | `True` | 60 | 4 | 3 | 1 | 0 | 2 | 3 | 3 | 9 | 1 | 2 | 2 | 0 | 0 |
| `C19` | `18.404J` | `True` | 65 | 12 | 1 | 6 | 0 | 10 | 1 | 3 | 17 | 1 | 10 | 0 | 5 | 0 |
| `C20` | `18.404J` | `True` | 65 | 12 | 0 | 0 | 0 | 7 | 0 | 0 | 12 | 0 | 8 | 2 | 0 | 1 |
| `C21` | `RES.6-007` | `True` | 36 | 2 | 0 | 2 | 0 | 0 | 0 | 0 | 9 | 0 | 0 | 2 | 2 | 1 |
| `C22` | `RES.6-007` | `True` | 34 | 4 | 0 | 1 | 0 | 4 | 0 | 0 | 6 | 0 | 4 | 0 | 0 | 0 |
| `C23` | `RES.6-007` | `True` | 29 | 4 | 0 | 0 | 0 | 3 | 0 | 0 | 13 | 0 | 2 | 0 | 0 | 0 |
| `C24` | `RES.6-007` | `True` | 35 | 1 | 0 | 3 | 0 | 0 | 0 | 1 | 13 | 0 | 0 | 1 | 4 | 1 |
| `C25` | `RES.6-007` | `True` | 31 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 0 | 0 | 0 | 0 | 0 |
| `C26` | `6.003` | `True` | 36 | 8 | 2 | 1 | 0 | 6 | 2 | 1 | 11 | 0 | 5 | 3 | 1 | 0 |
| `C27` | `6.003` | `True` | 38 | 4 | 0 | 1 | 0 | 4 | 0 | 2 | 9 | 0 | 5 | 1 | 2 | 0 |
| `C28` | `6.003` | `True` | 37 | 3 | 0 | 0 | 0 | 2 | 0 | 0 | 10 | 0 | 2 | 1 | 1 | 1 |
| `C29` | `6.003` | `True` | 40 | 3 | 1 | 2 | 0 | 4 | 1 | 2 | 10 | 0 | 4 | 1 | 3 | 0 |
| `C30` | `6.003` | `True` | 38 | 6 | 0 | 1 | 0 | 3 | 1 | 0 | 9 | 1 | 3 | 0 | 1 | 0 |
