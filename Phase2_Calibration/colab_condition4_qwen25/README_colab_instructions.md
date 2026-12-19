# Google Colab T4 Execution Guide — Condition 4 (`Qwen/Qwen2.5-1.5B-Instruct`, FP16)

This package supports **two explicit execution modes** controlled strictly through `condition4_qwen25_colab_config.json`:

1. **`SMOKE_TEST` *(Default)*:** Runs **Chunk `0` only** (`index 0`) and writes separately to:
   - `results/6.0002_L04/cond4_qwen25_1_5b_instruct/chunk00_smoke.json`
   - `results/cond4_qwen25_1_5b_instruct_chunk00_log.json`
   - `results/cond4_qwen25_chunk00_smoke.zip`
2. **`FULL_RUN` *(Requires explicit config edit)*:** Processes all `35` chunks (`0`–`34`) only after explicitly editing `"execution_mode": "FULL_RUN"` inside `condition4_qwen25_colab_config.json`, writing separately to:
   - `results/6.0002_L04/cond4_qwen25_1_5b_instruct/summary_en.json`
   - `results/cond4_qwen25_1_5b_instruct_log.json`
   - `results/cond4_qwen25_results.zip`

Both modes verify all `35` source chunks against SHA-256 `7e625b32fe34e67b5b5cd93682510d1c91f39a2537bd5cb6adfd924a44198044`, use `torch.float16` on Tesla T4, keep deterministic greedy decoding (`do_sample=False`, `min_new_tokens=None`, `max_new_tokens=256`, `repetition_penalty=1.0`), prohibit silent input truncation (`truncation=False`, `max_input_tokens=2048`), and do **not** run translation.

---

## 1. Exact Files to Upload to Google Drive

Create folder `MyDrive/LexiTrace_Condition4_Qwen25/` in Google Drive:

```text
MyDrive/LexiTrace_Condition4_Qwen25/
├── run_condition4_qwen25_colab.ipynb
├── condition4_qwen25_colab_config.json
└── inputs/
    ├── asr.json
    └── summary_en.json
```

Exact local source paths:
1. `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\colab_condition4_qwen25\run_condition4_qwen25_colab.ipynb`
2. `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\colab_condition4_qwen25\condition4_qwen25_colab_config.json` *(ships with `"execution_mode": "SMOKE_TEST"`)*
3. `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\6.0002_L04\asr_natural\asr.json` → `MyDrive/LexiTrace_Condition4_Qwen25/inputs/asr.json`
4. `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\6.0002_L04\asr_natural\summary_en.json` → `MyDrive/LexiTrace_Condition4_Qwen25/inputs/summary_en.json`

---

## 2. Running the Authorized Smoke Test First (`SMOKE_TEST`)

1. Open `run_condition4_qwen25_colab.ipynb` in Google Colab and choose **`Runtime → Change runtime type → T4 GPU`**.
2. Leave `condition4_qwen25_colab_config.json` unchanged (`"execution_mode": "SMOKE_TEST"`).
3. Run Cells **1 through 5** sequentially.
4. Cell 5 prints Chunk `0`'s generated summary directly and saves `chunk00_smoke.json`, `cond4_qwen25_1_5b_instruct_chunk00_log.json`, and `cond4_qwen25_chunk00_smoke.zip` under `MyDrive/LexiTrace_Condition4_Qwen25/results/`.

---

## 3. Enabling Full 35-Chunk Execution (`FULL_RUN`) After Approval

Only after reviewing Chunk `0`'s smoke-test outputs:
1. Edit `MyDrive/LexiTrace_Condition4_Qwen25/condition4_qwen25_colab_config.json` and change:
   `"execution_mode": "SMOKE_TEST"` → `"execution_mode": "FULL_RUN"`
2. Re-run Cells **1 through 5** (smoke-test files remain preserved untouched, while full outputs write to `summary_en.json` and `cond4_qwen25_1_5b_instruct_log.json`).
3. Download `cond4_qwen25_results.zip` to `D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\` so extracted outputs sit cleanly alongside Conditions 1–3.
