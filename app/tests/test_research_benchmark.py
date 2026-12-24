"""Internal regression tests grounded in verified Stage A/B/C failure patterns (without modifying research artifacts)."""

import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.services.guards import (
    assess_note_risks,
    scan_wav_speech_gaps,
    screen_asr_segment_risks,
)

STAGE_C_TELEMETRY_V2 = ROOT_DIR / "Phase2_StageC" / "evaluation" / "reports" / "stage_c_telemetry_audit_v2.json"


def _write_tone_gap_wav(path: Path, sr: int = 16000) -> None:
    """Create 22s WAV: 0-4s speech tone, 4-15s unmic'd speech tone (omitted by ASR!), 15-22s speech tone."""
    total_sec = 22.0
    samples = []
    for i in range(int(total_sec * sr)):
        t = i / sr
        amp = 0.25 if t < 4.0 else (0.16 if t < 15.0 else 0.25)
        samples.append(int(amp * 32767 * math.sin(2.0 * math.pi * 440.0 * t)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))


class TestStageCResearchRegressionGuards(unittest.TestCase):
    def test_01_c20_technical_statement_reversal_regression(self):
        """Pattern from C20_C10 (18.404J): 'different polynomials' inverted to 'same polynomials'."""
        src = "If the two branching programs compute different polynomials, we can distinguish them at a random point."
        reversed_summary = "- Two branching programs must compute the same polynomials to be distinguished."
        risks, prov, _ = assess_note_risks(src, reversed_summary, asr_uncertainty_flag="Contrast_Polarity_Risk")
        codes = {r["code"] for r in risks}
        self.assertIn("polarity_inversion_watch", codes)
        self.assertIn("asr_uncertainty_propagated", codes)
        self.assertEqual(prov, "Multiple_Compounded")

    def test_02_c16_asr_repetition_loop_regression(self):
        """Pattern from C16_C01 (18.404J): 5x Whisper repetition loop absent from spoken lecture."""
        asr_loop = (
            "So you can see that the transitions are more complicated. " * 5
        ).strip()
        flag, detail, needs_check = screen_asr_segment_risks(asr_loop)
        self.assertEqual(flag, "Repetition_Loop_Suspected")
        self.assertTrue(needs_check)
        self.assertIn("repetition", detail.lower())

        risks, prov, _ = assess_note_risks(asr_loop, "- Transitions in a GNFA allow regular expression labels.", asr_uncertainty_flag=flag)
        self.assertIn("asr_uncertainty_propagated", {r["code"] for r in risks})
        self.assertEqual(prov, "ASR_Origin")

    def test_03_c30_c26_numerical_factor_and_equation_loss_regression(self):
        """Pattern from C30_C11 (540-1600 kHz, 106 channels) & C26_C03 ((1-0.7R)(1-0.9R)Y=X)."""
        src = "The AM band covers 540 kHz to 1600 kHz with 106 channels and factored polynomial (1 - 0.7R)(1 - 0.9R)Y = X."
        lossy_summary = "- Radio stations broadcast signals across channels."
        risks, prov, _ = assess_note_risks(src, lossy_summary, asr_uncertainty_flag="Numerical_Symbol_Risk")
        codes = {r["code"] for r in risks}
        self.assertIn("numeric_token_drift", codes)
        self.assertIn("math_symbol_omission_watch", codes)
        self.assertEqual(prov, "Multiple_Compounded")

    def test_04_c27_c29_missing_unmicd_speech_gap_regression(self):
        """Pattern from C27/C28/C29 (6.003): substantive acoustic signal between 4.0s and 15.0s omitted by ASR."""
        with tempfile.TemporaryDirectory() as tmp:
            wav_p = Path(tmp) / "gap_test.wav"
            _write_tone_gap_wav(wav_p)
            segments = [
                {"start_sec": 0.0, "end_sec": 4.0, "text": "Why does infinite omega pass?"},
                {"start_sec": 15.0, "end_sec": 22.0, "text": "Right, I am bothered by infinite omega too."},
            ]
            rep = scan_wav_speech_gaps(wav_p, segments, min_gap_sec=8.0)
            self.assertTrue(rep["scanned"])
            self.assertEqual(rep["gap_count"], 1)
            self.assertEqual(rep["audible_gaps"][0]["risk"], "Potential_VAD_Gap_Omission")
            self.assertIn("diarization", rep["coverage_disclaimer"].lower())

    def test_05_stage_c_translation_short_truncation_and_devanagari_regression(self):
        """Pattern from Stage C v2 telemetry: HI/UR cap hits, missing punct, short collapse, and Unicode Devanagari."""
        src = "Binary search takes at most log2(n) + 1 comparisons."
        en = "- Binary search takes at most log2(n) + 1 comparisons in the worst case."
        normal_hi = (
            "- सबसे खराब स्थिति में बाइनरी सर्च में अधिकतम log2(n) + 1 तुलनाएँ लगती हैं और यह एरे को आधा करती है।"
        )
        truncated_short_ur = "بائنری سرچ مختصر"

        risks, prov, metrics = assess_note_risks(
            src,
            en,
            normal_hi,
            truncated_short_ur,
            hi_hit_cap=False,
            hi_natural_eos=True,
            ur_hit_cap=True,
            ur_natural_eos=False,
        )
        codes = {r["code"] for r in risks}
        self.assertNotIn("repetition_loop_hi", codes)
        self.assertIn("potential_truncation_ur", codes)
        self.assertIn("short_translation_watch_ur", codes)
        self.assertIn("missing_terminal_punct_ur", codes)
        self.assertEqual(prov, "Translation_Origin_UR")
        self.assertTrue(metrics["ur"]["potential_truncation"])

    def test_06_readonly_stage_c_telemetry_benchmark_anchor(self):
        """Read-only alignment check verifying benchmark expectations match audited Stage C v2 telemetry."""
        if not STAGE_C_TELEMETRY_V2.is_file():
            self.skipTest("Stage C v2 telemetry JSON not present in workspace")
        data = json.loads(STAGE_C_TELEMETRY_V2.read_text(encoding="utf-8"))
        self.assertEqual(data["total_lectures"], 30)
        self.assertEqual(data["total_chunks"], 1266)
        cnt = data["corpus_summary"]["affected_chunk_counts"]
        self.assertEqual(cnt["translation_hi_hit_max_new_tokens"], 6)
        self.assertEqual(cnt["translation_ur_hit_max_new_tokens"], 5)
        self.assertLess(cnt["translation_hi_rep_flag_unicode"], cnt["translation_hi_rep_flag_legacy_regex_unreliable"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
