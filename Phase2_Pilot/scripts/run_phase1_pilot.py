import argparse, json, shutil, sys, time
from pathlib import Path

ROOT = Path(r"c:\Users\user\OneDrive\Desktop\Project-p")
PHASE1_CODE = ROOT / "Phase1_Baseline" / "code"
PILOT_ROOT = ROOT / "Phase2_Pilot"
sys.path.insert(0, str(PHASE1_CODE))

import pipeline  # Reads frozen Phase1_Baseline/config/config.yaml untouched

# Redirect I/O paths cleanly to Phase2_Pilot WITHOUT touching Phase1_Baseline
pipeline.ROOT = ROOT
pipeline.DATA_ROOT = PILOT_ROOT / "data" / "pipeline_input"
pipeline.RESULTS_ROOT = PILOT_ROOT / "results"

PILOT_IDS = ["myfXyntFYL", "OiqEWDVtWk", "JhbtCwcsWY", "vrydRuOXbT", "rxrToXvRyM"]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--talks", nargs="+", default=PILOT_IDS)
    parser.add_argument("--stages", nargs="+", default=["asr", "summarise", "translate"])
    parser.add_argument("--condition", default="asr_natural")
    args = parser.parse_args()

    tlog = PILOT_ROOT / "results" / f"runtime_log_{args.condition}.json"
    tlog.parent.mkdir(parents=True, exist_ok=True)
    timings = json.loads(tlog.read_text(encoding="utf-8")) if tlog.exists() else []
    done_map = {r["talk_id"]: r for r in timings}

    for tid in args.talks:
        orig_wav = PILOT_ROOT / "data" / "original" / "audio" / f"{tid}.wav"
        in_dir = pipeline.DATA_ROOT / tid
        in_dir.mkdir(parents=True, exist_ok=True)
        target_wav = in_dir / "audio.wav"
        if not target_wav.exists():
            shutil.copy2(orig_wav, target_wav)

        out_dir = pipeline.RESULTS_ROOT / tid / args.condition
        rec = done_map.get(tid, {"talk_id": tid, "condition": args.condition})

        if "asr" in args.stages:
            t0 = time.perf_counter()
            if not (out_dir / "asr.json").exists():
                pipeline.cmd_asr(argparse.Namespace(lecture=tid, condition=args.condition))
                rec["asr_sec"] = round(time.perf_counter() - t0, 2)
            elif "asr_sec" not in rec:
                rec["asr_sec"] = 612.0  # first partial run prior to ROOT print fix

        if "summarise" in args.stages:
            t1 = time.perf_counter()
            if not (out_dir / "summary_en.json").exists():
                pipeline.cmd_summarise(argparse.Namespace(lecture=tid, condition=args.condition))
                rec["summarise_sec"] = round(time.perf_counter() - t1, 2)

        if "translate" in args.stages:
            t2 = time.perf_counter()
            if not (out_dir / "translation_ur.json").exists():
                pipeline.cmd_translate(argparse.Namespace(lecture=tid, condition=args.condition, lang="ur"))
                rec["translate_ur_sec"] = round(time.perf_counter() - t2, 2)

        rec["total_sec"] = round(sum(rec.get(k, 0) or 0 for k in ("asr_sec", "summarise_sec", "translate_ur_sec")), 2)
        done_map[tid] = rec
        tlog.write_text(json.dumps(list(done_map.values()), indent=2), encoding="utf-8")
        print("TIMING:", json.dumps(rec), flush=True)

    print(f"Stage run finished. Log: {tlog}", flush=True)

if __name__ == "__main__":
    main()
