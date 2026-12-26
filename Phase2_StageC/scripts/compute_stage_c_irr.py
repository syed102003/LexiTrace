"""Stage C inter-rater reliability (Cohen's kappa) and disagreement adjudication exporter."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path

from stage_c_schema import (
    ADJUDICATION_COLUMNS,
    BOOL_STRINGS,
    CONTEXT_COLUMNS,
    COURSE_ORDER,
    DOMAIN_ORDER,
    END_TO_END_LABELS,
    PRE_REGISTERED_IRR_LECTURES,
    SUMMARY_STATUSES,
    TRANSLATION_FIDELITY_LABELS,
    TRANSLATION_FIDELITY_TRANSLATABLE,
    prefixed_columns,
    read_csv_rows,
    validate_annotation_fields,
    write_csv_rows,
)

IRR_DIMENSIONS = (
    ("summary_status", SUMMARY_STATUSES, "nominal_5"),
    ("summary_numerical_error", BOOL_STRINGS, "binary"),
    ("hi_translation_fidelity", TRANSLATION_FIDELITY_LABELS, "nominal_6"),
    ("hi_trans_num_polarity_error", BOOL_STRINGS, "binary"),
    ("hi_end_to_end_correctness", END_TO_END_LABELS, "nominal_4"),
    ("ur_translation_fidelity", TRANSLATION_FIDELITY_LABELS, "nominal_6"),
    ("ur_trans_num_polarity_error", BOOL_STRINGS, "binary"),
    ("ur_end_to_end_correctness", END_TO_END_LABELS, "nominal_4"),
)

CORE_ADJUDICATION_FIELDS = (
    "summary_status",
    "summary_numerical_error",
    "hi_translation_fidelity",
    "hi_trans_num_polarity_error",
    "hi_end_to_end_correctness",
    "ur_translation_fidelity",
    "ur_trans_num_polarity_error",
    "ur_end_to_end_correctness",
)


def compute_cohens_kappa(labels_1: list[str], labels_2: list[str], categories: list[str] | tuple[str, ...]) -> dict:
    """Compute unweighted Cohen's kappa, Wald SE, clipped 95% CI, and confusion matrix."""
    if len(labels_1) != len(labels_2):
        raise ValueError("Label lists must have identical lengths.")
    n = len(labels_1)
    if n == 0:
        return {"n_items": 0, "cohens_kappa": None, "raw_agreement_pct": None}

    cats = list(categories)
    c1 = Counter(labels_1)
    c2 = Counter(labels_2)
    agree = sum(1 for a, b in zip(labels_1, labels_2) if a == b)
    p_o = agree / n
    p_e = sum((c1.get(k, 0) / n) * (c2.get(k, 0) / n) for k in cats)

    if abs(1.0 - p_e) < 1e-12:
        kappa = 1.0 if abs(p_o - 1.0) < 1e-12 else 0.0
        se_wald = None
        ci_clipped = None
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)
        se_wald = math.sqrt((p_o * (1.0 - p_o)) / (n * ((1.0 - p_e) ** 2)))
        ci_clipped = [
            max(-1.0, round(kappa - 1.96 * se_wald, 4)),
            min(1.0, round(kappa + 1.96 * se_wald, 4)),
        ]

    matrix = {r: {c: 0 for c in cats} for r in cats}
    for a, b in zip(labels_1, labels_2):
        matrix[a][b] += 1

    sparse_cats = [k for k in cats if c1.get(k, 0) < 5 or c2.get(k, 0) < 5]
    return {
        "n_items": n,
        "categories": cats,
        "raw_agreement_count": agree,
        "raw_agreement_pct": round(100.0 * p_o, 2),
        "raw_disagreement_count": n - agree,
        "raw_disagreement_pct": round(100.0 * (n - agree) / n, 2),
        "expected_chance_agreement": round(p_e, 6),
        "expected_agreement_pct": round(100.0 * p_e, 2),
        "cohens_kappa": round(kappa, 6),
        "approx_wald_se": round(se_wald, 6) if se_wald is not None else None,
        "approx_95pct_ci_clipped": ci_clipped,
        "rater1_marginals": {k: c1.get(k, 0) for k in cats},
        "rater2_marginals": {k: c2.get(k, 0) for k in cats},
        "sparse_categories_lt5": sparse_cats,
        "confusion_matrix": matrix,
    }


def compute_one_vs_rest_breakdown(labels_1: list[str], labels_2: list[str], categories: tuple[str, ...]) -> list[dict]:
    """Compute per-category binary kappa and sparse-marginal flags."""
    rows = []
    n = len(labels_1)
    for k in categories:
        b1 = ["YES" if x == k else "NO" for x in labels_1]
        b2 = ["YES" if x == k else "NO" for x in labels_2]
        res = compute_cohens_kappa(b1, b2, ("YES", "NO"))
        r1_c = sum(1 for x in labels_1 if x == k)
        r2_c = sum(1 for x in labels_2 if x == k)
        both = sum(1 for a, b in zip(labels_1, labels_2) if a == k and b == k)
        rows.append(
            {
                "category": k,
                "denominator": n,
                "rater1_count": r1_c,
                "rater2_count": r2_c,
                "both_agree_count": both,
                "one_vs_rest_raw_pct": res["raw_agreement_pct"],
                "one_vs_rest_kappa": res["cohens_kappa"],
                "insufficient_observations_flag": r1_c < 5 or r2_c < 5,
            }
        )
    return rows


def run_stage_c_irr(
    rater1_csv: Path,
    rater2_csv: Path,
    out_dir: Path,
    expected_irr_lectures: tuple[str, ...] = PRE_REGISTERED_IRR_LECTURES,
    enforce_all_12: bool = True,
) -> dict:
    """Validate paired IRR annotations, compute kappa metrics, and export disagreements."""
    r1_rows = read_csv_rows(rater1_csv)
    r2_rows = read_csv_rows(rater2_csv)

    r1_by_id = {r["rating_item_id"]: r for r in r1_rows}
    r2_by_id = {r["rating_item_id"]: r for r in r2_rows}
    if len(r1_by_id) != len(r1_rows) or len(r2_by_id) != len(r2_rows):
        raise ValueError("Duplicate rating_item_id detected in rater sheets.")

    irr_set = set(expected_irr_lectures)
    r1_irr = {rid: r for rid, r in r1_by_id.items() if r["lecture_id"] in irr_set}
    if set(r1_irr.keys()) != set(r2_by_id.keys()):
        raise ValueError("Mismatch between Rater 1 IRR subset IDs and Rater 2 blinded sheet IDs.")

    if enforce_all_12:
        covered_lecs = {r["lecture_id"] for r in r2_rows}
        if covered_lecs != irr_set:
            raise ValueError(f"Rater 2 must cover exact 12 IRR lectures; missing={sorted(irr_set - covered_lecs)}")
        by_course = Counter()
        seen_lecs = set()
        for r in r2_rows:
            if r["lecture_id"] not in seen_lecs:
                seen_lecs.add(r["lecture_id"])
                by_course[r["course"]] += 1
        if dict(by_course) != {c: 2 for c in COURSE_ORDER}:
            raise ValueError(f"IRR lectures not balanced 2 per course: {dict(by_course)}")

    val_errors = []
    paired_rows = []
    for rid in sorted(r2_by_id.keys()):
        r1 = r1_irr[rid]
        r2 = r2_by_id[rid]
        val_errors.extend(validate_annotation_fields(r1, "rater1", require_nonempty=True))
        val_errors.extend(validate_annotation_fields(r2, "rater2", require_nonempty=True))
        for col in ("concept_id", "lecture_id", "chunk_index", "target_concept"):
            if r1[col] != r2[col]:
                val_errors.append(f"{rid}: context mismatch on {col}")
        paired_rows.append((r1, r2))

    if val_errors:
        raise ValueError("Validation errors in paired IRR rows:\n" + "\n".join(val_errors[:20]))

    overall = {}
    for field, cats, scale in IRR_DIMENSIONS:
        l1 = [r1[f"rater1_{field}"] for r1, _ in paired_rows]
        l2 = [r2[f"rater2_{field}"] for _, r2 in paired_rows]
        res = compute_cohens_kappa(l1, l2, cats)
        res["scale"] = scale
        if len(cats) > 2:
            res["one_vs_rest"] = compute_one_vs_rest_breakdown(l1, l2, cats)
        overall[field] = res

    for lang in ("hi", "ur"):
        l1_sub, l2_sub = [], []
        for r1, r2 in paired_rows:
            v1 = r1[f"rater1_{lang}_translation_fidelity"]
            v2 = r2[f"rater2_{lang}_translation_fidelity"]
            if v1 in TRANSLATION_FIDELITY_TRANSLATABLE and v2 in TRANSLATION_FIDELITY_TRANSLATABLE:
                l1_sub.append(v1)
                l2_sub.append(v2)
        overall[f"{lang}_translation_fidelity_translatable_only"] = compute_cohens_kappa(
            l1_sub, l2_sub, TRANSLATION_FIDELITY_TRANSLATABLE
        )

    by_course_irr = {}
    for course in COURSE_ORDER:
        sub = [(r1, r2) for r1, r2 in paired_rows if r1["course"] == course]
        if sub:
            by_course_irr[course] = {
                "n_items": len(sub),
                "summary_status": compute_cohens_kappa(
                    [r1["rater1_summary_status"] for r1, _ in sub],
                    [r2["rater2_summary_status"] for _, r2 in sub],
                    SUMMARY_STATUSES,
                ),
                "hi_translation_fidelity": compute_cohens_kappa(
                    [r1["rater1_hi_translation_fidelity"] for r1, _ in sub],
                    [r2["rater2_hi_translation_fidelity"] for _, r2 in sub],
                    TRANSLATION_FIDELITY_LABELS,
                ),
                "ur_translation_fidelity": compute_cohens_kappa(
                    [r1["rater1_ur_translation_fidelity"] for r1, _ in sub],
                    [r2["rater2_ur_translation_fidelity"] for _, r2 in sub],
                    TRANSLATION_FIDELITY_LABELS,
                ),
            }

    by_domain_irr = {}
    for dom in DOMAIN_ORDER:
        sub = [(r1, r2) for r1, r2 in paired_rows if r1["domain_group"] == dom]
        if sub:
            by_domain_irr[dom] = {
                "n_items": len(sub),
                "summary_status": compute_cohens_kappa(
                    [r1["rater1_summary_status"] for r1, _ in sub],
                    [r2["rater2_summary_status"] for _, r2 in sub],
                    SUMMARY_STATUSES,
                ),
            }

    disagreement_rows = []
    adj_blank = {col: "" for col in prefixed_columns("adjudicated")}
    for r1, r2 in paired_rows:
        diffs = [
            f
            for f in CORE_ADJUDICATION_FIELDS
            if r1[f"rater1_{f}"] != r2[f"rater2_{f}"]
        ]
        if diffs:
            row = {col: r1[col] for col in CONTEXT_COLUMNS}
            row["disagreement_dimensions"] = "; ".join(diffs)
            for col in prefixed_columns("rater1"):
                row[col] = r1[col]
            for col in prefixed_columns("rater2"):
                row[col] = r2[col]
            row.update(adj_blank)
            disagreement_rows.append(row)

    out_dir.mkdir(parents=True, exist_ok=True)
    irr_json_p = out_dir / "stage_c_interrater_reliability.json"
    adj_csv_p = out_dir / "stage_c_adjudication_sheet.csv"

    report = {
        "metadata": {
            "rater1_csv": str(rater1_csv),
            "rater2_csv": str(rater2_csv),
            "total_paired_items": len(paired_rows),
            "irr_lectures": sorted({r1["lecture_id"] for r1, _ in paired_rows}),
            "disagreement_count": len(disagreement_rows),
        },
        "overall": overall,
        "by_course": by_course_irr,
        "by_domain_group": by_domain_irr,
    }
    irr_json_p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    write_csv_rows(adj_csv_p, ADJUDICATION_COLUMNS, disagreement_rows)
    return report


def run_stage_b_parity_check(stage_b_completed_csv: Path) -> dict:
    """Run compute_cohens_kappa on Stage B 98-item completed sheet for equivalence check."""
    rows = read_csv_rows(stage_b_completed_csv)
    st = compute_cohens_kappa(
        [r["rater1_status"] for r in rows],
        [r["rater2_status"] for r in rows],
        SUMMARY_STATUSES,
    )
    ne = compute_cohens_kappa(
        [r["rater1_numerical_error"] for r in rows],
        [r["rater2_numerical_error"] for r in rows],
        BOOL_STRINGS,
    )
    return {"n_items": len(rows), "status": st, "numerical_error": ne}


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute Stage C IRR and export disagreement adjudication sheet")
    parser.add_argument("--mode", choices=("stage-c", "stage-b"), default="stage-c")
    parser.add_argument("--rater1-csv", type=Path)
    parser.add_argument("--rater2-csv", type=Path)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--stage-b-csv", type=Path)
    parser.add_argument("--allow-partial-irr", action="store_true")
    args = parser.parse_args()

    if args.mode == "stage-b":
        if not args.stage_b_csv:
            raise SystemExit("--stage-b-csv required in stage-b mode")
        print(json.dumps(run_stage_b_parity_check(args.stage_b_csv), indent=2))
        return

    if not (args.rater1_csv and args.rater2_csv and args.out_dir):
        raise SystemExit("--rater1-csv, --rater2-csv, and --out-dir are required in stage-c mode")
    res = run_stage_c_irr(
        args.rater1_csv,
        args.rater2_csv,
        args.out_dir,
        enforce_all_12=not args.allow_partial_irr,
    )
    print(
        json.dumps(
            {
                "total_paired_items": res["metadata"]["total_paired_items"],
                "disagreement_count": res["metadata"]["disagreement_count"],
                "summary_kappa": res["overall"]["summary_status"]["cohens_kappa"],
                "hi_fidelity_kappa": res["overall"]["hi_translation_fidelity"]["cohens_kappa"],
                "ur_fidelity_kappa": res["overall"]["ur_translation_fidelity"]["cohens_kappa"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
