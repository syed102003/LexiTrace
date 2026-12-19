"""Stage B deterministic 180-word chunk preparation & parity verifier.

Given frozen ASR outputs (asr.json) under D:\\LexiTrace\\StageB\\<slug>\\,
constructs identical 180-word chunks using Phase 1 whitespace splitting, computes
canonical SHA-256 hashes, writes working/chunks_input.json for C2 (FLAN-T5-large)
and C4 (Qwen2.5-1.5B-Instruct), and validates exact parity across any existing
summarisation outputs.
"""

import argparse
import hashlib
import json
from pathlib import Path

STAGE_B_ROOT = Path(r"D:\LexiTrace\StageB")
LECTURE_SLUGS = {
    "B1": "B1_6.034_L05",
    "B2": "B2_18.065_L06",
    "B3": "B3_RES.6-008_L10",
    "B4": "B4_8.04_L01",
}

def chunk_words(text: str, words_per_chunk: int = 180) -> list[str]:
    """Split transcript text using exact Phase 1 whitespace slicing."""
    words = text.split()
    return [" ".join(words[i : i + words_per_chunk]) for i in range(0, len(words), words_per_chunk)] or [""]

def compute_chunks_sha256(chunks: list[str]) -> str:
    """Compute canonical Stage A/B chunk list digest."""
    return hashlib.sha256("\n<<<CHUNK>>>\n".join(chunks).encode("utf-8")).hexdigest()

def prepare_lecture_chunks(lecture_id: str, chunk_size: int = 180) -> dict:
    """Reconstruct and freeze identical chunk inputs for one Stage B lecture."""
    slug = LECTURE_SLUGS[lecture_id]
    ldir = STAGE_B_ROOT / slug
    asr_candidates = [
        ldir / "results" / "asr_cuda_t4" / "asr.json",
        ldir / "results" / "asr_natural" / "asr.json",
        ldir / "working" / "asr.json",
    ]
    asr_path = next((p for p in asr_candidates if p.is_file()), None)
    if asr_path is None:
        return {"lecture_id": lecture_id, "slug": slug, "ready": False, "reason": "asr.json not yet generated"}

    asr_data = json.loads(asr_path.read_text(encoding="utf-8"))
    chunks = chunk_words(asr_data["text"], chunk_size)
    sha = compute_chunks_sha256(chunks)

    payload = {
        "lecture_id": lecture_id,
        "slug": slug,
        "asr_path": str(asr_path),
        "chunk_words": chunk_size,
        "chunk_count": len(chunks),
        "transcript_word_count": len(asr_data["text"].split()),
        "inputs_sha256": sha,
        "chunks": chunks,
    }
    out_wrk = ldir / "working" / "chunks_input.json"
    out_asr = asr_path.parent / "chunks_input.json"
    text_out = json.dumps(payload, indent=2, ensure_ascii=False)
    out_wrk.write_text(text_out, encoding="utf-8")
    if out_asr != out_wrk:
        out_asr.write_text(text_out, encoding="utf-8")

    parity = {}
    for cond_name in ("cond2_flan_t5_large_b2_nr3", "cond4_qwen25_1_5b_instruct"):
        sum_p = ldir / "results" / cond_name / "summary_en.json"
        if sum_p.is_file():
            sd = json.loads(sum_p.read_text(encoding="utf-8"))
            ok = (
                len(sd.get("chunks", [])) == len(chunks)
                and all(ch["index"] == i and ch["source_text"] == chunks[i] for i, ch in enumerate(sd["chunks"]))
            )
            parity[cond_name] = ok
            if not ok:
                raise AssertionError(f"{lecture_id} {cond_name}: source_text parity failure vs {asr_path}")

    return {
        "lecture_id": lecture_id,
        "slug": slug,
        "ready": True,
        "asr_path": str(asr_path),
        "chunks_input_path": str(out_wrk),
        "chunk_count": len(chunks),
        "transcript_word_count": payload["transcript_word_count"],
        "inputs_sha256": sha,
        "existing_summary_parity": parity,
    }

def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare verified Stage B chunk inputs from ASR JSON")
    parser.add_argument("--lectures", nargs="+", default=list(LECTURE_SLUGS.keys()), choices=list(LECTURE_SLUGS.keys()))
    args = parser.parse_args()
    summary = {lid: prepare_lecture_chunks(lid) for lid in args.lectures}
    print(json.dumps(summary, indent=2))

if __name__ == "__main__":
    main()
