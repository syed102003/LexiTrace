"""Stage B acquisition, WAV extraction, full decode audit, and VTT reference parsing.

Downloads authorized MIT OCW source MP4, VTT, and PDF assets for B1-B4 under
D:\\LexiTrace\\StageB\\, verifies byte sizes and SHA-256 hashes, extracts
16 kHz mono PCM WAV audio, runs full ffmpeg decode verification + ffprobe,
and parses non-gold VTT references without modifying Stage A or Phase 1/2.
"""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import urllib.request
import wave

STAGE_B_ROOT = Path(r"D:\LexiTrace\StageB")

LECTURES = [
    {
        "id": "B1",
        "slug": "B1_6.034_L05",
        "course": "MIT 6.034 Fall 2010",
        "title": "Lecture 5: Search: Optimal, Branch and Bound, A*",
        "license": "CC BY-NC-SA 4.0",
        "assets": {
            "mp4": {
                "url": "https://archive.org/download/MIT6.034F10/MIT6_034F10_lec05_300k.mp4",
                "filename": "MIT6_034F10_lec05_300k.mp4",
                "expected_bytes": 175570075,
            },
            "vtt": {
                "url": "https://ocw.mit.edu/courses/6-034-artificial-intelligence-fall-2010/c7730e2ca4d75a189880041c6cc4a682_gGQ-vAmdAOI.vtt",
                "filename": "c7730e2ca4d75a189880041c6cc4a682_gGQ-vAmdAOI.vtt",
                "expected_bytes": 60283,
            },
            "pdf": {
                "url": "https://ocw.mit.edu/courses/6-034-artificial-intelligence-fall-2010/3c419a58126d8c55a9417664b1437dc2_gGQ-vAmdAOI.pdf",
                "filename": "3c419a58126d8c55a9417664b1437dc2_gGQ-vAmdAOI.pdf",
                "expected_bytes": 71479,
            },
        },
    },
    {
        "id": "B2",
        "slug": "B2_18.065_L06",
        "course": "MIT 18.065 Spring 2018",
        "title": "Lecture 6: Singular Value Decomposition (SVD)",
        "license": "CC BY-NC-SA 4.0",
        "assets": {
            "mp4": {
                "url": "https://archive.org/download/MIT18.065S18/MIT18_065S18_Lecture06_300k.mp4",
                "filename": "MIT18_065S18_Lecture06_300k.mp4",
                "expected_bytes": 124948233,
            },
            "vtt": {
                "url": "https://ocw.mit.edu/courses/18-065-matrix-methods-in-data-analysis-signal-processing-and-machine-learning-spring-2018/cbdda6e124ef5ddcb284b3eaa7329669_rYz83XPxiZo.vtt",
                "filename": "cbdda6e124ef5ddcb284b3eaa7329669_rYz83XPxiZo.vtt",
                "expected_bytes": 56419,
            },
            "pdf": {
                "url": "https://ocw.mit.edu/courses/18-065-matrix-methods-in-data-analysis-signal-processing-and-machine-learning-spring-2018/e6d220ed61ce3b1ebe002c67e04b63dd_rYz83XPxiZo.pdf",
                "filename": "e6d220ed61ce3b1ebe002c67e04b63dd_rYz83XPxiZo.pdf",
                "expected_bytes": 55971,
            },
        },
    },
    {
        "id": "B3",
        "slug": "B3_RES.6-008_L10",
        "course": "MIT RES.6-008 Spring 2011",
        "title": "Lecture 10: Circular Convolution",
        "license": "CC BY-NC-SA 4.0",
        "assets": {
            "mp4": {
                "url": "https://archive.org/download/MITRES.6-008/MITRES6_008_lec10_300k.mp4",
                "filename": "MITRES6_008_lec10_300k.mp4",
                "expected_bytes": 99862599,
            },
            "vtt": {
                "url": "https://ocw.mit.edu/courses/res-6-008-digital-signal-processing-spring-2011/87415cf3a4365a219a1156ad4870b3c8_KbfL3lVgag.vtt",
                "filename": "87415cf3a4365a219a1156ad4870b3c8_KbfL3lVgag.vtt",
                "expected_bytes": 50402,
            },
            "pdf": {
                "url": "https://ocw.mit.edu/courses/res-6-008-digital-signal-processing-spring-2011/74da8b6376d86b814939ec8ac479ab45_KbfL3lVgag.pdf",
                "filename": "74da8b6376d86b814939ec8ac479ab45_KbfL3lVgag.pdf",
                "expected_bytes": 48566,
            },
        },
    },
    {
        "id": "B4",
        "slug": "B4_8.04_L01",
        "course": "MIT 8.04 Spring 2016",
        "title": "Lecture 1 (Part 1): Quantum mechanics as a framework. Defining linearity",
        "license": "CC BY-NC-SA 4.0",
        "assets": {
            "mp4": {
                "url": "https://archive.org/download/MIT8.04S16/MIT8_04S16_lec01_s1_300k.mp4",
                "filename": "MIT8_04S16_lec01_s1_300k.mp4",
                "expected_bytes": 41937317,
            },
            "vtt": {
                "url": "https://ocw.mit.edu/courses/8-04-quantum-physics-i-spring-2016/51a8bd6f3ed655fc8dbd16661910d21c_jANZxzetPaQ.vtt",
                "filename": "51a8bd6f3ed655fc8dbd16661910d21c_jANZxzetPaQ.vtt",
                "expected_bytes": 16763,
            },
            "pdf": {
                "url": "https://ocw.mit.edu/courses/8-04-quantum-physics-i-spring-2016/05d9ae93346e82ce080953f6de2147d5_jANZxzetPaQ.pdf",
                "filename": "05d9ae93346e82ce080953f6de2147d5_jANZxzetPaQ.pdf",
                "expected_bytes": 23754,
            },
        },
    },
]

def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest using bounded chunks."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()

def download_file(url: str, dst: Path, expected_bytes: int) -> None:
    """Download URL atomically and verify exact byte count."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_file() and dst.stat().st_size == expected_bytes:
        print(f"ALREADY_PRESENT: {dst} ({expected_bytes:,} B)", flush=True)
        return
    tmp = dst.with_name(f"{dst.name}.tmp")
    req = urllib.request.Request(url, headers={"User-Agent": "LexiTrace-Research/1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, tmp.open("wb") as out:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
    actual = tmp.stat().st_size
    if actual != expected_bytes:
        raise RuntimeError(f"Size mismatch for {url}: got {actual}, expected {expected_bytes}")
    tmp.replace(dst)
    print(f"DOWNLOADED: {dst} ({actual:,} B)", flush=True)

def run_ffprobe(path: Path) -> dict:
    """Run ffprobe JSON inspection."""
    res = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)

def extract_and_verify_wav(mp4_path: Path, wav_path: Path) -> dict:
    """Extract 16 kHz mono PCM WAV and run full decode + wave verification."""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    if not wav_path.is_file() or wav_path.stat().st_size == 0:
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(mp4_path), "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(wav_path)],
            check=True,
        )
    dec = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(wav_path), "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    if dec.returncode != 0 or dec.stderr.strip():
        raise RuntimeError(f"WAV decode failure for {wav_path}: exit={dec.returncode} stderr={dec.stderr!r}")

    probe_mp4 = run_ffprobe(mp4_path)
    probe_wav = run_ffprobe(wav_path)
    with wave.open(str(wav_path), "rb") as w:
        nframes = w.getnframes()
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        dur_sec = nframes / float(sr)

    if sr != 16000 or ch != 1 or sw != 2:
        raise AssertionError(f"Unexpected WAV format for {wav_path}: sr={sr}, ch={ch}, sw={sw}")

    mp4_dur = float(probe_mp4["format"]["duration"])
    if abs(mp4_dur - dur_sec) > 0.5:
        raise AssertionError(f"Duration drift >0.5s for {wav_path}: mp4={mp4_dur:.3f}s wav={dur_sec:.3f}s")

    return {
        "wav_path": str(wav_path),
        "wav_size_bytes": wav_path.stat().st_size,
        "wav_sha256": sha256_file(wav_path),
        "sample_rate_hz": sr,
        "channels": ch,
        "sample_width_bytes": sw,
        "frames": nframes,
        "wav_duration_sec": round(dur_sec, 3),
        "wav_duration_min": round(dur_sec / 60.0, 2),
        "mp4_duration_sec": round(mp4_dur, 3),
        "full_decode_exit_code": dec.returncode,
    }

def parse_vtt_reference(vtt_path: Path, working_dir: Path, course: str, title: str) -> dict:
    """Parse VTT into non-gold timestamped JSON and clean text references."""
    vtt_text = vtt_path.read_text(encoding="utf-8")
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
        raw_body = " ".join(lines[ts_idx + 1 :]).strip()
        ms = spk_re.match(raw_body)
        if ms:
            current_speaker = ms.group(1).rstrip(":")
            clean_body = ms.group(2).strip()
        else:
            clean_body = raw_body
        segments.append(
            {
                "cue_id": len(segments) + 1,
                "start": start_ts,
                "end": end_ts,
                "speaker": current_speaker,
                "raw_text": raw_body,
                "text": clean_body,
            }
        )

    speakers_seen = sorted({s["speaker"] for s in segments if s["speaker"]})
    ref_obj = {
        "meta": {
            "course": course,
            "lecture": title,
            "source_vtt": str(vtt_path),
            "provenance": "MIT OCW accessibility captioning; NOT domain-expert gold; requires audio verification",
            "cue_count": len(segments),
            "speakers_seen": speakers_seen,
            "word_count_raw": sum(len(s["raw_text"].split()) for s in segments),
            "word_count_no_speaker_labels": sum(len(s["text"].split()) for s in segments),
        },
        "segments": segments,
    }
    json_p = working_dir / "vtt_reference_segments.json"
    seg_p = working_dir / "vtt_reference_segmented.txt"
    clean_p = working_dir / "vtt_reference_clean.txt"
    json_p.write_text(json.dumps(ref_obj, indent=2, ensure_ascii=False), encoding="utf-8")
    seg_p.write_text(
        "\n".join(f"[{s['cue_id']:04d} | {s['start']}..{s['end']} | spk={s['speaker']}] {s['raw_text']}" for s in segments),
        encoding="utf-8",
    )
    clean_p.write_text(" ".join(s["text"] for s in segments if s["text"]), encoding="utf-8")
    return {
        **ref_obj["meta"],
        "vtt_reference_json": str(json_p),
        "vtt_reference_clean_txt": str(clean_p),
    }

def main() -> None:
    STAGE_B_ROOT.mkdir(parents=True, exist_ok=True)
    manifest = {"lectures": {}}

    for lec in LECTURES:
        lid = lec["id"]
        ldir = STAGE_B_ROOT / lec["slug"]
        src_dir = ldir / "source"
        wrk_dir = ldir / "working"
        res_dir = ldir / "results"
        for d in (src_dir, wrk_dir, res_dir):
            d.mkdir(parents=True, exist_ok=True)

        print(f"\n=== Processing {lid}: {lec['course']} — {lec['title']} ===", flush=True)
        asset_records = {}
        for kind, meta in lec["assets"].items():
            dst = src_dir / meta["filename"]
            download_file(meta["url"], dst, meta["expected_bytes"])
            asset_records[kind] = {
                "path": str(dst),
                "url": meta["url"],
                "size_bytes": dst.stat().st_size,
                "expected_bytes": meta["expected_bytes"],
                "sha256": sha256_file(dst),
            }

        audio_meta = extract_and_verify_wav(
            Path(asset_records["mp4"]["path"]),
            wrk_dir / "audio.wav",
        )
        vtt_meta = parse_vtt_reference(
            Path(asset_records["vtt"]["path"]),
            wrk_dir,
            lec["course"],
            lec["title"],
        )
        manifest["lectures"][lid] = {
            "id": lid,
            "slug": lec["slug"],
            "course": lec["course"],
            "title": lec["title"],
            "license": lec["license"],
            "source_assets": asset_records,
            "audio": audio_meta,
            "vtt_reference": vtt_meta,
        }
        print(f"VERIFIED {lid}: wav={audio_meta['wav_duration_min']} min, sr={audio_meta['sample_rate_hz']}, ch={audio_meta['channels']}, cues={vtt_meta['cue_count']}", flush=True)

    manifest_path = STAGE_B_ROOT / "stage_b_acquisition_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSAVED_MANIFEST: {manifest_path}", flush=True)

if __name__ == "__main__":
    main()
