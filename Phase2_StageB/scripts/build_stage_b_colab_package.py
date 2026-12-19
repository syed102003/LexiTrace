"""Builds the Google Colab Tesla T4 package for Stage B ASR + Qwen2.5-1.5B-Instruct.

Reads D:\\LexiTrace\\StageB\\stage_b_acquisition_manifest.json (verified audio SHA-256s)
and Condition 4 settings from Stage A, and writes:
  - D:\\LexiTrace\\StageB\\colab_stage_b\\stage_b_colab_config.json
  - D:\\LexiTrace\\StageB\\colab_stage_b\\run_stage_b_asr_and_qwen_colab.ipynb
  - D:\\LexiTrace\\StageB\\colab_stage_b\\README_stage_b_colab.md
"""

import json
from pathlib import Path

STAGE_B_ROOT = Path(r"D:\LexiTrace\StageB")
COLAB_DIR = STAGE_B_ROOT / "colab_stage_b"
ACQ_MANIFEST_PATH = STAGE_B_ROOT / "stage_b_acquisition_manifest.json"
STAGE_A_C4_CFG_PATH = Path(r"D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\colab_condition4_qwen25\condition4_qwen25_colab_config.json")

def main() -> None:
    COLAB_DIR.mkdir(parents=True, exist_ok=True)
    acq = json.loads(ACQ_MANIFEST_PATH.read_text(encoding="utf-8"))
    c4_cfg = json.loads(STAGE_A_C4_CFG_PATH.read_text(encoding="utf-8"))

    lectures_cfg = []
    for lid in ("B1", "B2", "B3", "B4"):
        entry = acq["lectures"][lid]
        lectures_cfg.append(
            {
                "id": lid,
                "slug": entry["slug"],
                "course": entry["course"],
                "title": entry["title"],
                "wav_relative_path": f"{entry['slug']}/audio.wav",
                "wav_sha256": entry["audio"]["wav_sha256"],
                "wav_size_bytes": entry["audio"]["wav_size_bytes"],
                "wav_duration_sec": entry["audio"]["wav_duration_sec"],
            }
        )

    cfg = {
        "experiment_id": "stage_b_b1_b4_asr_t4_and_cond4_qwen25_1_5b_fp16",
        "stage_b_step_mode": "ASR_AND_QWEN",
        "allowed_step_modes": ["ASR_ONLY", "QWEN_ONLY", "ASR_AND_QWEN"],
        "lectures": lectures_cfg,
        "asr": {
            "model": "large-v3",
            "device": "cuda",
            "compute_type": "float16",
            "language": "en",
            "beam_size": 5,
            "vad_filter": True,
            "word_timestamps": True,
            "condition": "asr_cuda_t4",
            "note": "Matches Phase 1 Faster-Whisper large-v3 parameters on Colab T4 CUDA FP16 to replace ~6.9h local CPU ASR.",
        },
        "chunk_words": 180,
        "summarisation": {
            "condition": "cond4_qwen25_1_5b_instruct",
            "model_id": c4_cfg["model_id"],
            "target_hardware": "Tesla T4 (CUDA)",
            "dtype": "float16",
            "prompt_mode": c4_cfg["prompt_mode"],
            "prompt_hash": c4_cfg["prompt_hash"],
            "system_prompt": c4_cfg["system_prompt"],
            "user_prompt_template": c4_cfg["user_prompt_template"],
            "max_input_tokens": c4_cfg["max_input_tokens"],
            "silent_truncation_allowed": False,
            "decoding": c4_cfg["decoding"],
            "translation_enabled": False,
        },
    }
    cfg_path = COLAB_DIR / "stage_b_colab_config.json"
    cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")

    def md_cell(txt: str) -> dict:
        return {"cell_type": "markdown", "metadata": {}, "source": [line + "\n" for line in txt.splitlines()]}

    def code_cell(txt: str) -> dict:
        return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": [line + "\n" for line in txt.splitlines()]}

    cells = [
        md_cell(
            """# LexiTrace Stage B — GPU ASR (`Faster-Whisper large-v3`) & Condition 4 (`Qwen/Qwen2.5-1.5B-Instruct`, FP16)

Processes the **4 authorized Stage B development lectures** (`B1: 6.034 L05`, `B2: 18.065 L06`, `B3: RES.6-008 L10`, `B4: 8.04 L01`) cleanly on Google Colab **Tesla T4**:
1. Verifies each uploaded `audio.wav` against its local **SHA-256 checksum** from `stage_b_colab_config.json`.
2. Runs **Stage 1 (`Faster-Whisper large-v3`, CUDA `float16`, `beam_size=5`, `vad_filter=True`, `word_timestamps=True`)** and reconstructs identical `180`-word chunks (`chunks_input.json` + canonical `inputs_sha256`), exporting `stage_b_asr_and_chunks.zip` so local CPU `FLAN-T5-large` (`C2`) uses **100% identical chunks**.
3. Runs **Stage 2 (`Qwen/Qwen2.5-1.5B-Instruct`, CUDA `float16`, exact Stage A Condition 4 prompt `bf05deba60` & greedy decoding)** on those exact verified chunks, exporting `stage_b_qwen25_results.zip` (no translation, no silent input truncation)."""
        ),
        code_cell(
            """#@title 1. Mount Google Drive, Install faster-whisper (if needed), Verify GPU & WAV Inputs
from google.colab import drive
drive.mount('/content/drive')

import importlib.util, subprocess, sys
if importlib.util.find_spec('faster_whisper') is None:
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', 'faster-whisper'])

import hashlib, json, platform, torch, transformers
from pathlib import Path

DRIVE_ROOT = Path('/content/drive/MyDrive/LexiTrace_StageB')
INPUT_DIR = DRIVE_ROOT / 'inputs'
RESULTS_ROOT = DRIVE_ROOT / 'results'
CONFIG_PATH = DRIVE_ROOT / 'stage_b_colab_config.json'

if not CONFIG_PATH.is_file():
    raise FileNotFoundError(f'Missing {CONFIG_PATH}. Upload stage_b_colab_config.json to {DRIVE_ROOT}.')

CFG = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
STEP_MODE = CFG.get('stage_b_step_mode', 'ASR_AND_QWEN')
if STEP_MODE not in ('ASR_ONLY', 'QWEN_ONLY', 'ASR_AND_QWEN'):
    raise ValueError(f'Invalid stage_b_step_mode: {STEP_MODE!r}')

if not torch.cuda.is_available():
    raise RuntimeError('CUDA GPU is not active. Go to Runtime -> Change runtime type -> T4 GPU.')

gpu_name = torch.cuda.get_device_name(0)
gpu_vram_gib = round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 2)
print('Python:', platform.python_version(), '| PyTorch:', torch.__version__, '| CUDA:', torch.version.cuda)
print('Transformers:', transformers.__version__, '| GPU:', gpu_name, f'({gpu_vram_gib} GiB VRAM)')
print('Step Mode:', STEP_MODE, '| Prompt Hash:', CFG['summarisation']['prompt_hash'])

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

for lec in CFG['lectures']:
    wav_p = INPUT_DIR / lec['wav_relative_path']
    if not wav_p.is_file():
        raise FileNotFoundError(f"Missing {lec['id']} WAV at {wav_p}")
    actual_sz = wav_p.stat().st_size
    if actual_sz != lec['wav_size_bytes']:
        raise AssertionError(f"{lec['id']} WAV size mismatch: {actual_sz} != {lec['wav_size_bytes']}")
    actual_sha = sha256_file(wav_p)
    if actual_sha != lec['wav_sha256']:
        raise AssertionError(f"{lec['id']} WAV SHA-256 mismatch: {actual_sha} != {lec['wav_sha256']}")
    print(f"VERIFIED INPUT {lec['id']} ({lec['slug']}): {actual_sz:,} B | sha256={actual_sha[:16]}...")"""
        ),
        code_cell(
            """#@title 2. Run Faster-Whisper large-v3 ASR (T4 CUDA FP16) & Freeze Identical 180-Word Chunks
import gc, os, time, zipfile
from datetime import datetime

def chunk_words(text: str, words_per_chunk: int = 180):
    words = text.split()
    return [' '.join(words[i : i + words_per_chunk]) for i in range(0, len(words), words_per_chunk)] or ['']

def compute_chunks_sha256(chunks):
    return hashlib.sha256('\\n<<<CHUNK>>>\\n'.join(chunks).encode('utf-8')).hexdigest()

def atomic_write_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'{path.name}.tmp')
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, path)

asr_summary = {}
if STEP_MODE in ('ASR_ONLY', 'ASR_AND_QWEN'):
    from faster_whisper import WhisperModel
    asr_cfg = CFG['asr']
    t_load0 = time.perf_counter()
    asr_model = WhisperModel(asr_cfg['model'], device=asr_cfg['device'], compute_type=asr_cfg['compute_type'])
    asr_load_sec = round(time.perf_counter() - t_load0, 3)
    print(f"Loaded Faster-Whisper {asr_cfg['model']} ({asr_cfg['device']} {asr_cfg['compute_type']}) in {asr_load_sec} s")

    for lec in CFG['lectures']:
        lid, slug = lec['id'], lec['slug']
        wav_p = INPUT_DIR / lec['wav_relative_path']
        out_dir = RESULTS_ROOT / slug / asr_cfg['condition']
        asr_p = out_dir / 'asr.json'
        chk_p = out_dir / 'chunks_input.json'

        if asr_p.is_file() and chk_p.is_file():
            existing = json.loads(asr_p.read_text(encoding='utf-8'))
            if existing.get('meta', {}).get('wav_sha256') == lec['wav_sha256']:
                ci = json.loads(chk_p.read_text(encoding='utf-8'))
                asr_summary[lid] = {'status': 'REUSED_EXISTING', 'chunks': ci['chunk_count'], 'inputs_sha256': ci['inputs_sha256'], 'asr_path': str(asr_p)}
                print(f"[{lid}] Reusing verified ASR ({ci['chunk_count']} chunks, sha={ci['inputs_sha256'][:16]}...)")
                continue

        t0 = time.perf_counter()
        segments_iter, info = asr_model.transcribe(
            str(wav_p),
            language=asr_cfg['language'],
            beam_size=int(asr_cfg['beam_size']),
            word_timestamps=bool(asr_cfg['word_timestamps']),
            vad_filter=bool(asr_cfg['vad_filter']),
        )
        segment_records = []
        for seg in segments_iter:
            segment_records.append({
                'id': seg.id,
                'start': round(seg.start, 2),
                'end': round(seg.end, 2),
                'text': seg.text.strip(),
                'words': [
                    {'w': w.word, 'start': round(w.start, 2), 'end': round(w.end, 2), 'p': round(w.probability, 3)}
                    for w in (seg.words or [])
                ],
            })
        transcript = ' '.join(item['text'] for item in segment_records)
        asr_sec = round(time.perf_counter() - t0, 2)

        asr_payload = {
            'meta': {
                'stage': 'asr',
                'study_stage': 'stage_b',
                'lecture_id': lid,
                'slug': slug,
                'model': asr_cfg['model'],
                'device': asr_cfg['device'],
                'compute_type': asr_cfg['compute_type'],
                'language': asr_cfg['language'],
                'beam_size': asr_cfg['beam_size'],
                'vad_filter': asr_cfg['vad_filter'],
                'condition': asr_cfg['condition'],
                'wav_sha256': lec['wav_sha256'],
                'runtime_sec': asr_sec,
                'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            },
            'text': transcript,
            'segments': segment_records,
        }
        atomic_write_json(asr_p, asr_payload)

        chunks = chunk_words(transcript, int(CFG['chunk_words']))
        inputs_sha = compute_chunks_sha256(chunks)
        chunks_payload = {
            'lecture_id': lid,
            'slug': slug,
            'asr_path': str(asr_p),
            'chunk_words': int(CFG['chunk_words']),
            'chunk_count': len(chunks),
            'transcript_word_count': len(transcript.split()),
            'inputs_sha256': inputs_sha,
            'chunks': chunks,
        }
        atomic_write_json(chk_p, chunks_payload)
        asr_summary[lid] = {
            'status': 'COMPLETED',
            'asr_load_sec': asr_load_sec,
            'asr_runtime_sec': asr_sec,
            'segments': len(segment_records),
            'words': len(transcript.split()),
            'chunks': len(chunks),
            'inputs_sha256': inputs_sha,
            'asr_path': str(asr_p),
        }
        print(f"[{lid}] ASR completed in {asr_sec} s | {len(segment_records)} segs | {len(transcript.split())} words | {len(chunks)} chunks | sha={inputs_sha[:16]}...")

    del asr_model
    gc.collect()
    torch.cuda.empty_cache()

    asr_log_p = RESULTS_ROOT / 'stage_b_asr_cuda_log.json'
    atomic_write_json(asr_log_p, {'asr_config': CFG['asr'], 'lectures': asr_summary})
    asr_zip_p = RESULTS_ROOT / 'stage_b_asr_and_chunks.zip'
    with zipfile.ZipFile(asr_zip_p, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(asr_log_p, arcname=asr_log_p.name)
        for lec in CFG['lectures']:
            slug = lec['slug']
            for fn in ('asr.json', 'chunks_input.json'):
                fp = RESULTS_ROOT / slug / CFG['asr']['condition'] / fn
                zf.write(fp, arcname=f"{slug}/results/{CFG['asr']['condition']}/{fn}")
    print('SAVED Stage 1 ASR archive for local FLAN-T5-large C2 runs:', asr_zip_p)"""
        ),
        code_cell(
            """#@title 3. Run Qwen/Qwen2.5-1.5B-Instruct (FP16) Across B1-B4 on Verified Identical Chunks
import re, warnings
from transformers import AutoModelForCausalLM, AutoTokenizer

def build_chat_messages(src_text: str, s_cfg: dict):
    return [
        {'role': 'system', 'content': s_cfg['system_prompt']},
        {'role': 'user', 'content': s_cfg['user_prompt_template'].format(source_text=src_text)},
    ]

def analyze_text_quality(text: str) -> dict:
    word_tokens = re.findall(r"[a-z0-9']+|[0-9]+|\\S+", text.lower())
    words = text.split()
    max_3gram = 0
    if len(word_tokens) >= 3:
        c3 = {}
        for i in range(len(word_tokens) - 2):
            ng = tuple(word_tokens[i : i + 3])
            c3[ng] = c3.get(ng, 0) + 1
        max_3gram = max(c3.values(), default=0)
    max_2gram = 0
    if len(word_tokens) >= 2:
        c2 = {}
        for i in range(len(word_tokens) - 1):
            ng = tuple(word_tokens[i : i + 2])
            c2[ng] = c2.get(ng, 0) + 1
        max_2gram = max(c2.values(), default=0)
    sentences = [s.strip().lower() for s in re.split(r'[.!?]+', text) if len(s.strip().split()) >= 3]
    repeated_sentences = len(sentences) - len(set(sentences))
    stripped = text.strip()
    missing_terminal_punct = bool(stripped) and stripped[-1] not in '.!?:'
    return {
        'word_count': len(words),
        'max_3gram_occurrences': max_3gram,
        'max_2gram_occurrences': max_2gram,
        'repeated_sentences': repeated_sentences,
        'has_repetition_signal': (max_3gram >= 2) or (max_2gram >= 4) or (repeated_sentences >= 1),
        'is_short_collapse_le15w': len(words) <= 15,
        'missing_terminal_punct': missing_terminal_punct,
    }

def compute_causal_stats(full_output_ids, prompt_len: int, max_new_tokens: int, eos_set: set, pad_id):
    seq = full_output_ids[0].tolist()
    assert len(seq) >= prompt_len
    gen_seq = list(seq[prompt_len:])
    trimmed = list(gen_seq)
    if pad_id is not None and pad_id not in eos_set:
        while trimmed and trimmed[-1] == pad_id:
            trimmed.pop()
    gen_new = len(trimmed)
    ended_with_eos = bool(trimmed) and (trimmed[-1] in eos_set)
    reached_max = gen_new >= max_new_tokens
    likely_forced = bool(reached_max and not ended_with_eos)
    return trimmed, {
        'prompt_tokens': prompt_len,
        'generated_new_tokens': gen_new,
        'ended_with_eos': ended_with_eos,
        'hit_max_new_tokens': reached_max,
        'likely_forced_cutoff': likely_forced,
    }

if STEP_MODE in ('QWEN_ONLY', 'ASR_AND_QWEN'):
    s_cfg = CFG['summarisation']
    captured_warnings = []
    warnings.showwarning = lambda msg, cat, *a, **kw: captured_warnings.append(f'{cat.__name__}: {msg}')

    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    t_qload0 = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(s_cfg['model_id'])
    load_kwargs = {'low_cpu_mem_usage': True}
    if int(transformers.__version__.split('.')[0]) >= 5:
        load_kwargs['dtype'] = torch.float16
    else:
        load_kwargs['torch_dtype'] = torch.float16
    qmodel = AutoModelForCausalLM.from_pretrained(s_cfg['model_id'], **load_kwargs)
    qmodel.to('cuda')
    qmodel.eval()
    torch.cuda.synchronize()
    qwen_load_sec = round(time.perf_counter() - t_qload0, 3)

    gen_cfg = qmodel.generation_config
    eos_ids = getattr(gen_cfg, 'eos_token_id', None) or getattr(qmodel.config, 'eos_token_id', None)
    pad_id = getattr(tokenizer, 'pad_token_id', None) or getattr(qmodel.config, 'pad_token_id', None)
    eos_set = set(eos_ids) if isinstance(eos_ids, list) else ({eos_ids} if eos_ids is not None else set())
    if getattr(tokenizer, 'eos_token_id', None) is not None:
        eos_set.update(tokenizer.eos_token_id if isinstance(tokenizer.eos_token_id, list) else [tokenizer.eos_token_id])
    for attr in ('temperature', 'top_p', 'top_k', 'min_new_tokens', 'min_length', 'max_length'):
        if hasattr(gen_cfg, attr):
            setattr(gen_cfg, attr, None)
    gen_cfg.do_sample = False

    after_load_alloc_mb = round(torch.cuda.memory_allocated() / (1024**2), 2)
    after_load_reserved_mb = round(torch.cuda.memory_reserved() / (1024**2), 2)
    print(f"Loaded {s_cfg['model_id']} (FP16) in {qwen_load_sec} s | alloc={after_load_alloc_mb} MiB")

    max_in = int(s_cfg['max_input_tokens'])
    max_new = int(s_cfg['decoding']['max_new_tokens'])
    rep_pen = float(s_cfg['decoding']['repetition_penalty'])

    qwen_lectures = {}
    for lec in CFG['lectures']:
        lid, slug = lec['id'], lec['slug']
        asr_p = RESULTS_ROOT / slug / CFG['asr']['condition'] / 'asr.json'
        chk_p = RESULTS_ROOT / slug / CFG['asr']['condition'] / 'chunks_input.json'
        asr_data = json.loads(asr_p.read_text(encoding='utf-8'))
        chk_data = json.loads(chk_p.read_text(encoding='utf-8'))
        chunks = chunk_words(asr_data['text'], int(CFG['chunk_words']))
        inputs_sha = compute_chunks_sha256(chunks)
        assert chunks == chk_data['chunks'] and inputs_sha == chk_data['inputs_sha256'], f'{lid} chunk parity failure!'

        pre_prompts = []
        for idx, src_text in enumerate(chunks):
            rendered = tokenizer.apply_chat_template(build_chat_messages(src_text, s_cfg), tokenize=False, add_generation_prompt=True)
            enc = tokenizer(rendered, return_tensors='pt', truncation=False, add_special_tokens=False)
            plen = len(enc['input_ids'][0])
            if plen > max_in:
                raise ValueError(f'{lid} chunk {idx} prompt_tokens={plen} > {max_in}; silent truncation forbidden.')
            pre_prompts.append((idx, src_text, enc, plen))

        torch.cuda.reset_peak_memory_stats()
        out_chunks, chunk_audit = [], []
        start_wall = datetime.now().isoformat()
        t_run0 = time.perf_counter()

        for idx, src_text, enc, plen in pre_prompts:
            enc_cuda = {k: v.to('cuda') for k, v in enc.items()}
            gkw = {**enc_cuda, 'do_sample': False, 'max_new_tokens': max_new, 'repetition_penalty': rep_pen}
            if eos_ids is not None:
                gkw['eos_token_id'] = eos_ids
            if pad_id is not None:
                gkw['pad_token_id'] = pad_id
            torch.cuda.synchronize()
            c0 = time.perf_counter()
            with torch.inference_mode():
                out_ids = qmodel.generate(**gkw)
            torch.cuda.synchronize()
            c_sec = round(time.perf_counter() - c0, 3)
            gen_slice, tok_stats = compute_causal_stats(out_ids, plen, max_new, eos_set, pad_id)
            notes = tokenizer.decode(gen_slice, skip_special_tokens=True).strip()
            assert notes, f'{lid} chunk {idx} generated empty notes'
            qual = analyze_text_quality(notes)
            out_chunks.append({'index': idx, 'source_text': src_text, 'notes': notes})
            chunk_audit.append({'index': idx, 'source_words': len(src_text.split()), 'input_tokens': plen, 'input_truncated': False, 'notes_words': qual['word_count'], 'runtime_sec': c_sec, **tok_stats, **qual})

        torch.cuda.synchronize()
        runtime_sec = round(time.perf_counter() - t_run0, 2)
        peak_alloc_mb = round(torch.cuda.max_memory_allocated() / (1024**2), 2)
        peak_reserved_mb = round(torch.cuda.max_memory_reserved() / (1024**2), 2)

        out_p = RESULTS_ROOT / slug / s_cfg['condition'] / 'summary_en.json'
        sum_payload = {
            'meta': {
                'stage': 'summarise',
                'study_stage': 'stage_b',
                'lecture_id': lid,
                'slug': slug,
                'model': s_cfg['model_id'],
                'device': 'cuda',
                'gpu_name': gpu_name,
                'dtype': s_cfg['dtype'],
                'prompt_hash': s_cfg['prompt_hash'],
                'decoding': s_cfg['decoding'],
                'inputs_sha256': inputs_sha,
                'condition': s_cfg['condition'],
                'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            },
            'chunks': out_chunks,
            'notes': '\\n\\n'.join(c['notes'] for c in out_chunks),
        }
        atomic_write_json(out_p, sum_payload)
        qwen_lectures[lid] = {
            'lecture_id': lid,
            'slug': slug,
            'output_path': str(out_p),
            'inputs_sha256': inputs_sha,
            'start_time': start_wall,
            'end_time': datetime.now().isoformat(),
            'runtime_sec': runtime_sec,
            'chunk_count': len(out_chunks),
            'summary_word_count': sum(x['notes_words'] for x in chunk_audit),
            'max_input_tokens_seen': max(x['input_tokens'] for x in chunk_audit),
            'hit_max_new_tokens_count': sum(1 for x in chunk_audit if x['hit_max_new_tokens']),
            'likely_forced_cutoff_count': sum(1 for x in chunk_audit if x['likely_forced_cutoff']),
            'natural_eos_count': sum(1 for x in chunk_audit if x['ended_with_eos']),
            'repetition_flagged_count': sum(1 for x in chunk_audit if x['has_repetition_signal']),
            'short_collapse_count': sum(1 for x in chunk_audit if x['is_short_collapse_le15w']),
            'incomplete_ending_count': sum(1 for x in chunk_audit if x['missing_terminal_punct']),
            'gpu_memory_mb': {'after_load_allocated_mb': after_load_alloc_mb, 'peak_allocated_mb': peak_alloc_mb, 'peak_reserved_mb': peak_reserved_mb},
            'chunk_audit': chunk_audit,
        }
        print(f"[{lid}] Qwen completed {len(out_chunks)} chunks in {runtime_sec} s | words={qwen_lectures[lid]['summary_word_count']} | peak_alloc={peak_alloc_mb} MiB")

    qlog_p = RESULTS_ROOT / 'stage_b_qwen25_log.json'
    atomic_write_json(qlog_p, {'experiment_id': CFG['experiment_id'], 'model_load_sec': qwen_load_sec, 'gpu_name': gpu_name, 'gpu_vram_gib': gpu_vram_gib, 'config': s_cfg, 'warnings': captured_warnings, 'lectures': qwen_lectures})
    qzip_p = RESULTS_ROOT / 'stage_b_all_colab_outputs.zip'
    with zipfile.ZipFile(qzip_p, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(qlog_p, arcname=qlog_p.name)
        asr_log_p = RESULTS_ROOT / 'stage_b_asr_cuda_log.json'
        if asr_log_p.is_file():
            zf.write(asr_log_p, arcname=asr_log_p.name)
        for lec in CFG['lectures']:
            slug = lec['slug']
            for fn in ('asr.json', 'chunks_input.json'):
                fp = RESULTS_ROOT / slug / CFG['asr']['condition'] / fn
                if fp.is_file():
                    zf.write(fp, arcname=f"{slug}/results/{CFG['asr']['condition']}/{fn}")
            qp = RESULTS_ROOT / slug / s_cfg['condition'] / 'summary_en.json'
            zf.write(qp, arcname=f"{slug}/results/{s_cfg['condition']}/summary_en.json")
    print('SAVED full Stage B Colab bundle:', qzip_p)"""
        ),
    ]

    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.10"},
            "accelerator": "GPU",
            "colab": {"provenance": [], "gpuType": "T4"},
        },
        "cells": cells,
    }
    nb_path = COLAB_DIR / "run_stage_b_asr_and_qwen_colab.ipynb"
    nb_path.write_text(json.dumps(nb, indent=2, ensure_ascii=False), encoding="utf-8")

    readme = """# Google Colab Tesla T4 Guide — Stage B (`B1–B4` GPU ASR + Qwen2.5-1.5B-Instruct)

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

## 3. Sync Back to Local `D:\\LexiTrace\\StageB\\`
Extract `stage_b_all_colab_outputs.zip` directly into `D:\\LexiTrace\\StageB\\` so both local `FLAN-T5-large` (`run_stage_b_flan_t5_large.py`) and the Stage B audit consume the exact frozen `asr.json` and `chunks_input.json` files.
"""
    readme_path = COLAB_DIR / "README_stage_b_colab.md"
    readme_path.write_text(readme, encoding="utf-8")

    print("WROTE:", cfg_path)
    print("WROTE:", nb_path)
    print("WROTE:", readme_path)

if __name__ == "__main__":
    main()
