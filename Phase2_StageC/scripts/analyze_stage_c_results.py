"""Consolidate Stage C annotations and run course-clustered + Stage B-comparable analyses."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path

from stage_c_schema import (
    CONSOLIDATED_COLUMNS,
    CONTEXT_COLUMNS,
    COURSE_ORDER,
    DOMAIN_ORDER,
    END_TO_END_LABELS,
    ERROR_ORIGIN_STAGES,
    PRE_REGISTERED_IRR_LECTURES,
    RATER_ANNOTATION_FIELDS,
    SUMMARY_STATUSES,
    TRANSLATION_FIDELITY_LABELS,
    TRANSLATION_FIDELITY_TRANSLATABLE,
    prefixed_columns,
    read_csv_rows,
    validate_annotation_fields,
    write_csv_rows,
)

T_CRIT_95 = {1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706, 11: 2.2010, 29: 2.0452}

STAGE_B_BENCHMARK = {
    "source": "D:\\LexiTrace\\StageB\\results\\stage_b_consolidated_evaluation_report.md",
    "C4_Qwen25_1_5B_N49": {
        "denominator": 49,
        "Preserved_pct": 14.29,
        "Partially_preserved_pct": 46.94,
        "Combined_retained_pct": 61.22,
        "Omitted_pct": 10.20,
        "Distorted_pct": 26.53,
        "Unsupported_pct": 2.04,
        "Numerical_errors_pct": 14.29,
    },
    "C2_FLAN_T5_Large_N49": {
        "denominator": 49,
        "Preserved_pct": 16.33,
        "Partially_preserved_pct": 40.82,
        "Combined_retained_pct": 57.14,
        "Omitted_pct": 18.37,
        "Distorted_pct": 24.49,
        "Unsupported_pct": 0.00,
        "Numerical_errors_pct": 18.37,
    },
}


def rate_pct(num: int, den: int) -> float:
    return round(100.0 * num / den, 2) if den else 0.0


def exact_mcnemar_two_sided_p(b: int, c: int) -> float:
    """Compute exact two-sided McNemar binomial p-value for discordant counts (b, c)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p_tail = sum(math.comb(n, i) for i in range(k + 1)) * (0.5 ** n)
    return min(1.0, round(2.0 * p_tail, 6))


def summarize_summary_slice(rows: list[dict], prefix: str = "final") -> dict:
    """Compute Stage B-comparable English summary retention, corruption, and numeric rates."""
    den = len(rows)
    cnt = Counter(r[f"{prefix}_summary_status"] for r in rows)
    pres = cnt["Preserved"]
    part = cnt["Partially_preserved"]
    ret = pres + part
    omit = cnt["Omitted"]
    dist = cnt["Distorted"]
    unsup = cnt["Unsupported"]
    num_err = sum(1 for r in rows if r[f"{prefix}_summary_numerical_error"] == "True")
    return {
        "denominator": den,
        "counts": {
            "Preserved": pres,
            "Partially_preserved": part,
            "Combined_retained": ret,
            "Omitted": omit,
            "Distorted": dist,
            "Unsupported": unsup,
            "Total_corrupt": dist + unsup,
            "Numerical_errors": num_err,
        },
        "rates_pct": {
            "Preserved_pct": rate_pct(pres, den),
            "Partially_preserved_pct": rate_pct(part, den),
            "Combined_retained_pct": rate_pct(ret, den),
            "Omitted_pct": rate_pct(omit, den),
            "Distorted_pct": rate_pct(dist, den),
            "Unsupported_pct": rate_pct(unsup, den),
            "Total_corrupt_pct": rate_pct(dist + unsup, den),
            "Numerical_errors_pct": rate_pct(num_err, den),
        },
    }


def summarize_translation_slice(rows: list[dict], lang: str, prefix: str = "final") -> dict:
    """Compute stage-local translation fidelity, end-to-end correctness, and error propagation."""
    den_all = len(rows)
    tf_cnt = Counter(r[f"{prefix}_{lang}_translation_fidelity"] for r in rows)
    trans_rows = [r for r in rows if r[f"{prefix}_{lang}_translation_fidelity"] in TRANSLATION_FIDELITY_TRANSLATABLE]
    den_tr = len(trans_rows)

    e2e_cnt = Counter(r[f"{prefix}_{lang}_end_to_end_correctness"] for r in rows)
    orig_cnt = Counter(r[f"{prefix}_{lang}_error_origin_stage"] for r in rows)
    num_pol_all = sum(1 for r in rows if r[f"{prefix}_{lang}_trans_num_polarity_error"] == "True")
    num_pol_tr = sum(1 for r in trans_rows if r[f"{prefix}_{lang}_trans_num_polarity_error"] == "True")
    prop_cnt = sum(1 for r in rows if r[f"{prefix}_{lang}_is_propagated"] == "True")

    return {
        "denominator_all": den_all,
        "denominator_translatable": den_tr,
        "translation_fidelity_all_counts": {k: tf_cnt[k] for k in TRANSLATION_FIDELITY_LABELS},
        "translation_fidelity_translatable_pct": {
            k: rate_pct(tf_cnt[k], den_tr) for k in TRANSLATION_FIDELITY_TRANSLATABLE
        },
        "trans_num_polarity_error_all_count": num_pol_all,
        "trans_num_polarity_error_translatable_pct": rate_pct(num_pol_tr, den_tr),
        "end_to_end_counts": {k: e2e_cnt[k] for k in END_TO_END_LABELS},
        "end_to_end_pct": {k: rate_pct(e2e_cnt[k], den_all) for k in END_TO_END_LABELS},
        "error_origin_counts": {k: orig_cnt[k] for k in ERROR_ORIGIN_STAGES},
        "propagated_count": prop_cnt,
        "propagated_pct": rate_pct(prop_cnt, den_all),
    }


def course_clustered_ci(rows: list[dict], predicate) -> dict:
    """Estimate cluster-mean and 95% t-interval across k courses (df = k - 1)."""
    course_props = []
    per_course = {}
    for course in COURSE_ORDER:
        sub = [r for r in rows if r["course"] == course]
        if sub:
            prop = sum(1 for r in sub if predicate(r)) / len(sub)
            course_props.append(prop)
            per_course[course] = round(100.0 * prop, 2)

    k = len(course_props)
    if k == 0:
        return {"k_courses": 0}
    mean_p = sum(course_props) / k
    if k > 1:
        var = sum((x - mean_p) ** 2 for x in course_props) / (k - 1)
        se = math.sqrt(var / k)
        t_crit = T_CRIT_95.get(k - 1, 1.96)
        ci = [max(0.0, round(100.0 * (mean_p - t_crit * se), 2)), min(100.0, round(100.0 * (mean_p + t_crit * se), 2))]
        sd_pct = round(100.0 * math.sqrt(var), 2)
    else:
        ci = None
        sd_pct = None

    return {
        "k_courses": k,
        "df": k - 1,
        "cluster_mean_pct": round(100.0 * mean_p, 2),
        "between_course_sd_pct": sd_pct,
        "cluster_95pct_ci_pct": ci,
        "course_rates_pct": per_course,
    }


def consolidate_annotations(
    rater1_csv: Path,
    rater2_csv: Path | None,
    adjudication_csv: Path | None,
    irr_lectures: tuple[str, ...] = PRE_REGISTERED_IRR_LECTURES,
) -> list[dict]:
    """Merge Rater 1 (30 lectures), Rater 2 (12 IRR), and human adjudication without silent overwrites."""
    r1_rows = read_csv_rows(rater1_csv)
    r2_map = {r["rating_item_id"]: r for r in read_csv_rows(rater2_csv)} if rater2_csv and rater2_csv.is_file() else {}
    adj_map = {r["rating_item_id"]: r for r in read_csv_rows(adjudication_csv)} if adjudication_csv and adjudication_csv.is_file() else {}
    irr_set = set(irr_lectures)

    consolidated = []
    for r1 in r1_rows:
        rid = r1["rating_item_id"]
        err_r1 = validate_annotation_fields(r1, "rater1", require_nonempty=True)
        if err_r1:
            raise ValueError("\n".join(err_r1))

        in_irr = r1["lecture_id"] in irr_set
        r2 = r2_map.get(rid)
        adj = adj_map.get(rid)

        if in_irr and r2:
            err_r2 = validate_annotation_fields(r2, "rater2", require_nonempty=True)
            if err_r2:
                raise ValueError("\n".join(err_r2))
            if adj:
                err_adj = validate_annotation_fields(adj, "adjudicated", require_nonempty=True)
                if err_adj:
                    raise ValueError("\n".join(err_adj))
                src_prefix = "adjudicated"
                label_source = "adjudicated"
            else:
                for f in RATER_ANNOTATION_FIELDS[:-1]:
                    if r1[f"rater1_{f}"] != r2[f"rater2_{f}"]:
                        raise ValueError(f"{rid}: IRR disagreement on {f} missing from adjudication CSV")
                src_prefix = "rater1"
                label_source = "agreed_dual_rater"
        else:
            src_prefix = "rater1"
            label_source = "single_rater_only"

        out_row = {col: r1[col] for col in CONTEXT_COLUMNS}
        out_row["irr_subset"] = "True" if in_irr else "False"
        out_row["label_source"] = label_source
        for field in RATER_ANNOTATION_FIELDS:
            src_row = adj if src_prefix == "adjudicated" else r1
            out_row[f"final_{field}"] = src_row[f"{src_prefix}_{field}"]
        for col in prefixed_columns("rater1"):
            out_row[col] = r1[col]
        for col in prefixed_columns("rater2"):
            out_row[col] = r2[col] if r2 else ""
        for col in prefixed_columns("adjudicated"):
            out_row[col] = adj[col] if adj else ""
        consolidated.append(out_row)

    return consolidated


def analyze_stage_c(
    rater1_csv: Path,
    out_dir: Path,
    rater2_csv: Path | None = None,
    adjudication_csv: Path | None = None,
) -> dict:
    """Produce Stage C consolidated dataset, clustered statistics, and Stage B comparison."""
    rows = consolidate_annotations(rater1_csv, rater2_csv, adjudication_csv)

    overall_summary = summarize_summary_slice(rows)
    overall_hi = summarize_translation_slice(rows, "hi")
    overall_ur = summarize_translation_slice(rows, "ur")

    by_course = {
        c: {
            "summary": summarize_summary_slice(sub),
            "hi": summarize_translation_slice(sub, "hi"),
            "ur": summarize_translation_slice(sub, "ur"),
        }
        for c in COURSE_ORDER
        for sub in [[r for r in rows if r["course"] == c]]
        if sub
    }
    by_domain = {
        d: {
            "summary": summarize_summary_slice(sub),
            "hi": summarize_translation_slice(sub, "hi"),
            "ur": summarize_translation_slice(sub, "ur"),
        }
        for d in DOMAIN_ORDER
        for sub in [[r for r in rows if r["domain_group"] == d]]
        if sub
    }
    by_type = {t: summarize_summary_slice([r for r in rows if r["concept_type"] == t]) for t in ("Technical", "Ordinary")}
    by_crit = {c: summarize_summary_slice([r for r in rows if r["criticality"] == c]) for c in ("Critical", "Supporting")}

    translatable_both = [
        r
        for r in rows
        if r["final_hi_translation_fidelity"] in TRANSLATION_FIDELITY_TRANSLATABLE
        and r["final_ur_translation_fidelity"] in TRANSLATION_FIDELITY_TRANSLATABLE
    ]
    hi_only_faithful = sum(
        1
        for r in translatable_both
        if r["final_hi_translation_fidelity"] == "Faithful" and r["final_ur_translation_fidelity"] != "Faithful"
    )
    ur_only_faithful = sum(
        1
        for r in translatable_both
        if r["final_ur_translation_fidelity"] == "Faithful" and r["final_hi_translation_fidelity"] != "Faithful"
    )
    hi_only_e2e_ok = sum(
        1
        for r in rows
        if r["final_hi_end_to_end_correctness"] in ("Correct", "Partially_Correct")
        and r["final_ur_end_to_end_correctness"] not in ("Correct", "Partially_Correct")
    )
    ur_only_e2e_ok = sum(
        1
        for r in rows
        if r["final_ur_end_to_end_correctness"] in ("Correct", "Partially_Correct")
        and r["final_hi_end_to_end_correctness"] not in ("Correct", "Partially_Correct")
    )

    clustered_stats = {
        "note": "Lectures are nested inside k=6 MIT OCW courses; intervals use course-cluster means (df = k - 1).",
        "summary_retained_clustered": course_clustered_ci(
            rows, lambda r: r["final_summary_status"] in ("Preserved", "Partially_preserved")
        ),
        "summary_distorted_clustered": course_clustered_ci(
            rows, lambda r: r["final_summary_status"] == "Distorted"
        ),
        "summary_numerical_error_clustered": course_clustered_ci(
            rows, lambda r: r["final_summary_numerical_error"] == "True"
        ),
        "paired_hi_vs_ur_faithful_translatable": {
            "n_paired": len(translatable_both),
            "hi_only_faithful": hi_only_faithful,
            "ur_only_faithful": ur_only_faithful,
            "exact_mcnemar_two_sided_p": exact_mcnemar_two_sided_p(hi_only_faithful, ur_only_faithful),
        },
        "paired_hi_vs_ur_e2e_correct_or_partial": {
            "n_paired": len(rows),
            "hi_only_ok": hi_only_e2e_ok,
            "ur_only_ok": ur_only_e2e_ok,
            "exact_mcnemar_two_sided_p": exact_mcnemar_two_sided_p(hi_only_e2e_ok, ur_only_e2e_ok),
        },
    }

    report = {
        "metadata": {
            "total_concepts": len(rows),
            "lectures_covered": len({r["lecture_id"] for r in rows}),
            "label_source_counts": dict(Counter(r["label_source"] for r in rows)),
        },
        "overall_summary_en": overall_summary,
        "overall_translation_hi": overall_hi,
        "overall_translation_ur": overall_ur,
        "by_course": by_course,
        "by_domain_group": by_domain,
        "by_concept_type": by_type,
        "by_criticality": by_crit,
        "clustered_statistical_analysis": clustered_stats,
        "stage_b_comparison": {
            "stage_c_qwen_english": overall_summary["rates_pct"],
            **STAGE_B_BENCHMARK,
        },
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    cons_csv = out_dir / "stage_c_consolidated_items.csv"
    res_json = out_dir / "stage_c_evaluation_results.json"
    write_csv_rows(cons_csv, CONSOLIDATED_COLUMNS, rows)
    res_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def run_stage_b_consolidation_check(stage_b_consolidated_csv: Path) -> dict:
    """Verify summarize_summary_slice reproduces Stage B C4/C2 published rates."""
    raw = read_csv_rows(stage_b_consolidated_csv)
    out = {}
    for cond in ("C2", "C4"):
        sub = [
            {
                "final_summary_status": r["final_status"],
                "final_summary_numerical_error": r["final_numerical_error"],
            }
            for r in raw
            if r["true_condition"] == cond
        ]
        out[cond] = summarize_summary_slice(sub)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze consolidated Stage C annotations with course-clustered stats")
    parser.add_argument("--mode", choices=("stage-c", "stage-b-check"), default="stage-c")
    parser.add_argument("--rater1-csv", type=Path)
    parser.add_argument("--rater2-csv", type=Path)
    parser.add_argument("--adjudication-csv", type=Path)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--stage-b-consolidated-csv", type=Path)
    args = parser.parse_args()

    if args.mode == "stage-b-check":
        if not args.stage_b_consolidated_csv:
            raise SystemExit("--stage-b-consolidated-csv required")
        print(json.dumps(run_stage_b_consolidation_check(args.stage_b_consolidated_csv), indent=2))
        return

    if not (args.rater1_csv and args.out_dir):
        raise SystemExit("--rater1-csv and --out-dir required")
    res = analyze_stage_c(args.rater1_csv, args.out_dir, args.rater2_csv, args.adjudication_csv)
    print(json.dumps(res["overall_summary_en"], indent=2))


if __name__ == "__main__":
    main()
