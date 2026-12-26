"""Canonical Stage C research evaluation schema, enums, and shared helpers."""

import csv
import hashlib
import json
from pathlib import Path
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parents[2]
STAGE_C_DIR = REPO_ROOT / "Phase2_StageC"
MANIFEST_PATH = STAGE_C_DIR / "stage_c_acquisition_manifest.json"
EVAL_DIR = STAGE_C_DIR / "evaluation"
TEMPLATES_DIR = EVAL_DIR / "templates"

PRE_REGISTERED_IRR_LECTURES = (
    "C03", "C05",
    "C08", "C10",
    "C13", "C15",
    "C18", "C20",
    "C23", "C25",
    "C28", "C30",
)

COURSE_ORDER = ("6.0001", "6.0002", "6.041", "18.404J", "RES.6-007", "6.003")
DOMAIN_ORDER = ("CS & Data Science", "Mathematics & Theory", "EE & Signal Processing")

CONCEPT_TYPES = ("Technical", "Ordinary")
CRITICALITY_LEVELS = ("Critical", "Supporting")

ASR_STATUSES = (
    "Preserved",
    "Distorted_Phonetic",
    "Distorted_Semantic",
    "Omitted",
    "Hallucinated",
)

SUMMARY_STATUSES = (
    "Preserved",
    "Partially_preserved",
    "Omitted",
    "Distorted",
    "Unsupported",
)

TRANSLATION_FIDELITY_LABELS = (
    "Faithful",
    "Terminology_Drift",
    "Mistranslated",
    "Omitted_in_T",
    "Untranslated_Copy",
    "N/A_Omitted_in_E",
)

TRANSLATION_FIDELITY_TRANSLATABLE = (
    "Faithful",
    "Terminology_Drift",
    "Mistranslated",
    "Omitted_in_T",
    "Untranslated_Copy",
)

END_TO_END_LABELS = (
    "Correct",
    "Partially_Correct",
    "Distorted_Meaning",
    "Omitted",
)

ERROR_ORIGIN_STAGES = (
    "None",
    "ASR",
    "Summarisation",
    "Translation",
    "Multiple_Compounded",
)

LEXICAL_ERROR_TYPES = (
    "None",
    "Polysemy_Calque",
    "Sentence_Omission",
    "Untranslated_Token",
    "Grammar_Agreement",
    "Polarity_Inversion",
    "Symbolic_Corruption",
    "Other",
)

BOOL_STRINGS = ("False", "True")

CONCEPT_INVENTORY_COLUMNS = (
    "concept_id",
    "lecture_id",
    "course",
    "domain_group",
    "chunk_index",
    "audio_timestamp",
    "category",
    "concept_type",
    "criticality",
    "concept",
    "source_evidence",
    "asr_provenance_flag",
    "asr_status",
)

RATER_ANNOTATION_FIELDS = (
    "summary_status",
    "summary_numerical_error",
    "hi_translation_fidelity",
    "hi_trans_num_polarity_error",
    "hi_lexical_error_type",
    "hi_end_to_end_correctness",
    "hi_error_origin_stage",
    "hi_is_propagated",
    "ur_translation_fidelity",
    "ur_trans_num_polarity_error",
    "ur_lexical_error_type",
    "ur_end_to_end_correctness",
    "ur_error_origin_stage",
    "ur_is_propagated",
    "notes",
)

CONTEXT_COLUMNS = (
    "rating_item_id",
    "concept_id",
    "lecture_id",
    "course",
    "domain_group",
    "chunk_index",
    "audio_timestamp",
    "category",
    "concept_type",
    "criticality",
    "target_concept",
    "asr_provenance_flag",
    "asr_status",
    "source_text",
    "summary_text",
    "translation_hi_text",
    "translation_ur_text",
)


def prefixed_columns(prefix: str) -> tuple[str, ...]:
    return tuple(f"{prefix}_{field}" for field in RATER_ANNOTATION_FIELDS)


RATER1_SHEET_COLUMNS = CONTEXT_COLUMNS + prefixed_columns("rater1")
RATER2_BLINDED_COLUMNS = CONTEXT_COLUMNS + (
    "permitted_summary_labels",
    "permitted_translation_labels",
    "permitted_e2e_labels",
) + prefixed_columns("rater2")

ADJUDICATION_COLUMNS = (
    CONTEXT_COLUMNS
    + ("disagreement_dimensions",)
    + prefixed_columns("rater1")
    + prefixed_columns("rater2")
    + prefixed_columns("adjudicated")
)

CONSOLIDATED_COLUMNS = (
    CONTEXT_COLUMNS
    + ("irr_subset", "label_source")
    + prefixed_columns("final")
    + prefixed_columns("rater1")
    + prefixed_columns("rater2")
    + prefixed_columns("adjudicated")
)

EVALUATION_PLAN_COLUMNS = (
    "lecture_id",
    "slug",
    "course",
    "domain_group",
    "lec_num",
    "lecture_title",
    "dur",
    "words",
    "primary_rater_assigned",
    "rater2_irr_assigned",
    "target_min_concepts",
    "target_max_concepts",
    "locked_concept_count",
)


def compute_chunks_sha256(chunks: Iterable[str]) -> str:
    """Compute canonical Stage A/B/C chunk list SHA-256."""
    return hashlib.sha256("\n<<<CHUNK>>>\n".join(chunks).encode("utf-8")).hexdigest()


def load_manifest_primary_lectures(manifest_path: Path = MANIFEST_PATH) -> list[dict]:
    """Return the 30 ordered primary lecture records from Stage C manifest."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    primary = [e for e in data["lectures"] if e["role"] == "primary"]
    if len(primary) != 30:
        raise AssertionError(f"Expected 30 primary lectures, got {len(primary)}")
    return primary


def write_csv_rows(path: Path, fieldnames: Iterable[str], rows: list[dict]) -> None:
    """Write UTF-8 BOM CSV with explicit header preservation even when rows is empty."""
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = list(fieldnames)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        if rows:
            writer.writerows(rows)


def read_csv_rows(path: Path) -> list[dict]:
    """Read UTF-8/UTF-8-BOM CSV records."""
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def normalize_bool_str(val: str) -> str:
    """Normalize boolean text strictly to 'True' or 'False'."""
    if isinstance(val, bool):
        return "True" if val else "False"
    s = str(val).strip().lower()
    if s in ("true", "1", "yes"):
        return "True"
    if s in ("false", "0", "no"):
        return "False"
    raise ValueError(f"Invalid boolean string: {val!r}")


def validate_annotation_fields(row: dict, prefix: str, require_nonempty: bool = True) -> list[str]:
    """Return validation error messages for one annotated record under prefix."""
    errors = []
    enum_checks = (
        ("summary_status", SUMMARY_STATUSES),
        ("summary_numerical_error", BOOL_STRINGS),
        ("hi_translation_fidelity", TRANSLATION_FIDELITY_LABELS),
        ("hi_trans_num_polarity_error", BOOL_STRINGS),
        ("hi_lexical_error_type", LEXICAL_ERROR_TYPES),
        ("hi_end_to_end_correctness", END_TO_END_LABELS),
        ("hi_error_origin_stage", ERROR_ORIGIN_STAGES),
        ("hi_is_propagated", BOOL_STRINGS),
        ("ur_translation_fidelity", TRANSLATION_FIDELITY_LABELS),
        ("ur_trans_num_polarity_error", BOOL_STRINGS),
        ("ur_lexical_error_type", LEXICAL_ERROR_TYPES),
        ("ur_end_to_end_correctness", END_TO_END_LABELS),
        ("ur_error_origin_stage", ERROR_ORIGIN_STAGES),
        ("ur_is_propagated", BOOL_STRINGS),
    )
    for suffix, allowed in enum_checks:
        col = f"{prefix}_{suffix}"
        val = row.get(col, "")
        if val == "" and not require_nonempty:
            continue
        if val not in allowed:
            errors.append(f"{row.get('rating_item_id', '?')}: invalid {col}={val!r}")

    for lang in ("hi", "ur"):
        sum_st = row.get(f"{prefix}_summary_status", "")
        tf = row.get(f"{prefix}_{lang}_translation_fidelity", "")
        e2e = row.get(f"{prefix}_{lang}_end_to_end_correctness", "")
        if sum_st == "Omitted" and tf and tf != "N/A_Omitted_in_E":
            errors.append(
                f"{row.get('rating_item_id', '?')}: {lang} translation_fidelity must be 'N/A_Omitted_in_E' when summary_status='Omitted' (got {tf!r})"
            )
        if tf == "N/A_Omitted_in_E" and e2e and e2e != "Omitted":
            errors.append(
                f"{row.get('rating_item_id', '?')}: {lang} end_to_end_correctness must be 'Omitted' when {lang}_translation_fidelity='N/A_Omitted_in_E'"
            )
    return errors
