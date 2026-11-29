import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(r"c:\Users\user\OneDrive\Desktop\Project-p\Phase2_Pilot")

def classify_prefix(val: str) -> str:
    if not val:
        return "Unknown"
    v = val.strip()
    if v.startswith("Partially_Correct"):
        return "Partially_Correct"
    if v.startswith("Correct"):
        return "Correct"
    if v.startswith("Preserved"):
        return "Preserved"
    if v.startswith("Partial"):
        return "Partial"
    if v.startswith("Omitted"):
        return "Omitted"
    if v.startswith("Distorted"):
        return "Distorted"
    if v.startswith("Faithful"):
        return "Faithful"
    if v.startswith("N/A_Omitted_in_E"):
        return "N/A_Omitted_in_E"
    if v.startswith("Terminology_Drift"):
        return "Terminology_Drift"
    if v.startswith("Mistranslated"):
        return "Mistranslated"
    return v


def normalize_origin(val: str) -> str:
    v = (val or "").strip()
    if v == "None":
        return "None (No Error)"
    if v.startswith("Ref_Draft_Only"):
        return "Ref_Draft_Only (Recovered by Pipeline)"
    if v.startswith("Multiple_Compounded"):
        return "Multiple_Compounded"
    if v.startswith("Summarisation") and "Translation" not in v and "ASR" not in v:
        return "Summarisation_Only"
    if v.startswith("Summarisation") and ("ASR" in v or "Translation" in v):
        return "Multiple_Compounded"
    if v.startswith("ASR") and "Summarisation" in v:
        return "Multiple_Compounded"
    if v.startswith("Reference_Draft") and ("ASR" in v or "Summarisation" in v):
        return "Multiple_Compounded"
    if v.startswith("ASR"):
        return "ASR_Only (Propagated)"
    if v.startswith("Translation"):
        return "Translation_Only"
    return v


def classify_verdict(val: str) -> str:
    v = (val or "").strip()
    if v.startswith("Accurate"):
        return "Accurate"
    if v.startswith("Inaccurate"):
        return "Inaccurate"
    if v.startswith("Uncertain"):
        return "Uncertain"
    return v

def main():
    traj = json.loads((ROOT / "annotations" / "pilot_concept_trajectories.json").read_text(encoding="utf-8"))
    blind = json.loads((ROOT / "annotations" / "concept_selection_blind.json").read_text(encoding="utf-8"))
    audio_log = json.loads((ROOT / "data" / "working" / "audio_verification_log.json").read_text(encoding="utf-8"))
    changelog = json.loads((ROOT / "data" / "working" / "normalization_changelog.json").read_text(encoding="utf-8"))
    runtimes = json.loads((ROOT / "results" / "runtime_log_asr_natural.json").read_text(encoding="utf-8"))

    blind_map = {x["concept_id"]: x for x in blind}
    assert len(traj) == len(blind) == 55, f"Count mismatch: traj={len(traj)}, blind={len(blind)}"

    by_talk = defaultdict(list)
    for row in traj:
        by_talk[row["talk_id"]].append(row)

    summary = {
        "total_concepts": len(traj),
        "concept_types": dict(Counter(r["concept_type"] for r in traj)),
        "criticality": dict(Counter(r["criticality"] for r in traj)),
        "audio_verified_concepts": sum(1 for r in traj if r["stage_A_audio"]["verified_by_listening"]),
        "audio_unverified_concepts": sum(1 for r in traj if not r["stage_A_audio"]["verified_by_listening"]),
        "stage_R_status": dict(Counter(classify_prefix(r["stage_R_draft"]["status"]) for r in traj)),
        "stage_S_status": dict(Counter(classify_prefix(r["stage_S_asr"]["status"]) for r in traj)),
        "stage_E_status": dict(Counter(classify_prefix(r["stage_E_summary_en"]["status"]) for r in traj)),
        "stage_U_translation_fidelity": dict(Counter(classify_prefix(r["stage_U_translation_ur"]["translation_fidelity"]) for r in traj)),
        "stage_U_end_to_end": dict(Counter(classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) for r in traj)),
        "error_origin_normalized": dict(Counter(normalize_origin(r["error_origin_stage"]) for r in traj)),
        "error_origin_counts": dict(Counter(r["error_origin_stage"] for r in traj)),
        "propagated_count": sum(1 for r in traj if r["is_propagated"]),
        "faithful_U_but_distorted_or_omitted_e2e": [
            r["concept_id"] for r in traj
            if classify_prefix(r["stage_U_translation_ur"]["translation_fidelity"]) == "Faithful"
            and classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) in ("Distorted", "Omitted")
        ],
        "critical_vs_supporting": {},
        "technical_vs_ordinary_S_distorted": {},
        "technical_vs_ordinary_U_correct": {},
        "per_talk": {},
        "audio_clip_audit": {
            "total_clips_listened": len(audio_log),
            "verdict_buckets": dict(Counter(classify_verdict(x["verdict"]) for x in audio_log)),
            "verdicts": dict(Counter(x["verdict"] for x in audio_log)),
            "changelog_entries": len(changelog),
            "mechanical_normalizations": sum(len(x["mechanical_normalizations"]) for x in changelog),
            "flagged_segments_kept": sum(1 for x in changelog if x["flags_preserved_without_editing"]),
        },
        "runtimes": runtimes,
    }

    for crit in ("Critical", "Supporting"):
        sub = [r for r in traj if r["criticality"] == crit]
        summary["critical_vs_supporting"][crit] = {
            "total": len(sub),
            "S_preserved": sum(1 for r in sub if classify_prefix(r["stage_S_asr"]["status"]) == "Preserved"),
            "S_distorted": sum(1 for r in sub if classify_prefix(r["stage_S_asr"]["status"]) == "Distorted"),
            "E_preserved_or_partial": sum(1 for r in sub if classify_prefix(r["stage_E_summary_en"]["status"]) in ("Preserved", "Partial")),
            "E_omitted": sum(1 for r in sub if classify_prefix(r["stage_E_summary_en"]["status"]) == "Omitted"),
            "E_distorted": sum(1 for r in sub if classify_prefix(r["stage_E_summary_en"]["status"]) == "Distorted"),
            "U_correct": sum(1 for r in sub if classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) == "Correct"),
            "U_partial": sum(1 for r in sub if classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) == "Partially_Correct"),
            "U_distorted": sum(1 for r in sub if classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) == "Distorted"),
            "U_omitted": sum(1 for r in sub if classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) == "Omitted"),
        }

    # Technical vs Ordinary breakdown
    for ctype in ("Technical", "Ordinary"):
        sub = [r for r in traj if r["concept_type"] == ctype]
        summary["technical_vs_ordinary_S_distorted"][ctype] = {
            "total": len(sub),
            "S_preserved": sum(1 for r in sub if classify_prefix(r["stage_S_asr"]["status"]) == "Preserved"),
            "S_distorted": sum(1 for r in sub if classify_prefix(r["stage_S_asr"]["status"]) == "Distorted"),
            "E_preserved_or_partial": sum(1 for r in sub if classify_prefix(r["stage_E_summary_en"]["status"]) in ("Preserved", "Partial")),
            "E_omitted": sum(1 for r in sub if classify_prefix(r["stage_E_summary_en"]["status"]) == "Omitted"),
            "E_distorted": sum(1 for r in sub if classify_prefix(r["stage_E_summary_en"]["status"]) == "Distorted"),
        }
        summary["technical_vs_ordinary_U_correct"][ctype] = {
            "total": len(sub),
            "U_correct": sum(1 for r in sub if classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) == "Correct"),
            "U_partial": sum(1 for r in sub if classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) == "Partially_Correct"),
            "U_distorted": sum(1 for r in sub if classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) == "Distorted"),
            "U_omitted": sum(1 for r in sub if classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) == "Omitted"),
        }

    # Fidelity breakdown for concepts actually rendered in E (non-omitted in E)
    non_omitted_E = [r for r in traj if classify_prefix(r["stage_E_summary_en"]["status"]) != "Omitted"]
    summary["non_omitted_in_E_count"] = len(non_omitted_E)
    summary["non_omitted_in_E_U_fidelity"] = dict(Counter(classify_prefix(r["stage_U_translation_ur"]["translation_fidelity"]) for r in non_omitted_E))
    summary["non_omitted_in_E_U_e2e"] = dict(Counter(classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) for r in non_omitted_E))

    for tid, rows in by_talk.items():
        summary["per_talk"][tid] = {
            "concepts": len(rows),
            "Technical": sum(1 for r in rows if r["concept_type"] == "Technical"),
            "Ordinary": sum(1 for r in rows if r["concept_type"] == "Ordinary"),
            "Critical": sum(1 for r in rows if r["criticality"] == "Critical"),
            "Supporting": sum(1 for r in rows if r["criticality"] == "Supporting"),
            "audio_verified": sum(1 for r in rows if r["stage_A_audio"]["verified_by_listening"]),
            "S_status": dict(Counter(classify_prefix(r["stage_S_asr"]["status"]) for r in rows)),
            "E_status": dict(Counter(classify_prefix(r["stage_E_summary_en"]["status"]) for r in rows)),
            "U_e2e": dict(Counter(classify_prefix(r["stage_U_translation_ur"]["end_to_end_correctness"]) for r in rows)),
            "propagated": sum(1 for r in rows if r["is_propagated"]),
        }

    wav_durations = {
        "myfXyntFYL": 277.03,
        "OiqEWDVtWk": 299.00,
        "JhbtCwcsWY": 357.54,
        "vrydRuOXbT": 358.27,
        "rxrToXvRyM": 425.81,
    }
    logged_asr = [r for r in runtimes if "asr_sec" in r]
    asr_sum_sec = sum(r["asr_sec"] for r in logged_asr)
    aud_sum_sec = sum(wav_durations[r["talk_id"]] for r in logged_asr)
    rtf_mean = asr_sum_sec / aud_sum_sec if aud_sum_sec else 0.0
    rtfs = {r["talk_id"]: round(r["asr_sec"] / wav_durations[r["talk_id"]], 2) for r in logged_asr}
    sum_logged = [r["summarise_sec"] for r in logged_asr if "summarise_sec" in r]
    trans_all = [r["translate_ur_sec"] for r in runtimes if "translate_ur_sec" in r]
    summary["runtime_projections"] = {
        "wav_durations_sec": wav_durations,
        "total_audio_sec": round(sum(wav_durations.values()), 2),
        "total_audio_min": round(sum(wav_durations.values()) / 60.0, 2),
        "logged_asr_talk_count": len(logged_asr),
        "logged_asr_rtfs": rtfs,
        "aggregate_asr_rtf_4talks": round(rtf_mean, 3),
        "projected_mit_ocw_26_64h_cpu_asr_hours": round(26.64 * rtf_mean, 2),
        "mean_summarise_sec_4talks": round(sum(sum_logged) / len(sum_logged), 2),
        "mean_translate_sec_5talks": round(sum(trans_all) / len(trans_all), 2),
    }

    out_path = ROOT / "annotations" / "pilot_metrics_summary.json"
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
