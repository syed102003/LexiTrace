import json, re, subprocess, wave
from pathlib import Path

cal = Path(r"D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking")
mp4 = cal / "source" / "MIT6_0002F16_lec04_300k.mp4"
vtt = cal / "source" / "8f30fbded7a45916bec11a59017feacf_-1BnXEwHUok.vtt"
wav_path = cal / "working" / "6.0002_L04" / "audio.wav"

if not wav_path.exists():
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(wav_path)],
        check=True,
    )

dec = subprocess.run(
    ["ffmpeg", "-v", "error", "-i", str(wav_path), "-f", "null", "-"],
    capture_output=True, text=True
)
print(f"WAV_DECODE_EXIT={dec.returncode}, stderr={dec.stderr!r}")
assert dec.returncode == 0

probe = subprocess.run(
    ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(wav_path)],
    capture_output=True, text=True, check=True
)
probe_json = json.loads(probe.stdout)
print("FFPROBE_WAV:", json.dumps(probe_json, indent=2))

with wave.open(str(wav_path), "rb") as w:
    nframes = w.getnframes()
    sr = w.getframerate()
    ch = w.getnchannels()
    sw = w.getsampwidth()
    dur = nframes / float(sr)
print(f"WAVE_HEADER: path={wav_path}, size={wav_path.stat().st_size:,} B, sr={sr}, ch={ch}, bits={sw*8}, frames={nframes:,}, dur={dur:.3f}s ({dur/60:.2f}m)")

vtt_text = vtt.read_text(encoding="utf-8")
blocks = re.split(r"\r?\n\r?\n+", vtt_text.strip())
segments = []
current_speaker = None
cue_re = re.compile(r"^(\d{2}:\d{2}:\d{2}\.\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}\.\d{3})(.*)$")
spk_re = re.compile(r"^([A-Z][A-Z0-9 .\-]{1,40}:)\s*(.*)$")

for blk in blocks:
    lines = [l.strip() for l in blk.splitlines() if l.strip()]
    if not lines or lines[0] == "WEBVTT":
        continue
    ts_idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
    if ts_idx is None:
        continue
    m = cue_re.match(lines[ts_idx])
    if not m:
        continue
    start_ts, end_ts = m.group(1), m.group(2)
    raw_body = " ".join(lines[ts_idx + 1:]).strip()
    ms = spk_re.match(raw_body)
    if ms:
        current_speaker = ms.group(1).rstrip(":")
        clean_body = ms.group(2).strip()
    else:
        clean_body = raw_body
    segments.append({
        "cue_id": len(segments) + 1,
        "start": start_ts,
        "end": end_ts,
        "speaker": current_speaker,
        "raw_text": raw_body,
        "text": clean_body,
    })

speakers_seen = sorted({s["speaker"] for s in segments if s["speaker"]})
ref_obj = {
    "meta": {
        "course": "6.0002 Fall 2016",
        "lecture": "Lecture 4: Stochastic Thinking",
        "source_vtt": str(vtt),
        "provenance": "MIT OCW accessibility captioning (ASR + human post-editing); NOT domain-expert gold; requires audio verification",
        "cue_count": len(segments),
        "speakers_seen": speakers_seen,
        "word_count_raw": sum(len(s["raw_text"].split()) for s in segments),
        "word_count_no_speaker_labels": sum(len(s["text"].split()) for s in segments),
    },
    "segments": segments,
}
(cal / "working" / "vtt_reference_segments.json").write_text(json.dumps(ref_obj, indent=2, ensure_ascii=False), encoding="utf-8")
(cal / "working" / "vtt_reference_segmented.txt").write_text(
    "\n".join(f"[{s['cue_id']:04d} | {s['start']}..{s['end']} | spk={s['speaker']}] {s['raw_text']}" for s in segments),
    encoding="utf-8",
)
(cal / "working" / "vtt_reference_clean.txt").write_text(" ".join(s["text"] for s in segments if s["text"]), encoding="utf-8")
print("VTT_META:", json.dumps(ref_obj["meta"], indent=2))
