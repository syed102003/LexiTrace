# Google Colab Tesla T4 Guide — Stage B (`B1–B4` GPU ASR + Qwen2.5-1.5B-Instruct)

Runs **Faster-Whisper `large-v3` (CUDA FP16)** across all `163.02` minutes (`~2–4 min` GPU vs `~6.9 hours` CPU), freezes identical `180`-word chunks (`chunks_input.json` + SHA-256), and executes **`Qwen/Qwen2.5-1.5B-Instruct` (`FP16`)** on those identical chunks.

## 1. Upload to Google Drive (`MyDrive/LexiTrace_StageB/`)
```text
MyDrive/LexiTrace_StageB/
├── run_stage_b_asr_and_qwen_colab.ipynb
├── stage_b_colab_config.json
└── inputs/
    ├── B1_6.034_L05/audio.wav
    ├── B2_18.065_L06/audio.wav
    ├── B3_RES.6-008_L10/audio.wav
    └── B4_8.04_L01/audio.wav
```

## 2. Run on Colab Tesla T4
1. Open `run_stage_b_asr_and_qwen_colab.ipynb` in Colab (`Runtime -> Change runtime type -> T4 GPU`).
2. Run Cells **1, 2, and 3** sequentially:
   - Cell 1 validates all `4` `audio.wav` SHA-256 checksums.
   - Cell 2 runs `Faster-Whisper large-v3` (`cuda`, `float16`, `beam_size=5`, `vad_filter=True`, `word_timestamps=True`), builds `chunks_input.json`, and saves `results/stage_b_asr_and_chunks.zip`.
   - Cell 3 runs `Qwen/Qwen2.5-1.5B-Instruct` (`FP16`, greedy, prompt `bf05deba60`, no translation) across `B1–B4` and saves `results/stage_b_all_colab_outputs.zip`.

## 3. Sync Back to Local `D:\LexiTrace\StageB\`
Extract `stage_b_all_colab_outputs.zip` directly into `D:\LexiTrace\StageB\` so both local `FLAN-T5-large` (`run_stage_b_flan_t5_large.py`) and the Stage B audit consume the exact frozen `asr.json` and `chunks_input.json` files.
