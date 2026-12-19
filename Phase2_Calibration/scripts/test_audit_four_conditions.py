"""Automated verification tests for the 4-condition Stage A calibration audit."""

import csv
import json
from pathlib import Path
import sys
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parent
RES_DIR = SCRIPTS_DIR.parent / "results"
REPORTS_DIR = SCRIPTS_DIR.parent / "reports"

sys.path.insert(0, str(SCRIPTS_DIR))
import audit_four_conditions as audit4

class TestAuditFourConditions(unittest.TestCase):
    def test_verify_inputs_and_logs_parity(self):
        verified = audit4.verify_inputs_and_logs()
        self.assertEqual(len(verified["src_chunks"]), 35)
        self.assertEqual(verified["inputs_sha256"], audit4.EXPECTED_INPUTS_SHA256)
        self.assertEqual(len(verified["summaries"]["C4"]["chunks"]), 35)

    def test_c1_c3_labels_unmodified_against_three_condition_reference(self):
        with (RES_DIR / "stage_a_three_condition_concepts.csv").open(encoding="utf-8-sig", newline="") as f:
            ref_concepts = list(csv.DictReader(f))
        with (RES_DIR / "stage_a_four_condition_concepts.csv").open(encoding="utf-8-sig", newline="") as f:
            four_concepts = list(csv.DictReader(f))
        self.assertEqual(len(ref_concepts), 65)
        self.assertEqual(len(four_concepts), 65)
        preserve_cols = [
            "concept_id", "chunk_index", "category", "concept", "asr_provenance_note",
            "c1_status", "c1_evidence", "c2_status", "c2_evidence", "c3_status", "c3_evidence",
        ]
        for r_ref, r_four in zip(ref_concepts, four_concepts):
            for col in preserve_cols:
                self.assertEqual(r_four[col], r_ref[col], f"Mismatch in {col} for {r_ref['concept_id']}")

        with (RES_DIR / "stage_a_three_condition_audit.csv").open(encoding="utf-8-sig", newline="") as f:
            ref_chunks = list(csv.DictReader(f))
        with (RES_DIR / "stage_a_four_condition_chunks.csv").open(encoding="utf-8-sig", newline="") as f:
            four_chunks = list(csv.DictReader(f))
        self.assertEqual(len(ref_chunks), 35)
        self.assertEqual(len(four_chunks), 35)
        for ch_ref, ch_four in zip(ref_chunks, four_chunks):
            for col in ref_chunks[0].keys():
                self.assertEqual(ch_four[col], ch_ref[col], f"Chunk {ch_ref['chunk_index']} mismatch in {col}")

    def test_summary_csv_and_json_match_raw_concept_and_chunk_csvs(self):
        with (RES_DIR / "stage_a_four_condition_concepts.csv").open(encoding="utf-8-sig", newline="") as f:
            concepts = list(csv.DictReader(f))
        with (RES_DIR / "stage_a_condition4_qwen_concepts.csv").open(encoding="utf-8-sig", newline="") as f:
            q_concepts = list(csv.DictReader(f))
        with (RES_DIR / "stage_a_condition4_qwen_chunks.csv").open(encoding="utf-8-sig", newline="") as f:
            q_chunks = list(csv.DictReader(f))
        with (RES_DIR / "stage_a_four_condition_summary.csv").open(encoding="utf-8-sig", newline="") as f:
            summary_rows = {r["condition_id"]: r for r in csv.DictReader(f)}
        audit_json = json.loads((RES_DIR / "stage_a_four_condition_audit.json").read_text(encoding="utf-8"))

        self.assertEqual(len(q_concepts), 65)
        self.assertEqual(len(q_chunks), 35)
        self.assertEqual(set(summary_rows.keys()), {"C1", "C2", "C3", "C4"})

        for qc, fc in zip(q_concepts, concepts):
            self.assertEqual(qc["concept_id"], fc["concept_id"])
            self.assertEqual(qc["c4_status"], fc["c4_status"])
            self.assertEqual(qc["c4_evidence"], fc["c4_evidence"])

        col_map = {"C1": "c1_status", "C2": "c2_status", "C3": "c3_status", "C4": "c4_status"}
        for cid, col in col_map.items():
            stats = audit4.summarize_condition_concepts(concepts, col, denom=65)
            sr = summary_rows[cid]
            self.assertEqual(int(sr["concepts_total"]), 65)
            self.assertEqual(int(sr["preserved_accurate_count"]), stats["counts"]["Preserved"])
            self.assertEqual(float(sr["preserved_accurate_pct"]), stats["rates_pct"]["Preserved_pct"])
            self.assertEqual(int(sr["partial_count"]), stats["counts"]["Partially_preserved"])
            self.assertEqual(float(sr["partial_pct"]), stats["rates_pct"]["Partially_preserved_pct"])
            self.assertEqual(int(sr["retained_any_count"]), stats["counts"]["Retained_any_Preserved_or_Partial"])
            self.assertEqual(float(sr["retained_any_pct"]), stats["rates_pct"]["Retained_any_pct"])
            self.assertEqual(int(sr["omitted_count"]), stats["counts"]["Omitted"])
            self.assertEqual(float(sr["omitted_pct"]), stats["rates_pct"]["Omitted_pct"])
            self.assertEqual(int(sr["distorted_count"]), stats["counts"]["Distorted"])
            self.assertEqual(float(sr["distorted_pct"]), stats["rates_pct"]["Distorted_pct"])
            self.assertEqual(int(sr["hallucinated_replaced_count"]), stats["counts"]["Hallucinated_replaced"])
            self.assertEqual(float(sr["hallucinated_replaced_pct"]), stats["rates_pct"]["Hallucinated_replaced_pct"])
            self.assertEqual(int(sr["total_corrupt_count"]), stats["counts"]["Distorted_or_Hallucinated"])
            self.assertEqual(float(sr["total_corrupt_pct"]), stats["rates_pct"]["Distorted_or_Hallucinated_pct"])

        c4_sr = summary_rows["C4"]
        self.assertEqual(int(c4_sr["total_output_words"]), sum(int(x["c4_words_auto"]) for x in q_chunks))
        self.assertEqual(int(c4_sr["chunks_with_unsupported_claims"]), sum(1 for x in q_chunks if x["c4_unsupported_claim_manual"] == "True"))
        self.assertEqual(int(c4_sr["chunks_with_lead_bias_truncation"]), sum(1 for x in q_chunks if x["c4_lead_bias_truncation_manual"] == "True"))
        self.assertEqual(
            audit_json["manual_aggregate_comparison"]["conditions"]["Condition_4_qwen25_1_5b_instruct"]["chunk_level_qualitative_counts"]["numerical_error_chunks_count"],
            sum(1 for x in q_chunks if x["c4_numerical_error_manual"] == "True"),
        )

    def test_markdown_reports_contain_verified_metrics_and_calibration_disclaimer(self):
        c4_md = (REPORTS_DIR / "stage_a_condition4_qwen_quality_audit.md").read_text(encoding="utf-8")
        four_md = (REPORTS_DIR / "stage_a_four_condition_comparison_report.md").read_text(encoding="utf-8")
        self.assertIn("Single-lecture calibration results ONLY", c4_md)
        self.assertIn("20 / 65", c4_md)
        self.assertIn("30.77%", c4_md)
        self.assertIn("28 / 65", c4_md)
        self.assertIn("43.08%", c4_md)
        self.assertIn("10 / 65", c4_md)
        self.assertIn("15.38%", c4_md)
        self.assertIn("7 / 65", c4_md)
        self.assertIn("10.77%", c4_md)
        self.assertIn("single-lecture calibration experiment", four_md)
        self.assertIn("73.85%", four_md)
        self.assertIn("62.37 s", four_md)
        self.assertIn("77.26 s", four_md)

if __name__ == "__main__":
    unittest.main(verbosity=2)
