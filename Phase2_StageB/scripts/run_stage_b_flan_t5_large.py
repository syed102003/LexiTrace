"""Stage B local CPU runner for Candidate C2 (google/flan-t5-large).

Consumes the frozen Stage B ASR outputs (asr.json and chunks_input.json) under
D:\\LexiTrace\\StageB\\<slug>\\working\\ or results\\, verifies chunk SHA-256
parity, and executes google/flan-t5-large strictly offline with exact Stage A
Condition 2 settings (CPU float32, num_beams=2, no_repeat_ngram_size=3,
max_input_tokens=512, max_new_tokens=256, Phase 1 prompts.summarise).
"""

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import time
import warnings

import psutil
import yaml

os.environ["HF_HOME"] = r"D:\LexiTrace\LexiTraceCache"
os.environ["HF_HUB_CACHE"] = r"D:\LexiTrace\LexiTraceCache\hub"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

STAGE_B_ROOT = Path(r"D:\LexiTrace\StageB")
PHASE1_CFG_PATH = Path(__file__).resolve().parents[2] / "Phase1_Baseline" / "config" / "config.yaml"
CACHE_HUB = Path(r"D:\LexiTrace\LexiTraceCache\hub")

C2_MODEL_ID = "google/flan-t5-large"
C2_CONDITION = "cond2_flan_t5_large_b2_nr3"
C2_CONFIG = {
    "model": C2_MODEL_ID,
    "device": "cpu",
    "dtype": "float32",
    "chunk_words": 180,
    "max_input_tokens": 512,
    "max_new_tokens": 256,
    "do_sample": False,
    "num_beams": 2,
    "no_repeat_ngram_size": 3,
}

LECTURE_SLUGS = {
    "B1": "B1_6.034_L05",
    "B2": "B2_18.065_L06",
    "B3": "B3_RES.6-008_L10",
    "B4": "B4_8.04_L01",
}

def chunk_words(text: str, words_per_chunk: int = 180) -> list[str]:
    """Reproduce exact Phase 1 whitespace chunking."""
    words = text.split()
    return [" ".join(words[i : i + words_per_chunk]) for i in range(0, len(words), words_per_chunk)] or [""]

def compute_chunks_sha256(chunks: list[str]) -> str:
    """Compute canonical Stage A/B chunk list SHA-256."""
    return hashlib.sha256("\n<<<CHUNK>>>\n".join(chunks).encode("utf-8")).hexdigest()

def analyze_text_quality(text: str) -> dict:
    """Compute heuristic surface telemetry (distinct from semantic concept audit)."""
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
    return {
        "word_count": len(words),
        "max_3gram_occurrences": max_3gram,
        "max_2gram_occurrences": max_2gram,
        "repeated_sentences": repeated_sentences,
        "has_repetition_signal": (max_3gram >= 2) or (max_2gram >= 4) or (repeated_sentences >= 1),
        "is_short_collapse_le15w": len(words) <= 15,
        "missing_terminal_punct": missing_terminal_punct,
    }

def resolve_cached_snapshot(model_id: str) -> dict:
    """Resolve active Hugging Face snapshot read-only via refs/main."""
    repo_dir = CACHE_HUB / f"models--{model_id.replace('/', '--')}"
    refs_main = repo_dir / "refs" / "main"
    snap_dir = None
    if refs_main.is_file():
        rev = refs_main.read_text(encoding="utf-8").strip()
        cand = repo_dir / "snapshots" / rev
        if cand.is_dir():
            snap_dir = cand
    req = ("config.json", "tokenizer_config.json")
    has_req = bool(snap_dir and all((snap_dir / r).is_file() for r in req))
    has_weights = bool(
        snap_dir
        and (
            (snap_dir / "model.safetensors").is_file()
            or (snap_dir / "pytorch_model.bin").is_file()
            or any(snap_dir.glob("model-*.safetensors"))
        )
    )
    return {
        "model_id": model_id,
        "repo_dir": str(repo_dir),
        "snapshot": str(snap_dir) if snap_dir else None,
        "cached": bool(snap_dir and has_req and has_weights),
    }

def load_verified_lecture_asr(lecture_id: str) -> dict:
    """Load asr.json and optional chunks_input.json and verify identical chunking."""
    slug = LECTURE_SLUGS[lecture_id]
    ldir = STAGE_B_ROOT / slug
    asr_candidates = [
        ldir / "results" / "asr_cuda_t4" / "asr.json",
        ldir / "results" / "asr_natural" / "asr.json",
        ldir / "working" / "asr.json",
    ]
    asr_path = next((p for p in asr_candidates if p.is_file()), None)
    if asr_path is None:
        raise FileNotFoundError(
            f"{lecture_id}: missing ASR transcript. Checked: {[str(p) for p in asr_candidates]}"
        )
    asr_data = json.loads(asr_path.read_text(encoding="utf-8"))
    chunks = chunk_words(asr_data["text"], C2_CONFIG["chunk_words"])
    sha = compute_chunks_sha256(chunks)

    chunks_input_path = asr_path.parent / "chunks_input.json"
    if chunks_input_path.is_file():
        ci = json.loads(chunks_input_path.read_text(encoding="utf-8"))
        if ci.get("inputs_sha256") != sha or ci.get("chunks") != chunks:
            raise AssertionError(f"{lecture_id}: chunks_input.json parity/hash mismatch vs {asr_path}")

    return {
        "lecture_id": lecture_id,
        "slug": slug,
        "asr_path": asr_path,
        "chunks": chunks,
        "inputs_sha256": sha,
    }

def count_seq2seq_tokens(output_ids, tokenizer, max_new_tokens: int) -> dict:
    """Extract exact generated tokens, EOS presence, and cap status for Seq2SeqLM."""
    seq = output_ids[0].tolist()
    pad_id = getattr(tokenizer, "pad_token_id", None)
    eos_id = getattr(tokenizer, "eos_token_id", None)
    trimmed = list(seq)
    if trimmed and pad_id is not None and pad_id != eos_id and trimmed[0] == pad_id:
        trimmed = trimmed[1:]
    while trimmed and pad_id is not None and pad_id != eos_id and trimmed[-1] == pad_id:
        trimmed.pop()
    ended_with_eos = bool(trimmed) and (eos_id is not None) and (trimmed[-1] == eos_id)
    gen_new = len(trimmed)
    reached_max = gen_new >= max_new_tokens
    likely_forced = bool(reached_max and not ended_with_eos)
    return {
        "generated_tokens": gen_new,
        "ended_with_eos": ended_with_eos,
        "hit_max_new_tokens": reached_max,
        "likely_forced_cutoff": likely_forced,
    }

def run_lecture(lecture_id: str, model, tokenizer, prompt_tmpl: str, prompt_hash: str) -> dict:
    """Run C2 FLAN-T5-large inference on one verified Stage B lecture."""
    inp = load_verified_lecture_asr(lecture_id)
    chunks = inp["chunks"]
    slug = inp["slug"]
    out_path = STAGE_B_ROOT / slug / "results" / C2_CONDITION / "summary_en.json"

    import torch

    proc = psutil.Process()
    peak_rss = proc.memory_info().rss
    out_chunks = []
    chunk_audit = []
    t0 = time.perf_counter()
    start_wall = datetime.now().isoformat()

    for idx, src in enumerate(chunks):
        prompt = prompt_tmpl.format(text=src)
        raw_enc = tokenizer(prompt, truncation=False)
        in_tok = len(raw_enc["input_ids"])
        if in_tok > C2_CONFIG["max_input_tokens"]:
            raise ValueError(
                f"{lecture_id} chunk {idx}: input_tokens={in_tok} > {C2_CONFIG['max_input_tokens']}; silent truncation forbidden."
            )
        enc = tokenizer(prompt, return_tensors="pt", truncation=False)
        c0 = time.perf_counter()
        with torch.inference_mode():
            out_ids = model.generate(
                **enc,
                max_new_tokens=C2_CONFIG["max_new_tokens"],
                do_sample=C2_CONFIG["do_sample"],
                num_beams=C2_CONFIG["num_beams"],
                no_repeat_ngram_size=C2_CONFIG["no_repeat_ngram_size"],
            )
        c_sec = round(time.perf_counter() - c0, 3)
        rss_now = proc.memory_info().rss
        if rss_now > peak_rss:
            peak_rss = rss_now

        tok_stats = count_seq2seq_tokens(out_ids, tokenizer, C2_CONFIG["max_new_tokens"])
        notes = tokenizer.decode(out_ids[0], skip_special_tokens=True).strip()
        if not notes:
            raise AssertionError(f"{lecture_id} chunk {idx}: empty generated notes")
        qual = analyze_text_quality(notes)

        out_chunks.append({"index": idx, "source_text": src, "notes": notes})
        chunk_audit.append(
            {
                "index": idx,
                "source_words": len(src.split()),
                "input_tokens": in_tok,
                "input_truncated": False,
                "notes_words": qual["word_count"],
                "runtime_sec": c_sec,
                **tok_stats,
                **qual,
            }
        )
        print(f"[{lecture_id}] Chunk {idx:02d}/{len(chunks)-1:02d} | in={in_tok} | out={tok_stats['generated_tokens']} | eos={tok_stats['ended_with_eos']} | {c_sec}s", flush=True)

    runtime_sec = round(time.perf_counter() - t0, 2)
    payload = {
        "meta": {
            "stage": "summarise",
            "study_stage": "stage_b",
            "lecture_id": lecture_id,
            "slug": slug,
            "model": C2_MODEL_ID,
            "condition": C2_CONDITION,
            "prompt_hash": prompt_hash,
            "asr_source_path": str(inp["asr_path"]),
            "inputs_sha256": inp["inputs_sha256"],
            "decoding": C2_CONFIG,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
        "chunks": out_chunks,
        "notes": "\n\n".join(c["notes"] for c in out_chunks),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(f"{out_path.name}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, out_path)

    return {
        "lecture_id": lecture_id,
        "slug": slug,
        "asr_source_path": str(inp["asr_path"]),
        "inputs_sha256": inp["inputs_sha256"],
        "output_path": str(out_path),
        "start_time": start_wall,
        "end_time": datetime.now().isoformat(),
        "runtime_sec": runtime_sec,
        "chunk_count": len(out_chunks),
        "summary_word_count": sum(x["notes_words"] for x in chunk_audit),
        "max_input_tokens_seen": max(x["input_tokens"] for x in chunk_audit),
        "hit_max_new_tokens_count": sum(1 for x in chunk_audit if x["hit_max_new_tokens"]),
        "likely_forced_cutoff_count": sum(1 for x in chunk_audit if x["likely_forced_cutoff"]),
        "natural_eos_count": sum(1 for x in chunk_audit if x["ended_with_eos"]),
        "repetition_flagged_count": sum(1 for x in chunk_audit if x["has_repetition_signal"]),
        "short_collapse_count": sum(1 for x in chunk_audit if x["is_short_collapse_le15w"]),
        "incomplete_ending_count": sum(1 for x in chunk_audit if x["missing_terminal_punct"]),
        "peak_rss_mb": round(peak_rss / (1024**2), 2),
        "chunk_audit": chunk_audit,
    }

def main() -> None:
    parser = argparse.ArgumentParser(description="Stage B C2 FLAN-T5-large runner")
    parser.add_argument("--lectures", nargs="+", default=["B1", "B2", "B3", "B4"], choices=list(LECTURE_SLUGS.keys()))
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()

    cache_info = resolve_cached_snapshot(C2_MODEL_ID)
    if not cache_info["cached"]:
        raise RuntimeError(f"Offline cache missing for {C2_MODEL_ID}: {cache_info}")

    phase1_cfg = yaml.safe_load(PHASE1_CFG_PATH.read_text(encoding="utf-8"))
    prompt_tmpl = phase1_cfg["prompts"]["summarise"]
    p_hash = hashlib.sha256(prompt_tmpl.encode("utf-8")).hexdigest()[:10]

    if args.preflight_only:
        avail = {}
        for lid in args.lectures:
            try:
                info = load_verified_lecture_asr(lid)
                avail[lid] = {"ready": True, "chunks": len(info["chunks"]), "inputs_sha256": info["inputs_sha256"], "asr_path": str(info["asr_path"])}
            except FileNotFoundError as e:
                avail[lid] = {"ready": False, "reason": str(e)}
        print(json.dumps({"cache": cache_info, "prompt_hash": p_hash, "config": C2_CONFIG, "lectures": avail}, indent=2))
        return

    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
    import torch

    captured_warnings: list[str] = []
    warnings.showwarning = lambda msg, cat, *a, **kw: captured_warnings.append(f"{cat.__name__}: {msg}")

    t_load0 = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(C2_MODEL_ID, local_files_only=True)
    model = AutoModelForSeq2SeqLM.from_pretrained(C2_MODEL_ID, local_files_only=True, dtype=torch.float32)
    model.eval()
    model_load_sec = round(time.perf_counter() - t_load0, 3)

    results = {}
    for lid in args.lectures:
        results[lid] = run_lecture(lid, model, tokenizer, prompt_tmpl, p_hash)

    log_path = STAGE_B_ROOT / "stage_b_flan_t5_large_log.json"
    log_payload = {
        "experiment_id": "stage_b_cond2_flan_t5_large_b2_nr3",
        "condition": C2_CONDITION,
        "config": C2_CONFIG,
        "prompt_hash": p_hash,
        "model_load_sec": model_load_sec,
        "environment": {"python": platform.python_version(), "cpu": platform.processor()},
        "lectures": results,
        "warnings": captured_warnings,
    }
    log_path.write_text(json.dumps(log_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"SAVED_LOG: {log_path}", flush=True)

if __name__ == "__main__":
    main()
