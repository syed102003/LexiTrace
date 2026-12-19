"""Isolated Condition 4 Stage A runner for Qwen/Qwen2.5-1.5B-Instruct on MIT 6.0002 L04.

Preserves Phase1_Baseline/, Phase2_Pilot/, Condition 1 (asr_natural),
Condition 2 (cond2_flan_t5_large_b2_nr3), and Condition 3 (cond3_bart_large_cnn)
completely untouched.

Design guarantees:
- Offline D: cache enforcement (D:\\LexiTrace\\LexiTraceCache) and refs/main resolution.
- Exact 35-chunk source verification against SHA-256 7e625b32...44198044.
- Chat-template formatting with system/user prompt prohibiting extrapolation/filler.
- Never silently truncates inputs (raises if prompt exceeds max_input_tokens=2048).
- Deterministic greedy decoding (do_sample=False), NO forced min_new_tokens,
  natural EOS termination, configurable repetition_penalty (default 1.0 neutral
  unbiased greedy decoding), and CausalLM prompt-slice token accounting.
- Supports single-chunk diagnostic smoke testing (--chunk-index 0 -> chunk00_smoke.json)
  separately from the full 35-chunk run (summary_en.json). Does NOT run translation.
"""

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import traceback
import warnings

import yaml

HF_CACHE_ROOT = Path(r"D:\LexiTrace\LexiTraceCache")
HF_HUB_DIR = HF_CACHE_ROOT / "hub"

os.environ["HF_HOME"] = str(HF_CACHE_ROOT)
os.environ["HF_HUB_CACHE"] = str(HF_HUB_DIR)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

REPO_ROOT = Path(__file__).resolve().parents[2]
BASELINE_CONFIG_PATH = REPO_ROOT / "Phase1_Baseline" / "config" / "config.yaml"

CAL_ROOT = Path(r"D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking")
LECTURE_ID = "6.0002_L04"
COND1_DIR = CAL_ROOT / "results" / LECTURE_ID / "asr_natural"
COND2_DIR = CAL_ROOT / "results" / LECTURE_ID / "cond2_flan_t5_large_b2_nr3"
COND3_DIR = CAL_ROOT / "results" / LECTURE_ID / "cond3_bart_large_cnn"
COND4_NAME = "cond4_qwen25_1_5b_instruct"
COND4_DIR = CAL_ROOT / "results" / LECTURE_ID / COND4_NAME
LOG_PATH = CAL_ROOT / "results" / "cond4_qwen25_1_5b_instruct_log.json"

EXPECTED_CHUNKS = 35
EXPECTED_INPUTS_SHA256 = "7e625b32fe34e67b5b5cd93682510d1c91f39a2537bd5cb6adfd924a44198044"

SUM_MODEL_ID = "Qwen/Qwen2.5-1.5B-Instruct"
SUM_MAX_INPUT_TOKENS = 2048
DEFAULT_MAX_NEW_TOKENS = 256
DEFAULT_REPETITION_PENALTY = 1.0
DEFAULT_DTYPE = "bfloat16"
QWEN_ESTIMATED_DOWNLOAD_BYTES = 3_090_000_000 + 15_000_000

SYSTEM_PROMPT = (
    "You write concise, factually faithful English lecture study notes from noisy "
    "automatic speech recognition (ASR) transcript segments. Preserve exact technical "
    "terms, definitions, formulas, numbers, code identifiers, examples, and causal or "
    "contrasting relationships (such as X vs. Y, if/then, or negations). Do NOT invent "
    "facts, add external background knowledge, or extrapolate beyond the segment. Omit "
    "greetings, website banners, and spoken disfluencies. Write only the notes as clear "
    "statements or short bullet points without introductory or closing chatter."
)

USER_PROMPT_TEMPLATE = (
    "Summarize only the substantive technical content from this lecture transcript "
    "segment (if the segment contains only course logistics or noise, state that briefly "
    "in one factual sentence). Keep all stated numbers, probabilities, equations, named "
    "concepts, and distinctions faithful to the transcript:\n\n{source_text}"
)

class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    """Windows PSAPI memory counters structure for process RSS and commit."""

    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]

def get_process_memory_mb() -> dict:
    """Return current and peak working-set RSS and commit memory in MiB."""
    counters = PROCESS_MEMORY_COUNTERS_EX()
    counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS_EX)
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    get_mem = getattr(kernel32, "K32GetProcessMemoryInfo", None) or ctypes.windll.psapi.GetProcessMemoryInfo
    get_mem.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX), wintypes.DWORD]
    get_mem.restype = wintypes.BOOL
    if not get_mem(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError()
    mib = 1024.0 * 1024.0
    return {
        "rss_mb": round(counters.WorkingSetSize / mib, 2),
        "peak_rss_mb": round(counters.PeakWorkingSetSize / mib, 2),
        "peak_commit_mb": round(counters.PeakPagefileUsage / mib, 2),
    }

def get_system_memory_gib() -> dict:
    """Return host physical RAM total and currently available GiB via GlobalMemoryStatusEx."""

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_uint64),
            ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64),
            ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64),
            ("ullAvailVirtual", ctypes.c_uint64),
            ("sullAvailExtendedVirtual", ctypes.c_uint64),
        ]

    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    gib = 1024.0**3
    return {
        "total_phys_gib": round(m.ullTotalPhys / gib, 2),
        "avail_phys_gib": round(m.ullAvailPhys / gib, 2),
        "avail_pagefile_gib": round(m.ullAvailPageFile / gib, 2),
    }

def atomic_write_json(path: Path, payload: dict):
    """Write JSON atomically via sibling temp file inside Condition 4 paths only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_path, path)

def load_baseline_config() -> dict:
    """Load frozen Phase1_Baseline/config/config.yaml read-only."""
    if not BASELINE_CONFIG_PATH.is_file():
        raise FileNotFoundError(f"Missing frozen baseline config: {BASELINE_CONFIG_PATH}")
    return yaml.safe_load(BASELINE_CONFIG_PATH.read_text(encoding="utf-8"))

def chunk_words(text: str, words_per_chunk: int) -> list[str]:
    """Split transcript text identically to Phase1_Baseline/code/pipeline.py."""
    if words_per_chunk <= 0:
        raise ValueError("words_per_chunk must be greater than zero.")
    words = text.split()
    return [" ".join(words[i : i + words_per_chunk]) for i in range(0, len(words), words_per_chunk)] or [""]

def compute_chunks_sha256(chunks: list[str]) -> str:
    """Compute canonical SHA-256 over the ordered 35 chunk strings."""
    return hashlib.sha256("\n<<<CHUNK>>>\n".join(chunks).encode("utf-8")).hexdigest()

def verify_and_reconstruct_inputs(
    chunk_size: int,
    asr_path: Path | None = None,
    cond1_sum_path: Path | None = None,
    expected_sha256: str = EXPECTED_INPUTS_SHA256,
) -> tuple[list[str], str]:
    """Reconstruct 35 ASR chunks and assert exact equality with Condition 1 and SHA-256."""
    asr_file = asr_path or (COND1_DIR / "asr.json")
    c1_file = cond1_sum_path or (COND1_DIR / "summary_en.json")
    if not asr_file.is_file():
        raise FileNotFoundError(f"Missing baseline ASR file: {asr_file}")
    if not c1_file.is_file():
        raise FileNotFoundError(f"Missing baseline Condition 1 summary: {c1_file}")

    asr_data = json.loads(asr_file.read_text(encoding="utf-8"))
    cond1_sum = json.loads(c1_file.read_text(encoding="utf-8"))
    reconstructed = chunk_words(asr_data["text"], chunk_size)
    cond1_chunks = cond1_sum.get("chunks", [])

    if len(reconstructed) != EXPECTED_CHUNKS or len(cond1_chunks) != EXPECTED_CHUNKS:
        raise ValueError(
            f"Chunk count mismatch: reconstructed={len(reconstructed)}, "
            f"cond1={len(cond1_chunks)}, expected={EXPECTED_CHUNKS}"
        )

    for idx, (rec_text, c1_item) in enumerate(zip(reconstructed, cond1_chunks)):
        if c1_item.get("index") != idx:
            raise ValueError(f"Condition 1 chunk index gap at {idx}: got {c1_item.get('index')}")
        if rec_text != c1_item.get("source_text"):
            raise ValueError(f"Chunk {idx} source_text mismatch between ASR and Condition 1.")

    digest = compute_chunks_sha256(reconstructed)
    if expected_sha256 and digest != expected_sha256:
        raise ValueError(f"Input SHA-256 mismatch: computed={digest}, expected={expected_sha256}")
    return reconstructed, digest

def resolve_active_snapshot(cache_dir: Path, snapshots_dir: Path) -> tuple[Path | None, dict]:
    """Resolve active Hugging Face snapshot read-only via cache refs when present."""
    refs_dir = cache_dir / "refs"
    meta = {"active_ref": None, "resolved_revision": None, "snapshot_resolution": None}

    if (refs_dir / "main").is_file():
        rev = (refs_dir / "main").read_text(encoding="utf-8").strip()
        meta["active_ref"] = "main"
        meta["resolved_revision"] = rev or None
        meta["snapshot_resolution"] = "refs/main"
        if not rev:
            return None, {**meta, "error": f"Empty refs/main file in {refs_dir}"}
        target = snapshots_dir / rev
        if not target.is_dir():
            return None, {**meta, "error": f"refs/main points to missing snapshot directory: {target}"}
        return target, meta

    if refs_dir.is_dir():
        ref_files = sorted(r for r in refs_dir.iterdir() if r.is_file())
        nonempty = [(r.name, r.read_text(encoding="utf-8").strip()) for r in ref_files]
        nonempty = [(name, rev) for name, rev in nonempty if rev]
        unique_revs = {rev for _, rev in nonempty}
        if len(unique_revs) == 1 and nonempty:
            ref_name, rev = nonempty[0]
            meta["active_ref"] = ref_name
            meta["resolved_revision"] = rev
            meta["snapshot_resolution"] = f"refs/{ref_name}"
            target = snapshots_dir / rev
            if not target.is_dir():
                return None, {**meta, "error": f"refs/{ref_name} points to missing snapshot directory: {target}"}
            return target, meta
        if len(unique_revs) > 1:
            return None, {
                **meta,
                "error": f"Multiple distinct refs exist without refs/main: {[n for n, _ in nonempty]}",
            }

    snap_dirs = sorted(d for d in snapshots_dir.iterdir() if d.is_dir())
    if not snap_dirs:
        return None, {**meta, "error": f"No snapshot subdirectories under {snapshots_dir}"}
    if len(snap_dirs) == 1:
        snap = snap_dirs[0]
        meta["resolved_revision"] = snap.name
        meta["snapshot_resolution"] = "single_snapshot_without_ref"
        return snap, meta
    return None, {
        **meta,
        "error": f"Multiple snapshot directories ({len(snap_dirs)}) exist without cache ref resolution.",
    }

def check_hf_model_cache(repo_id: str, tokenizer_family: str = "qwen2") -> dict:
    """Inspect Hugging Face model cache directory read-only under D: cache."""
    cache_dir = HF_HUB_DIR / f"models--{repo_id.replace('/', '--')}"
    status = {
        "repo_id": repo_id,
        "cache_dir": str(cache_dir),
        "cached": False,
        "active_ref": None,
        "resolved_revision": None,
        "snapshot_resolution": None,
        "snapshot_dir": None,
        "has_config": False,
        "has_generation_config": False,
        "tokenizer_files": {},
        "tokenizer_valid": False,
        "weight_files": [],
        "incomplete_files": [],
        "reason": None,
    }
    if not cache_dir.is_dir():
        status["reason"] = f"Missing model cache directory: {cache_dir}"
        return status

    incomplete = [str(p.name) for p in cache_dir.rglob("*.incomplete")]
    status["incomplete_files"] = incomplete
    if incomplete:
        status["reason"] = f"Incomplete download blob(s) present: {incomplete}"
        return status

    snapshots_dir = cache_dir / "snapshots"
    if not snapshots_dir.is_dir():
        status["reason"] = f"Missing snapshots directory in {cache_dir}"
        return status

    snap, res_meta = resolve_active_snapshot(cache_dir, snapshots_dir)
    status["active_ref"] = res_meta.get("active_ref")
    status["resolved_revision"] = res_meta.get("resolved_revision")
    status["snapshot_resolution"] = res_meta.get("snapshot_resolution")
    if snap is None:
        status["reason"] = res_meta.get("error", f"Failed to resolve snapshot in {snapshots_dir}")
        return status

    status["snapshot_dir"] = str(snap)
    has_config = (snap / "config.json").is_file()
    has_gen_cfg = (snap / "generation_config.json").is_file()
    tok_checks = {
        "tokenizer.json": (snap / "tokenizer.json").is_file() and (snap / "tokenizer.json").stat().st_size > 0,
        "tokenizer_config.json": (
            (snap / "tokenizer_config.json").is_file() and (snap / "tokenizer_config.json").stat().st_size > 0
        ),
        "vocab.json": (snap / "vocab.json").is_file() and (snap / "vocab.json").stat().st_size > 0,
        "merges.txt": (snap / "merges.txt").is_file() and (snap / "merges.txt").stat().st_size > 0,
    }
    has_bpe_pair = tok_checks["vocab.json"] and tok_checks["merges.txt"]
    if tokenizer_family == "qwen2":
        tok_valid = tok_checks["tokenizer_config.json"] and (has_bpe_pair or tok_checks["tokenizer.json"])
    else:
        tok_valid = has_bpe_pair or tok_checks["tokenizer.json"]

    weights = [
        p.name
        for p in sorted(snap.iterdir())
        if (p.is_file() or p.is_symlink())
        and p.name.endswith((".safetensors", ".bin"))
        and p.stat().st_size > 0
    ]

    status["has_config"] = has_config
    status["has_generation_config"] = has_gen_cfg
    status["tokenizer_files"] = tok_checks
    status["tokenizer_valid"] = tok_valid
    status["weight_files"] = weights

    if not has_config or not tok_valid or not weights:
        status["reason"] = (
            f"Snapshot missing required artifacts in {snap}: "
            f"config={has_config}, tokenizer={tok_valid} ({tok_checks}), weights={bool(weights)}"
        )
        return status

    status["cached"] = True
    return status

def build_chat_messages(src_text: str) -> list[dict[str, str]]:
    """Construct strict system+user chat messages for a single chunk."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": USER_PROMPT_TEMPLATE.format(source_text=src_text)},
    ]

def analyze_text_quality(text: str) -> dict:
    """Measure repetition and short/incomplete heuristics separately from factual accuracy."""
    tokens = re.findall(r"[a-z0-9']+|[0-9]+|[^\w\s]", text.lower())
    word_tokens = re.findall(r"[a-z0-9']+|[0-9]+|\S+", text.lower())
    words = text.split()

    max_3gram = 0
    if len(word_tokens) >= 3:
        c3: dict[tuple[str, ...], int] = {}
        for i in range(len(word_tokens) - 2):
            ng = tuple(word_tokens[i : i + 3])
            c3[ng] = c3.get(ng, 0) + 1
        max_3gram = max(c3.values(), default=0)

    max_2gram = 0
    if len(word_tokens) >= 2:
        c2: dict[tuple[str, ...], int] = {}
        for i in range(len(word_tokens) - 1):
            ng = tuple(word_tokens[i : i + 2])
            c2[ng] = c2.get(ng, 0) + 1
        max_2gram = max(c2.values(), default=0)

    sentences = [s.strip().lower() for s in re.split(r"[.!?]+", text) if len(s.strip().split()) >= 3]
    repeated_sentences = len(sentences) - len(set(sentences))
    stripped = text.strip()
    missing_terminal_punct = bool(stripped) and stripped[-1] not in ".!?:"
    has_repetition_signal = (max_3gram >= 2) or (max_2gram >= 4) or (repeated_sentences >= 1)

    return {
        "word_count": len(words),
        "token_count_heuristic": len(tokens),
        "max_3gram_occurrences": max_3gram,
        "max_2gram_occurrences": max_2gram,
        "repeated_sentences": repeated_sentences,
        "has_repetition_signal": has_repetition_signal,
        "is_short_collapse_le15w": len(words) <= 15,
        "missing_terminal_punct": missing_terminal_punct,
    }

def compute_causal_generated_token_stats(
    full_output_ids,
    prompt_token_len: int,
    tokenizer,
    max_new_tokens: int,
    model,
) -> tuple[list[int], dict]:
    """Slice CausalLM generated tokens after prompt and report EOS/cap telemetry."""
    seq = list(full_output_ids[0].tolist())
    if len(seq) < prompt_token_len:
        raise ValueError(f"Output length {len(seq)} shorter than prompt length {prompt_token_len}")
    if seq[:prompt_token_len] == []:
        raise ValueError("Prompt length cannot be zero for CausalLM generation.")

    gen_seq = seq[prompt_token_len:]

    eos_cfg = getattr(model.config, "eos_token_id", None)
    eos_ids = set(eos_cfg) if isinstance(eos_cfg, list) else ({eos_cfg} if eos_cfg is not None else set())
    tok_eos = getattr(tokenizer, "eos_token_id", None)
    if isinstance(tok_eos, list):
        eos_ids.update(tok_eos)
    elif tok_eos is not None:
        eos_ids.add(tok_eos)
    gen_cfg = getattr(model, "generation_config", None)
    if gen_cfg is not None:
        gc_eos = getattr(gen_cfg, "eos_token_id", None)
        if isinstance(gc_eos, list):
            eos_ids.update(gc_eos)
        elif gc_eos is not None:
            eos_ids.add(gc_eos)

    pad_id = getattr(tokenizer, "pad_token_id", None)
    if pad_id is None:
        pad_id = getattr(model.config, "pad_token_id", None)

    trimmed = list(gen_seq)
    if pad_id is not None and pad_id not in eos_ids:
        while trimmed and trimmed[-1] == pad_id:
            trimmed.pop()

    generated_new_tokens = len(trimmed)
    ended_with_eos = bool(trimmed) and (trimmed[-1] in eos_ids)
    reached_max_new_tokens = generated_new_tokens >= max_new_tokens
    likely_forced_cutoff = bool(reached_max_new_tokens and not ended_with_eos)
    natural_eos_at_limit = bool(reached_max_new_tokens and ended_with_eos)

    if likely_forced_cutoff:
        termination_status = "likely_forced_cutoff"
    elif natural_eos_at_limit:
        termination_status = "natural_eos_at_limit"
    elif ended_with_eos:
        termination_status = "natural_eos"
    else:
        termination_status = "stopped_without_eos_below_limit"

    return trimmed, {
        "prompt_tokens": prompt_token_len,
        "full_sequence_tokens": len(seq),
        "generated_new_tokens": generated_new_tokens,
        "ended_with_eos": ended_with_eos,
        "reached_max_new_tokens": reached_max_new_tokens,
        "hit_max_new_tokens": reached_max_new_tokens,
        "likely_forced_cutoff": likely_forced_cutoff,
        "natural_eos_at_limit": natural_eos_at_limit,
        "termination_status": termination_status,
    }

def validate_stage_output(
    json_path: Path,
    expected_source_chunks: list[str],
    expected_indices: list[int] | None = None,
):
    """Strictly verify Condition 4 JSON output schema, ordering, and source parity."""
    if not json_path.is_file():
        raise FileNotFoundError(f"Expected output file missing: {json_path}")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("meta"), dict):
        raise ValueError(f"{json_path.name}: top-level object must contain dict 'meta'")
    if not isinstance(data.get("notes"), str) or not data["notes"].strip():
        raise ValueError(f"{json_path.name}: top-level 'notes' must be a non-empty string")

    target_indices = expected_indices if expected_indices is not None else list(range(EXPECTED_CHUNKS))
    chunks = data.get("chunks")
    if not isinstance(chunks, list) or len(chunks) != len(target_indices):
        actual = len(chunks) if isinstance(chunks, list) else type(chunks).__name__
        raise ValueError(f"{json_path.name}: expected {len(target_indices)} chunks, found {actual}")

    for pos, (exp_idx, ch) in enumerate(zip(target_indices, chunks)):
        if not isinstance(ch, dict):
            raise ValueError(f"{json_path.name}: position {pos} must be a dict")
        missing = [f for f in ("index", "source_text", "notes") if f not in ch]
        if missing:
            raise ValueError(f"{json_path.name}: chunk position {pos} missing field(s): {missing}")
        if ch["index"] != exp_idx:
            raise ValueError(f"{json_path.name}: index mismatch at pos {pos}: expected {exp_idx}, got {ch['index']}")
        if not isinstance(ch["source_text"], str) or ch["source_text"] != expected_source_chunks[exp_idx]:
            raise ValueError(f"{json_path.name}: chunk {exp_idx} source_text diverged from Condition 1")
        if not isinstance(ch["notes"], str) or not ch["notes"].strip():
            raise ValueError(f"{json_path.name}: chunk {exp_idx} has empty summary notes")

def summarize_chunks_with_loaded_qwen(
    indexed_chunks: list[tuple[int, str]],
    tokenizer,
    model,
    max_input_tokens: int = SUM_MAX_INPUT_TOKENS,
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
    repetition_penalty: float = DEFAULT_REPETITION_PENALTY,
) -> tuple[list[dict], list[dict]]:
    """Run deterministic greedy Qwen2.5-1.5B-Instruct summarisation with no silent truncation."""
    import torch

    if repetition_penalty <= 0:
        raise ValueError(f"repetition_penalty must be positive, got {repetition_penalty}")

    gen_cfg = getattr(model, "generation_config", None)
    eos_ids = getattr(model.config, "eos_token_id", None)
    pad_id = getattr(tokenizer, "pad_token_id", None) or getattr(model.config, "pad_token_id", None)
    if gen_cfg is not None:
        if getattr(gen_cfg, "eos_token_id", None) is not None:
            eos_ids = gen_cfg.eos_token_id
        for attr in ("temperature", "top_p", "top_k", "min_new_tokens", "min_length", "max_length"):
            if hasattr(gen_cfg, attr):
                setattr(gen_cfg, attr, None)
        gen_cfg.do_sample = False

    out_chunks = []
    chunk_audit = []

    for idx, src_text in indexed_chunks:
        raw_src_ids = tokenizer(src_text, truncation=False, add_special_tokens=False)["input_ids"]
        messages = build_chat_messages(src_text)
        rendered_prompt = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )
        encoded = tokenizer(
            rendered_prompt,
            return_tensors="pt",
            truncation=False,
            add_special_tokens=False,
        )
        input_ids = encoded["input_ids"]
        prompt_len = len(input_ids[0].tolist()) if hasattr(input_ids[0], "tolist") else len(input_ids[0])
        if prompt_len > max_input_tokens:
            raise ValueError(
                f"Chunk {idx} prompt length ({prompt_len} tokens) exceeds max_input_tokens ({max_input_tokens}); "
                "silent input truncation is disabled."
            )

        gen_kwargs = {
            **encoded,
            "do_sample": False,
            "max_new_tokens": int(max_new_tokens),
            "repetition_penalty": float(repetition_penalty),
        }
        if eos_ids is not None:
            gen_kwargs["eos_token_id"] = eos_ids
        if pad_id is not None:
            gen_kwargs["pad_token_id"] = pad_id

        c0 = time.perf_counter()
        with torch.inference_mode():
            output_ids = model.generate(**gen_kwargs)
        chunk_sec = round(time.perf_counter() - c0, 3)

        gen_slice, tok_stats = compute_causal_generated_token_stats(
            output_ids,
            prompt_token_len=prompt_len,
            tokenizer=tokenizer,
            max_new_tokens=int(max_new_tokens),
            model=model,
        )
        notes = tokenizer.decode(gen_slice, skip_special_tokens=True).strip()
        qual = analyze_text_quality(notes)

        out_chunks.append({"index": idx, "source_text": src_text, "notes": notes})
        chunk_audit.append(
            {
                "index": idx,
                "source_words": len(src_text.split()),
                "raw_source_tokens": len(raw_src_ids),
                "input_tokens": prompt_len,
                "input_truncated": False,
                "silent_truncation_blocked": True,
                "notes_words": qual["word_count"],
                "compression_ratio": round(qual["word_count"] / max(1, len(src_text.split())), 4),
                "generated_new_tokens": tok_stats["generated_new_tokens"],
                "full_sequence_tokens": tok_stats["full_sequence_tokens"],
                "ended_with_eos": tok_stats["ended_with_eos"],
                "reached_max_new_tokens": tok_stats["reached_max_new_tokens"],
                "hit_max_new_tokens": tok_stats["hit_max_new_tokens"],
                "likely_forced_cutoff": tok_stats["likely_forced_cutoff"],
                "natural_eos_at_limit": tok_stats["natural_eos_at_limit"],
                "termination_status": tok_stats["termination_status"],
                "runtime_sec": chunk_sec,
                **qual,
            }
        )

    return out_chunks, chunk_audit

def resolve_torch_dtype(dtype_name: str):
    """Map validated CLI dtype name to PyTorch dtype object."""
    import torch

    mapping = {"bfloat16": torch.bfloat16, "float32": torch.float32}
    if dtype_name not in mapping:
        raise ValueError(f"Unsupported CPU dtype: {dtype_name}")
    return mapping[dtype_name]

def run_summarise_stage(
    stage_log_path: Path,
    out_path: Path,
    chunk_indices: list[int],
    dtype_name: str,
    max_new_tokens: int,
    repetition_penalty: float,
):
    """Subprocess entrypoint: load ONLY Qwen2.5-1.5B-Instruct on CPU and run selected chunks."""
    from transformers import AutoModelForCausalLM, AutoTokenizer

    captured_warnings: list[str] = []
    warnings.showwarning = lambda msg, cat, *a, **kw: captured_warnings.append(f"{cat.__name__}: {msg}")

    cfg = load_baseline_config()
    chunk_size = int(cfg["summarisation"]["chunk_words"])
    chunks, inputs_sha256 = verify_and_reconstruct_inputs(chunk_size)
    indexed_chunks = [(i, chunks[i]) for i in chunk_indices]

    mem_start = get_process_memory_mb()
    t_load0 = time.perf_counter()
    torch_dtype = resolve_torch_dtype(dtype_name)
    tokenizer = AutoTokenizer.from_pretrained(SUM_MODEL_ID, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(
        SUM_MODEL_ID,
        local_files_only=True,
        dtype=torch_dtype,
    )
    model.to("cpu")
    model.eval()
    load_sec = round(time.perf_counter() - t_load0, 3)
    mem_after_load = get_process_memory_mb()

    t_run0 = time.perf_counter()
    start_wall = datetime.now().isoformat()
    out_chunks, chunk_audit = summarize_chunks_with_loaded_qwen(
        indexed_chunks,
        tokenizer=tokenizer,
        model=model,
        max_input_tokens=SUM_MAX_INPUT_TOKENS,
        max_new_tokens=max_new_tokens,
        repetition_penalty=repetition_penalty,
    )
    runtime_sec = round(time.perf_counter() - t_run0, 2)
    end_wall = datetime.now().isoformat()
    mem_end = get_process_memory_mb()

    prompt_hash = hashlib.sha256(f"{SYSTEM_PROMPT}\n---\n{USER_PROMPT_TEMPLATE}".encode("utf-8")).hexdigest()[:10]
    summary_payload = {
        "meta": {
            "stage": "summarise",
            "model": SUM_MODEL_ID,
            "device": "cpu",
            "dtype": dtype_name,
            "prompt_mode": "qwen_chat_template_system_user",
            "prompt_hash": prompt_hash,
            "max_input_tokens": SUM_MAX_INPUT_TOKENS,
            "silent_truncation_allowed": False,
            "max_new_tokens": max_new_tokens,
            "min_new_tokens": None,
            "chunk_words": chunk_size,
            "chunk_indices": chunk_indices,
            "decoding": {
                "do_sample": False,
                "min_new_tokens": None,
                "max_new_tokens": max_new_tokens,
                "repetition_penalty": repetition_penalty,
            },
            "inputs_sha256": inputs_sha256,
            "condition": COND4_NAME,
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
        "chunks": out_chunks,
        "notes": "\n\n".join(item["notes"] for item in out_chunks),
    }
    atomic_write_json(out_path, summary_payload)

    stage_record = {
        "stage": "summarise",
        "model": SUM_MODEL_ID,
        "device": "cpu",
        "dtype": dtype_name,
        "chunk_indices": chunk_indices,
        "start_time": start_wall,
        "end_time": end_wall,
        "model_load_sec": load_sec,
        "runtime_sec": runtime_sec,
        "output_path": str(out_path),
        "output_size_bytes": out_path.stat().st_size,
        "inputs_sha256": inputs_sha256,
        "chunk_count": len(out_chunks),
        "summary_word_count": sum(x["notes_words"] for x in chunk_audit),
        "any_input_truncated": any(x["input_truncated"] for x in chunk_audit),
        "max_input_tokens_seen": max(x["input_tokens"] for x in chunk_audit),
        "hit_max_new_tokens_count": sum(1 for x in chunk_audit if x["hit_max_new_tokens"]),
        "hit_max_new_tokens_chunks": [x["index"] for x in chunk_audit if x["hit_max_new_tokens"]],
        "likely_forced_cutoff_count": sum(1 for x in chunk_audit if x["likely_forced_cutoff"]),
        "likely_forced_cutoff_chunks": [x["index"] for x in chunk_audit if x["likely_forced_cutoff"]],
        "natural_eos_count": sum(1 for x in chunk_audit if x["ended_with_eos"]),
        "repetition_flagged_count": sum(1 for x in chunk_audit if x["has_repetition_signal"]),
        "repetition_flagged_chunks": [x["index"] for x in chunk_audit if x["has_repetition_signal"]],
        "short_collapse_count": sum(1 for x in chunk_audit if x["is_short_collapse_le15w"]),
        "short_collapse_chunks": [x["index"] for x in chunk_audit if x["is_short_collapse_le15w"]],
        "incomplete_ending_count": sum(1 for x in chunk_audit if x["missing_terminal_punct"]),
        "empty_note_chunks": sum(1 for x in chunk_audit if x["notes_words"] == 0),
        "memory_mb": {
            "before_load_rss_mb": mem_start["rss_mb"],
            "after_load_rss_mb": mem_after_load["rss_mb"],
            "peak_rss_mb": mem_end["peak_rss_mb"],
            "peak_commit_mb": mem_end["peak_commit_mb"],
        },
        "warnings": captured_warnings,
        "chunk_audit": chunk_audit,
    }
    atomic_write_json(stage_log_path, stage_record)

def run_preflight(cfg: dict, dtype_name: str, max_new_tokens: int, repetition_penalty: float) -> dict:
    """Run strictly read-only verification of inputs, isolation, RAM, disk, and cache."""
    chunk_size = int(cfg["summarisation"]["chunk_words"])
    chunks, inputs_sha256 = verify_and_reconstruct_inputs(chunk_size)

    qwen_cache = check_hf_model_cache(SUM_MODEL_ID, tokenizer_family="qwen2")
    cond1_preserved = all((COND1_DIR / fn).is_file() for fn in ("asr.json", "summary_en.json", "translation_ur.json"))
    cond2_preserved = all((COND2_DIR / fn).is_file() for fn in ("summary_en.json", "translation_ur.json"))
    cond3_preserved = (COND3_DIR / "summary_en.json").is_file()

    return {
        "timestamp": datetime.now().isoformat(),
        "baseline_config": str(BASELINE_CONFIG_PATH),
        "hf_home": str(HF_CACHE_ROOT),
        "hf_hub_cache": str(HF_HUB_DIR),
        "chunk_count_verified": len(chunks),
        "chunk_words": chunk_size,
        "inputs_sha256": inputs_sha256,
        "expected_inputs_sha256": EXPECTED_INPUTS_SHA256,
        "inputs_sha256_matches": inputs_sha256 == EXPECTED_INPUTS_SHA256,
        "cond1_preserved": cond1_preserved,
        "cond2_preserved": cond2_preserved,
        "cond3_preserved": cond3_preserved,
        "cond4_output_dir": str(COND4_DIR),
        "cond4_log_path": str(LOG_PATH),
        "prompt_mode": "qwen_chat_template_system_user",
        "max_input_tokens": SUM_MAX_INPUT_TOKENS,
        "silent_truncation_allowed": False,
        "decoding": {
            "dtype": dtype_name,
            "do_sample": False,
            "min_new_tokens": None,
            "max_new_tokens": max_new_tokens,
            "repetition_penalty": repetition_penalty,
            "repetition_penalty_rationale": (
                "Default 1.0 uses unmodified neutral greedy decoding so repetition behavior "
                "is measured before introducing penalty hyperparameters."
            ),
        },
        "translation_enabled": False,
        "host_memory_gib": get_system_memory_gib(),
        "disk_free_gib": {
            "C": round(shutil.disk_usage("C:\\").free / (1024**3), 3),
            "D": round(shutil.disk_usage("D:\\").free / (1024**3), 3),
        },
        "qwen_estimated_download_gb": round(QWEN_ESTIMATED_DOWNLOAD_BYTES / 1e9, 3),
        "summariser_cache": qwen_cache,
        "ready_for_summarisation": bool(qwen_cache["cached"] and cond1_preserved and cond2_preserved and cond3_preserved),
    }

def invoke_isolated_subprocess(
    stage_log_path: Path,
    out_path: Path,
    chunk_indices: list[int],
    dtype_name: str,
    max_new_tokens: int,
    repetition_penalty: float,
) -> dict:
    """Execute summarisation inside a fresh Python process for exact RAM isolation."""
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--stage",
        "summarise",
        "--stage-log",
        str(stage_log_path),
        "--stage-out",
        str(out_path),
        "--dtype",
        dtype_name,
        "--max-new-tokens",
        str(max_new_tokens),
        "--repetition-penalty",
        str(repetition_penalty),
        "--chunk-indices",
        *[str(i) for i in chunk_indices],
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Subprocess failed (exit {proc.returncode}).\n"
            f"STDOUT:\n{proc.stdout[-2000:]}\nSTDERR:\n{proc.stderr[-2000:]}"
        )
    if not stage_log_path.is_file():
        raise FileNotFoundError(f"Child exited 0 without writing {stage_log_path}")
    return json.loads(stage_log_path.read_text(encoding="utf-8"))

def run_orchestrator(
    preflight_only: bool,
    chunk_indices: list[int] | None,
    dtype_name: str,
    max_new_tokens: int,
    repetition_penalty: float,
) -> int:
    """Coordinate read-only preflight, isolated subprocess execution, validation, and logging."""
    cfg = load_baseline_config()
    preflight = run_preflight(cfg, dtype_name, max_new_tokens, repetition_penalty)

    if preflight_only:
        print(json.dumps(preflight, indent=2))
        return 0 if preflight["ready_for_summarisation"] else 2

    target_indices = list(range(EXPECTED_CHUNKS)) if chunk_indices is None else chunk_indices
    for idx in target_indices:
        if idx < 0 or idx >= EXPECTED_CHUNKS:
            raise ValueError(f"Invalid chunk index {idx}; must be in 0..{EXPECTED_CHUNKS - 1}")

    is_full_run = target_indices == list(range(EXPECTED_CHUNKS))
    if is_full_run:
        out_path = COND4_DIR / "summary_en.json"
        log_path = LOG_PATH
        exp_id = "stage_a_6.0002_l04_cond4_qwen25_1_5b_instruct"
    else:
        tag = f"chunk{target_indices[0]:02d}" if len(target_indices) == 1 else f"subset_{len(target_indices)}"
        out_path = COND4_DIR / f"{tag}_smoke.json"
        log_path = CAL_ROOT / "results" / f"cond4_qwen25_1_5b_instruct_{tag}_log.json"
        exp_id = f"stage_a_6.0002_l04_cond4_qwen25_{tag}"

    log_payload = {
        "experiment_id": exp_id,
        "lecture_id": LECTURE_ID,
        "condition": COND4_NAME,
        "is_full_35_chunk_run": is_full_run,
        "chunk_indices": target_indices,
        "status": "RUNNING",
        "preflight": preflight,
        "stages": {},
        "error": None,
    }

    if not preflight["ready_for_summarisation"]:
        msg = (
            "Preflight halted: Qwen/Qwen2.5-1.5B-Instruct is not cached in D:\\LexiTrace\\LexiTraceCache. "
            f"Details: {preflight['summariser_cache']['reason']}"
        )
        log_payload["status"] = "ABORTED_PREFLIGHT"
        log_payload["error"] = msg
        atomic_write_json(log_path, log_payload)
        print(msg, file=sys.stderr)
        return 2

    atomic_write_json(log_path, log_payload)
    tmp_stage_log = COND4_DIR / f"_stage_summarise_{out_path.stem}.tmp.json"

    try:
        expected_chunks, _ = verify_and_reconstruct_inputs(int(cfg["summarisation"]["chunk_words"]))
        sum_rec = invoke_isolated_subprocess(
            tmp_stage_log,
            out_path=out_path,
            chunk_indices=target_indices,
            dtype_name=dtype_name,
            max_new_tokens=max_new_tokens,
            repetition_penalty=repetition_penalty,
        )
        validate_stage_output(out_path, expected_source_chunks=expected_chunks, expected_indices=target_indices)
        log_payload["stages"]["summarise"] = sum_rec
        log_payload["parent_memory_mb"] = get_process_memory_mb()
        log_payload["status"] = "COMPLETED_SUMMARISE_ONLY" if is_full_run else "COMPLETED_SUBSET_SMOKE"
        atomic_write_json(log_path, log_payload)
        if tmp_stage_log.exists():
            tmp_stage_log.unlink()
        return 0
    except Exception as exc:
        log_payload["status"] = "FAILED"
        log_payload["error"] = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
        atomic_write_json(log_path, log_payload)
        print(log_payload["error"], file=sys.stderr)
        return 1

def parse_args():
    """Parse CLI options."""
    p = argparse.ArgumentParser(description="Isolated Condition 4 Stage A runner for Qwen/Qwen2.5-1.5B-Instruct.")
    p.add_argument("--preflight-only", action="store_true", help="Run read-only preflight checks and exit.")
    p.add_argument(
        "--chunk-indices",
        nargs="+",
        type=int,
        default=None,
        help="Optional subset of chunk indices (e.g., --chunk-indices 0 for single-chunk smoke test).",
    )
    p.add_argument("--dtype", choices=["bfloat16", "float32"], default=DEFAULT_DTYPE)
    p.add_argument("--max-new-tokens", type=int, default=DEFAULT_MAX_NEW_TOKENS)
    p.add_argument(
        "--repetition-penalty",
        type=float,
        default=DEFAULT_REPETITION_PENALTY,
        help="Greedy decoding repetition penalty (default 1.0 = unmodified neutral greedy decoding).",
    )
    p.add_argument("--stage", choices=["summarise"], help="Internal isolated subprocess mode.")
    p.add_argument("--stage-log", type=Path, help="Stage telemetry JSON output path.")
    p.add_argument("--stage-out", type=Path, help="Stage summary JSON output path.")
    return p.parse_args()

def main():
    args = parse_args()
    if args.stage == "summarise":
        if not args.stage_log or not args.stage_out:
            raise ValueError("--stage-log and --stage-out are required with --stage summarise")
        indices = list(range(EXPECTED_CHUNKS)) if args.chunk_indices is None else args.chunk_indices
        run_summarise_stage(
            stage_log_path=args.stage_log,
            out_path=args.stage_out,
            chunk_indices=indices,
            dtype_name=args.dtype,
            max_new_tokens=args.max_new_tokens,
            repetition_penalty=args.repetition_penalty,
        )
        return 0
    return run_orchestrator(
        preflight_only=args.preflight_only,
        chunk_indices=args.chunk_indices,
        dtype_name=args.dtype,
        max_new_tokens=args.max_new_tokens,
        repetition_penalty=args.repetition_penalty,
    )

if __name__ == "__main__":
    sys.exit(main())
