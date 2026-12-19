import argparse, json, os, sys, time, warnings
from datetime import datetime
from pathlib import Path

os.environ["HF_HOME"] = r"D:\LexiTrace\LexiTraceCache"
os.environ["HF_HUB_CACHE"] = r"D:\LexiTrace\LexiTraceCache\hub"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

PHASE1_CODE = Path(__file__).resolve().parents[2] / "Phase1_Baseline" / "code"
CAL_ROOT = Path(r"D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking")
LECTURE_ID = "6.0002_L04"
CONDITION = "asr_natural"

sys.path.insert(0, str(PHASE1_CODE))
import pipeline

pipeline.ROOT = CAL_ROOT
pipeline.DATA_ROOT = CAL_ROOT / "working"
pipeline.RESULTS_ROOT = CAL_ROOT / "results"

log_path = CAL_ROOT / "results" / "calibration_execution_log.json"
out_dir = CAL_ROOT / "results" / LECTURE_ID / CONDITION
wav_path = CAL_ROOT / "working" / LECTURE_ID / "audio.wav"

captured_warnings = []
def _warn_hook(message, category, filename, lineno, file=None, line=None):
    captured_warnings.append(f"{category.__name__}: {message}")
warnings.showwarning = _warn_hook

record = {
    "lecture_id": LECTURE_ID,
    "condition": CONDITION,
    "config_snapshot": pipeline.CFG,
    "input_wav": {"path": str(wav_path), "size_bytes": wav_path.stat().st_size},
    "stages": {},
    "warnings": captured_warnings,
}

def flush_log():
    record["warnings"] = list(captured_warnings)
    log_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")

print(f"[{datetime.now().isoformat()}] Starting ASR...", flush=True)
t0_wall = datetime.now().isoformat()
t0 = time.perf_counter()
pipeline.cmd_asr(argparse.Namespace(lecture=LECTURE_ID, condition=CONDITION))
asr_sec = round(time.perf_counter() - t0, 2)
t1_wall = datetime.now().isoformat()
asr_file = out_dir / "asr.json"
asr_data = json.loads(asr_file.read_text(encoding="utf-8"))
segs = asr_data.get("segments", [])
record["stages"]["asr"] = {
    "start_time": t0_wall,
    "end_time": t1_wall,
    "runtime_sec": asr_sec,
    "output_path": str(asr_file),
    "output_size_bytes": asr_file.stat().st_size,
    "segment_count": len(segs),
    "transcript_word_count": len(asr_data.get("text", "").split()),
    "first_segment_start": segs[0]["start"] if segs else None,
    "last_segment_end": segs[-1]["end"] if segs else None,
}
flush_log()
print(f"[{t1_wall}] ASR done in {asr_sec}s ({record['stages']['asr']['segment_count']} segs, {record['stages']['asr']['transcript_word_count']} words)", flush=True)

print(f"[{datetime.now().isoformat()}] Starting Summarise...", flush=True)
s0_wall = datetime.now().isoformat()
s0 = time.perf_counter()
pipeline.cmd_summarise(argparse.Namespace(lecture=LECTURE_ID, condition=CONDITION))
sum_sec = round(time.perf_counter() - s0, 2)
s1_wall = datetime.now().isoformat()
sum_file = out_dir / "summary_en.json"
sum_data = json.loads(sum_file.read_text(encoding="utf-8"))

sum_tok, _, _ = pipeline.get_summariser()
sum_max_in = pipeline.CFG["summarisation"]["max_input_tokens"]
sum_max_new = pipeline.CFG["summarisation"]["max_new_tokens"]
prompt_tmpl = pipeline.CFG["prompts"]["summarise"]
sum_chunk_audit = []
for ch in sum_data.get("chunks", []):
    p_text = prompt_tmpl.format(text=ch["source_text"])
    in_toks = len(sum_tok(p_text, truncation=False)["input_ids"])
    out_toks = len(sum_tok(ch["notes"], truncation=False)["input_ids"])
    sum_chunk_audit.append({
        "index": ch["index"],
        "source_words": len(ch["source_text"].split()),
        "notes_words": len(ch["notes"].split()),
        "input_tokens": in_toks,
        "input_truncated": in_toks > sum_max_in,
        "output_tokens": out_toks,
        "hit_max_new_tokens": out_toks >= sum_max_new,
    })

record["stages"]["summarise"] = {
    "start_time": s0_wall,
    "end_time": s1_wall,
    "runtime_sec": sum_sec,
    "output_path": str(sum_file),
    "output_size_bytes": sum_file.stat().st_size,
    "chunk_count": len(sum_data.get("chunks", [])),
    "summary_word_count": len(sum_data.get("notes", "").split()),
    "any_input_truncated": any(x["input_truncated"] for x in sum_chunk_audit),
    "max_input_tokens_seen": max((x["input_tokens"] for x in sum_chunk_audit), default=0),
    "any_hit_max_new_tokens": any(x["hit_max_new_tokens"] for x in sum_chunk_audit),
    "empty_note_chunks": sum(1 for x in sum_chunk_audit if x["notes_words"] == 0),
    "chunk_audit": sum_chunk_audit,
}
flush_log()
print(f"[{s1_wall}] Summarise done in {sum_sec}s ({len(sum_chunk_audit)} chunks, {record['stages']['summarise']['summary_word_count']} words)", flush=True)

print(f"[{datetime.now().isoformat()}] Starting Translate (ur)...", flush=True)
u0_wall = datetime.now().isoformat()
u0 = time.perf_counter()
pipeline.cmd_translate(argparse.Namespace(lecture=LECTURE_ID, condition=CONDITION, lang="ur"))
tr_sec = round(time.perf_counter() - u0, 2)
u1_wall = datetime.now().isoformat()
tr_file = out_dir / "translation_ur.json"
tr_data = json.loads(tr_file.read_text(encoding="utf-8"))

tr_tok, _, _ = pipeline.get_translator()
tr_tok.src_lang = pipeline.CFG["translation"]["source_language_code"]
tr_max_in = pipeline.CFG["translation"]["max_input_tokens"]
tr_max_new = pipeline.CFG["translation"]["max_new_tokens"]
tr_chunk_audit = []
for ch in tr_data.get("chunks", []):
    in_toks = len(tr_tok(ch["english_notes"], truncation=False)["input_ids"])
    out_toks = len(tr_tok(ch["translation"], truncation=False)["input_ids"])
    tr_chunk_audit.append({
        "index": ch["index"],
        "english_words": len(ch["english_notes"].split()),
        "urdu_words": len(ch["translation"].split()),
        "input_tokens": in_toks,
        "input_truncated": in_toks > tr_max_in,
        "output_tokens": out_toks,
        "hit_max_new_tokens": out_toks >= tr_max_new,
    })

record["stages"]["translate_ur"] = {
    "start_time": u0_wall,
    "end_time": u1_wall,
    "runtime_sec": tr_sec,
    "output_path": str(tr_file),
    "output_size_bytes": tr_file.stat().st_size,
    "chunk_count": len(tr_data.get("chunks", [])),
    "urdu_word_count": len(tr_data.get("notes", "").split()),
    "any_input_truncated": any(x["input_truncated"] for x in tr_chunk_audit),
    "max_input_tokens_seen": max((x["input_tokens"] for x in tr_chunk_audit), default=0),
    "any_hit_max_new_tokens": any(x["hit_max_new_tokens"] for x in tr_chunk_audit),
    "empty_translation_chunks": sum(1 for x in tr_chunk_audit if x["urdu_words"] == 0),
    "chunk_audit": tr_chunk_audit,
}
flush_log()
print(f"[{u1_wall}] Translate done in {tr_sec}s ({record['stages']['translate_ur']['urdu_word_count']} words)", flush=True)
