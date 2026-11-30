# LexiTrace Condition 2 Summariser Model-Selection & Development Plan
**Date:** 2026-11-30  
**Scope:** Model-selection design for Phase 2 Condition 2 English summarisation following diagnostic calibration on **MIT `6.0002` Fall 2016 — *Lecture 4: Stochastic Thinking***  
**Upstream Documents:**
- [Phase1_Baseline/config/config.yaml](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase1_Baseline/config/config.yaml) · [Phase1_Baseline/code/pipeline.py](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase1_Baseline/code/pipeline.py) · [phase1_observations.md](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase1_Baseline/documentation/phase1_observations.md)
- [pilot_planning_report.md](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/pilot_planning_report.md) · [pilot_results_report.md](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/pilot_results_report.md)
- [calibration_audit_report.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/calibration_audit_report.md) · [audit_correction_log.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/audit_correction_log.md) · [post_calibration_protocol_decision.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/post_calibration_protocol_decision.md)

**Plan Status:** **Design Only — No Candidate Selected, Cached, or Executed; No Winning Model Chosen**

---

## 1. Rationale for Retaining Frozen `google/flan-t5-base` as Condition 1

Although `google/flan-t5-base` (`chunk_words=180`, `max_input_tokens=512`, `max_new_tokens=256`, greedy `do_sample=False`, neutral bullet-note prompt) suffered severe semantic collapse and degeneration in both [Phase2_Pilot](file:///c:/Users/user/OneDrive/Desktop/Project-p/Phase2_Pilot/pilot_results_report.md) (`44/55` = `80.0%` concept omission/distortion before translation) and the `6.0002` L04 diagnostic calibration ([calibration_audit_report.md](file:///D:/LexiTrace/Calibration/6.0002_L04_Stochastic_Thinking/results/calibration_audit_report.md): `19/35` chunks collapsing to `<= 15` words, `9/35` repetition loops including `6/35` hitting the `256`-token cap, recurring hallucinations, and `Chunk 23` semantic distortion), **frozen `google/flan-t5-base` remains Condition 1 (Reference Baseline)** for four methodological reasons:

1. **Invariant Experimental Anchor Across Phases:** `Phase1_Baseline/` established the end-to-end reference pipeline on `L01` (`phase1_observations.md`), `Phase2_Pilot` executed it unchanged across five `MCIF-ST` scientific talks, and diagnostic calibration documented its exact long-lecture failure profile on `6.0002` L04. Replacing or tuning `Phase1_Baseline/` in place would erase cross-phase comparability and turn the baseline into a moving target.
2. **Quantifying Attributable Gains in Condition 2:** LexiTrace tracks technical concept propagation (`Audio -> ASR -> Summary -> Translation`). Measuring whether a Condition 2 summariser genuinely improves concept fidelity (rather than merely producing longer fluent prose) requires paired comparison on the exact same `Faster-Whisper large-v3` transcripts (`asr.json`) and downstream `facebook/nllb-200-distilled-600M` translator against the unmodified Condition 1 reference.
3. **Controlled Variable Isolation:** Because Condition 1 freezes ASR (`large-v3`, CPU `int8`), translation (`nllb-200-distilled-600M`), and chunk boundaries (`chunk_words=180`), paired evaluation under Condition 2 isolates the summarisation stage's causal effect on concept retention and Urdu downstream stability.
4. **Governance & Provenance Integrity:** Preserving `Phase1_Baseline/` strictly untouched ensures auditability and allows future researchers to reproduce baseline failure rates alongside Condition 2 outcomes cleanly in a separate Phase 2 experimental runner.

---

## 2. Local Hardware, Environment & Model-Cache Constraints

All candidate models must operate within the verified constraints of the local workstation and `lexitrace` runtime environment:

| Machine / Environment Dimension | Verified Observation (`2026-11-30`) | Design Implication for Condition 2 |
| :--- | :--- | :--- |
| **Host System** | `HP ProBook 635 Aero G7 Notebook PC` | Mobile CPU thermal/power envelope during multi-hour batch runs. |
| **CPU** | `AMD Ryzen 5 4500U with Radeon Graphics` (`6` cores / `6` logical threads, `2,375 MHz` base clock) | CPU-bound throughput (`Faster-Whisper large-v3` took `7,593.99 s` = `2.54× RT` on `49.82 min` lecture). Summarisation must avoid multi-hour CPU bottlenecks per lecture. |
| **GPU / PyTorch Backend** | Integrated `AMD Radeon(TM) Graphics`; `torch 2.15.0+cpu`, **`CUDA: False`** | No NVIDIA CUDA acceleration available; candidates must run cleanly on CPU (`torch.float32` or supported CPU `bfloat16`/quantized paths). |
| **Transformers Library** | `transformers 5.23.0` (`C:\Users\user\anaconda3\envs\lexitrace\python.exe`) | Modern `Seq2SeqLM` and `CausalLM` architectures (including `qwen2`) are natively supported without upgrading core packages. |
| **System RAM** | `16,459,829,248 bytes` (**`15.33 GiB`** physical RAM) | Sequential single-model stage loading is mandatory so summariser weights + KV/activations fit comfortably alongside OS overhead (`Phase1_Baseline` loads ASR, Summariser, and NLLB separately per CLI stage invocation). Target peak summariser RSS `<= ~6–8 GB`. |
| **Disk Headroom** | `C:\` **`16.401 GiB`** free (`128.327 GiB` total); `D:\` **`70.705 GiB`** free (`108.506 GiB` total) | Zero weights may be stored on `C:\`. All models and outputs must live in `D:\LexiTrace\LexiTraceCache` (`HF_HOME`, `HF_HUB_CACHE`) while reserving tens of GiB on `D:\` for future lecture audio/outputs. |
| **Current `D:` Model Cache (`D:\LexiTrace\LexiTraceCache\hub`)** | `models--Systran--faster-whisper-large-v3` (`3,267.2 MB`), `models--google--flan-t5-base` (`947.5 MB`), `models--facebook--nllb-200-distilled-600M` (`4,714.0 MB`) | All three Phase 1 baseline models load strictly offline from `D:\`. **No Condition 2 candidates are cached yet.** |

---

## 3. Plausible Candidate Summarisation Models for Condition 2

Three open-weight local candidates spanning distinct architectural paradigms and input-window capacities are proposed for comparative screening and development selection against Condition 1 (`google/flan-t5-base`, ~`250M` params, `Apache-2.0`, `512` tokens). Throughout this table, **Published Evidence** and **Engineering Feasibility Estimates** are explicitly separated.

### Candidate 2A: `google/flan-t5-large` *(Capacity-Scaled Instruction Encoder-Decoder)*

| Attribute | Documented Specification / Feasibility Assessment |
| :--- | :--- |
| **Model Name & Exact HF Repo** | `google/flan-t5-large` ([https://huggingface.co/google/flan-t5-large](https://huggingface.co/google/flan-t5-large)) |
| **Supporting Paper / Report** | **Published Evidence:** Chung et al. (2022), *"Scaling Instruction-Finetuned Language Models"*, [arXiv:2210.11416](https://arxiv.org/abs/2210.11416) (instruction-finetuned across >1,800 tasks). |
| **Official Model Card** | Hugging Face model card: [google/flan-t5-large](https://huggingface.co/google/flan-t5-large) |
| **License & Usage Restrictions** | **Published Evidence:** `Apache-2.0`. Model card warns training mixture was not explicitly filtered for toxicity/bias and lacks live deployment safety testing; research use requires task-specific evaluation (satisfies academic research use; zero gated-access barriers). |
| **Parameters & Memory Footprint** | **Published Evidence:** **`780M`** parameters reported in paper specification tables (~`774M` exact HF tensor tally).<br>**Engineering Feasibility Estimate:** ~`3.1 GB` weight memory in CPU `FP32` (~`1.55 GB` if `BF16` is supported/stable on CPU); estimated `~4.0–5.5 GB` peak process RSS during inference — fits within `15.33 GiB` RAM when NLLB/Whisper are not co-resident. |
| **Maximum Input Context** | **Published Evidence:** `512` tokens (`n_positions = 512` T5 positional configuration). Matches `Phase1_Baseline` `chunk_words=180` (`74–315` tokens observed on `6.0002` L04) with `0` expected input truncations at `180` words. |
| **Technical Lecture Suitability** | **Published Evidence:** Preserves instruction-following `Seq2SeqLM` architecture (`AutoModelForSeq2SeqLM`), enabling comparable bullet-note prompting as Condition 1 to test capacity scaling (`~3.1×` `flan-t5-base`).<br>**Engineering Risk:** Shares FLAN-T5 greedy decoding (`do_sample=False`) tendencies; larger capacity may mitigate 2-word collapse and repetition loops, or may still exhibit extractive/collapse modes on fragmented ASR speech until empirically tested. |
| **Offline Capability & Cache Status** | Fully local/offline via `transformers` `AutoModelForSeq2SeqLM`. **Cache Status:** **Not currently cached** in `D:\LexiTrace\LexiTraceCache\hub` (estimated download footprint `~3.0 GB`). |
| **CPU Runtime / Resource Concerns** | **Engineering Feasibility Estimate:** Roughly `~3–4×` the compute of `flan-t5-base` (`163.34 s` measured for `35` chunks on `6.0002` L04), projecting `~8–12 min` per ~50-minute lecture (`35` chunks) on Ryzen 5 4500U CPU `FP32`. Tractable relative to ASR latency, though slower than `base`. |

### Candidate 2B: `facebook/bart-large-cnn` *(Abstractive Seq2Seq Summariser with Extended `1,024` Context)*

| Attribute | Documented Specification / Feasibility Assessment |
| :--- | :--- |
| **Model Name & Exact HF Repo** | `facebook/bart-large-cnn` ([https://huggingface.co/facebook/bart-large-cnn](https://huggingface.co/facebook/bart-large-cnn)) |
| **Supporting Paper / Report** | **Published Evidence:** Lewis et al. (2019 / ACL 2020), *"BART: Denoising Sequence-to-Sequence Pre-training for Natural Language Generation, Translation, and Comprehension"*, [arXiv:1910.13461](https://arxiv.org/abs/1910.13461). |
| **Official Model Card** | Hugging Face model card: [facebook/bart-large-cnn](https://huggingface.co/facebook/bart-large-cnn) |
| **License & Usage Restrictions** | **Published Evidence:** `MIT` license. Model card specifies optimization for CNN/DailyMail English news summarisation and explicitly notes performance can degrade on out-of-domain corpora (academic/conversational transcripts) without domain evaluation or tuning. |
| **Parameters & Memory Footprint** | **Published Evidence:** **`406M`** parameters (`12` encoder layers, `12` decoder layers, `d_model=1024`, `16` attention heads).<br>**Engineering Feasibility Estimate:** ~`1.6 GB` weight memory in CPU `FP32` (~`0.8 GB` `FP16`); estimated `~2.5–3.5 GB` peak process RSS — lowest RAM footprint among the three candidates and easily sustainable on `15.33 GiB` RAM. |
| **Maximum Input Context** | **Published Evidence:** **`1,024` tokens** hard encoder limit. Accommodates `chunk_words=180` easily and allows optional pre-registered testing of wider `~400–600`-word segments (~`2×` T5's `512` limit). |
| **Technical Lecture Suitability** | **Published Evidence:** Dedicated abstractive seq2seq architecture (`AutoModelForSeq2SeqLM`) designed to produce multi-sentence prose summaries rather than early-EOS 2-word fragments.<br>**Engineering Risk:** Trained on CNN/DailyMail news text rather than instruction-following bullet notes (`prompts.summarise` instruction text cannot be zero-shot obeyed as an instruction prompt and must be omitted in favor of raw transcript input). Risk of news-style framing or dropping exact mathematical/code syntax unless screened empirically. |
| **Offline Capability & Cache Status** | Fully local/offline via `transformers` `AutoModelForSeq2SeqLM`. **Cache Status:** **Not currently cached** in `D:\LexiTrace\LexiTraceCache\hub` (estimated download footprint `~1.6 GB`). |
| **CPU Runtime / Resource Concerns** | **Engineering Feasibility Estimate:** `406M` params (`~1.6×` `flan-t5-base`) with multi-sentence generation length bounds; estimated `~4–8 min` per ~50-minute lecture on Ryzen 5 4500U CPU (subject to Stage A/B measurement). |

### Candidate 2C: `Qwen/Qwen2.5-1.5B-Instruct` *(Compact Instruction-Tuned Causal LLM with `32K` Context)*

| Attribute | Documented Specification / Feasibility Assessment |
| :--- | :--- |
| **Model Name & Exact HF Repo** | `Qwen/Qwen2.5-1.5B-Instruct` ([https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct)) |
| **Supporting Paper / Report** | **Published Evidence:** Qwen Team (2024), *"Qwen2.5 Technical Report"*, [arXiv:2412.15115](https://arxiv.org/abs/2412.15115) (pretrained on up to 18T tokens; SFT + DPO/GRPO post-training). |
| **Official Model Card** | Hugging Face model card: [Qwen/Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) |
| **License & Usage Restrictions** | **Published Evidence:** `Apache-2.0` (unrestricted academic/research use; non-gated). Model card specifies `transformers >= 4.37.0` required for `qwen2` architecture (`transformers 5.23.0` is verified installed in `lexitrace`). |
| **Parameters & Memory Footprint** | **Published Evidence:** **`~1.54B`** total parameters (`~1.31B` non-embedding; `28` layers; Grouped-Query Attention with `12` Q heads and `2` KV heads; RoPE; SwiGLU; RMSNorm).<br>**Engineering Feasibility Estimate:** Checkpoint stores `BF16` (~`3.1 GB` weights). On `torch 2.15.0+cpu`, loading in `bfloat16`/`float32` implies **`~3.1–6.2 GB` model weights** plus KV cache & activations (**`~5–9 GB` peak RSS** depending on precision and chunk length). Requires strict sequential loading (ASR/NLLB unloaded) and bounded prompt size on `15.33 GiB` RAM; `FP32` loading leaves tighter RAM headroom than `2A` or `2B`. |
| **Maximum Input Context** | **Published Evidence:** Up to **`32,768` tokens** input window and up to **`8,192` tokens** generation length. Exceeds chunk input needs and permits multi-sentence segments while keeping output length tightly bounded for downstream NLLB. |
| **Technical Lecture Suitability** | **Published Evidence:** Explicitly post-trained for structured instruction following, coding, and mathematics (`Qwen2.5 Technical Report`), aligning closely with STEM lecture bullet notes (code identifiers, formulas, definitions).<br>**Engineering Risk:** Requires an isolated `AutoModelForCausalLM` + `apply_chat_template()` runner (keeping `Phase1_Baseline/` unmodified). Risk of verbose output exceeding NLLB's `512`-token input ceiling unless generation length and prompt constraints are tightly enforced. |
| **Offline Capability & Cache Status** | Fully local/offline via `transformers` `AutoModelForCausalLM`. **Cache Status:** **Not currently cached** in `D:\LexiTrace\LexiTraceCache\hub` (estimated download footprint `~3.1 GB`). |
| **CPU Runtime / Resource Concerns** | **Engineering Feasibility Estimate:** Highest CPU cost of the three candidates: `1.54B` autoregressive decoding on CPU memory bandwidth (`Ryzen 5 4500U`, `CUDA: False`) may take **`~15–40+ min` per ~50-minute lecture** depending on `FP32` vs `BF16` CPU kernel efficiency, chunk size, and generated token count. Exceeding acceptable throughput budgets in Stage A/B triggers rejection on feasibility grounds. |

*(Disk headroom note: Candidates `2A`, `2B`, and `2C` represent `~7.7 GB` total cache if all three are later stored under `D:\LexiTrace\LexiTraceCache\hub` [`70.705 GiB` currently free]; **zero** downloads are permitted until Stage A/B execution is explicitly authorized.)*

---

## 4. Corpus Partitioning & Stage B Model-Selection/Development Protocol

To eliminate data leakage and selection optimism, LexiTrace strictly enforces a **four-partition separation** across all study phases:

| Corpus Partition | Designated Role | Strict Partition Boundary | Reporting / Inference Restriction |
| :--- | :--- | :--- | :--- |
| **1. `Phase2_Pilot`** (`5` `FBK-MT/MCIF-ST` talks) | **Pilot only** | `myfXyntFYL`, `OiqEWDVtWk`, `JhbtCwcsWY`, `vrydRuOXbT`, `rxrToXvRyM` only. | Pilot schema/workflow refinement only; excluded from Stage B and main-study evaluation. |
| **2. `6.0002` L04** (`MIT 6.0002 Fall 2016 — L04`) | **Diagnostic calibration only** | Single long-lecture diagnostic case (`Stage A` preliminary screening). | **Not an independent validation set**; excluded from Stage B selection pool and main-study evaluation. |
| **3. Stage B Lectures** (`3–4` lectures) — **`model-selection/development set`** | **Model selection only** | Must NOT belong to `Phase2_Pilot`; must NOT belong to the main-study evaluation set; must NOT reuse `6.0002` L04. | Used strictly to choose and tune/screen Condition 2 prior to protocol freeze. **Because candidate results are used to choose Condition 2, Stage B MUST NOT be described as an independent validation set and MUST NOT be reported as unbiased performance estimates or pooled into main-study results.** |
| **4. Main-Study Lectures** (`~30` provisional MIT OCW lectures) | **Held-out evaluation** | `6 courses × 5 lectures` provisional MIT OCW pool kept completely untouched until protocol freeze. | Evaluated **only once** after all protocol settings are frozen (`Condition 1` vs frozen `Condition 2`). |

### Mandatory Pre-Evaluation Scope & Protocol Freeze
- **Evidence boundary of Stage B (`3–4` lectures):** Evaluating `3–4` lectures in Stage B provides **qualitative screening and practical feasibility evidence only** — **not statistical validation and not proof of general suitability** across unseen courses, speakers, or disciplines.
- **Pre-Main-Study Protocol Freeze:** Before processing **any** lecture in the held-out main-study evaluation set, LexiTrace must **freeze and log in versioned configuration**:
  1. the selected Condition 2 model checkpoint (exact repo ID & commit/revision),
  2. exact prompts / chat-template strings,
  3. exact chunking rule (word/token segmentation and boundary handling),
  4. exact deterministic decoding parameters (`do_sample`, beams, length penalties),
  5. exact input/output token budget (`max_input_tokens`, `max_new_tokens`), and
  6. the exact downstream `facebook/nllb-200-distilled-600M` translation condition.

**Current Status:** No Stage B model-selection/development set exists yet, no candidate has been evaluated, and **no winning model is selected in this document**.

---

## 5. Fair Paired Model Comparison & Evaluation Dimensions

### 5.1 Fair Paired Comparison Rules
Because raw differences in output length, prompt framing, chunking, or downstream MT settings can create illusory advantages, all candidates (`Condition 1` + `2A`, `2B`, `2C`) will be compared strictly under **controlled paired conditions**:

1. **Identical Source Lecture Segments & Concept Inventory:** Every candidate runs on the exact same `Faster-Whisper large-v3` ASR transcript (`asr.json`) and is scored against the exact same pre-locked concept inventory per lecture. If a model tests a wider chunk size than `chunk_words=180` (e.g., `2B` or `2C`), segments are constructed from identical contiguous `asr.json` intervals and concept mapping is evaluated per identical underlying source segment span and locked concept ID so no candidate receives easier passages.
2. **Comparable Target Summary Length / Compression Budget:** Pre-register a comparable target study-note length / compression budget across candidates (calibrated so outputs provide concise study notes rather than 2-word collapses or near-verbatim full-transcript copies), while logging actual output word count, output token count, and compression ratio (`notes_words / source_words`).
3. **Documented Model-Specific Prompt or Chat-Template Handling:** Pre-register and document exact model-appropriate prompt handling per architecture (e.g., Condition 1 neutral bullet-note instruction untouched; `2A` using comparable bullet-note instruction text; `2B` `bart-large-cnn` receiving clean transcript text without instruction boilerplate incompatible with CNN/DailyMail fine-tuning; `2C` using exact Qwen2.5 `apply_chat_template()` system/user messages constraining bullet format and conciseness).
4. **Reproducible Decoding Settings:** Fix and log deterministic decoding parameters prior to running Stage B (`do_sample=False`, explicit `num_beams`, `min_new_tokens`/`max_new_tokens`, `no_repeat_ngram_size` policy if tested — distinguishing raw model behavior from explicit decoding constraints — and exact library versions).
5. **Identical Downstream NLLB Condition:** Pass each candidate's English notes verbatim through the exact same frozen `facebook/nllb-200-distilled-600M` translator (`eng_Latn -> urd_Arab`, `max_input_tokens=512`, `max_new_tokens=512`, `do_sample=False`, no post-editing of English notes).
6. **Separate Recording of Cap Termination & Repetition:** Log `input_truncated`, `hit_max_new_tokens` (generation-cap cutoff), and **repetition-loop degeneration** (both at-cap loops and below-cap phrase loops) as **distinct, non-conflated fields** in per-chunk execution logs for both summarisation and Urdu translation.

### 5.2 Evaluation Dimensions

| Comparison Dimension | Primary Operational Metrics | Target / Screening Signal |
| :--- | :--- | :--- |
| **1. Technical concept retention** | Proportion of pre-locked `Technical` & `Critical` concepts scored `Preserved` / `Partially_Preserved` (`S -> E` and `A -> U`), compared against `Ordinary` control concepts. | Substantially higher retention than Condition 1 (`20%` non-omission/non-distortion in pilot) with strong coverage of `Critical` domain terms. |
| **2. Concept distortion & omission** | Chunk & concept counts tagged `Omitted`, `Distorted_Semantic`, `Altered_Compression`, or `Incomplete sentence` (`<= 15w` semantic collapse on substantive chunks). | Eliminates unmotivated `<= 15`-word collapses and minimizes semantic inversions or dangling clauses. |
| **3. Fabricated procedures or numerical changes** | Count of chunks containing ungrounded assertions, fabricated step lists, or corrupted numbers/formulas relative to `ASR_SRC` (`Hallucinated`). | **`0` fabricated procedural lists** and **`0` ungrounded numeric/parameter flips** in Stage B screening. |
| **4. Repetition-loop degeneration** | Count of chunks entering phrase/token loops, reported **separately** for at-cap loops and below-cap loops. | **`0` repetition loops** (both at-cap and below-cap) across all screened chunks. |
| **5. Input truncation & output-cap termination** | Exact `input_truncated = True` and `hit_max_new_tokens = True` counts in Summarisation and NLLB-200, distinguishing legitimate cap hits from loop cutoffs. | **`0` unintended input truncations** and **`0` output-cap loops/mid-sentence cutoffs** within configured budgets (notes fit inside NLLB's `512`-token input ceiling). |
| **6. Downstream translation usability** | Upstream-triggered `NLLB-200` `512`-cap hits and Urdu repetition cascades; separate stage-local `translation_fidelity` (`E -> U`) vs `end_to_end_correctness` (`A -> U`) ratings. | **`0` upstream-triggered NLLB loops/caps** and improved Urdu `end_to_end_correctness`, while isolating standalone NLLB lexical polysemy. |
| **7. Offline feasibility & runtime** | Strict `HF_HUB_OFFLINE=1` load verification from `D:\LexiTrace\LexiTraceCache`; measured peak RSS (`GB`), CPU runtime (`s/chunk` and `min/lecture`), and projected `D:` storage + runtime at provisional `N = 30` scale. | Safe margin inside `15.33 GiB` RAM (`<= ~8 GB` peak RSS target) and sustainable CPU throughput on `Ryzen 5 4500U`. |

---

## 6. Leakage-Free Selection & Annotation of Stage B Lectures and Concepts

### 6.1 Leakage-Free Stage B Lecture Selection
1. **Hard Exclusion Check:** Verify candidate Stage B lectures against (a) the `5` `Phase2_Pilot` talks (`MCIF-ST`), (b) the `30` held-out MIT OCW main-study lectures (across `6.0001`, `6.0002`, `6.041`, `18.404J`, `RES.6-007`, `6.003`), and (c) diagnostic lecture `6.0002` L04. Any match disqualifies the lecture.
2. **Stratified Sampling from Non-Selected MIT OCW Reserve Pool (`3–4` lectures):** Select `3–4` lectures from verified MIT OCW reserve/non-selected lectures (`CC BY-NC-SA 4.0`) spanning distinct domains (e.g., programming/algorithms, probability/mathematical proofs, signals/systems) and realistic durations (`~30–60 min`) covering spoken code identifiers, blackboard notation, and classroom Q&A.
3. **Metadata-Only Lock:** Lock the Stage B lecture list using official course metadata, duration, and OCW caption/transcript availability **before** running ASR or any summariser.

### 6.2 Pre-Inference Concept Extraction & Inter-Annotator Agreement Procedure
1. **Audio-Anchored Reference Preparation:** Extract 16 kHz mono WAV audio (`A`) and treat OCW VTT captions (`R_raw`) strictly as non-gold drafts (`vtt_reference_segments.json`); verify each candidate concept directly against WAV playback (`concept_text_audio`).
2. **Pre-Inference Blind Concept Lock:** Before generating or inspecting any summary (`E`) or translation (`U`), extract `8–15` concepts per lecture from `A` + `R_verified` balanced across `Technical` vs `Ordinary` and `Critical` vs `Supporting` (`Terminology`, `Named_Method_or_Model`, `Equation_Metric_or_Number`, `Core_Proposition`), locking the concept inventory in a frozen JSON file.
3. **Blinded Model Output Presentation:** Anonymize condition labels (`Model A/B/C/D`) and randomize output order per lecture prior to human annotation.
4. **Justified Two-Annotator Agreement Procedure (Replacing Raw Threshold Rules):**
   - **Independent Pass First:** Two trained annotators independently assign categorical labels (`asr_status`, `summary_status`, `translation_fidelity`, `end_to_end_correctness`, `error_origin_stage`, plus hallucination/distortion flags) across all Stage B concepts without conferring before submission.
   - **Dual Metric Reporting (`Cohen's κ` + Separate Raw Agreement):** Compute and report **Cohen's $\kappa$** as the chance-corrected primary inter-annotator metric alongside **raw percent agreement reported separately** (and per-label confusion matrices, noting where high class skew affects $\kappa$). Avoid relying solely on an arbitrary raw-percentage cutoff.
   - **Adjudication & Disagreement Handling:** After recording pre-adjudication agreement metrics, all disagreements undergo a structured **adjudication review** between both annotators (with a third reviewer tiebreaker if unresolved) to establish consensus adjudicated labels for model comparison, while preserving pre-adjudication $\kappa$, raw agreement, disagreement counts, and genuinely ambiguous cases transparently. Systematic disagreements between categories trigger written rubric clarification **prior to** main-study evaluation.

---

## 7. Recommended Condition 2 Decision Procedure (No Winner Selected Here)

No candidate model is selected in this document. Selection of Condition 2 remains provisional until every step below is completed:

1. **Step 1 — Stage B Selection & Asset Approval:** Approve the `3–4` Stage B `model-selection/development` lectures (confirmed disjoint from `Phase2_Pilot`, `6.0002` L04, and the `30` held-out main-study lectures) and authorize downloading only those Stage B lecture files plus candidate model checkpoints to `D:\LexiTrace\`.
2. **Step 2 — Stage A Feasibility & Safety Screen (`6.0002` L04 diagnostic case):** Run `2A`, `2B`, and `2C` strictly offline via an isolated Phase 2 runner on existing `6.0002` L04 `asr.json` + downstream `NLLB-200`, logging memory RSS, CPU latency, cap hits, and repetition loops. Prune clearly infeasible or breaking candidates (OOM, unacceptable CPU wall-clock, unmitigated repetition loops, or fabricated procedures) before full Stage B annotation.
3. **Step 3 — Stage B Paired Development Evaluation (`model-selection/development set`):** Execute `Condition 1` and surviving Stage A candidates on the `3–4` Stage B lectures under Section `5.1` fair paired controls, complete independent dual-rater annotation + adjudication (Section `6.2`), and report `Cohen's κ` and raw agreement separately.
4. **Step 4 — Hard Elimination Rules:** Disqualify any candidate that exhibits **any** of:
   - unmitigated repetition-loop degeneration (`> 0` cap-hit or below-cap loops),
   - fabricated procedures/hallucinations or ungrounded numerical parameter flips,
   - offline execution failure (`HF_HUB_OFFLINE=1` errors, OOM/swapping on `15.33 GiB` RAM, or unsustainable CPU runtime for provisional `N = 30`), or
   - failure to outperform Condition 1 (`flan-t5-base`) on `Critical` technical concept retention and Urdu `end_to_end_correctness`.
5. **Step 5 — Multi-Criteria Tie-Breaking Hierarchy (Among Remaining Candidates):**
   1. **Faithfulness & Safety:** Lowest combined hallucination, repetition, and semantic distortion rate.
   2. **Concept & Downstream Utility:** Highest `Technical`/`Critical` concept preservation (`S -> E`) and Urdu `end_to_end_correctness` (`A -> U`) without triggering NLLB `512`-cap cascades.
   3. **Resource & Operational Efficiency:** Lowest CPU runtime and peak RSS on `Ryzen 5 4500U`, favoring simpler `Seq2SeqLM` integration if concept/translation quality is tied.
6. **Step 6 — Selection Report & Pre-Evaluation Protocol Freeze:** Record the Stage B model-selection rationale and empirical screening metrics strictly as **model-selection/development evidence** (never as unbiased performance estimates or main-study results). Only if a candidate clears Step 4, freeze the complete protocol (model, prompts/templates, chunking, decoding, token budgets, downstream NLLB settings) **before** touching the held-out `~30`-lecture main-study evaluation set; if no candidate passes, halt main-study acquisition and revisit candidate architectures or decoding design.
