"""Unit tests for the isolated Condition 3 BART runner (all mocked / read-only)."""

import ast
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

SCRIPT_PATH = Path(__file__).resolve().parent / "run_condition3_bart.py"
sys.path.insert(0, str(SCRIPT_PATH.parent))
import run_condition3_bart as runner

class _FakeTensor:
    def __init__(self, data):
        self._data = data

    def tolist(self):
        return list(self._data)

class _FakeTokenizer:
    def __init__(self, seq_map, eos_token_id=2, pad_token_id=1):
        self.eos_token_id = eos_token_id
        self.pad_token_id = pad_token_id
        self.calls = []
        self._seq_map = seq_map

    def __call__(self, text, truncation=False, max_length=None, return_tensors=None):
        self.calls.append(
            {
                "text": text,
                "truncation": truncation,
                "max_length": max_length,
                "return_tensors": return_tensors,
            }
        )
        words = text.split()
        toks = [10] * (len(words) + 5)
        if truncation and max_length is not None and len(toks) > max_length:
            toks = toks[:max_length]
        if return_tensors == "pt":
            return {"input_ids": [toks], "attention_mask": [[1] * len(toks)]}
        return {"input_ids": toks}

    def decode(self, ids, skip_special_tokens=True):
        return self._seq_map[tuple(ids.tolist())]["text"]

class _FakeModel:
    def __init__(self, gen_outputs):
        self.config = types.SimpleNamespace(
            decoder_start_token_id=2,
            eos_token_id=2,
            pad_token_id=1,
        )
        self.generation_config = types.SimpleNamespace(max_length=142, min_length=56)
        self._gen_outputs = list(gen_outputs)
        self.generate_calls = []

    def generate(self, **kwargs):
        self.generate_calls.append(kwargs)
        idx = len(self.generate_calls) - 1
        return [_FakeTensor(self._gen_outputs[idx])]

class Condition3BartTests(unittest.TestCase):
    def test_ast_syntax_valid(self):
        ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))

    def test_real_input_hash_and_reconstruction(self):
        chunks, digest = runner.verify_and_reconstruct_inputs(chunk_size=180)
        self.assertEqual(len(chunks), 35)
        self.assertEqual(digest, runner.EXPECTED_INPUTS_SHA256)

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            bad_asr = td / "asr.json"
            bad_sum = td / "summary_en.json"
            bad_chunks = [f"chunk {i}" for i in range(35)]
            bad_asr.write_text(json.dumps({"text": " ".join(bad_chunks)}), encoding="utf-8")
            bad_sum.write_text(
                json.dumps({"chunks": [{"index": i, "source_text": bad_chunks[i]} for i in range(35)]}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                runner.verify_and_reconstruct_inputs(1, asr_path=bad_asr, cond1_sum_path=bad_sum)

    def test_bart_preprocessing_and_explicit_generation_kwargs(self):
        chunks = [
            "Stochastic thinking models uncertainty explicitly.",
            " ".join(["word"] * 1050),
        ]
        seq0 = [2, 0, 21, 22, 23, 2]
        seq1 = [2, 0] + [30] * 256
        seq_map = {
            tuple(seq0): {"text": "Stochastic models quantify uncertainty explicitly."},
            tuple(seq1): {"text": "A long repetitive sentence without punctuation ending"},
        }
        tok = _FakeTokenizer(seq_map=seq_map)
        mdl = _FakeModel([seq0, seq1])

        out_chunks, audit = runner.summarize_chunks_with_loaded_model(chunks, tok, mdl)

        self.assertIsNone(mdl.generation_config.max_length)
        self.assertIsNone(mdl.generation_config.min_length)

        for text_sent in [c["text"] for c in tok.calls if c["return_tensors"] == "pt"]:
            self.assertNotIn("You are given a segment", text_sent)
        self.assertEqual(tok.calls[0]["text"], chunks[0])
        self.assertEqual(tok.calls[1]["max_length"], 1024)
        self.assertTrue(tok.calls[1]["truncation"])

        self.assertEqual(len(mdl.generate_calls), 2)
        for call in mdl.generate_calls:
            for k, v in runner.SUM_DECODING.items():
                self.assertIn(k, call)
                self.assertEqual(call[k], v)

        self.assertEqual(out_chunks[0]["source_text"], chunks[0])
        self.assertFalse(audit[0]["input_truncated"])
        self.assertTrue(audit[1]["input_truncated"])
        self.assertFalse(audit[0]["likely_forced_cutoff"])
        self.assertTrue(audit[1]["likely_forced_cutoff"])
        self.assertTrue(audit[1]["missing_terminal_punct"])

    def test_validate_stage_output_schema_and_chunk_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            srcs = [f"source chunk {i}" for i in range(runner.EXPECTED_CHUNKS)]
            notes = [f"BART note {i}." for i in range(runner.EXPECTED_CHUNKS)]
            valid_sum = {
                "meta": {"stage": "summarise", "model": runner.SUM_MODEL_ID},
                "notes": "\n\n".join(notes),
                "chunks": [
                    {"index": i, "source_text": srcs[i], "notes": notes[i]}
                    for i in range(runner.EXPECTED_CHUNKS)
                ],
            }
            p_ok = td / "summary_en.json"
            p_ok.write_text(json.dumps(valid_sum), encoding="utf-8")
            runner.validate_stage_output(p_ok, stage="summarise", expected_source_chunks=srcs)

            bad = json.loads(json.dumps(valid_sum))
            bad["chunks"][4]["notes"] = "   "
            p_empty = td / "sum_empty.json"
            p_empty.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                runner.validate_stage_output(p_empty, stage="summarise", expected_source_chunks=srcs)

            bad = json.loads(json.dumps(valid_sum))
            bad["chunks"][0], bad["chunks"][1] = bad["chunks"][1], bad["chunks"][0]
            p_order = td / "sum_order.json"
            p_order.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                runner.validate_stage_output(p_order, stage="summarise", expected_source_chunks=srcs)

            bad = json.loads(json.dumps(valid_sum))
            del bad["chunks"][2]["source_text"]
            p_missing = td / "sum_missing.json"
            p_missing.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                runner.validate_stage_output(p_missing, stage="summarise")

            bad_srcs = list(srcs)
            bad_srcs[7] = "altered text"
            with self.assertRaises(ValueError):
                runner.validate_stage_output(p_ok, stage="summarise", expected_source_chunks=bad_srcs)

            valid_tr = {
                "meta": {"stage": "translate"},
                "notes": "\n\n".join(f"ur {i}" for i in range(runner.EXPECTED_CHUNKS)),
                "chunks": [
                    {"index": i, "english_notes": notes[i], "translation": f"ur {i}."}
                    for i in range(runner.EXPECTED_CHUNKS)
                ],
            }
            p_tr = td / "translation_ur.json"
            p_tr.write_text(json.dumps(valid_tr), encoding="utf-8")
            runner.validate_stage_output(p_tr, stage="translate_ur", expected_english_notes=notes)

            bad_tr = json.loads(json.dumps(valid_tr))
            bad_tr["chunks"][9]["english_notes"] = "wrong english"
            p_tr_bad = td / "tr_bad.json"
            p_tr_bad.write_text(json.dumps(bad_tr), encoding="utf-8")
            with self.assertRaises(ValueError):
                runner.validate_stage_output(p_tr_bad, stage="translate_ur", expected_english_notes=notes)

    def test_cap_eos_and_forced_cutoff_telemetry_bart(self):
        tok = types.SimpleNamespace(eos_token_id=2, pad_token_id=1)
        mdl = types.SimpleNamespace(
            config=types.SimpleNamespace(decoder_start_token_id=2, eos_token_id=2, pad_token_id=1)
        )
        tensor = lambda seq: [_FakeTensor(seq)]

        st_eos = runner.compute_generated_token_stats(tensor([2, 0, 10, 11, 2, 1, 1]), tok, 256, mdl)
        self.assertTrue(st_eos["ended_with_eos"])
        self.assertFalse(st_eos["reached_max_new_tokens"])
        self.assertFalse(st_eos["likely_forced_cutoff"])
        self.assertEqual(st_eos["generated_new_tokens"], 4)
        self.assertEqual(st_eos["termination_status"], "natural_eos")

        st_cut = runner.compute_generated_token_stats(tensor([2] + [42] * 256), tok, 256, mdl)
        self.assertFalse(st_cut["ended_with_eos"])
        self.assertTrue(st_cut["reached_max_new_tokens"])
        self.assertTrue(st_cut["likely_forced_cutoff"])
        self.assertEqual(st_cut["termination_status"], "likely_forced_cutoff")

        st_lim = runner.compute_generated_token_stats(tensor([2] + [42] * 255 + [2]), tok, 256, mdl)
        self.assertTrue(st_lim["ended_with_eos"])
        self.assertTrue(st_lim["reached_max_new_tokens"])
        self.assertTrue(st_lim["natural_eos_at_limit"])
        self.assertFalse(st_lim["likely_forced_cutoff"])
        self.assertEqual(st_lim["termination_status"], "natural_eos_at_limit")

        st_empty = runner.compute_generated_token_stats(tensor([2]), tok, 256, mdl)
        self.assertFalse(st_empty["ended_with_eos"])
        self.assertEqual(st_empty["generated_new_tokens"], 0)

    def test_cache_resolution_and_bart_tokenizer_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_hub = Path(tmp) / "hub"
            repo = fake_hub / "models--facebook--bart-large-cnn"
            snaps = repo / "snapshots"
            s_ref = snaps / "aaaa1111"
            s_later = snaps / "zzzz9999"
            s_ref.mkdir(parents=True)
            s_later.mkdir(parents=True)
            (repo / "refs").mkdir()
            (repo / "refs" / "main").write_text("aaaa1111\n", encoding="utf-8")

            (s_ref / "config.json").write_text("{}", encoding="utf-8")
            (s_ref / "vocab.json").write_text("{}", encoding="utf-8")
            (s_ref / "merges.txt").write_text("#version: 0.2\n", encoding="utf-8")
            (s_ref / "model.safetensors").write_bytes(b"weights")

            orig_hub = runner.HF_HUB_DIR
            try:
                runner.HF_HUB_DIR = fake_hub
                st = runner.check_hf_model_cache("facebook/bart-large-cnn", tokenizer_family="bart")
                self.assertTrue(st["cached"])
                self.assertEqual(st["resolved_revision"], "aaaa1111")
                self.assertTrue(st["tokenizer_files"]["vocab.json"])
                self.assertTrue(st["tokenizer_files"]["merges.txt"])

                (s_ref / "merges.txt").unlink()
                st_no_merges = runner.check_hf_model_cache("facebook/bart-large-cnn", tokenizer_family="bart")
                self.assertFalse(st_no_merges["cached"])
                self.assertFalse(st_no_merges["tokenizer_valid"])

                (s_ref / "merges.txt").write_text("#version: 0.2\n", encoding="utf-8")
                (repo / "refs" / "main").unlink()
                st_ambig = runner.check_hf_model_cache("facebook/bart-large-cnn", tokenizer_family="bart")
                self.assertFalse(st_ambig["cached"])
                self.assertIn("Multiple snapshot directories", st_ambig["reason"])
            finally:
                runner.HF_HUB_DIR = orig_hub

        st_nllb = runner.check_hf_model_cache("facebook/nllb-200-distilled-600M")
        self.assertTrue(st_nllb["cached"])
        st_bart_real = runner.check_hf_model_cache("facebook/bart-large-cnn", tokenizer_family="bart")
        self.assertFalse(st_bart_real["cached"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
