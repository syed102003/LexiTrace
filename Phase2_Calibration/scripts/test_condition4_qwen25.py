"""Mocked and read-only unit tests for the isolated Condition 4 Qwen2.5 runner."""

import ast
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

SCRIPT_PATH = Path(__file__).resolve().parent / "run_condition4_qwen25.py"
sys.path.insert(0, str(SCRIPT_PATH.parent))
import run_condition4_qwen25 as runner

class _FakeTensor:
    def __init__(self, data):
        self._data = data

    def tolist(self):
        return list(self._data)

    def __len__(self):
        return len(self._data)

class _FakeQwenTokenizer:
    def __init__(self, reply_tokens, reply_text):
        self.eos_token_id = [151645, 151643]
        self.pad_token_id = 151643
        self.calls = []
        self.template_calls = []
        self._reply_tokens = reply_tokens
        self._reply_text = reply_text

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True):
        self.template_calls.append((messages, tokenize, add_generation_prompt))
        sys_txt = messages[0]["content"]
        usr_txt = messages[1]["content"]
        return f"<|im_start|>system\n{sys_txt}<|im_end|>\n<|im_start|>user\n{usr_txt}<|im_end|>\n<|im_start|>assistant\n"

    def __call__(self, text, truncation=False, add_special_tokens=False, return_tensors=None):
        self.calls.append(
            {
                "text": text,
                "truncation": truncation,
                "add_special_tokens": add_special_tokens,
                "return_tensors": return_tensors,
            }
        )
        toks = [100 + i for i in range(max(1, len(text.split())))]
        if return_tensors == "pt":
            return {"input_ids": [toks], "attention_mask": [[1] * len(toks)]}
        return {"input_ids": toks}

    def decode(self, ids, skip_special_tokens=True):
        assert list(ids) == self._reply_tokens or list(ids) == self._reply_tokens[:-1]
        return self._reply_text

class _FakeQwenModel:
    def __init__(self, reply_tokens):
        self.config = types.SimpleNamespace(eos_token_id=[151645, 151643], pad_token_id=151643)
        self.generation_config = types.SimpleNamespace(
            do_sample=True,
            temperature=0.7,
            top_p=0.8,
            top_k=20,
            min_new_tokens=16,
            min_length=5,
            max_length=20,
            eos_token_id=[151645, 151643],
        )
        self.generate_calls = []
        self._reply_tokens = reply_tokens

    def generate(self, **kwargs):
        self.generate_calls.append(kwargs)
        prompt_ids = kwargs["input_ids"][0]
        return [_FakeTensor(list(prompt_ids) + list(self._reply_tokens))]

class Condition4QwenTests(unittest.TestCase):
    def test_ast_syntax_valid(self):
        ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))

    def test_real_input_hash_and_35_chunks(self):
        chunks, digest = runner.verify_and_reconstruct_inputs(chunk_size=180)
        self.assertEqual(len(chunks), 35)
        self.assertEqual(digest, runner.EXPECTED_INPUTS_SHA256)

    def test_chat_template_greedy_no_min_tokens_and_configurable_penalty(self):
        reply_toks = [201, 202, 203, 151645]
        tok = _FakeQwenTokenizer(reply_tokens=reply_toks, reply_text="Short natural EOS note.")
        mdl = _FakeQwenModel(reply_tokens=reply_toks)

        out_chunks, audit = runner.summarize_chunks_with_loaded_qwen(
            [(0, "Stochastic thinking treats incomplete knowledge as unpredictable.")],
            tokenizer=tok,
            model=mdl,
            max_input_tokens=2048,
            max_new_tokens=256,
            repetition_penalty=1.0,
        )

        self.assertFalse(mdl.generation_config.do_sample)
        for attr in ("temperature", "top_p", "top_k", "min_new_tokens", "min_length", "max_length"):
            self.assertIsNone(getattr(mdl.generation_config, attr))

        call = mdl.generate_calls[0]
        self.assertFalse(call["do_sample"])
        self.assertEqual(call["max_new_tokens"], 256)
        self.assertEqual(call["repetition_penalty"], 1.0)
        self.assertNotIn("min_new_tokens", call)
        self.assertFalse(tok.calls[-1]["truncation"])

        self.assertEqual(len(tok.template_calls), 1)
        self.assertTrue(tok.template_calls[0][2])
        self.assertEqual(out_chunks[0]["notes"], "Short natural EOS note.")
        self.assertEqual(audit[0]["generated_new_tokens"], 4)
        self.assertTrue(audit[0]["ended_with_eos"])
        self.assertFalse(audit[0]["likely_forced_cutoff"])
        self.assertTrue(audit[0]["silent_truncation_blocked"])

        mdl2 = _FakeQwenModel(reply_tokens=reply_toks)
        tok2 = _FakeQwenTokenizer(reply_tokens=reply_toks, reply_text="Short natural EOS note.")
        runner.summarize_chunks_with_loaded_qwen(
            [(0, "Stochastic thinking test.")],
            tokenizer=tok2,
            model=mdl2,
            repetition_penalty=1.08,
        )
        self.assertEqual(mdl2.generate_calls[0]["repetition_penalty"], 1.08)

    def test_refuses_silent_input_truncation(self):
        tok = _FakeQwenTokenizer(reply_tokens=[201, 151645], reply_text="Ok.")
        mdl = _FakeQwenModel(reply_tokens=[201, 151645])
        huge_text = " ".join(["token"] * 50)
        with self.assertRaises(ValueError):
            runner.summarize_chunks_with_loaded_qwen(
                [(0, huge_text)],
                tokenizer=tok,
                model=mdl,
                max_input_tokens=40,
            )

    def test_causal_eos_cutoff_and_prompt_slicing(self):
        tok = types.SimpleNamespace(eos_token_id=[151645, 151643], pad_token_id=151643)
        mdl = types.SimpleNamespace(
            config=types.SimpleNamespace(eos_token_id=[151645, 151643], pad_token_id=151643),
            generation_config=types.SimpleNamespace(eos_token_id=[151645, 151643]),
        )

        sl, st = runner.compute_causal_generated_token_stats(
            [_FakeTensor([10, 151645, 11, 200, 201, 151645])],
            prompt_token_len=3,
            tokenizer=tok,
            max_new_tokens=256,
            model=mdl,
        )
        self.assertEqual(sl, [200, 201, 151645])
        self.assertEqual(st["generated_new_tokens"], 3)
        self.assertTrue(st["ended_with_eos"])
        self.assertFalse(st["likely_forced_cutoff"])

        sl_cut, st_cut = runner.compute_causal_generated_token_stats(
            [_FakeTensor([10, 11, 12] + [99] * 256)],
            prompt_token_len=3,
            tokenizer=tok,
            max_new_tokens=256,
            model=mdl,
        )
        self.assertEqual(len(sl_cut), 256)
        self.assertFalse(st_cut["ended_with_eos"])
        self.assertTrue(st_cut["likely_forced_cutoff"])

    def test_output_validation_single_chunk_and_full_35(self):
        srcs = [f"chunk {i}" for i in range(35)]
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            p_smoke = td / "chunk00_smoke.json"
            p_smoke.write_text(
                json.dumps(
                    {
                        "meta": {"stage": "summarise"},
                        "notes": "Summary zero.",
                        "chunks": [{"index": 0, "source_text": "chunk 0", "notes": "Summary zero."}],
                    }
                ),
                encoding="utf-8",
            )
            runner.validate_stage_output(p_smoke, expected_source_chunks=srcs, expected_indices=[0])

            p_bad = td / "bad.json"
            p_bad.write_text(
                json.dumps(
                    {
                        "meta": {"stage": "summarise"},
                        "notes": "x",
                        "chunks": [{"index": 0, "source_text": "chunk 0", "notes": "  "}],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                runner.validate_stage_output(p_bad, expected_source_chunks=srcs, expected_indices=[0])

    def test_qwen_cache_resolution_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_hub = Path(tmp) / "hub"
            repo = fake_hub / "models--Qwen--Qwen2.5-1.5B-Instruct"
            snap = repo / "snapshots" / "rev123"
            snap.mkdir(parents=True)
            (repo / "refs").mkdir()
            (repo / "refs" / "main").write_text("rev123\n", encoding="utf-8")
            (snap / "config.json").write_text("{}", encoding="utf-8")
            (snap / "tokenizer_config.json").write_text("{}", encoding="utf-8")
            (snap / "tokenizer.json").write_text("{}", encoding="utf-8")
            (snap / "model.safetensors").write_bytes(b"weights")

            orig = runner.HF_HUB_DIR
            try:
                runner.HF_HUB_DIR = fake_hub
                st = runner.check_hf_model_cache("Qwen/Qwen2.5-1.5B-Instruct", tokenizer_family="qwen2")
                self.assertTrue(st["cached"])
                self.assertEqual(st["resolved_revision"], "rev123")
            finally:
                runner.HF_HUB_DIR = orig

        real_st = runner.check_hf_model_cache("Qwen/Qwen2.5-1.5B-Instruct", tokenizer_family="qwen2")
        self.assertFalse(real_st["cached"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
