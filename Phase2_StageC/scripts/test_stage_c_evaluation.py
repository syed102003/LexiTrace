"""Unit and Stage B parity tests for Stage C research evaluation infrastructure."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from analyze_stage_c_results import (
    analyze_stage_c,
    exact_mcnemar_two_sided_p,
    run_stage_b_consolidation_check,
)
from audit_stage_c_telemetry import (
    audit_single_lecture,
    detect_repetition_signal_legacy_regex,
    detect_repetition_signal_unicode,
    run_telemetry_audit,
    tokenize_unicode_words,
)
from build_stage_c_sheets import build_rater_sheets
from compute_stage_c_irr import run_stage_b_parity_check, run_stage_c_irr
from init_stage_c_evaluation import generate_evaluation_artifacts
from stage_c_schema import (
    ADJUDICATION_COLUMNS,
    CONCEPT_INVENTORY_COLUMNS,
    EVALUATION_PLAN_COLUMNS,
    MANIFEST_PATH,
    PRE_REGISTERED_IRR_LECTURES,
    RATER1_SHEET_COLUMNS,
    RATER2_BLINDED_COLUMNS,
    compute_chunks_sha256,
    load_manifest_primary_lectures,
    read_csv_rows,
    write_csv_rows,
)

STAGE_B_COMPLETED_CSV = Path(r"D:\LexiTrace\StageB\results\stage_b_dual_rater_annotation_sheet_completed.csv")
STAGE_B_CONSOLIDATED_CSV = Path(r"D:\LexiTrace\StageB\results\stage_b_consolidated_98_items.csv")
STAGE_A_QWEN_SUMMARY = Path(r"D:\LexiTrace\Calibration\6.0002_L04_Stochastic_Thinking\results\6.0002_L04\cond4_qwen25_1_5b_instruct\summary_en.json")
STAGE_A_HI_TRANS = Path(r"D:\LexiTrace\Pipeline_Freeze\smoke_test_stage_a_qwen_nllb_hi\translation_hi.json")
STAGE_A_UR_TRANS = Path(r"D:\LexiTrace\Pipeline_Freeze\smoke_test_stage_a_qwen_nllb_ur\translation_ur.json")


def build_synthetic_stage_c_fixture(base_dir: Path, concepts_per_lecture: int = 8) -> dict:
    """Create synthetic 30-lecture JSON outputs and locked concept inventory in temp dir."""
    primary = load_manifest_primary_lectures(MANIFEST_PATH)
    lectures_root = base_dir / "lectures"
    inv_rows = []

    for m_idx, meta in enumerate(primary):
        ldir = lectures_root / meta["slug"]
        ldir.mkdir(parents=True, exist_ok=True)
        chunks = [f"Chunk {c} technical source content for {meta['lecture_id']} ({meta['code']})." for c in range(concepts_per_lecture)]
        sha = compute_chunks_sha256(chunks)

        (ldir / "asr.json").write_text(json.dumps({"text": " ".join(chunks)}), encoding="utf-8")
        (ldir / "chunks_input.json").write_text(
            json.dumps({"chunks": chunks, "inputs_sha256": sha}), encoding="utf-8"
        )
        sum_chunks = [
            {
                "index": i,
                "source_text": s,
                "notes": (
                    f"- Technical concept summary {i} for lecture {meta['lecture_id']} "
                    f"covering definitions, equations, variables, assumptions, and analytical examples carefully."
                ),
                "input_tokens": 200,
                "output_tokens": 40,
                "hit_max_new_tokens": False,
                "natural_eos": True,
            }
            for i, s in enumerate(chunks)
        ]
        if m_idx == 0:
            sum_chunks[1]["notes"] = "loop token " * 20
        hi_chunks = [
            {
                "index": i,
                "english_notes": c["notes"],
                "translation": (
                    f"तकनीकी अवधारणा सारांश {i} व्याख्यान {meta['lecture_id']} के लिए परिभाषाओं समीकरणों चर मान्यताओं और विश्लेषणात्मक उदाहरणों का स्पष्ट विवरण प्रस्तुत करता है।"
                ),
                "input_tokens": 35,
                "output_tokens": 45,
                "hit_max_new_tokens": False,
                "natural_eos": True,
            }
            for i, c in enumerate(sum_chunks)
        ]
        ur_chunks = [
            {
                "index": i,
                "english_notes": c["notes"],
                "translation": (
                    f"تکنیکی تصور خلاصہ {i} لیکچر {meta['lecture_id']} کے لیے تعریفوں مساواتوں متغیرات مفروضات اور تجزیاتی مثالوں کی واضح وضاحت پیش کرتا ہے۔"
                ),
                "input_tokens": 35,
                "output_tokens": 48,
                "hit_max_new_tokens": False,
                "natural_eos": True,
            }
            for i, c in enumerate(sum_chunks)
        ]
        if m_idx == 1:
            hi_chunks[0]["translation"] = "बहुत छोटा नोट"
            hi_chunks[0]["output_tokens"] = 513
            hi_chunks[0]["hit_max_new_tokens"] = True
            hi_chunks[0]["natural_eos"] = False
            ur_chunks[1]["translation"] = "مختصر ترجمہ"
            ur_chunks[1]["output_tokens"] = 513
            ur_chunks[1]["hit_max_new_tokens"] = True
            ur_chunks[1]["natural_eos"] = False

        (ldir / "summary_en.json").write_text(json.dumps({"chunks": sum_chunks}), encoding="utf-8")
        (ldir / "translation_hi.json").write_text(json.dumps({"chunks": hi_chunks}, ensure_ascii=False), encoding="utf-8")
        (ldir / "translation_ur.json").write_text(json.dumps({"chunks": ur_chunks}, ensure_ascii=False), encoding="utf-8")
        (ldir / "execution_log.json").write_text(json.dumps({"status": "COMPLETED"}), encoding="utf-8")

        for i in range(concepts_per_lecture):
            inv_rows.append(
                {
                    "concept_id": f"{meta['lecture_id']}_C{i+1:02d}",
                    "lecture_id": meta["lecture_id"],
                    "course": meta["code"],
                    "domain_group": meta["domain_group"],
                    "chunk_index": i,
                    "audio_timestamp": f"00:{i*3:02d}:00-00:{i*3+1:02d}:00",
                    "category": "Definition" if i % 2 == 0 else "Equation",
                    "concept_type": "Technical" if i < 6 else "Ordinary",
                    "criticality": "Critical" if i < 5 else "Supporting",
                    "concept": f"Locked concept {i+1} in {meta['lecture_id']}",
                    "source_evidence": chunks[i],
                    "asr_provenance_flag": "Clean ASR" if i != 2 else "ASR_VERIFICATION_REQUIRED: test span",
                    "asr_status": "Preserved" if i != 2 else "Distorted_Phonetic",
                }
            )

    inv_path = base_dir / "concept_inventory.csv"
    write_csv_rows(inv_path, CONCEPT_INVENTORY_COLUMNS, inv_rows)
    return {"lectures_root": lectures_root, "inventory_csv": inv_path, "primary": primary}


class TestStageCEvaluationInfrastructure(unittest.TestCase):
    def test_01_generated_templates_and_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            files = generate_evaluation_artifacts(
                manifest_path=MANIFEST_PATH,
                eval_dir=tpath / "eval",
                templates_dir=tpath / "templates",
            )
            schema = json.loads(Path(files["schema_json"]).read_text(encoding="utf-8"))
            self.assertEqual(schema["study_design"]["total_primary_lectures"], 30)
            self.assertEqual(schema["study_design"]["rater2_irr_stratification"]["total_irr_lectures"], 12)
            self.assertEqual(
                set(schema["enums"]["summary_status"]),
                {"Preserved", "Partially_preserved", "Omitted", "Distorted", "Unsupported"},
            )
            self.assertEqual(
                set(schema["enums"]["translation_fidelity_all"]),
                {"Faithful", "Terminology_Drift", "Mistranslated", "Omitted_in_T", "Untranslated_Copy", "N/A_Omitted_in_E"},
            )

            plan_rows = read_csv_rows(Path(files["evaluation_plan_csv"]))
            self.assertEqual(len(plan_rows), 30)
            self.assertEqual(list(plan_rows[0].keys()), list(EVALUATION_PLAN_COLUMNS))
            irr_rows = [r for r in plan_rows if r["rater2_irr_assigned"] == "True"]
            self.assertEqual(len(irr_rows), 12)
            for course in ("6.0001", "6.0002", "6.041", "18.404J", "RES.6-007", "6.003"):
                self.assertEqual(sum(1 for r in irr_rows if r["course"] == course), 2)

            self.assertEqual(read_csv_rows(Path(files["concept_inventory_template_csv"])), [])
            self.assertEqual(read_csv_rows(Path(files["rater1_template_csv"])), [])
            self.assertEqual(read_csv_rows(Path(files["rater2_irr_blinded_template_csv"])), [])
            self.assertEqual(read_csv_rows(Path(files["adjudication_template_csv"])), [])

    def test_02_telemetry_audit_synthetic_and_readonly_stage_a_smoke(self):
        devanagari_normal = (
            "कंप्यूटर केवल वही करता है जो उसे कहा जाता है और प्रोग्रामिंग में कंप्यूटर के लिए निर्देश लिखने की प्रक्रिया शामिल है "
            "जिससे डेटा प्रकार मान संचालन अभिव्यक्तियाँ वस्तुएँ और निष्पादन प्रवाह स्पष्ट रूप से परिभाषित होते हैं।"
        )
        self.assertIn("कंप्यूटर", tokenize_unicode_words(devanagari_normal))
        self.assertIn("परिभाषित", tokenize_unicode_words(devanagari_normal))
        self.assertFalse(detect_repetition_signal_unicode(devanagari_normal))

        devanagari_loop = ("डेटा प्रकार मान उदाहरण " * 4).strip() + "।"
        self.assertTrue(detect_repetition_signal_unicode(devanagari_loop))

        devanagari_matra_artifact = (
            "की और को का के से में है हैं कि पर ने ही तो भी या ये वह वो थे थी था यह सभी नियम क्रम रूप नाम काम मान ज्ञान ध्यान"
        )
        self.assertFalse(detect_repetition_signal_unicode(devanagari_matra_artifact))
        _ = detect_repetition_signal_legacy_regex(devanagari_normal)

        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            fix = build_synthetic_stage_c_fixture(tpath, concepts_per_lecture=4)
            out_dir = tpath / "telemetry_out"
            rep = run_telemetry_audit(fix["lectures_root"], out_dir, require_media_stat=False, output_suffix="_v2")
            self.assertEqual(rep["report_version"], "v2")
            self.assertEqual(rep["total_lectures"], 30)
            self.assertEqual(rep["structural_passed"], 30)
            self.assertEqual(rep["total_chunks"], 120)
            self.assertEqual(rep["lectures"][0]["summary_en_rep_flagged_chunks"], 1)
            cs = rep["corpus_summary"]
            self.assertEqual(cs["affected_chunk_ids"]["translation_hi_short_le15w"], ["C02#00"])
            self.assertEqual(cs["affected_chunk_ids"]["translation_hi_missing_punct"], ["C02#00"])
            self.assertEqual(cs["affected_chunk_ids"]["translation_hi_hit_max_new_tokens"], ["C02#00"])
            self.assertEqual(cs["affected_chunk_ids"]["translation_hi_non_eos"], ["C02#00"])
            self.assertEqual(cs["affected_chunk_ids"]["translation_ur_short_le15w"], ["C02#01"])
            self.assertEqual(cs["affected_chunk_ids"]["translation_ur_missing_punct"], ["C02#01"])
            self.assertEqual(cs["affected_chunk_ids"]["translation_ur_hit_max_new_tokens"], ["C02#01"])
            self.assertEqual(cs["affected_chunk_ids"]["translation_ur_non_eos"], ["C02#01"])
            for p_str in rep["generated_files"].values():
                self.assertTrue(Path(p_str).is_file())

            c01_dir = fix["lectures_root"] / fix["primary"][0]["slug"]
            hi_obj = json.loads((c01_dir / "translation_hi.json").read_text(encoding="utf-8"))
            hi_obj["chunks"][0]["english_notes"] = "TAMPERED"
            (c01_dir / "translation_hi.json").write_text(json.dumps(hi_obj), encoding="utf-8")
            bad_rec, _ = audit_single_lecture(fix["primary"][0], c01_dir, require_media_stat=False)
            self.assertFalse(bad_rec["structural_pass"])
            self.assertTrue(any("english_notes mismatch" in e for e in bad_rec["errors"]))

            if STAGE_A_QWEN_SUMMARY.is_file() and STAGE_A_HI_TRANS.is_file() and STAGE_A_UR_TRANS.is_file():
                sum_obj = json.loads(STAGE_A_QWEN_SUMMARY.read_text(encoding="utf-8"))
                hi_smoke = json.loads(STAGE_A_HI_TRANS.read_text(encoding="utf-8"))
                ur_smoke = json.loads(STAGE_A_UR_TRANS.read_text(encoding="utf-8"))
                self.assertEqual(len(sum_obj["chunks"]), 35)
                self.assertEqual(len(hi_smoke["chunks"]), 35)
                self.assertEqual(len(ur_smoke["chunks"]), 35)

    def test_03_stage_b_irr_and_consolidation_parity(self):
        if STAGE_B_COMPLETED_CSV.is_file():
            irr_b = run_stage_b_parity_check(STAGE_B_COMPLETED_CSV)
            self.assertEqual(irr_b["n_items"], 98)
            self.assertAlmostEqual(irr_b["status"]["cohens_kappa"], 0.665196, places=6)
            self.assertAlmostEqual(irr_b["status"]["raw_agreement_pct"], 75.51, places=2)
            self.assertAlmostEqual(irr_b["numerical_error"]["cohens_kappa"], 0.736086, places=6)
            self.assertAlmostEqual(irr_b["numerical_error"]["raw_agreement_pct"], 93.88, places=2)

        if STAGE_B_CONSOLIDATED_CSV.is_file():
            cons_b = run_stage_b_consolidation_check(STAGE_B_CONSOLIDATED_CSV)
            self.assertEqual(cons_b["C4"]["denominator"], 49)
            self.assertAlmostEqual(cons_b["C4"]["rates_pct"]["Combined_retained_pct"], 61.22, places=2)
            self.assertAlmostEqual(cons_b["C4"]["rates_pct"]["Distorted_pct"], 26.53, places=2)
            self.assertAlmostEqual(cons_b["C4"]["rates_pct"]["Numerical_errors_pct"], 14.29, places=2)
            self.assertAlmostEqual(cons_b["C2"]["rates_pct"]["Combined_retained_pct"], 57.14, places=2)

    def test_04_end_to_end_sheets_irr_adjudication_and_clustered_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            fix = build_synthetic_stage_c_fixture(tpath, concepts_per_lecture=8)
            sheets_dir = tpath / "sheets"
            sheet_info = build_rater_sheets(fix["inventory_csv"], fix["lectures_root"], sheets_dir)
            self.assertEqual(sheet_info["rater1_items"], 240)
            self.assertEqual(sheet_info["rater2_items"], 96)

            r1_rows = read_csv_rows(Path(sheet_info["rater1_sheet"]))
            r2_rows = read_csv_rows(Path(sheet_info["rater2_blinded_sheet"]))
            self.assertEqual(list(r1_rows[0].keys()), list(RATER1_SHEET_COLUMNS))
            self.assertEqual(list(r2_rows[0].keys()), list(RATER2_BLINDED_COLUMNS))
            self.assertFalse(any(k.startswith("rater1_") or k.startswith("adjudicated_") for k in r2_rows[0]))

            for idx, r in enumerate(r1_rows):
                if idx % 10 == 0:
                    r["rater1_summary_status"] = "Omitted"
                    r["rater1_summary_numerical_error"] = "False"
                    r["rater1_hi_translation_fidelity"] = "N/A_Omitted_in_E"
                    r["rater1_hi_trans_num_polarity_error"] = "False"
                    r["rater1_hi_lexical_error_type"] = "None"
                    r["rater1_hi_end_to_end_correctness"] = "Omitted"
                    r["rater1_hi_error_origin_stage"] = "Summarisation"
                    r["rater1_hi_is_propagated"] = "False"
                    r["rater1_ur_translation_fidelity"] = "N/A_Omitted_in_E"
                    r["rater1_ur_trans_num_polarity_error"] = "False"
                    r["rater1_ur_lexical_error_type"] = "None"
                    r["rater1_ur_end_to_end_correctness"] = "Omitted"
                    r["rater1_ur_error_origin_stage"] = "Summarisation"
                    r["rater1_ur_is_propagated"] = "False"
                else:
                    r["rater1_summary_status"] = "Partially_preserved" if idx % 3 == 0 else "Preserved"
                    r["rater1_summary_numerical_error"] = "True" if idx % 12 == 0 else "False"
                    r["rater1_hi_translation_fidelity"] = "Terminology_Drift" if idx % 7 == 0 else "Faithful"
                    r["rater1_hi_trans_num_polarity_error"] = "False"
                    r["rater1_hi_lexical_error_type"] = "Polysemy_Calque" if idx % 7 == 0 else "None"
                    r["rater1_hi_end_to_end_correctness"] = "Partially_Correct" if idx % 7 == 0 else "Correct"
                    r["rater1_hi_error_origin_stage"] = "Translation" if idx % 7 == 0 else "None"
                    r["rater1_hi_is_propagated"] = "False"
                    r["rater1_ur_translation_fidelity"] = "Mistranslated" if idx % 11 == 0 else "Faithful"
                    r["rater1_ur_trans_num_polarity_error"] = "True" if idx % 11 == 0 else "False"
                    r["rater1_ur_lexical_error_type"] = "Polarity_Inversion" if idx % 11 == 0 else "None"
                    r["rater1_ur_end_to_end_correctness"] = "Distorted_Meaning" if idx % 11 == 0 else "Correct"
                    r["rater1_ur_error_origin_stage"] = "Translation" if idx % 11 == 0 else "None"
                    r["rater1_ur_is_propagated"] = "False"
                r["rater1_notes"] = "Synthetic R1 judgment"

            r1_map = {r["rating_item_id"]: r for r in r1_rows}
            for j, r2 in enumerate(r2_rows):
                r1 = r1_map[r2["rating_item_id"]]
                for suffix in (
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
                ):
                    r2[f"rater2_{suffix}"] = r1[f"rater1_{suffix}"]
                if j in (1, 15, 40) and r1["rater1_summary_status"] != "Omitted":
                    r2["rater2_summary_status"] = "Distorted" if r1["rater1_summary_status"] == "Preserved" else "Preserved"
                r2["rater2_notes"] = "Synthetic blinded R2 judgment"

            r1_done = tpath / "rater1_completed.csv"
            r2_done = tpath / "rater2_completed.csv"
            write_csv_rows(r1_done, RATER1_SHEET_COLUMNS, r1_rows)
            write_csv_rows(r2_done, RATER2_BLINDED_COLUMNS, r2_rows)

            irr_dir = tpath / "irr_out"
            irr_res = run_stage_c_irr(r1_done, r2_done, irr_dir)
            self.assertEqual(irr_res["metadata"]["total_paired_items"], 96)
            self.assertEqual(irr_res["metadata"]["irr_lectures"], sorted(PRE_REGISTERED_IRR_LECTURES))
            self.assertGreater(irr_res["metadata"]["disagreement_count"], 0)
            self.assertLess(irr_res["overall"]["summary_status"]["cohens_kappa"], 1.0)

            adj_rows = read_csv_rows(irr_dir / "stage_c_adjudication_sheet.csv")
            self.assertEqual(list(adj_rows[0].keys()), list(ADJUDICATION_COLUMNS))
            for a in adj_rows:
                for col_suffix in (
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
                ):
                    a[f"adjudicated_{col_suffix}"] = a[f"rater1_{col_suffix}"]
                a["adjudicated_notes"] = "Adjudicated consensus"

            adj_done = tpath / "adjudicated_final.csv"
            write_csv_rows(adj_done, ADJUDICATION_COLUMNS, adj_rows)

            analysis_dir = tpath / "analysis_out"
            final_res = analyze_stage_c(r1_done, analysis_dir, rater2_csv=r2_done, adjudication_csv=adj_done)
            self.assertEqual(final_res["metadata"]["total_concepts"], 240)
            self.assertEqual(final_res["metadata"]["lectures_covered"], 30)
            self.assertEqual(final_res["metadata"]["label_source_counts"]["single_rater_only"], 144)
            self.assertEqual(
                final_res["metadata"]["label_source_counts"]["adjudicated"]
                + final_res["metadata"]["label_source_counts"]["agreed_dual_rater"],
                96,
            )
            self.assertEqual(final_res["clustered_statistical_analysis"]["summary_retained_clustered"]["k_courses"], 6)
            self.assertEqual(final_res["clustered_statistical_analysis"]["summary_retained_clustered"]["df"], 5)
            self.assertAlmostEqual(exact_mcnemar_two_sided_p(10, 2), 0.038574, places=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
