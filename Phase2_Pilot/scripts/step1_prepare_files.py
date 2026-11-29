import os, re, json, wave
from pathlib import Path

BASE = Path(r"c:\Users\user\OneDrive\Desktop\Project-p\Phase2_Pilot")
ORIG = BASE / "data" / "original"
WORK = BASE / "data" / "working"
TRANS_DIR = WORK / "transcripts"
CLIP_DIR = WORK / "audio_clips"
TRANS_DIR.mkdir(parents=True, exist_ok=True)
CLIP_DIR.mkdir(parents=True, exist_ok=True)

PILOT_IDS = ["myfXyntFYL", "vrydRuOXbT", "OiqEWDVtWk", "rxrToXvRyM", "JhbtCwcsWY"]

# Known pre-identified anomalies to flag WITHOUT silently editing text
FLAG_PATTERNS = {
    "myfXyntFYL": [
        (r"transition capability", "Suspected homophone ('translation' vs 'transition') - verify audio"),
        (r"several short promptings", "Suspected ASR/transcription slip ('zero-shot prompting'?) - verify audio"),
        (r"results so a better", "Suspected ('show' vs 'so') - verify audio"),
        (r"made in translation", "Suspected ('omitted' vs 'made') - verify audio"),
        (r"\bBLEURT\b|\bMQM\b|\bPaLM\b|\bWMT\b", "Technical metric/model/venue term - verify audio"),
    ],
    "vrydRuOXbT": [
        (r"Karen Fences", "Suspected co-author spelling error - verify audio/PDF"),
        (r"acceptable sentence or a grammatical sentence and then you show an acceptable sentence or an ungrammatical sentence", "Repeated 'acceptable' instead of 'unacceptable' - verify audio"),
        (r"1024 for to max out", "Awkward phrasing/wording - verify audio"),
        (r"judgement print", "Suspected word error ('trend'?) - verify audio"),
        (r"\bBLiMP\b|\bSyntaxGym\b|\bCrowS pairs\b|\bAdjunct Island\b|\bOPT\b|\bGPT 2\b", "Technical benchmark/phenomenon/model term - verify audio"),
    ],
    "OiqEWDVtWk": [
        (r"Foundazione", "Spelling error ('Fondazione Bruno Kessler') - verify"),
        (r"as lambda speech frames", "Unclear symbol verbalization ('last lambda speech frames'?) - verify audio"),
        (r"simultaneous pre-translation", "Suspected ('speech translation'?) - verify audio"),
        (r"\bSimulST\b|\bEDAtt\b|\bBLEU\b|average lagging|Wait-k|Local Agreement|alpha|lambda", "Technical method/symbol/metric term - verify audio"),
    ],
    "rxrToXvRyM": [
        (r"usually only\. measure", "Stray mid-sentence period punctuation defect (preserved as flagged)"),
        (r"Strong Black Women", "Verify singular vs plural archetype ('Strong Black Woman') in audio"),
        (r"Fightin", "Named method ('Fightin Words' / weighted log-odds ratios) - verify audio"),
        (r"\bGPT-4\b|\bMarked Personas\b|\bMarked Words\b|intersectionality|markedness|tropicalism", "Technical concept/method term - verify audio"),
    ],
    "JhbtCwcsWY": [
        (r"German text identification", "Suspected critical domain-term substitution ('text simplification' vs 'text identification') - verify audio"),
        (r"much, stronger simplified", "Punctuation quirk (preserved as flagged)"),
        (r"Hello, I am Omar", "Unmarked speaker change inside speaker_id=15 - flag speaker boundary"),
        (r"\bDEPLAIN\b|\bMASSalign\b|\bmBART\b|lexical substitution|clause deletion", "Technical corpus/method term - verify audio"),
    ],
}

# Parse audio-segments.yaml and en.txt (read-only originals)
yaml_lines = (ORIG / "audio-segments.yaml").read_text(encoding="utf-8", errors="ignore").splitlines()
en_lines = (ORIG / "en.txt").read_text(encoding="utf-8", errors="ignore").splitlines()
assert len(yaml_lines) == len(en_lines), f"Line mismatch: {len(yaml_lines)} vs {len(en_lines)}"

segments_meta = []
for ln in yaml_lines:
    m = re.match(r'^-\s*\{(.*)\}\s*$', ln.strip())
    if m:
        d = {}
        for part in m.group(1).split(","):
            k, v = part.split(":", 1)
            d[k.strip()] = v.strip().strip("'\"")
        segments_meta.append(d)

changelog = []

for pid in PILOT_IDS:
    rows = []
    local_idx = 0
    for meta, raw_txt in zip(segments_meta, en_lines):
        if pid in meta.get("wav", ""):
            rows.append({
                "seg_idx": local_idx,
                "id": f"{pid}_{local_idx:04d}",
                "offset": float(meta["offset"]),
                "duration": float(meta["duration"]),
                "speaker_id": meta["speaker_id"],
                "wav": meta["wav"],
                "raw_text": raw_txt,
            })
            local_idx += 1

    # Detect outer CSV quote wrap across first and last segment
    has_outer = len(rows) > 0 and rows[0]["raw_text"].startswith('"') and rows[-1]["raw_text"].endswith('"')
    for idx, r in enumerate(rows):
        norm = r["raw_text"]
        actions = []
        if has_outer and idx == 0 and norm.startswith('"'):
            norm = norm[1:]
            actions.append("strip_leading_csv_quote")
        if has_outer and idx == len(rows) - 1 and norm.endswith('"'):
            norm = norm[:-1]
            actions.append("strip_trailing_csv_quote")
        if '""' in norm:
            cnt = norm.count('""')
            norm = norm.replace('""', '"')
            actions.append(f"unescape_doubled_quotes(count={cnt})")
        r["normalized_text"] = norm
        # Flag suspicious patterns without altering wording
        flags = []
        for pat, desc in FLAG_PATTERNS.get(pid, []):
            if re.search(pat, norm, re.I):
                flags.append(desc)
        r["flags"] = flags
        if actions or flags:
            changelog.append({
                "talk_id": pid,
                "segment_id": r["id"],
                "offset": r["offset"],
                "duration": r["duration"],
                "mechanical_normalizations": actions,
                "flags_preserved_without_editing": flags,
                "before": r["raw_text"],
                "after": norm,
            })

    # Write working transcript JSON & clean TXT
    (TRANS_DIR / f"{pid}_segments.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    (TRANS_DIR / f"{pid}_clean.txt").write_text(" ".join(r["normalized_text"] for r in rows), encoding="utf-8")
    # Write human-readable segmented working transcript with timestamps & flags
    readable = []
    for r in rows:
        flag_str = f"  [FLAG: {'; '.join(r['flags'])}]" if r["flags"] else ""
        readable.append(f"[{r['id']} | {r['offset']:6.2f}s..{r['offset']+r['duration']:6.2f}s ({r['duration']:5.2f}s) | spk={r['speaker_id']}] {r['normalized_text']}{flag_str}")
    (TRANS_DIR / f"{pid}_segmented.txt").write_text("\n".join(readable), encoding="utf-8")

    # Slice audio clips for ALL flagged segments (if WAV exists locally)
    wav_file = ORIG / "audio" / f"{pid}.wav"
    if wav_file.exists() and wav_file.stat().st_size > 1000:
        with wave.open(str(wav_file), "rb") as w:
            fr = w.getframerate()
            sw = w.getsampwidth()
            nc = w.getnchannels()
            nframes = w.getnframes()
            for r in rows:
                if r["flags"]:
                    start_f = max(0, int((r["offset"] - 0.3) * fr))
                    end_f = min(nframes, int((r["offset"] + r["duration"] + 0.3) * fr))
                    w.setpos(start_f)
                    frames = w.readframes(end_f - start_f)
                    out_clip = CLIP_DIR / f"{r['id']}.wav"
                    with wave.open(str(out_clip), "wb") as cw:
                        cw.setnchannels(nc)
                        cw.setsampwidth(sw)
                        cw.setframerate(fr)
                        cw.writeframes(frames)

(WORK / "normalization_changelog.json").write_text(json.dumps(changelog, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"Prepared 5 pilot talks. Total changelog/flagged entries: {len(changelog)}")
print(f"Flagged audio clips created: {len(list(CLIP_DIR.glob('*.wav')))}")
