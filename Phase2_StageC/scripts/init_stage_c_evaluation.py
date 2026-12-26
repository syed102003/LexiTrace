"""Generate Stage C evaluation JSON schema and CSV templates from the locked manifest."""

from collections import Counter
import json
from pathlib import Path

from stage_c_schema import (
    ADJUDICATION_COLUMNS,
    ASR_STATUSES,
    BOOL_STRINGS,
    CONCEPT_INVENTORY_COLUMNS,
    CONCEPT_TYPES,
    CONSOLIDATED_COLUMNS,
    COURSE_ORDER,
    CRITICALITY_LEVELS,
    DOMAIN_ORDER,
    END_TO_END_LABELS,
    EVALUATION_PLAN_COLUMNS,
    EVAL_DIR,
    ERROR_ORIGIN_STAGES,
    LEXICAL_ERROR_TYPES,
    MANIFEST_PATH,
    PRE_REGISTERED_IRR_LECTURES,
    RATER1_SHEET_COLUMNS,
    RATER2_BLINDED_COLUMNS,
    SUMMARY_STATUSES,
    TEMPLATES_DIR,
    TRANSLATION_FIDELITY_LABELS,
    TRANSLATION_FIDELITY_TRANSLATABLE,
    load_manifest_primary_lectures,
    write_csv_rows,
)


def build_schema_payload(primary_lectures: list[dict]) -> dict:
    """Construct canonical machine-readable Stage C evaluation schema."""
    irr_set = set(PRE_REGISTERED_IRR_LECTURES)
    irr_by_course = Counter(e["code"] for e in primary_lectures if e["lecture_id"] in irr_set)
    if dict(irr_by_course) != {c: 2 for c in COURSE_ORDER}:
        raise AssertionError(f"Stratified IRR must select 2 per course: {irr_by_course}")

    return {
        "schema_version": "1.0",
        "stage": "Phase2_StageC_Evaluation",
        "manifest_reference": str(MANIFEST_PATH),
        "comparability_basis": "Preserves Stage B 5-category summary taxonomy, binary numerical_error, Cohen's kappa IRR, and adjudication governance while adding Pilot-derived ASR attribution and separate Hindi/Urdu translation fidelity.",
        "study_design": {
            "total_primary_lectures": len(primary_lectures),
            "courses": list(COURSE_ORDER),
            "lectures_per_course": 5,
            "domain_groups": list(DOMAIN_ORDER),
            "lectures_per_domain": 10,
            "primary_rater_lecture_ids": [e["lecture_id"] for e in primary_lectures],
            "rater2_irr_lecture_ids": list(PRE_REGISTERED_IRR_LECTURES),
            "rater2_irr_stratification": {
                "rule": "2 stratified lectures per course (course midpoint + late-course slot across all 6 courses)",
                "total_irr_lectures": len(PRE_REGISTERED_IRR_LECTURES),
                "counts_by_course": dict(irr_by_course),
            },
            "target_concepts_per_lecture": {"min": 8, "max": 12},
        },
        "enums": {
            "concept_type": list(CONCEPT_TYPES),
            "criticality": list(CRITICALITY_LEVELS),
            "asr_status": list(ASR_STATUSES),
            "summary_status": list(SUMMARY_STATUSES),
            "translation_fidelity_all": list(TRANSLATION_FIDELITY_LABELS),
            "translation_fidelity_translatable": list(TRANSLATION_FIDELITY_TRANSLATABLE),
            "end_to_end_correctness": list(END_TO_END_LABELS),
            "error_origin_stage": list(ERROR_ORIGIN_STAGES),
            "lexical_error_type": list(LEXICAL_ERROR_TYPES),
            "boolean_labels": list(BOOL_STRINGS),
        },
        "columns": {
            "concept_inventory": list(CONCEPT_INVENTORY_COLUMNS),
            "rater1_sheet": list(RATER1_SHEET_COLUMNS),
            "rater2_irr_blinded_sheet": list(RATER2_BLINDED_COLUMNS),
            "adjudication_sheet": list(ADJUDICATION_COLUMNS),
            "consolidated_sheet": list(CONSOLIDATED_COLUMNS),
            "evaluation_plan": list(EVALUATION_PLAN_COLUMNS),
        },
    }


def generate_evaluation_artifacts(
    manifest_path: Path = MANIFEST_PATH,
    eval_dir: Path = EVAL_DIR,
    templates_dir: Path = TEMPLATES_DIR,
) -> dict:
    """Write schema JSON and empty CSV templates without touching research outputs."""
    primary_lectures = load_manifest_primary_lectures(manifest_path)
    irr_set = set(PRE_REGISTERED_IRR_LECTURES)

    schema_path = eval_dir / "stage_c_evaluation_schema.json"
    eval_dir.mkdir(parents=True, exist_ok=True)
    schema_payload = build_schema_payload(primary_lectures)
    schema_path.write_text(json.dumps(schema_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    plan_rows = [
        {
            "lecture_id": e["lecture_id"],
            "slug": e["slug"],
            "course": e["code"],
            "domain_group": e["domain_group"],
            "lec_num": e["lec_num"],
            "lecture_title": e["lecture_title"],
            "dur": e["dur"],
            "words": e["words"],
            "primary_rater_assigned": "True",
            "rater2_irr_assigned": "True" if e["lecture_id"] in irr_set else "False",
            "target_min_concepts": 8,
            "target_max_concepts": 12,
            "locked_concept_count": "",
        }
        for e in primary_lectures
    ]

    templates_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "schema_json": str(schema_path),
        "evaluation_plan_csv": str(templates_dir / "stage_c_lecture_evaluation_plan.csv"),
        "concept_inventory_template_csv": str(templates_dir / "stage_c_concept_inventory_template.csv"),
        "rater1_template_csv": str(templates_dir / "stage_c_rater1_annotation_template.csv"),
        "rater2_irr_blinded_template_csv": str(templates_dir / "stage_c_rater2_irr_blinded_template.csv"),
        "adjudication_template_csv": str(templates_dir / "stage_c_adjudication_template.csv"),
    }

    write_csv_rows(Path(files["evaluation_plan_csv"]), EVALUATION_PLAN_COLUMNS, plan_rows)
    write_csv_rows(Path(files["concept_inventory_template_csv"]), CONCEPT_INVENTORY_COLUMNS, [])
    write_csv_rows(Path(files["rater1_template_csv"]), RATER1_SHEET_COLUMNS, [])
    write_csv_rows(Path(files["rater2_irr_blinded_template_csv"]), RATER2_BLINDED_COLUMNS, [])
    write_csv_rows(Path(files["adjudication_template_csv"]), ADJUDICATION_COLUMNS, [])
    return files


def main() -> None:
    files = generate_evaluation_artifacts()
    print(json.dumps({"status": "CREATED", "files": files}, indent=2))


if __name__ == "__main__":
    main()
