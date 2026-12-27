"""Local CPU / CUDA GPU inference engine executing the LexiTrace pipeline across 6 languages."""

from __future__ import annotations

import gc
import os
from pathlib import Path
import time
import wave
from typing import Any

from ..config import SUPPORTED_LANGUAGES
from .frozen_spec import (
    ASR_MODEL_ID,
    ASR_REVISION,
    ASR_SETTINGS,
    CHUNK_WORDS,
    NLLB_SOURCE_LANG,
    QWEN_PROMPT_HASH,
    QWEN_SYSTEM_PROMPT,
    QWEN_USER_PROMPT_TEMPLATE,
    SUMMARISER_MODEL_ID,
    SUMMARISER_REVISION,
    SUMMARISER_SETTINGS,
    TRANSLATION_MODEL_ID,
    TRANSLATION_REVISION,
    TRANSLATION_SETTINGS,
    chunk_asr_words,
    compute_chunks_sha256,
)


def resolve_app_target_lang(lang_key: str) -> tuple[str, str]:
    """Normalize short code ('hi', 'kn', ...) or NLLB code ('hin_Deva', ...) to (short_key, nllb_code)."""
    cleaned = (lang_key or "").strip()
    if cleaned in SUPPORTED_LANGUAGES and cleaned != "en":
        return cleaned, SUPPORTED_LANGUAGES[cleaned]["nllb_code"]
    for short_k, meta in SUPPORTED_LANGUAGES.items():
        if short_k != "en" and meta["nllb_code"].lower() == cleaned.lower():
            return short_k, meta["nllb_code"]
    raise ValueError(f"Unsupported translation target language: {lang_key!r}")


def _is_oom_error(exc: BaseException) -> bool:
    """Detect Python MemoryError as well as PyTorch/CTranslate2 CUDA out-of-memory errors."""
    if isinstance(exc, MemoryError):
        return True
    cls_name = type(exc).__name__.lower()
    if "outofmemory" in cls_name:
        return True
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in (
            "out of memory",
            "cublas_status_alloc_failed",
            "cufft_alloc_failed",
            "cudnn_status_alloc_failed",
            "cuda error: out of memory",
        )
    )


class LocalModelInferenceEngine:
    """Hardware-adaptive inference engine for local CPU and local CUDA GPU hosts."""

    def __init__(self, plan: dict[str, Any], cache_dir: str | None = None) -> None:
        self.plan = plan
        self.cache_dir = (
            cache_dir
            or (plan.get("hardware") or {}).get("hf_cache_dir")
            or os.environ.get("HF_HUB_CACHE")
            or os.environ.get("HF_HOME")
            or None
        )

    def _free_memory(self) -> None:
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def run_asr(self, wav_path: Path, *, allow_cpu_fallback: bool = True) -> dict[str, Any]:
        from faster_whisper import WhisperModel
        import ctranslate2
        import faster_whisper

        with wave.open(str(wav_path), "rb") as w:
            if w.getframerate() != 16000 or w.getnchannels() != 1:
                raise ValueError(
                    f"ASR requires 16 kHz mono PCM WAV; got {w.getframerate()} Hz, {w.getnchannels()} ch."
                )
            wav_dur = round(w.getnframes() / w.getframerate(), 3)

        asr_dev = self.plan.get("asr_device", "cpu")
        asr_compute = self.plan.get("asr_compute_type", "int8")
        t0 = time.perf_counter()
        model = None
        try:
            model = WhisperModel(
                ASR_MODEL_ID,
                device=asr_dev,
                compute_type=asr_compute,
                download_root=self.cache_dir,
            )
            load_sec = round(time.perf_counter() - t0, 3)
            t1 = time.perf_counter()
            seg_iter, info = model.transcribe(
                str(wav_path),
                language=ASR_SETTINGS["language"],
                task=ASR_SETTINGS["task"],
                beam_size=ASR_SETTINGS["beam_size"],
                vad_filter=ASR_SETTINGS["vad_filter"],
                word_timestamps=ASR_SETTINGS["word_timestamps"],
            )
            segments = []
            full_texts = []
            for idx, sg in enumerate(seg_iter):
                txt = (sg.text or "").strip()
                if txt:
                    full_texts.append(txt)
                segments.append({
                    "id": idx,
                    "start": round(float(sg.start), 3),
                    "end": round(float(sg.end), 3),
                    "text": txt,
                })
            inf_sec = round(time.perf_counter() - t1, 3)
        except Exception as exc:
            if not _is_oom_error(exc):
                raise
            if model is not None:
                del model
                model = None
            self._free_memory()
            if asr_dev == "cuda" and allow_cpu_fallback:
                self.plan["asr_device"] = "cpu"
                self.plan["asr_compute_type"] = "int8"
                return self.run_asr(wav_path, allow_cpu_fallback=False)
            raise RuntimeError(
                f"Insufficient RAM/VRAM during local Faster-Whisper ({asr_dev}/{asr_compute}) execution."
            ) from exc
        finally:
            if model is not None:
                del model
            self._free_memory()

        return {
            "model": ASR_MODEL_ID,
            "revision": ASR_REVISION,
            "versions": {"faster_whisper": faster_whisper.__version__, "ctranslate2": ctranslate2.__version__},
            "duration": wav_dur,
            "duration_after_vad": round(float(getattr(info, "duration_after_vad", wav_dur)), 3),
            "language": getattr(info, "language", ASR_SETTINGS["language"]),
            "text": " ".join(full_texts).strip(),
            "segments": segments,
            "device": asr_dev,
            "compute_type": asr_compute,
            "timings": {"model_load_sec": load_sec, "inference_sec": inf_sec},
        }

    def run_summarisation(
        self,
        chunks: list[str],
        inputs_sha256: str,
        *,
        allow_cpu_fallback: bool = True,
    ) -> dict[str, Any]:
        import torch
        import transformers
        from transformers import AutoModelForCausalLM, AutoTokenizer

        llm_dev = self.plan.get("llm_device", "cpu")
        dtype = torch.float16 if llm_dev == "cuda" else torch.float32
        t0 = time.perf_counter()
        model = None
        try:
            tokenizer = AutoTokenizer.from_pretrained(
                SUMMARISER_MODEL_ID,
                revision=SUMMARISER_REVISION,
                cache_dir=self.cache_dir,
            )
            major_tf = int(transformers.__version__.split(".")[0])
            load_kwargs: dict[str, Any] = {
                "revision": SUMMARISER_REVISION,
                "low_cpu_mem_usage": True,
                "cache_dir": self.cache_dir,
            }
            load_kwargs["dtype" if major_tf >= 5 else "torch_dtype"] = dtype
            model = AutoModelForCausalLM.from_pretrained(SUMMARISER_MODEL_ID, **load_kwargs)
            model.to(llm_dev)
            model.eval()
            gen_cfg = model.generation_config
            for attr in ("temperature", "top_p", "top_k", "min_new_tokens", "min_length", "max_length"):
                if hasattr(gen_cfg, attr):
                    setattr(gen_cfg, attr, None)
            gen_cfg.do_sample = False
            load_sec = round(time.perf_counter() - t0, 3)

            eos_ids = set(SUMMARISER_SETTINGS["eos_token_id"])
            pad_id = getattr(tokenizer, "pad_token_id", None) or SUMMARISER_SETTINGS["pad_token_id"]
            out_chunks = []
            t1 = time.perf_counter()
            with torch.inference_mode():
                for idx, src in enumerate(chunks):
                    messages = [
                        {"role": "system", "content": QWEN_SYSTEM_PROMPT},
                        {"role": "user", "content": QWEN_USER_PROMPT_TEMPLATE.format(source_text=src)},
                    ]
                    rendered = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
                    enc = tokenizer(rendered, return_tensors="pt", truncation=False, add_special_tokens=False)
                    in_len = int(enc["input_ids"].shape[1])
                    if in_len > SUMMARISER_SETTINGS["max_input_tokens"]:
                        raise ValueError(f"Chunk {idx} input_tokens={in_len} exceeds 2048 token limit.")
                    enc = {k: v.to(llm_dev) for k, v in enc.items()}
                    gen_out = model.generate(
                        **enc,
                        max_new_tokens=SUMMARISER_SETTINGS["max_new_tokens"],
                        do_sample=False,
                        repetition_penalty=SUMMARISER_SETTINGS["repetition_penalty"],
                        pad_token_id=pad_id,
                    )
                    trimmed = gen_out[0].tolist()[in_len:]
                    if pad_id not in eos_ids:
                        while trimmed and trimmed[-1] == pad_id:
                            trimmed.pop()
                    gen_len = len(trimmed)
                    ended_eos = bool(trimmed) and (trimmed[-1] in eos_ids)
                    hit_cap = gen_len >= SUMMARISER_SETTINGS["max_new_tokens"]
                    out_chunks.append({
                        "index": idx,
                        "source_text": src,
                        "notes": tokenizer.decode(trimmed, skip_special_tokens=True).strip(),
                        "inputs_sha256": inputs_sha256,
                        "input_tokens": in_len,
                        "output_tokens": gen_len,
                        "hit_max_new_tokens": hit_cap,
                        "natural_eos": ended_eos,
                    })
            inf_sec = round(time.perf_counter() - t1, 3)
        except Exception as exc:
            if not _is_oom_error(exc):
                raise
            if model is not None:
                del model
                model = None
            self._free_memory()
            if llm_dev == "cuda" and allow_cpu_fallback:
                self.plan["llm_device"] = "cpu"
                return self.run_summarisation(chunks, inputs_sha256, allow_cpu_fallback=False)
            raise RuntimeError(
                f"Insufficient RAM/VRAM running Qwen2.5-1.5B-Instruct on {llm_dev}. "
                "Configure a remote inference worker or GPU server."
            ) from exc
        finally:
            if model is not None:
                del model
            self._free_memory()

        return {
            "model": SUMMARISER_MODEL_ID,
            "revision": SUMMARISER_REVISION,
            "prompt_hash": QWEN_PROMPT_HASH,
            "inputs_sha256": inputs_sha256,
            "device": llm_dev,
            "timings": {"model_load_sec": load_sec, "inference_sec": inf_sec},
            "chunks": out_chunks,
        }

    def run_translation(
        self,
        english_notes_list: list[str],
        target_key: str,
        inputs_sha256: str = "",
        *,
        allow_cpu_fallback: bool = True,
    ) -> dict[str, Any]:
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        _, target_code = resolve_app_target_lang(target_key)
        nllb_dev = self.plan.get("nllb_device", "cpu")

        t0 = time.perf_counter()
        model = None
        try:
            tokenizer = AutoTokenizer.from_pretrained(
                TRANSLATION_MODEL_ID,
                revision=TRANSLATION_REVISION,
                src_lang=NLLB_SOURCE_LANG,
                cache_dir=self.cache_dir,
            )
            model = AutoModelForSeq2SeqLM.from_pretrained(
                TRANSLATION_MODEL_ID,
                revision=TRANSLATION_REVISION,
                cache_dir=self.cache_dir,
            )
            model.to(nllb_dev)
            model.eval()
            forced_bos = int(tokenizer.convert_tokens_to_ids(target_code))
            eos_id = getattr(tokenizer, "eos_token_id", 2) or 2
            pad_id = getattr(tokenizer, "pad_token_id", 1) or 1
            load_sec = round(time.perf_counter() - t0, 3)

            out_chunks = []
            t1 = time.perf_counter()
            with torch.inference_mode():
                for idx, en_text in enumerate(english_notes_list):
                    raw_enc = tokenizer(en_text, return_tensors="pt", truncation=False)
                    raw_len = int(raw_enc["input_ids"].shape[1])
                    input_truncated = raw_len > TRANSLATION_SETTINGS["max_input_tokens"]
                    enc = tokenizer(
                        en_text,
                        return_tensors="pt",
                        truncation=True,
                        max_length=TRANSLATION_SETTINGS["max_input_tokens"],
                    )
                    enc = {k: v.to(nllb_dev) for k, v in enc.items()}
                    gen_out = model.generate(
                        **enc,
                        forced_bos_token_id=forced_bos,
                        max_new_tokens=TRANSLATION_SETTINGS["max_new_tokens"],
                        do_sample=False,
                        num_beams=TRANSLATION_SETTINGS["num_beams"],
                        no_repeat_ngram_size=TRANSLATION_SETTINGS["no_repeat_ngram_size"],
                        length_penalty=TRANSLATION_SETTINGS["length_penalty"],
                    )
                    seq = gen_out[0].tolist()
                    while seq and seq[-1] == pad_id:
                        seq.pop()
                    gen_len = len(seq)
                    ended_eos = bool(seq) and (seq[-1] == eos_id)
                    hit_cap = gen_len >= TRANSLATION_SETTINGS["max_new_tokens"]
                    out_chunks.append({
                        "index": idx,
                        "english_notes": en_text,
                        "translation": tokenizer.decode(seq, skip_special_tokens=True).strip(),
                        "inputs_sha256": inputs_sha256,
                        "input_tokens": raw_len,
                        "input_truncated": input_truncated,
                        "output_tokens": gen_len,
                        "hit_max_new_tokens": hit_cap,
                        "natural_eos": ended_eos,
                    })
            inf_sec = round(time.perf_counter() - t1, 3)
        except Exception as exc:
            if not _is_oom_error(exc):
                raise
            if model is not None:
                del model
                model = None
            self._free_memory()
            if nllb_dev == "cuda" and allow_cpu_fallback:
                self.plan["nllb_device"] = "cpu"
                return self.run_translation(
                    english_notes_list,
                    target_key,
                    inputs_sha256=inputs_sha256,
                    allow_cpu_fallback=False,
                )
            raise RuntimeError(
                f"Insufficient RAM/VRAM running NLLB-200 ({target_code}) on {nllb_dev}."
            ) from exc
        finally:
            if model is not None:
                del model
            self._free_memory()

        return {
            "model": TRANSLATION_MODEL_ID,
            "revision": TRANSLATION_REVISION,
            "source_language": NLLB_SOURCE_LANG,
            "target_language": target_code,
            "forced_bos_token_id": forced_bos,
            "inputs_sha256": inputs_sha256,
            "device": nllb_dev,
            "timings": {"model_load_sec": load_sec, "inference_sec": inf_sec},
            "chunks": out_chunks,
        }

    def run_full_lecture(
        self,
        wav_path: Path,
        target_languages: tuple[str, ...],
        *,
        run_summarisation_chunks: bool = True,
    ) -> dict[str, Any]:
        """Execute ASR -> 180w chunking -> optional Qwen summarisation -> NLLB translation sequentially."""
        asr_res = self.run_asr(wav_path)
        chunks = chunk_asr_words(asr_res.get("text", ""), chunk_words=CHUNK_WORDS)
        if not chunks:
            raise ValueError("ASR returned empty transcript text; cannot generate notes.")
        inputs_sha = compute_chunks_sha256(chunks)
        if run_summarisation_chunks:
            sum_res = self.run_summarisation(chunks, inputs_sha)
            en_notes = [c["notes"] for c in sum_res["chunks"]]
            translations: dict[str, Any] = {}
            for tgt in target_languages:
                if tgt == "en":
                    continue
                short_k, _ = resolve_app_target_lang(tgt)
                translations[short_k] = self.run_translation(en_notes, short_k, inputs_sha256=inputs_sha)
        else:
            sum_res = {
                "model": "skipped_external_llm",
                "revision": "",
                "prompt_hash": QWEN_PROMPT_HASH,
                "inputs_sha256": inputs_sha,
                "timings": {"model_load_sec": 0.0, "inference_sec": 0.0},
                "skipped": True,
                "chunks": [],
            }
            translations = {}
        return {
            "is_real_inference": True,
            "summarisation_skipped": not run_summarisation_chunks,
            "hardware": self.plan.get("hardware") or {},
            "execution_plan": {
                "resolved_backend": self.plan.get("resolved_backend"),
                "asr_device": self.plan.get("asr_device"),
                "llm_device": self.plan.get("llm_device"),
                "nllb_device": self.plan.get("nllb_device"),
            },
            "asr": asr_res,
            "chunks_input": {
                "chunk_words": CHUNK_WORDS,
                "inputs_sha256": inputs_sha,
                "chunks": [
                    {"index": idx, "source_text": s, "inputs_sha256": inputs_sha}
                    for idx, s in enumerate(chunks)
                ],
            },
            "summary_en": sum_res,
            "translations": translations,
        }
