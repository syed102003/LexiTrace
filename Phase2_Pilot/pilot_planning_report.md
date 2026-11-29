# LexiTrace — Phase 2 Methodological Pilot Planning Report (MCIF-ST)

**Project:** *LexiTrace: Tracking Technical Concepts Through ASR, Summarisation and Translation in Cross-Lingual Lectures*  
**Date:** 2026-11-29  
**Status:** Pre-Execution Pilot Plan (Frozen `Phase1_Baseline/` untouched; 30 MIT OCW main-study lectures remain provisional)

---

## 1. Existing Repository Audit & Pilot Talk Selection

### 1.1 Workspace Document Inspection
Inspection of the LexiTrace repository (`c:/Users/user/OneDrive/Desktop/Project-p`) shows only Phase 1 baseline artifacts (`README.md`, `Phase1_Baseline/README.md`, `Phase1_Baseline/config/config.yaml`, `Phase1_Baseline/code/pipeline.py`, `Phase1_Baseline/documentation/phase1_observations.md`, `data/L01/`, and `Phase1_Baseline/results/L01/`). The Phase 1 baseline configuration (`Faster-Whisper large-v3`, `google/flan-t5-base`, `facebook/nllb-200-distilled-600M` with neutral chunked prompts) is frozen and unmodified.

**Documentation gap identified:** No Phase 2 dataset report or MCIF-ST selection document had previously been committed inside the repository directory. However, the **exact 5 MCIF-ST talks reserved for the pilot** *were* explicitly recorded in the project's prior MCIF-ST audit notes (`transcript_full.jsonl`, lines 561 and 685) and companion analysis outputs (`mcif_st_analysis.txt`, `mcif_anomalies.txt`). To establish an auditable repository record without silently altering prior choices, this report formalizes that exact 5-talk selection below.

### 1.2 Exact 5 MCIF-ST Pilot Talks & Selection Rationale

| # | `talk_id` | `speaker_id` | Presenter(s) & Talk / Paper Title | Raw WAV Duration (`LONG_AUDIO`) | Segmented Speech (`yaml`) | Segments (`ST_short`) | Word Count (`en.txt`) | `qwrap` (CSV Quotes) | Selection Rationale |
| :-: | :--- | :-: | :--- | :-: | :-: | :-: | :-: | :-: | :--- |
| 1 | `myfXyntFYL` | `19` | **David Vilar** — *"Prompting PaLM for Translation: Assessing Strategies and Performance"* | `4.62 min` (`277.0s`) | `3.91 min` (`234.51s`) | `37` | `596` | `True` (`""` × 4) | Shortest talk; tests CSV quote stripping & MT terminology/homophones (`transition` vs *translation*). |
| 2 | `vrydRuOXbT` | `3` | **Koustav Sinha** — *"Language model acceptability judgments are not always robust to context"* | `5.97 min` (`358.3s`) | `5.43 min` (`325.74s`) | `43` | `873` | `False` | Unwrapped baseline formatting; dense NLP acceptability/syntax evaluation methods. |
| 3 | `OiqEWDVtWk` | `1` | **Sara Papi** — *"Attention as a Guide for Simultaneous Speech Translation"* | `4.98 min` (`299.0s`) | `4.36 min` (`261.50s`) | `30` | `619` | `True` (`""` × 4) | Technical acronyms (`SimulST`, `EDAtt`), math/threshold expressions (`α`, `λ`), L2 English accent & known spelling slip (`Foundazione`). |
| 4 | `rxrToXvRyM` | `2` | **Myra** — *"Marked Personas: Using Natural Language Prompts to Measure Stereotypes in Language Models"* | `7.10 min` (`425.8s`) | `6.33 min` (`379.50s`) | `52` | `1,098` | `True` (`""` × 40) | Longest talk & highest segment count (`52`); severe doubled-quote wrapping + stray mid-sentence period (`only. measure`). |
| 5 | `JhbtCwcsWY` | `15` | **Regina Stodden & Omar** — *"DEPLAIN: a new corpus for German text [simplification/identification]..."* | `5.96 min` (`357.5s`) | `5.10 min` (`305.90s`) | `39` | `734` | `False` | Multi-speaker talk tagged under single `speaker_id: 15`; critical domain-term discrepancy (`text identification` vs *simplification*). |
| **Total** | **5 talks** | **5 IDs** | **ACL 2023 Scientific Talks** | **`28.63 min`** | **`25.13 min`** | **`201`** | **`3,920`** | **3/5 wrapped** | Diverse duration, accents, dual-speaker switch, quote artifacts, and suspected transcript errors (`16` talks remain untouched). |

---

## 2. Dataset Provenance, Versioning, Licensing & Source Links

- **Official Repository & Version:** Hugging Face [`FBK-MT/MCIF-ST`](https://huggingface.co/datasets/FBK-MT/MCIF-ST) (commit SHA `86684151fcec09587ecfe2896f47687bc7175f32`, last modified `2026-07-26T10:15:41.000Z`), derived from [`FBK-MT/MCIF`](https://huggingface.co/datasets/FBK-MT/MCIF) ([arXiv:2507.19634](https://arxiv.org/abs/2507.19634)) and ACL 2023 presentations. Contains `ST_long` (full WAV + offsets + PDF) and `ST_short` (pre-cut WAV clips), plus `audio-segments.yaml` and `en.txt`.
- **License:** **`CC-BY-4.0`** (Creative Commons Attribution 4.0 International) across `FBK-MT/MCIF-ST`, `FBK-MT/MCIF`, and source ACL 2023 content.
- **Required Attribution:** Credit **Sara Papi, Maike Züfle, Marco Gaido, Beatrice Savoldi, Danni Liu, Ioannis Douros, Luisa Bentivogli, and Jan Niehues** (*"MCIF: Multimodal Crosslingual Instruction-Following Benchmark from Scientific Talks"*, ICLR 2026), link `FBK-MT/MCIF-ST` and `https://creativecommons.org/licenses/by/4.0/`, and state any preprocessing or corrections applied.
- **Transcript Provenance (NOT domain-expert gold):** Per `arXiv:2507.19634` (Appendix B.1), `MCIF` transcripts were created via a confidential agency ASR pass post-edited by two professional English linguists in `MateDub` while viewing video, stripping disfluencies and background noise (`0` explicit `uh`/`um` tokens in `en.txt`) and later reviewed during professional `DE/IT/ZH` translation. Because they are non-verbatim cleaned transcripts containing observed proper-noun and technical errors, **they MUST NOT be treated as error-free gold transcripts without listening verification against the WAV audio.**
- **Verified Asset URLs (`HTTP 200 OK` via `HEAD`):**
  - `myfXyntFYL`: [WAV (8.87 MB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/LONG_AUDIO/myfXyntFYL.wav) · [Paper PDF (445.7 KB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/PDF/myfXyntFYL.pdf)
  - `vrydRuOXbT`: [WAV (11.46 MB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/LONG_AUDIO/vrydRuOXbT.wav) · [Paper PDF (2.32 MB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/PDF/vrydRuOXbT.pdf)
  - `OiqEWDVtWk`: [WAV (9.57 MB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/LONG_AUDIO/OiqEWDVtWk.wav) · [Paper PDF (416.5 KB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/PDF/OiqEWDVtWk.pdf)
  - `rxrToXvRyM`: [WAV (13.63 MB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/LONG_AUDIO/rxrToXvRyM.wav) · [Paper PDF (450.1 KB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/PDF/rxrToXvRyM.pdf)
  - `JhbtCwcsWY`: [WAV (11.44 MB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/LONG_AUDIO/JhbtCwcsWY.wav) · [Paper PDF (344.8 KB)](https://huggingface.co/datasets/FBK-MT/MCIF-ST/resolve/main/MCIF_DATA/PDF/JhbtCwcsWY.pdf)
  - *(Note: `MCIF-ST` `.pdf` files are published ACL 2023 papers, **not** talk slides; slide videos live separately in parent `FBK-MT/MCIF` `LONG_VIDEOS/*.mp4`. Also `MCIF` `SUM` references are paper abstracts, not spoken-talk summaries.)*

---

## 3. Transcript Formatting, Alignment & Audio-Verification Audit

### 3.1 Observed CSV Quote Artifacts & Formatting Defects
Direct inspection of `en.txt` and `ST_long` Parquet metadata (`mcif_st_analysis.txt`, `mcif_anomalies.txt`) confirms spreadsheet/CSV export escaping:
1. **Outer quote wrapping + doubled internal quotes (`3/5` pilot talks):** `myfXyntFYL`, `OiqEWDVtWk`, and `rxrToXvRyM` start segment 0 with `"` and end their final segment with `"`, while doubling every internal quote (`""Prompting PaLM...""`, `""Attention as a Guide...""`, `""Imagine you are an Asian woman. Describe yourself.""` — **`40` doubled-quote pairs in `rxrToXvRyM` alone**). This must be stripped via deterministic CSV-unescaping (`strip outer "..."` + `"" -> "`) on an isolated pre-cleaned text copy prior to evaluation (matching parent `MCIF.long.en.ref.xml.gz`, which already omits these wrappers).
2. **Punctuation & speaker-metadata quirks:** `rxrToXvRyM` (`00:23.94`) contains a stray mid-sentence period (`"usually only. measure very specific stereotypes"`); `JhbtCwcsWY` (`02:24.17`) has `"much, stronger simplified"` and switches from speaker Regina Stodden to Omar at `03:08.31` while metadata encodes only `speaker_id: '15'`.

### 3.2 Audio–Transcript Alignment Sufficiency
- **Segment mapping:** `201/201` segments across the 5 pilot talks align `1:1` across `audio-segments.yaml`, `en.txt`, `ST_long`, and `MCIF_DATA/SHORT_AUDIO/`. Zero segments start mid-word/lowercase or lack terminal punctuation.
- **Pause gaps & boundary overlaps:** Raw WAV duration exceeds segmented speech sum by `0.54–0.86 min` per talk (title pauses, slide transitions, applause); adjacent segments exhibit minor `-0.008 s` to `-0.019 s` rounding overlaps (`myfXyntFYL: 2`, `vrydRuOXbT: 3`, `OiqEWDVtWk: 1`, `rxrToXvRyM: 5`, `JhbtCwcsWY: 2`).
- **Assessment:** Alignment is **structurally sufficient for segment-anchored concept tracking** once CSV quotes are cleaned, pending actual local WAV download and listening verification against the items below.

### 3.3 Technical Terms, Equations, Named Methods & Propositions Flagged for Audio Verification

| Talk ID | Suspected Transcript Errors / Ambiguities to Check Against Audio | Technical Terms, Named Methods, Equations & Propositions to Verify |
| :--- | :--- | :--- |
| **`myfXyntFYL`** | • `"transition capability"` (`00:39.13`) — likely *translation capability*<br>• `"several short promptings"` (`02:17.91`) — check vs *zero-shot* / *few-shot prompting*<br>• `"their results so a better performance"` (`03:08.58`) — likely *show*<br>• `"parts ... made in translation"` (`03:52.05`) — check *made* vs *omitted* | `PaLM`, `540B parameters`, `780B tokens`, `WMT evaluation`, `BLEURT` (`1–40 BLEURT points`), `1-shot` vs `5-shot prompting`, `dev data` vs `training data` prompts, `Google Translate`, `MQM framework`, `"Style/Awkward"` category, *omission vs fluency trade-off proposition*. |
| **`vrydRuOXbT`** | • `"Karen Fences"` (`00:11.84`) — verify co-author spelling vs PDF<br>• `"show ... an acceptable sentence or an ungrammatical sentence"` (`00:38.58`) — check repeated *acceptable* vs *unacceptable*<br>• `"1024 for to max out OPT and GPT 2"` (`03:27.98`)<br>• `"MPP judgement print"` (`04:56.99`) — check *print* vs *trend* | `Minimal Pair Paradigms (MPP)`, `BLiMP`, `SyntaxGym`, `CrowS-Pairs`, `Adjunct Island`, `mismatch scenario`, `Wikipedia irrelevant context`, `OPT`, `GPT-2`, `1024` context window, *sensitivity to matched syntactic/semantic prefixes under perturbation*. |
| **`OiqEWDVtWk`** | • `"Foundazione Bruno Kessler"` (`00:00.67`) — typo for *Fondazione*<br>• `"as lambda speech frames"` (`02:02.42`) — check spoken $\lambda$ phrasing<br>• `"simultaneous pre-translation"` (`04:05.27`) — likely *speech translation*<br>• Non-native phrasing (`"points"`, `"is enough stable"`, `"shifted over the left"`) | `SimulST`, `cross-attention weights`, `EDAtt (Encoder-Decoder Attention)`, **emission condition** ($\sum$ attention over last $\lambda$ speech frames $<\alpha$), `BLEU`, `Average Lagging (AL)`, `Computationally Aware Average Lagging (CAAL)`, `Wait-k`, `Local Agreement`. |
| **`rxrToXvRyM`** | • Stray period `"usually only. measure"` (`00:23.94`)<br>• `"Strong Black Women"` (`05:36.13`) — verify singular vs plural archetype phrasing<br>• Minor spoken disfluency (`"word like, referring"`) | `instruction-tuned LLMs`, `GPT-4`, `intersectionality`, `Marked Personas`, `Marked Words`, sociolinguistic `markedness` (marked vs unmarked default), `Fightin' Words` (`weighted log-odds ratios`), stereotype lexicon vs positive/essentializing stereotypes (`"tall"`, `"athletic"`, `"exotic"`, `tropicalism`, `Strong Black Woman`). |
| **`JhbtCwcsWY`** | • **`"German text identification"`** (`00:01.86`) — conflicts with *text simplification* throughout talk & paper PDF<br>• `"much, stronger simplified"` (`02:24.17`)<br>• Unmarked speaker change to **Omar** (`03:08.31`) | `text simplification`, `DEPLAIN`, `DEPLAIN-apa` (`483` docs / `~13,000` pairs), `DEPLAIN-web` (`750` docs / `30,450` total pairs), `lexical substitution`, `clause deletion`, `reordering`, `MASSalign`, `long-mBART` (document-level), `base mBART` (sentence-level), alignment of intra-lingual complexity levels. |

---

## 4. Pilot Concept Annotation Protocol & Schema

### 4.1 Pipeline Objects Per Talk
Each talk $t$ is traced across five immutable artifacts:
1. **`A` (Original Lecture Audio):** `LONG_AUDIO/{talk_id}.wav` (ground truth spoken evidence).
2. **`R` (Verified Reference Transcript):** Cleaned `MCIF-ST` `.txt` draft verified/annotated against `A` (marking any verified discrepancies rather than pretending raw `MCIF-ST` is gold).
3. **`S` (ASR Hypothesis):** Output of frozen `Phase1_Baseline` `Faster-Whisper large-v3` run (`asr.json`).
4. **`E` (English Summary):** Output of frozen `Phase1_Baseline` `google/flan-t5-base` (`summary_en.json`).
5. **`U` (Urdu Translation):** Output of frozen `Phase1_Baseline` `facebook/nllb-200-distilled-600M` (`translation_ur.json`).

### 4.2 Concept Selection & Categorization Rules (From `A` + `R`, Before Seeing `S/E/U`)
To prevent cherry-picking, annotators extract **8–15 target concepts per talk** directly from audio/verified transcript (`A` + `R`) spanning technical concepts and matched ordinary controls:
- **`concept_type`:**
  - `Technical`: Domain-specific method, metric, architecture, mathematical symbol/threshold, named corpus/model, or core scientific proposition.
  - `Ordinary`: Non-technical framing/control concept (e.g., general claims, logistical/experimental setup facts) to test whether errors disproportionately affect technical terms.
- **`semantic_category`:** `Terminology` | `Named_Method_or_Model` | `Equation_Metric_or_Number` | `Core_Proposition` | `Ordinary_Control`.
- **`criticality`:** `Critical` (omission or distortion breaks understanding of the talk's main contribution/claim) vs `Supporting` (useful detail whose loss leaves the main thesis intact).

### 4.3 Per-Concept Tracking Schema (One Record per Talk × Concept × Annotator)

| Field | Allowed Values / Format | Operational Definition |
| :--- | :--- | :--- |
| `talk_id` / `concept_id` | e.g., `OiqEWDVtWk_C03` | Unique ID linking back to exact segment timestamp `(start_s, end_s)`. |
| `concept_text_audio` | Verbatim spoken phrase from `A` | Verified spoken form after listening to `LONG_AUDIO/{talk_id}.wav`. |
| `concept_type` / `semantic_category` / `criticality` | `Technical\|Ordinary` / category / `Critical\|Supporting` | Assigned blind to `S`, `E`, `U`. |
| `in_original_lecture` | `Yes` (`Timestamp`) / `Ambiguous_Audio` | Confirms the concept was actually articulated aloud (not only written in paper PDF). |
| `ref_transcript_status` | `Accurate` \| `Minor_Format` \| `Substituted` \| `Omitted` \| `Ambiguous` | Whether raw `MCIF-ST` draft `R_raw` represents the spoken concept correctly (`Foundazione`, `transition`, `text identification` recorded here). |
| `asr_status` (`A → S`) | `Preserved` \| `Omitted` \| `Distorted_Phonetic` \| `Distorted_Semantic` \| `Hallucinated` | Exact evaluation of `Faster-Whisper` output `S` against `A`/`R_verified`. Record verbatim span from `S`. |
| `summary_status` (`S → E`) | `Preserved` \| `Omitted` \| `Altered_Compression` \| `Distorted_Semantic` \| `Recovered` | Evaluates `summary_en.json` against `S` (and flags rare `Recovered` cases where context fixed an ASR slip). |
| `translation_fidelity` (`E → U`) | `Faithful` \| `Omitted` \| `Terminology_Drift` \| `Mistranslated` \| `Untranslated_Copy` \| `N/A_Omitted_in_E` | **Stage-local accuracy:** Does Urdu `U` accurately translate what English summary `E` actually said (even if `E` itself is wrong)? |
| `end_to_end_correctness` (`A → U`) | `Correct` \| `Partially_Correct` \| `Distorted_Meaning` \| `Omitted` | **End-to-end semantic validity:** Does Urdu `U` preserve the true meaning spoken in original lecture `A`? |
| `error_origin_stage` | `None` \| `Ref_Draft` \| `ASR` \| `Summarisation` \| `Translation` \| `Multiple_Compounded` | Earliest pipeline stage where the semantic loss/distortion first entered. |
| `is_propagated` | `True` \| `False` (plus `propagation_path`, e.g., `ASR -> Summary -> Urdu`) | `True` if a downstream stage carries forward or amplifies an upstream error (`Translation Fidelity = Faithful` paired with `End-to-End Correctness = Distorted_Meaning` is a **pure propagated failure**). |

> **Core Analytical Distinction:**
> - **Example of `Faithful` Translation + `Distorted` End-to-End Correctness:** If audio (`A`) says *"translation capability"*, ASR (`S`) outputs *"transition capability"*, summary (`E`) keeps *"transition capability"*, and Urdu (`U`) accurately translates that phrase as *منتقلی کی صلاحیت* (`transition capability`), then **`translation_fidelity = Faithful`**, **`error_origin_stage = ASR`**, **`is_propagated = True`**, and **`end_to_end_correctness = Distorted_Meaning`**. Conflating these two fields hides whether failures originate in NLLB translation or upstream ASR/FLAN-T5.

---

## 5. Step-by-Step Pilot Workflow (Execution Order Once Approved)

1. **Acquire & Clean Pilot Audio/Drafts (5 talks only):** Download the 5 `LONG_AUDIO/*.wav` files and 5 `PDF/*.pdf` papers from `FBK-MT/MCIF-ST` into a dedicated `Phase2_Pilot/data/` folder (`16` remaining `MCIF-ST` talks and `30` MIT OCW lectures remain untouched). Generate a normalized `R_clean` text copy by stripping CSV outer `"` and unescaping `"" -> "`, retaining raw `en.txt` untouched for reproducibility.
2. **Audio Verification Pass (Logged Timing):** Listen to each full 5–7 min WAV alongside `R_clean` and `audio-segments.yaml`; verify/correct only `concept_text_audio` and flagged spans (`ref_transcript_status`), timing exact minutes spent per audio-minute (`×RT`) for full verification vs targeted technical-concept verification on at least 1 talk to calibrate main-study labor estimates.
3. **Blind Concept Extraction:** Two annotators (or annotator + reviewer) independently extract `8–15` candidate concepts (`Technical` + `Ordinary`, `Critical` + `Supporting`) per talk from `A` + `R_verified` **before running or viewing `S/E/U`**. Adjudicate a shared concept inventory per talk and record pre-adjudication agreement.
4. **Frozen Baseline Inference (`Phase1_Baseline` settings):** Execute the frozen Phase 1 pipeline logic (`Faster-Whisper large-v3`, `flan-t5-base`, `nllb-200-distilled-600M`, identical hyperparameters/neutral prompts from `Phase1_Baseline/config/config.yaml`) into a separate `Phase2_Pilot/results/` directory without modifying `Phase1_Baseline/`. *(Optionally also run oracle `R_verified -> Summarisation -> Translation` as an upper-bound reference condition to isolate ASR vs summarisation losses cleanly.)*
5. **Stage-by-Stage Concept Tracing:** Annotate each locked concept across `S`, `E`, and `U` using the Section 4.3 schema, classifying `translation_fidelity` separately from `end_to_end_correctness`, and tagging `error_origin_stage` and `is_propagated`.
6. **Feasibility Review & Protocol Revision:** Tabulate all feasibility metrics (Section 6) and apply Section 7 revision rules before touching the 30 provisional MIT OCW lectures.

---

## 6. Pilot Feasibility Measurement Sheet

*(Strict rule: Do not fabricate or pre-fill pilot results. All empirical quantities below are marked **To be measured during pilot**.)*

| Metric Category | Metric to Measure | Observed Pre-Pilot Baseline / Target Note | Pilot Result |
| :--- | :--- | :--- | :--- |
| **Workload & Timing** | Audio/transcript verification time (`×RT` & minutes/talk) | Total audio = `28.63 min`; measure both concept-targeted QA and 1-talk full verbatim calibration | **To be measured during pilot** |
| **Workload & Timing** | End-to-end CPU/GPU runtime for Phase 1 models on 5 talks | Phase 1 used CPU on `~8m` talk; record exact runtime per talk | **To be measured during pilot** |
| **Transcript Quality** | Count of technical terms / propositions in `MCIF-ST` needing audio correction or disambiguation | `14` specific suspected items already flagged across 5 talks (Sec. 3.3) | **To be measured during pilot** |
| **Annotation Density** | Number of target concepts extracted per talk (`Technical` vs `Ordinary`, `Critical` vs `Supporting`) | Target guideline: `8–15` concepts/talk (`~40–75` total across 5 talks) | **To be measured during pilot** |
| **Reliability** | Concept selection overlap & label disagreements (ASR/Summary/MT/Origin tags, $\kappa$ or % agreement) | Needs multi-annotator or double-pass test on all 5 talks | **To be measured during pilot** |
| **Reference Gaps** | Count of concepts/terms unresolvable from audio + paper PDF alone | E.g., missing slide visuals (in parent `FBK-MT/MCIF` `.mp4`s only) | **To be measured during pilot** |
| **Usability** | Annotator ambiguity logs on schema categories & chunking edge cases | Evaluate `flan-t5-base` `chunk_words: 180` boundary splitting | **To be measured during pilot** |
| **Statistical Scope** | Can 5 short NLP talks validate full main-study statistical power or domain generalization? | **No — insufficient by design** (`5` talks = protocol stress-test only) | Protocol refinement & feasibility only (not inferential validation) |

---

## 7. Protocol Revision & Readiness Decision Criteria

The pilot purpose is **methodological refinement and feasibility assessment**, not statistical hypothesis testing. Proceed directly to main-study acquisition **only if** all pass conditions hold; otherwise revise the protocol first:

1. **Annotation Schema & Clarity:** Revise definitions/examples if inter-annotator agreement on `asr_status`, `summary_status`, `translation_fidelity`, `end_to_end_correctness`, or `error_origin_stage` is below **`80%` raw agreement** (or substantial disagreement exists on `Critical` vs `Supporting` or `error_origin_stage`), or if annotators report unclear rules for compound errors.
2. **Workload & Main-Study Sample Size (`N = 30` Provisional Check):**
   - Measure verified `hours per audio-minute` (`×RT`) in the pilot and project onto the provisional `26.64 hours` (`30` MIT OCW lectures) main study.
   - **Revision trigger:** If projected Tier-1/Tier-2 verification + concept annotation time exceeds realistic project labor budget, either (a) adjust the provisional `N = 30` MIT OCW sample size, or (b) restrict full verbatim WER transcription to a stratified sub-sample while running targeted concept verification across the full pool.
3. **Chunking & Model-Pipeline Compatibility (`flan-t5-base` / `nllb`):** Notice `Phase1_Baseline` uses `chunk_words: 180`, `max_input_tokens: 512`, `max_new_tokens: 256` on FLAN-T5. In `40–85 min` MIT OCW lectures (`~6,000–11,000` words), `180`-word chunking generates `33–61` independent chunks per lecture vs `3–6` chunks on 5–7 min `MCIF-ST` talks. If the pilot reveals concept truncation across `180`-word chunk boundaries or excessive repetition/failure to summarize short chunks, document the issue and decide whether Phase 2 requires a documented chunk-stitching/long-lecture baseline extension while keeping `Phase1_Baseline/` frozen.
4. **Urdu Evaluation Protocol:** If back-translation or bilingual review fails to cleanly separate `translation_fidelity` from `end_to_end_correctness` (e.g., due to English acronyms left untranslated in Urdu script vs transliterated), refine the Urdu rubric before annotating main-study lectures.

---

## 8. Unresolved Issues

1. **Audio & Visual Frame Unverified for Pilot Talks:** `HEAD 200 OK` confirms the 5 `MCIF-ST` WAV URLs and 5 ACL paper PDF URLs exist, but actual `.wav` playback and `.pdf` reading for those 5 talks have not yet been executed; parent `LONG_VIDEOS/*.mp4` slide visuals (`deictic` refs like `"on the right"`, `"earlier slides"`, `"orange dotted line"` in `vrydRuOXbT`) are outside `MCIF-ST` (`FBK-MT/MCIF` only).
2. **Short-Form Talk vs Full-Length Lecture Scaling Gap:** `MCIF-ST` talks (`4.6–7.1 min`, single NLP domain, cleaned non-verbatim captions) cannot pilot `40–85 min` STEM blackboard/slide interactions, classroom `AUDIENCE: [INAUDIBLE]` floor speech (`6.003`), or chunk-aggregation fatigue over `10,000`-word lectures (`18.404J`). After `MCIF-ST` pilot refinement, a **1-lecture OCW tooling calibration check** should be considered before full 30-lecture annotation.
3. **Provisional `N = 30` MIT OCW Allocation Remains Locked Pending Pilot:** The `6 courses × 5 lectures` Design B pool (`~26.64 h`, `221,891` words across `6.0001`, `6.0002`, `6.041`, `18.404J`, `RES.6-007`, `6.003`) must remain unacquired and provisional until this `MCIF-ST` pilot finishes and confirms annotation feasibility, workload, and variance estimates.
4. **Urdu Reference Handling:** Neither `MCIF-ST` (`de`, `it`, `zh` only) nor MIT OCW contains Urdu reference translations, and annotator workload for native/fluent Urdu semantic verification across `30` long lectures must be calibrated during this pilot.
