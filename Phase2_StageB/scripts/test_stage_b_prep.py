"""Verification tests for Stage B acquisition, chunk prep, C2 runner, and Colab package."""

import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest

STAGE_B_ROOT = Path(r"D:\LexiTrace\StageB")
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

import prepare_stage_b_chunks as prep
import run_stage_b_flan_t5_large as c2_runner

class TestStageBSetup(unittest.TestCase):
    def test_scripts_ast_syntax(self):
        for fn in (
            "acquire_and_prepare_stage_b.py",
            "prepare_stage_b_chunks.py",
            "run_stage_b_flan_t5_large.py",
            "build_stage_b_colab_package.py",
        ):
            src = (SCRIPTS_DIR / fn).read_text(encoding="utf-8")
            ast.parse(src)

    def test_acquisition_manifest_and_files_exist(self):
        m = json.loads((STAGE_B_ROOT / "stage_b_acquisition_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(set(m["lectures"].keys()), {"B1", "B2", "B3", "B4"})
        for lid, info in m["lectures"].items():
            for kind in ("mp4", "vtt", "pdf"):
                meta = info["source_assets"][kind]
                p = Path(meta["path"])
                self.assertTrue(p.is_file(), f"Missing {lid} {kind}: {p}")
                self.assertEqual(p.stat().st_size, meta["expected_bytes"])
            aud = info["audio"]
            wav_p = Path(aud["wav_path"])
            self.assertTrue(wav_p.is_file(), f"Missing {lid} WAV: {wav_p}")
            self.assertEqual(aud["sample_rate_hz"], 16000)
            self.assertEqual(aud["channels"], 1)
            self.assertEqual(aud["full_decode_exit_code"], 0)
            self.assertTrue(Path(info["vtt_reference"]["vtt_reference_json"]).is_file())
            self.assertTrue(Path(info["vtt_reference"]["vtt_reference_clean_txt"]).is_file())

    def test_colab_notebook_ast_and_config_parity(self):
        acq = json.loads((STAGE_B_ROOT / "stage_b_acquisition_manifest.json").read_text(encoding="utf-8"))
        cfg = json.loads((STAGE_B_ROOT / "colab_stage_b" / "stage_b_colab_config.json").read_text(encoding="utf-8"))
        nb = json.loads((STAGE_B_ROOT / "colab_stage_b" / "run_stage_b_asr_and_qwen_colab.ipynb").read_text(encoding="utf-8"))
        code_cells = [c for c in nb["cells"] if c["cell_type"] == "code"]
        self.assertEqual(len(code_cells), 3)
        for cell in code_cells:
            ast.parse("".join(cell["source"]))
        self.assertEqual(cfg["summarisation"]["prompt_hash"], "bf05deba60")
        self.assertFalse(cfg["summarisation"]["translation_enabled"])
        self.assertEqual(len(cfg["lectures"]), 4)
        for lec in cfg["lectures"]:
            self.assertEqual(lec["wav_sha256"], acq["lectures"][lec["id"]]["audio"]["wav_sha256"])

    def test_chunk_reconstruction_and_c2_cache(self):
        sample = " ".join(f"w{i}" for i in range(400))
        chunks = prep.chunk_words(sample, 180)
        self.assertEqual([len(c.split()) for c in chunks], [180, 180, 40])
        self.assertEqual(chunks, c2_runner.chunk_words(sample, 180))
        self.assertEqual(prep.compute_chunks_sha256(chunks), c2_runner.compute_chunks_sha256(chunks))
        cache_info = c2_runner.resolve_cached_snapshot(c2_runner.C2_MODEL_ID)
        self.assertTrue(cache_info["cached"], f"FLAN-T5-large missing from offline cache: {cache_info}")

        with tempfile.TemporaryDirectory() as td:
            old_root = prep.STAGE_B_ROOT
            old_c2_root = c2_runner.STAGE_B_ROOT
            try:
                root = Path(td)
                prep.STAGE_B_ROOT = root
                c2_runner.STAGE_B_ROOT = root
                b4_asr = root / "B4_8.04_L01" / "results" / "asr_cuda_t4" / "asr.json"
                b4_asr.parent.mkdir(parents=True, exist_ok=True)
                (root / "B4_8.04_L01" / "working").mkdir(parents=True, exist_ok=True)
                b4_asr.write_text(json.dumps({"text": sample, "segments": []}), encoding="utf-8")
                res = prep.prepare_lecture_chunks("B4")
                self.assertTrue(res["ready"])
                self.assertEqual(res["chunk_count"], 3)
                loaded = c2_runner.load_verified_lecture_asr("B4")
                self.assertEqual(loaded["inputs_sha256"], res["inputs_sha256"])
            finally:
                prep.STAGE_B_ROOT = old_root
                c2_runner.STAGE_B_ROOT = old_c2_root

if __name__ == "__main__":
    unittest.main(verbosity=2)
