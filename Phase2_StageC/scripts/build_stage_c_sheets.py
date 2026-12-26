"""Build Stage C Rater 1 (30 lectures) and blinded Rater 2 IRR (12 stratified lectures) sheets."""

import argparse
from collections import Counter
import json
from pathlib import Path

from stage_c_schema import (
    ASR_STATUSES,
    CONCEPT_INVENTORY_COLUMNS,
    CONCEPT_TYPES,
    COURSE_ORDER,
    CRITICALITY_LEVELS,
    END_TO_END_LABELS,
    MANIFEST_PATH,
    PRE_REGISTERED_IRR_LECTURES,
    RATER1_SHEET_COLUMNS,
    RATER2_BLINDED_COLUMNS,
    SUMMARY_STATUSES,
    TRANSLATION_FIDELITY_LABELS,
    load_manifest_primary_lectures,
    prefixed_columns,
    read_csv_rows,
    write_csv_rows,
)


def validate_concept_inventory(
    inventory_rows: list[dict],
    primary_lectures: list[dict],
    enforce_all_30: bool = True,
) -> dict[str, dict]:
    """Validate pre-locked concept inventory rows against manifest and enums."""
    if not inventory_rows:
        raise ValueError("Concept inventory is empty.")

    primary_map = {e["lecture_id"]: e for e in primary_lectures}
    seen_ids = set()
    by_lecture = Counter()

    for row in inventory_rows:
        for col in CONCEPT_INVENTORY_COLUMNS:
            if row.get(col, "") == "":
                raise ValueError(f"Missing required column {col!r} in concept {row.get('concept_id', '?')}")

        cid = row["concept_id"]
        lid = row["lecture_id"]
        if cid in seen_ids:
            raise ValueError(f"Duplicate concept_id: {cid}")
        seen_ids.add(cid)

        if lid not in primary_map:
            raise ValueError(f"{cid}: unknown primary lecture_id {lid!r}")
        if row["course"] != primary_map[lid]["code"]:
            raise ValueError(f"{cid}: course {row['course']!r} != {primary_map[lid]['code']!r}")
        if row["domain_group"] != primary_map[lid]["domain_group"]:
            raise ValueError(f"{cid}: domain_group {row['domain_group']!r} != {primary_map[lid]['domain_group']!r}")
        if row["concept_type"] not in CONCEPT_TYPES:
            raise ValueError(f"{cid}: invalid concept_type {row['concept_type']!r}")
        if row["criticality"] not in CRITICALITY_LEVELS:
            raise ValueError(f"{cid}: invalid criticality {row['criticality']!r}")
        if row["asr_status"] not in ASR_STATUSES:
            raise ValueError(f"{cid}: invalid asr_status {row['asr_status']!r}")

        int(row["chunk_index"])
        by_lecture[lid] += 1

    if enforce_all_30 and set(by_lecture.keys()) != set(primary_map.keys()):
        missing = sorted(set(primary_map.keys()) - set(by_lecture.keys()))
        raise ValueError(f"Concept inventory missing primary lectures: {missing}")

    return primary_map


def load_lecture_chunk_outputs(lecture_dir: Path) -> dict[int, dict]:
    """Load English summary, Hindi translation, and Urdu translation chunk maps read-only."""
    sum_data = json.loads((lecture_dir / "summary_en.json").read_text(encoding="utf-8"))
    hi_data = json.loads((lecture_dir / "translation_hi.json").read_text(encoding="utf-8"))
    ur_data = json.loads((lecture_dir / "translation_ur.json").read_text(encoding="utf-8"))

    sum_map = {c["index"]: c for c in sum_data["chunks"]}
    hi_map = {c["index"]: c for c in hi_data["chunks"]}
    ur_map = {c["index"]: c for c in ur_data["chunks"]}

    merged = {}
    for idx, sc in sum_map.items():
        if idx not in hi_map or idx not in ur_map:
            raise ValueError(f"{lecture_dir.name}: missing translation chunk {idx}")
        notes_en = sc["notes"]
        if hi_map[idx]["english_notes"] != notes_en or ur_map[idx]["english_notes"] != notes_en:
            raise ValueError(f"{lecture_dir.name}: english_notes parity failure at chunk {idx}")
        merged[idx] = {
            "source_text": sc["source_text"],
            "summary_text": notes_en,
            "translation_hi_text": hi_map[idx]["translation"],
            "translation_ur_text": ur_map[idx]["translation"],
        }
    return merged


def build_rater_sheets(
    concept_inventory_csv: Path,
    lectures_root: Path,
    out_dir: Path,
    manifest_path: Path = MANIFEST_PATH,
    irr_lecture_ids: tuple[str, ...] = PRE_REGISTERED_IRR_LECTURES,
    enforce_all_30: bool = True,
) -> dict:
    """Create Rater 1 (30 lectures) and strictly blinded Rater 2 IRR (12 lectures) sheets."""
    primary = load_manifest_primary_lectures(manifest_path)
    primary_map = {e["lecture_id"]: e for e in primary}

    irr_set = set(irr_lecture_ids)
    irr_course_counts = Counter(primary_map[lid]["code"] for lid in irr_set)
    if len(irr_set) != 12 or dict(irr_course_counts) != {c: 2 for c in COURSE_ORDER}:
        raise ValueError(f"IRR lectures must contain 2 per course (12 total), got {dict(irr_course_counts)}")

    inv_rows = read_csv_rows(concept_inventory_csv)
    validate_concept_inventory(inv_rows, primary, enforce_all_30=enforce_all_30)

    outputs_cache = {}
    for lid in {r["lecture_id"] for r in inv_rows}:
        outputs_cache[lid] = load_lecture_chunk_outputs(lectures_root / primary_map[lid]["slug"])

    r1_rows = []
    r2_rows = []
    r1_blank = {col: "" for col in prefixed_columns("rater1")}
    r2_blank = {col: "" for col in prefixed_columns("rater2")}
    perm_meta = {
        "permitted_summary_labels": " | ".join(SUMMARY_STATUSES),
        "permitted_translation_labels": " | ".join(TRANSLATION_FIDELITY_LABELS),
        "permitted_e2e_labels": " | ".join(END_TO_END_LABELS),
    }

    for inv in inv_rows:
        lid = inv["lecture_id"]
        idx = int(inv["chunk_index"])
        chunk_map = outputs_cache[lid]
        if idx not in chunk_map:
            raise ValueError(f"{inv['concept_id']}: chunk_index {idx} missing in {lid}")
        texts = chunk_map[idx]
        base = {
            "rating_item_id": inv["concept_id"],
            "concept_id": inv["concept_id"],
            "lecture_id": lid,
            "course": inv["course"],
            "domain_group": inv["domain_group"],
            "chunk_index": idx,
            "audio_timestamp": inv["audio_timestamp"],
            "category": inv["category"],
            "concept_type": inv["concept_type"],
            "criticality": inv["criticality"],
            "target_concept": inv["concept"],
            "asr_provenance_flag": inv["asr_provenance_flag"],
            "asr_status": inv["asr_status"],
            "source_text": texts["source_text"],
            "summary_text": texts["summary_text"],
            "translation_hi_text": texts["translation_hi_text"],
            "translation_ur_text": texts["translation_ur_text"],
        }
        r1_rows.append({**base, **r1_blank})
        if lid in irr_set:
            r2_rows.append({**base, **perm_meta, **r2_blank})

    out_dir.mkdir(parents=True, exist_ok=True)
    r1_path = out_dir / "stage_c_rater1_annotation_sheet.csv"
    r2_path = out_dir / "stage_c_rater2_irr_blinded_sheet.csv"
    write_csv_rows(r1_path, RATER1_SHEET_COLUMNS, r1_rows)
    write_csv_rows(r2_path, RATER2_BLINDED_COLUMNS, r2_rows)

    return {
        "rater1_sheet": str(r1_path),
        "rater1_items": len(r1_rows),
        "rater2_blinded_sheet": str(r2_path),
        "rater2_items": len(r2_rows),
        "irr_lectures": sorted(irr_set),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Stage C Rater 1 and blinded Rater 2 IRR CSV sheets")
    parser.add_argument("--concept-inventory", type=Path, required=True)
    parser.add_argument("--lectures-root", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    args = parser.parse_args()
    summary = build_rater_sheets(args.concept_inventory, args.lectures_root, args.out_dir, manifest_path=args.manifest)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
