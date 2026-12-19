"""Isolated Condition 3 screening runner for facebook/bart-large-cnn on MIT 6.0002 L04.

Preserves Phase1_Baseline/, Phase2_Pilot/, Condition 1 (asr_natural), and
Condition 2 (cond2_flan_t5_large_b2_nr3) completely untouched; enforces strict
offline caching under D:\\LexiTrace\\LexiTraceCache; verifies the exact 35-chunk
SHA-256 input contract; feeds raw source_text (no FLAN instruction wrapper)
within BART's 1,024-token ceiling using explicit deterministic decoding; and
supports sequential isolated NLLB-200 Urdu translation in a child subprocess.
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
COND3_NAME = "cond3_bart_large_cnn"
COND3_DIR = CAL_ROOT / "results" / LECTURE_ID / COND3_NAME
LOG_PATH = CAL_ROOT / "results" / "cond3_bart_large_cnn_log.json"

EXPECTED_CHUNKS = 35
EXPECTED_INPUTS_SHA256 = "7e625b32fe34e67b5b5cd93682510d1c91f39a2537bd5cb6adfd924a44198044"

SUM_MODEL_ID = "facebook/bart-large-cnn"
SUM_MAX_INPUT_TOKENS = 1024
SUM_DECODING = {
    "do_sample": False,
    "num_beams": 4,
    "min_new_tokens": 24,
    "max_new_tokens": 256,
    "no_repeat_ngram_size": 3,
    "length_penalty": 1.0,
    "early_stopping": True,
}
BART_ESTIMATED_DOWNLOAD_BYTES = 1_630_000_000 + 3_000_000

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
    ok = get_mem(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    if not ok:
        raise ctypes.WinError()
    mib = 1024.0 * 1024.0
    return {
        "rss_mb": round(counters.WorkingSetSize / mib, 2),
        "peak_rss_mb": round(counters.PeakWorkingSetSize / mib, 2),
        "peak_commit_mb": round(counters.PeakPagefileUsage / mib, 2),
    }

def atomic_write_json(path: Path, payload: dict):
    """Write JSON atomically via sibling temp file inside Condition 3 paths only."""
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
    """Reconstruct ASR chunks and enforce exact equality with Condition 1 & SHA-256."""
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
        raise ValueError(
            f"Input SHA-256 mismatch: computed={digest}, expected={expected_sha256}"
        )
    return reconstructed, digest

def resolve_active_snapshot(cache_dir: Path, snapshots_dir: Path) -> tuple[Path | None, dict]:
    """Resolve active Hugging Face snapshot read-only via cache refs when present."""
    refs_dir = cache_dir / "refs"
    meta = {
        "active_ref": None,
        "resolved_revision": None,
        "snapshot_resolution": None,
    }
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

def check_hf_model_cache(repo_id: str, tokenizer_family: str = "auto") -> dict:
    """Inspect Hugging Face model directory in D: cache read-only."""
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
        "vocab.json": (snap / "vocab.json").is_file() and (snap / "vocab.json").stat().st_size > 0,
        "merges.txt": (snap / "merges.txt").is_file() and (snap / "merges.txt").stat().st_size > 0,
        "spiece.model": (snap / "spiece.model").is_file() and (snap / "spiece.model").stat().st_size > 0,
        "sentencepiece.bpe.model": (
            (snap / "sentencepiece.bpe.model").is_file() and (snap / "sentencepiece.bpe.model").stat().st_size > 0
        ),
    }
    has_bpe_pair = tok_checks["vocab.json"] and tok_checks["merges.txt"]
    if tokenizer_family == "bart":
        tok_valid = has_bpe_pair or tok_checks["tokenizer.json"]
    else:
        tok_valid = (
            tok_checks["tokenizer.json"]
            or tok_checks["spiece.model"]
            or tok_checks["sentencepiece.bpe.model"]
            or has_bpe_pair
        )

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

def analyze_text_quality(text: str) -> dict:
    """Measure repetition and collapse heuristics separately from factual evaluation."""
    tokens = re.findall(r"[a-z0-9']+|[0-9]+|[^\w\s]", text.lower())
    word_tokens = re.findall(r"[a-z0-9']+|[0-9]+|\S+", text.lower())
    words = text.split()

    max_3gram = 0
    if len(word_tokens) >= 3:
        counts3: dict[tuple[str, ...], int] = {}
        for i in range(len(word_tokens) - 2):
            ng = tuple(word_tokens[i : i + 3])
            counts3[ng] = counts3.get(ng, 0) + 1
        max_3gram = max(counts3.values(), default=0)

    max_2gram = 0
    if len(word_tokens) >= 2:
        counts2: dict[tuple[str, ...], int] = {}
        for i in range(len(word_tokens) - 1):
            ng = tuple(word_tokens[i : i + 2])
            counts2[ng] = counts2.get(ng, 0) + 1
        max_2gram = max(counts2.values(), default=0)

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

def compute_generated_token_stats(output_ids, tokenizer, max_new_tokens: int, model) -> dict:
    """Extract raw generated-token counts, EOS presence, and forced-cutoff status.

    Handles both T5/NLLB and BART decoder conventions (where BART uses id=2 for
    both decoder_start_token_id and eos_token_id, and pad_token_id=1).
    """
    seq = list(output_ids[0].tolist())
    decoder_start = getattr(model.config, "decoder_start_token_id", None)
    prefix_offset = 1 if (seq and decoder_start is not None and seq[0] == decoder_start) else 0

    eos_cfg = getattr(model.config, "eos_token_id", None)
    eos_ids = set(eos_cfg) if isinstance(eos_cfg, list) else ({eos_cfg} if eos_cfg is not None else set())
    if getattr(tokenizer, "eos_token_id", None) is not None:
        eos_ids.add(tokenizer.eos_token_id)

    pad_id = getattr(tokenizer, "pad_token_id", None)
    if pad_id is None:
        pad_id = getattr(model.config, "pad_token_id", None)

    seq_trimmed = list(seq)
    if pad_id is not None and pad_id not in eos_ids:
        while len(seq_trimmed) > prefix_offset and seq_trimmed[-1] == pad_id:
            seq_trimmed.pop()

    generated_new_tokens = max(0, len(seq_trimmed) - prefix_offset)
    ended_with_eos = (len(seq_trimmed) > prefix_offset) and (seq_trimmed[-1] in eos_ids)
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

    return {
        "raw_sequence_tokens": len(seq),
        "trimmed_sequence_tokens": len(seq_trimmed),
        "prefix_tokens": prefix_offset,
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
    stage: str = "summarise",
    expected_source_chunks: list[str] | None = None,
    expected_english_notes: list[str] | None = None,
):
    """Strictly verify a stage JSON output file for schema, ordering, and parity."""
    if not json_path.is_file():
        raise FileNotFoundError(f"Expected output file missing: {json_path}")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("meta"), dict):
        raise ValueError(f"{json_path.name}: top-level object must contain dict 'meta'")
    if not isinstance(data.get("notes"), str) or not data["notes"].strip():
        raise ValueError(f"{json_path.name}: top-level 'notes' must be a non-empty string")

    chunks = data.get("chunks")
    if not isinstance(chunks, list) or len(chunks) != EXPECTED_CHUNKS:
        actual = len(chunks) if isinstance(chunks, list) else type(chunks).__name__
        raise ValueError(f"{json_path.name}: expected {EXPECTED_CHUNKS} chunks, found {actual}")

    if stage == "summarise":
        required_fields = ("index", "source_text", "notes")
    elif stage == "translate_ur":
        required_fields = ("index", "english_notes", "translation")
    else:
        raise ValueError(f"Unsupported stage for validation: {stage}")

    for idx, ch in enumerate(chunks):
        if not isinstance(ch, dict):
            raise ValueError(f"{json_path.name}: chunk {idx} must be a dict")
        missing = [f for f in required_fields if f not in ch]
        if missing:
            raise ValueError(f"{json_path.name}: chunk {idx} missing required field(s): {missing}")
        if ch["index"] != idx:
            raise ValueError(f"{json_path.name}: chunk ordering/index mismatch at {idx}: got {ch['index']}")

        if stage == "summarise":
            src = ch["source_text"]
            notes = ch["notes"]
            if not isinstance(src, str) or not src.strip():
                raise ValueError(f"{json_path.name}: chunk {idx} has empty source_text")
            if expected_source_chunks is not None and src != expected_source_chunks[idx]:
                raise ValueError(f"{json_path.name}: chunk {idx} source_text diverged from Condition 1")
            if not isinstance(notes, str) or not notes.strip():
                raise ValueError(f"{json_path.name}: chunk {idx} has empty English summary notes")
        else:
            en_notes = ch["english_notes"]
            tr = ch["translation"]
            if not isinstance(en_notes, str) or not en_notes.strip():
                raise ValueError(f"{json_path.name}: chunk {idx} has empty english_notes")
            if expected_english_notes is not None and en_notes != expected_english_notes[idx]:
                raise ValueError(f"{json_path.name}: chunk {idx} english_notes mismatch against summary_en.json")
            if not isinstance(tr, str) or not tr.strip():
                raise ValueError(f"{json_path.name}: chunk {idx} has empty Urdu translation")

def summarize_chunks_with_loaded_model(
    chunks: list[str],
    tokenizer,
    model,
    decoding_cfg: dict | None = None,
    max_input_tokens: int = SUM_MAX_INPUT_TOKENS,
) -> tuple[list[dict], list[dict]]:
    """Run deterministic BART chunk summarisation over raw source_text with explicit kwargs."""
    import torch

    cfg = dict(decoding_cfg or SUM_DECODING)
    required_keys = (
        "do_sample",
        "num_beams",
        "min_new_tokens",
        "max_new_tokens",
        "no_repeat_ngram_size",
        "length_penalty",
        "early_stopping",
    )
    missing_keys = [k for k in required_keys if k not in cfg]
    if missing_keys:
        raise ValueError(f"Missing explicit generation parameter(s): {missing_keys}")
    if cfg["do_sample"] is not False:
        raise ValueError("Condition 3 requires deterministic decoding (do_sample=False).")

    gen_cfg = getattr(model, "generation_config", None)
    if gen_cfg is not None:
        if hasattr(gen_cfg, "max_length"):
            gen_cfg.max_length = None
        if hasattr(gen_cfg, "min_length"):
            gen_cfg.min_length = None

    out_chunks = []
    chunk_audit = []
    max_new_tokens = int(cfg["max_new_tokens"])

    for idx, src_text in enumerate(chunks):
        full_in_ids = tokenizer(src_text, truncation=False)["input_ids"]
        in_tokens = len(full_in_ids)
        inputs = tokenizer(
            src_text,
            return_tensors="pt",
            truncation=True,
            max_length=max_input_tokens,
        )

        c0 = time.perf_counter()
        with torch.inference_mode():
            output_ids = model.generate(
                **inputs,
                do_sample=cfg["do_sample"],
                num_beams=int(cfg["num_beams"]),
                min_new_tokens=int(cfg["min_new_tokens"]),
                max_new_tokens=max_new_tokens,
                no_repeat_ngram_size=int(cfg["no_repeat_ngram_size"]),
                length_penalty=float(cfg["length_penalty"]),
                early_stopping=bool(cfg["early_stopping"]),
            )
        chunk_sec = round(time.perf_counter() - c0, 3)

        notes = tokenizer.decode(output_ids[0], skip_special_tokens=True).strip()
        tok_stats = compute_generated_token_stats(output_ids, tokenizer, max_new_tokens, model)
        decoded_reencoded = len(tokenizer(notes, truncation=False)["input_ids"])
        qual = analyze_text_quality(notes)

        out_chunks.append({"index": idx, "source_text": src_text, "notes": notes})
        chunk_audit.append(
            {
                "index": idx,
                "source_words": len(src_text.split()),
                "notes_words": qual["word_count"],
                "compression_ratio": round(qual["word_count"] / max(1, len(src_text.split())), 4),
                "input_tokens": in_tokens,
                "input_truncated": in_tokens > max_input_tokens,
                "generated_new_tokens": tok_stats["generated_new_tokens"],
                "raw_sequence_tokens": tok_stats["raw_sequence_tokens"],
                "trimmed_sequence_tokens": tok_stats["trimmed_sequence_tokens"],
                "decoded_reencoded_tokens": decoded_reencoded,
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

def run_summarise_stage(stage_log_path: Path):
    """Subprocess entrypoint: load ONLY facebook/bart-large-cnn and summarise 35 chunks."""
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    captured_warnings: list[str] = []
    warnings.showwarning = lambda msg, cat, *a, **kw: captured_warnings.append(f"{cat.__name__}: {msg}")

    cfg = load_baseline_config()
    chunk_size = int(cfg["summarisation"]["chunk_words"])
    chunks, inputs_sha256 = verify_and_reconstruct_inputs(chunk_size)

    mem_start = get_process_memory_mb()
    t_load0 = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(SUM_MODEL_ID, local_files_only=True)
    model = AutoModelForSeq2SeqLM.from_pretrained(SUM_MODEL_ID, local_files_only=True)
    model.to("cpu")
    model.eval()
    load_sec = round(time.perf_counter() - t_load0, 3)
    mem_after_load = get_process_memory_mb()

    t_run0 = time.perf_counter()
    start_wall = datetime.now().isoformat()
    out_chunks, chunk_audit = summarize_chunks_with_loaded_model(chunks, tokenizer, model)
    runtime_sec = round(time.perf_counter() - t_run0, 2)
    end_wall = datetime.now().isoformat()
    mem_end = get_process_memory_mb()

    summary_payload = {
        "meta": {
            "stage": "summarise",
            "model": SUM_MODEL_ID,
            "device": "cpu",
            "prompt_mode": "raw_source_text_no_instruction",
            "prompt_applied": False,
            "max_input_tokens": SUM_MAX_INPUT_TOKENS,
            "max_new_tokens": SUM_DECODING["max_new_tokens"],
            "chunk_words": chunk_size,
            "decoding": dict(SUM_DECODING),
            "inputs_sha256": inputs_sha256,
            "condition": COND3_NAME,
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
        "chunks": out_chunks,
        "notes": "\n\n".join(item["notes"] for item in out_chunks),
    }
    sum_out_path = COND3_DIR / "summary_en.json"
    atomic_write_json(sum_out_path, summary_payload)

    stage_record = {
        "stage": "summarise",
        "model": SUM_MODEL_ID,
        "prompt_mode": "raw_source_text_no_instruction",
        "start_time": start_wall,
        "end_time": end_wall,
        "model_load_sec": load_sec,
        "runtime_sec": runtime_sec,
        "output_path": str(sum_out_path),
        "output_size_bytes": sum_out_path.stat().st_size,
        "inputs_sha256": inputs_sha256,
        "chunk_count": len(out_chunks),
        "summary_word_count": sum(x["notes_words"] for x in chunk_audit),
        "any_input_truncated": any(x["input_truncated"] for x in chunk_audit),
        "max_input_tokens_seen": max(x["input_tokens"] for x in chunk_audit),
        "hit_max_new_tokens_count": sum(1 for x in chunk_audit if x["hit_max_new_tokens"]),
        "hit_max_new_tokens_chunks": [x["index"] for x in chunk_audit if x["hit_max_new_tokens"]],
        "likely_forced_cutoff_count": sum(1 for x in chunk_audit if x["likely_forced_cutoff"]),
        "likely_forced_cutoff_chunks": [x["index"] for x in chunk_audit if x["likely_forced_cutoff"]],
        "natural_eos_at_limit_count": sum(1 for x in chunk_audit if x["natural_eos_at_limit"]),
        "natural_eos_at_limit_chunks": [x["index"] for x in chunk_audit if x["natural_eos_at_limit"]],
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

def run_translate_stage(stage_log_path: Path):
    """Subprocess entrypoint: load ONLY NLLB-200 600M and translate Condition 3 English notes."""
    import torch
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    captured_warnings: list[str] = []
    warnings.showwarning = lambda msg, cat, *a, **kw: captured_warnings.append(f"{cat.__name__}: {msg}")

    cfg = load_baseline_config()
    tr_cfg = cfg["translation"]
    tr_model_id = tr_cfg["model"]
    if "bart" in tr_model_id.lower() or "flan-t5" in tr_model_id.lower():
        raise RuntimeError(f"Translator stage refused unexpected summariser model: {tr_model_id}")

    sum_in_path = COND3_DIR / "summary_en.json"
    validate_stage_output(sum_in_path, stage="summarise")
    sum_data = json.loads(sum_in_path.read_text(encoding="utf-8"))
    sum_chunks = sum_data["chunks"]

    lang_cfg = cfg["target_languages"]["ur"]
    src_code = tr_cfg["source_language_code"]
    tgt_code = lang_cfg["code"]
    max_in = int(tr_cfg["max_input_tokens"])
    max_new = int(tr_cfg["max_new_tokens"])

    mem_start = get_process_memory_mb()
    t_load0 = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(tr_model_id, local_files_only=True)
    model = AutoModelForSeq2SeqLM.from_pretrained(tr_model_id, local_files_only=True)
    model.to("cpu")
    model.eval()
    load_sec = round(time.perf_counter() - t_load0, 3)
    mem_after_load = get_process_memory_mb()

    tokenizer.src_lang = src_code
    target_token_id = tokenizer.convert_tokens_to_ids(tgt_code)
    if target_token_id is None or target_token_id == tokenizer.unk_token_id:
        raise ValueError(f"Unsupported NLLB target language code: {tgt_code}")

    t_run0 = time.perf_counter()
    start_wall = datetime.now().isoformat()
    out_chunks = []
    chunk_audit = []

    for item in sum_chunks:
        idx = item["index"]
        en_notes = item["notes"]
        full_in_ids = tokenizer(en_notes, truncation=False)["input_ids"]
        in_tokens = len(full_in_ids)
        inputs = tokenizer(en_notes, return_tensors="pt", truncation=True, max_length=max_in)

        c0 = time.perf_counter()
        with torch.inference_mode():
            output_ids = model.generate(
                **inputs,
                forced_bos_token_id=target_token_id,
                max_new_tokens=max_new,
                do_sample=False,
            )
        chunk_sec = round(time.perf_counter() - c0, 3)

        tr_text = tokenizer.decode(output_ids[0], skip_special_tokens=True).strip()
        tok_stats = compute_generated_token_stats(output_ids, tokenizer, max_new, model)
        decoded_reencoded = len(tokenizer(tr_text, truncation=False)["input_ids"])
        qual = analyze_text_quality(tr_text)

        out_chunks.append({"index": idx, "english_notes": en_notes, "translation": tr_text})
        chunk_audit.append(
            {
                "index": idx,
                "english_words": len(en_notes.split()),
                "urdu_words": qual["word_count"],
                "input_tokens": in_tokens,
                "input_truncated": in_tokens > max_in,
                "generated_new_tokens": tok_stats["generated_new_tokens"],
                "raw_sequence_tokens": tok_stats["raw_sequence_tokens"],
                "trimmed_sequence_tokens": tok_stats["trimmed_sequence_tokens"],
                "decoded_reencoded_tokens": decoded_reencoded,
                "ended_with_eos": tok_stats["ended_with_eos"],
                "reached_max_new_tokens": tok_stats["reached_max_new_tokens"],
                "hit_max_new_tokens": tok_stats["hit_max_new_tokens"],
                "likely_forced_cutoff": tok_stats["likely_forced_cutoff"],
                "natural_eos_at_limit": tok_stats["natural_eos_at_limit"],
                "termination_status": tok_stats["termination_status"],
                "runtime_sec": chunk_sec,
                "has_repetition_signal": qual["has_repetition_signal"],
                "max_3gram_occurrences": qual["max_3gram_occurrences"],
                "max_2gram_occurrences": qual["max_2gram_occurrences"],
                "repeated_sentences": qual["repeated_sentences"],
            }
        )

    runtime_sec = round(time.perf_counter() - t_run0, 2)
    end_wall = datetime.now().isoformat()
    mem_end = get_process_memory_mb()

    tr_hash = hashlib.sha256(
        json.dumps(
            {
                "model": tr_model_id,
                "source_language_code": src_code,
                "target_language_code": tgt_code,
                "max_input_tokens": max_in,
                "max_new_tokens": max_new,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:12]

    tr_payload = {
        "meta": {
            "stage": "translate",
            "language": lang_cfg["name"],
            "language_code": tgt_code,
            "model": tr_model_id,
            "device": "cpu",
            "config_hash": tr_hash,
            "condition": COND3_NAME,
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
        "chunks": out_chunks,
        "notes": "\n\n".join(item["translation"] for item in out_chunks),
    }
    tr_out_path = COND3_DIR / "translation_ur.json"
    atomic_write_json(tr_out_path, tr_payload)

    stage_record = {
        "stage": "translate_ur",
        "model": tr_model_id,
        "start_time": start_wall,
        "end_time": end_wall,
        "model_load_sec": load_sec,
        "runtime_sec": runtime_sec,
        "output_path": str(tr_out_path),
        "output_size_bytes": tr_out_path.stat().st_size,
        "chunk_count": len(out_chunks),
        "urdu_word_count": sum(x["urdu_words"] for x in chunk_audit),
        "any_input_truncated": any(x["input_truncated"] for x in chunk_audit),
        "max_input_tokens_seen": max(x["input_tokens"] for x in chunk_audit),
        "hit_max_new_tokens_count": sum(1 for x in chunk_audit if x["hit_max_new_tokens"]),
        "hit_max_new_tokens_chunks": [x["index"] for x in chunk_audit if x["hit_max_new_tokens"]],
        "likely_forced_cutoff_count": sum(1 for x in chunk_audit if x["likely_forced_cutoff"]),
        "likely_forced_cutoff_chunks": [x["index"] for x in chunk_audit if x["likely_forced_cutoff"]],
        "natural_eos_at_limit_count": sum(1 for x in chunk_audit if x["natural_eos_at_limit"]),
        "natural_eos_at_limit_chunks": [x["index"] for x in chunk_audit if x["natural_eos_at_limit"]],
        "repetition_flagged_count": sum(1 for x in chunk_audit if x["has_repetition_signal"]),
        "repetition_flagged_chunks": [x["index"] for x in chunk_audit if x["has_repetition_signal"]],
        "empty_translation_chunks": sum(1 for x in chunk_audit if x["urdu_words"] == 0),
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

def run_preflight(cfg: dict) -> dict:
    """Run strictly read-only preflight verification of inputs, isolation, and D: cache."""
    chunk_size = int(cfg["summarisation"]["chunk_words"])
    chunks, inputs_sha256 = verify_and_reconstruct_inputs(chunk_size)
    nllb_repo = cfg["translation"]["model"]

    bart_cache = check_hf_model_cache(SUM_MODEL_ID, tokenizer_family="bart")
    nllb_cache = check_hf_model_cache(nllb_repo, tokenizer_family="auto")

    cond1_preserved = all((COND1_DIR / fn).is_file() for fn in ("asr.json", "summary_en.json", "translation_ur.json"))
    cond2_preserved = all((COND2_DIR / fn).is_file() for fn in ("summary_en.json", "translation_ur.json"))
    d_free_gib = round(shutil.disk_usage("D:\\").free / (1024**3), 3)
    c_free_gib = round(shutil.disk_usage("C:\\").free / (1024**3), 3)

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
        "cond3_output_dir": str(COND3_DIR),
        "cond3_log_path": str(LOG_PATH),
        "prompt_mode": "raw_source_text_no_instruction",
        "max_input_tokens": SUM_MAX_INPUT_TOKENS,
        "decoding": dict(SUM_DECODING),
        "disk_free_gib": {"C": c_free_gib, "D": d_free_gib},
        "bart_estimated_download_gb": round(BART_ESTIMATED_DOWNLOAD_BYTES / 1e9, 3),
        "summariser_cache": bart_cache,
        "translator_cache": nllb_cache,
        "ready_for_summarisation": bool(bart_cache["cached"] and cond1_preserved and cond2_preserved),
        "ready_for_full_pipeline": bool(
            bart_cache["cached"] and nllb_cache["cached"] and cond1_preserved and cond2_preserved
        ),
    }

def invoke_isolated_subprocess(stage_name: str, stage_log_path: Path) -> dict:
    """Execute a stage in a clean child Python subprocess so RAM is fully reclaimed."""
    cmd = [sys.executable, str(Path(__file__).resolve()), "--stage", stage_name, "--stage-log", str(stage_log_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Subprocess stage '{stage_name}' failed (exit {proc.returncode}).\n"
            f"STDOUT:\n{proc.stdout[-2000:]}\nSTDERR:\n{proc.stderr[-2000:]}"
        )
    if not stage_log_path.is_file():
        raise FileNotFoundError(f"Stage '{stage_name}' exited 0 without writing {stage_log_path}")
    return json.loads(stage_log_path.read_text(encoding="utf-8"))

def run_orchestrator(preflight_only: bool, with_translate: bool) -> int:
    """Coordinate preflight, isolated subprocess execution, validation, and logging."""
    cfg = load_baseline_config()
    preflight = run_preflight(cfg)

    if preflight_only:
        print(json.dumps(preflight, indent=2))
        return 0 if preflight["ready_for_summarisation"] else 2

    log_payload = {
        "experiment_id": "stage_a_6.0002_l04_cond3_bart_large_cnn",
        "lecture_id": LECTURE_ID,
        "condition": COND3_NAME,
        "reference_condition": "asr_natural",
        "status": "RUNNING",
        "with_translate": with_translate,
        "preflight": preflight,
        "config_snapshot": {
            "summarisation": {
                "model": SUM_MODEL_ID,
                "device": "cpu",
                "chunk_words": int(cfg["summarisation"]["chunk_words"]),
                "prompt_mode": "raw_source_text_no_instruction",
                "max_input_tokens": SUM_MAX_INPUT_TOKENS,
                "decoding": dict(SUM_DECODING),
            },
            "translation": cfg["translation"] if with_translate else {"enabled": False, "architecture_ready": True},
            "target_language": cfg["target_languages"]["ur"] if with_translate else None,
        },
        "stages": {},
        "error": None,
    }

    ready_gate = preflight["ready_for_full_pipeline"] if with_translate else preflight["ready_for_summarisation"]
    if not ready_gate:
        missing = [
            s["reason"]
            for s in (preflight["summariser_cache"], preflight["translator_cache"])
            if not s["cached"]
        ]
        msg = (
            "Preflight halted: required offline model(s) not cached in D:\\LexiTrace\\LexiTraceCache. "
            "Download missing model(s) separately first -> " + " | ".join(missing)
        )
        log_payload["status"] = "ABORTED_PREFLIGHT"
        log_payload["error"] = msg
        atomic_write_json(LOG_PATH, log_payload)
        print(msg, file=sys.stderr)
        return 2

    atomic_write_json(LOG_PATH, log_payload)
    sum_stage_log = COND3_DIR / "_stage_summarise_log.tmp.json"
    tr_stage_log = COND3_DIR / "_stage_translate_ur_log.tmp.json"

    try:
        expected_chunks, _ = verify_and_reconstruct_inputs(int(cfg["summarisation"]["chunk_words"]))
        sum_rec = invoke_isolated_subprocess("summarise", sum_stage_log)
        sum_path = COND3_DIR / "summary_en.json"
        validate_stage_output(sum_path, stage="summarise", expected_source_chunks=expected_chunks)
        log_payload["stages"]["summarise"] = sum_rec
        atomic_write_json(LOG_PATH, log_payload)

        if with_translate:
            expected_en = [c["notes"] for c in json.loads(sum_path.read_text(encoding="utf-8"))["chunks"]]
            tr_rec = invoke_isolated_subprocess("translate_ur", tr_stage_log)
            validate_stage_output(
                COND3_DIR / "translation_ur.json",
                stage="translate_ur",
                expected_english_notes=expected_en,
            )
            log_payload["stages"]["translate_ur"] = tr_rec
            log_payload["status"] = "COMPLETED"
        else:
            log_payload["status"] = "COMPLETED_SUMMARISE_ONLY"

        log_payload["parent_memory_mb"] = get_process_memory_mb()
        atomic_write_json(LOG_PATH, log_payload)

        for tmp_log in (sum_stage_log, tr_stage_log):
            if tmp_log.exists():
                tmp_log.unlink()
        return 0

    except Exception as exc:
        log_payload["status"] = "FAILED"
        log_payload["error"] = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
        atomic_write_json(LOG_PATH, log_payload)
        print(log_payload["error"], file=sys.stderr)
        return 1

def parse_args():
    """Parse CLI options for preflight, summarise-only, full pipeline, or child stage."""
    parser = argparse.ArgumentParser(description="Isolated Condition 3 runner for facebook/bart-large-cnn.")
    parser.add_argument("--preflight-only", action="store_true", help="Run read-only cache/input preflight and exit.")
    parser.add_argument(
        "--with-translate",
        action="store_true",
        help="Also run isolated NLLB-200 Urdu translation after BART summarisation.",
    )
    parser.add_argument("--stage", choices=["summarise", "translate_ur"], help="Internal isolated stage mode.")
    parser.add_argument("--stage-log", type=Path, help="Stage output log JSON path for child subprocess.")
    return parser.parse_args()

def main():
    """CLI entrypoint."""
    args = parse_args()
    if args.stage:
        if not args.stage_log:
            raise ValueError("--stage-log is required with --stage")
        if args.stage == "summarise":
            run_summarise_stage(args.stage_log)
        elif args.stage == "translate_ur":
            run_translate_stage(args.stage_log)
        return 0
    return run_orchestrator(preflight_only=args.preflight_only, with_translate=args.with_translate)

if __name__ == "__main__":
    sys.exit(main())
