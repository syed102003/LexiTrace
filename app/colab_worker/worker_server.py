"""Authenticated Google Colab T4 GPU worker executing the exact frozen Stage C pipeline."""

from dataclasses import dataclass
import gc
import hmac
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import uuid
import wave

from flask import Flask, jsonify, request
from werkzeug.utils import secure_filename

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import SUPPORTED_LANGUAGES
from app.services.frozen_spec import (
    ASR_MODEL_ID,
    ASR_REVISION,
    ASR_SETTINGS,
    CHUNK_WORDS,
    NLLB_SOURCE_LANG,
    NLLB_TARGETS,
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


class FrozenColabPipelineEngine:
    """Loads and runs Faster-Whisper large-v3, Qwen2.5-1.5B-Instruct, and NLLB-200 on Colab T4 CUDA."""

    def __init__(self, cache_dir: str | None = None, sequential_vram_unload: bool = True) -> None:
        self.cache_dir = cache_dir
        self.sequential_vram_unload = sequential_vram_unload
        self._lock = threading.Lock()
        self.last_env: dict = {}

    def get_hardware_status(self) -> dict:
        import importlib

        info = {
            "python": sys.version.split()[0],
            "cuda_available": False,
            "gpu_name": "Unavailable",
            "vram_total_gib": 0.0,
            "packages": {},
        }
        for pkg in ("torch", "transformers", "faster_whisper", "ctranslate2"):
            try:
                mod = importlib.import_module(pkg)
                info["packages"][pkg] = getattr(mod, "__version__", "installed")
                if pkg == "torch" and mod.cuda.is_available():
                    info["cuda_available"] = True
                    info["gpu_name"] = mod.cuda.get_device_name(0)
                    props = mod.cuda.get_device_properties(0)
                    info["vram_total_gib"] = round(props.total_memory / (1024**3), 2)
            except Exception:
                info["packages"][pkg] = None
        self.last_env = info
        return info

    def _free_cuda(self) -> None:
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def run_asr(self, wav_path: Path) -> dict:
        from faster_whisper import WhisperModel
        import faster_whisper
        import ctranslate2

        with wave.open(str(wav_path), "rb") as w:
            if w.getframerate() != 16000 or w.getnchannels() != 1:
                raise ValueError(
                    f"Worker requires 16 kHz mono WAV; received {w.getframerate()} Hz, {w.getnchannels()} ch"
                )
            wav_dur = round(w.getnframes() / w.getframerate(), 3)

        t0 = time.perf_counter()
        model = WhisperModel(
            ASR_REVISION if Path(ASR_REVISION).exists() else ASR_MODEL_ID,
            device=ASR_SETTINGS["device"],
            compute_type=ASR_SETTINGS["compute_type"],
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

        del model
        if self.sequential_vram_unload:
            self._free_cuda()

        return {
            "model": ASR_MODEL_ID,
            "revision": ASR_REVISION,
            "versions": {"faster_whisper": faster_whisper.__version__, "ctranslate2": ctranslate2.__version__},
            "duration": wav_dur,
            "duration_after_vad": round(float(getattr(info, "duration_after_vad", wav_dur)), 3),
            "language": getattr(info, "language", ASR_SETTINGS["language"]),
            "language_probability": round(float(getattr(info, "language_probability", 0.0)), 4),
            "text": " ".join(full_texts).strip(),
            "segments": segments,
            "timings": {"model_load_sec": load_sec, "inference_sec": inf_sec},
        }

    def run_summarisation(self, chunks: list[str], inputs_sha256: str) -> dict:
        import torch
        import transformers
        from transformers import AutoModelForCausalLM, AutoTokenizer

        t0 = time.perf_counter()
        tokenizer = AutoTokenizer.from_pretrained(SUMMARISER_MODEL_ID, revision=SUMMARISER_REVISION, cache_dir=self.cache_dir)
        major_tf = int(transformers.__version__.split(".")[0])
        load_kwargs = {"revision": SUMMARISER_REVISION, "low_cpu_mem_usage": True, "cache_dir": self.cache_dir}
        load_kwargs["dtype" if major_tf >= 5 else "torch_dtype"] = torch.float16
        model = AutoModelForCausalLM.from_pretrained(SUMMARISER_MODEL_ID, **load_kwargs)
        model.to("cuda")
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
                    raise ValueError(f"Chunk {idx} input_tokens={in_len} exceeds 2048 limit (truncation forbidden)")
                enc = {k: v.to("cuda") for k, v in enc.items()}
                gen_out = model.generate(
                    **enc,
                    max_new_tokens=SUMMARISER_SETTINGS["max_new_tokens"],
                    do_sample=False,
                    repetition_penalty=SUMMARISER_SETTINGS["repetition_penalty"],
                    pad_token_id=pad_id,
                )
                gen_seq = gen_out[0].tolist()[in_len:]
                trimmed = list(gen_seq)
                if pad_id not in eos_ids:
                    while trimmed and trimmed[-1] == pad_id:
                        trimmed.pop()
                gen_len = len(trimmed)
                ended_eos = bool(trimmed) and (trimmed[-1] in eos_ids)
                hit_cap = gen_len >= SUMMARISER_SETTINGS["max_new_tokens"]
                notes_text = tokenizer.decode(trimmed, skip_special_tokens=True).strip()
                out_chunks.append({
                    "index": idx,
                    "source_text": src,
                    "notes": notes_text,
                    "inputs_sha256": inputs_sha256,
                    "input_tokens": in_len,
                    "output_tokens": gen_len,
                    "hit_max_new_tokens": hit_cap,
                    "natural_eos": ended_eos,
                })
        inf_sec = round(time.perf_counter() - t1, 3)

        del model
        if self.sequential_vram_unload:
            self._free_cuda()

        return {
            "model": SUMMARISER_MODEL_ID,
            "revision": SUMMARISER_REVISION,
            "prompt_hash": QWEN_PROMPT_HASH,
            "inputs_sha256": inputs_sha256,
            "timings": {"model_load_sec": load_sec, "inference_sec": inf_sec},
            "chunks": out_chunks,
        }

    def run_translation(self, english_notes_list: list[str], target_key: str, inputs_sha256: str = "") -> dict:
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        if target_key in NLLB_TARGETS:
            target_code = NLLB_TARGETS[target_key]["code"]
        elif target_key in SUPPORTED_LANGUAGES and target_key != "en":
            target_code = SUPPORTED_LANGUAGES[target_key]["nllb_code"]
        else:
            raise ValueError(f"Unsupported NLLB target key: {target_key!r}")

        t0 = time.perf_counter()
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
        device = "cuda" if torch.cuda.is_available() else "cpu"
        model.to(device)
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
                enc = {k: v.to(device) for k, v in enc.items()}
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
                trans_text = tokenizer.decode(seq, skip_special_tokens=True).strip()
                out_chunks.append({
                    "index": idx,
                    "english_notes": en_text,
                    "translation": trans_text,
                    "inputs_sha256": inputs_sha256,
                    "input_tokens": raw_len,
                    "input_truncated": input_truncated,
                    "output_tokens": gen_len,
                    "hit_max_new_tokens": hit_cap,
                    "natural_eos": ended_eos,
                })
        inf_sec = round(time.perf_counter() - t1, 3)

        del model
        if self.sequential_vram_unload:
            self._free_cuda()

        return {
            "model": TRANSLATION_MODEL_ID,
            "revision": TRANSLATION_REVISION,
            "source_language": NLLB_SOURCE_LANG,
            "target_language": target_code,
            "forced_bos_token_id": forced_bos,
            "inputs_sha256": inputs_sha256,
            "timings": {"model_load_sec": load_sec, "inference_sec": inf_sec},
            "chunks": out_chunks,
        }


@dataclass
class WorkerJobState:
    job_id: str
    lecture_title: str
    status: str = "queued"
    stage_key: str = "queued"
    progress_pct: int = 0
    stage_message: str = "Queued on Colab worker."
    error: str = ""
    result: dict | None = None


def create_worker_app(
    auth_token: str | None = None,
    engine=None,
    work_dir: Path | None = None,
) -> Flask:
    """Create the authenticated Colab T4 worker HTTP service."""
    token = auth_token if auth_token is not None else os.environ.get("LEXITRACE_WORKER_TOKEN", "")
    if not token or len(token) < 16:
        raise ValueError("LEXITRACE_WORKER_TOKEN must be set (>= 16 characters); refusing unauthenticated worker startup.")

    app = Flask("lexitrace_colab_worker")
    app.config["WORKER_TOKEN"] = token
    app.config["WORKER_WORK_DIR"] = Path(work_dir or tempfile.mkdtemp(prefix="lexitrace_worker_"))
    app.config["WORKER_WORK_DIR"].mkdir(parents=True, exist_ok=True)
    app.config["WORKER_ENGINE"] = engine or FrozenColabPipelineEngine(
        cache_dir=os.environ.get("HF_HUB_CACHE") or os.environ.get("HF_HOME"),
    )
    app.config["WORKER_JOBS"] = {}
    app.config["WORKER_LOCK"] = threading.Lock()
    app.config["JOB_THREADS"] = {}

    def _require_auth():
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Missing Bearer Authorization header."}), 401
        supplied = auth_header[7:].strip()
        if not hmac.compare_digest(supplied, app.config["WORKER_TOKEN"]):
            return jsonify({"error": "Invalid worker authentication token."}), 403
        return None

    @app.before_request
    def auth_guard():
        return _require_auth()

    @app.get("/health")
    def health():
        eng = app.config["WORKER_ENGINE"]
        hw = eng.get_hardware_status()
        return jsonify({
            "status": "ok",
            "worker_type": "lexitrace_colab_t4_worker",
            "gpu_available": bool(hw.get("cuda_available", False)),
            "hardware": hw,
            "frozen_revisions": {
                "asr": f"{ASR_MODEL_ID}@{ASR_REVISION}",
                "summariser": f"{SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION}",
                "translation": f"{TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION}",
                "prompt_hash": QWEN_PROMPT_HASH,
            },
        })

    @app.post("/jobs/process")
    def process_lecture():
        if "audio" not in request.files:
            return jsonify({"error": "Missing multipart 'audio' 16 kHz mono WAV file."}), 400
        up = request.files["audio"]
        if not up or not up.filename:
            return jsonify({"error": "Audio filename is empty."}), 400

        job_id = str(uuid.uuid4())
        lecture_title = (request.form.get("lecture_title") or Path(up.filename).stem).strip()
        raw_targets = request.form.get("target_languages", "hi,ur")
        targets = [
            t.strip()
            for t in raw_targets.split(",")
            if t.strip() in SUPPORTED_LANGUAGES and t.strip() != "en"
        ] or ["hi", "ur"]

        wav_path = app.config["WORKER_WORK_DIR"] / f"{job_id}_{secure_filename(up.filename)}"
        up.save(str(wav_path))

        st = WorkerJobState(job_id=job_id, lecture_title=lecture_title)
        with app.config["WORKER_LOCK"]:
            app.config["WORKER_JOBS"][job_id] = st

        def _worker():
            eng = app.config["WORKER_ENGINE"]
            try:
                st.status = "running"
                st.stage_key = "asr_transcription"
                st.progress_pct = 20
                st.stage_message = f"Running {ASR_MODEL_ID}@{ASR_REVISION[:8]}..."
                asr_res = eng.run_asr(wav_path)

                chunks = chunk_asr_words(asr_res.get("text", ""), chunk_words=CHUNK_WORDS)
                if not chunks:
                    raise ValueError("ASR returned empty transcript text; cannot proceed to summarisation.")
                inputs_sha = compute_chunks_sha256(chunks)

                st.stage_key = "english_summarisation"
                st.progress_pct = 55
                st.stage_message = f"Running {SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION[:8]} on {len(chunks)} chunks..."
                sum_res = eng.run_summarisation(chunks, inputs_sha)
                en_notes = [c["notes"] for c in sum_res["chunks"]]

                translations = {}
                for i, tgt in enumerate(targets):
                    st.stage_key = "translating_hi_ur"
                    st.progress_pct = 75 + (i * 10)
                    t_meta = NLLB_TARGETS.get(tgt) or SUPPORTED_LANGUAGES[tgt]
                    t_label = t_meta.get("code") or t_meta.get("nllb_code", tgt)
                    st.stage_message = f"Running {TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION[:8]} -> {t_label}..."
                    translations[tgt] = eng.run_translation(en_notes, tgt, inputs_sha256=inputs_sha)

                st.result = {
                    "worker_job_id": job_id,
                    "lecture_title": lecture_title,
                    "is_real_inference": True,
                    "hardware": eng.get_hardware_status(),
                    "pinned_revisions": {
                        "asr": f"{ASR_MODEL_ID}@{ASR_REVISION}",
                        "summariser": f"{SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION}",
                        "translation": f"{TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION}",
                        "prompt_hash": QWEN_PROMPT_HASH,
                    },
                    "asr": asr_res,
                    "chunks_input": {
                        "chunk_words": CHUNK_WORDS,
                        "inputs_sha256": inputs_sha,
                        "chunks": [{"index": idx, "source_text": s, "inputs_sha256": inputs_sha} for idx, s in enumerate(chunks)],
                    },
                    "summary_en": sum_res,
                    "translations": translations,
                }
                st.status = "completed"
                st.stage_key = "completed"
                st.progress_pct = 100
                st.stage_message = "Colab T4 inference completed cleanly."
            except Exception as exc:
                st.status = "failed"
                st.stage_key = "failed"
                st.progress_pct = 100
                st.error = str(exc)
                st.stage_message = f"Worker inference error: {exc}"
            finally:
                try:
                    if wav_path.is_file():
                        wav_path.unlink()
                except OSError:
                    pass

        t = threading.Thread(target=_worker, daemon=True)
        app.config["JOB_THREADS"][job_id] = t
        t.start()
        return jsonify({"worker_job_id": job_id, "status": "queued"}), 202

    @app.get("/jobs/<job_id>")
    def get_job_status(job_id: str):
        with app.config["WORKER_LOCK"]:
            st = app.config["WORKER_JOBS"].get(job_id)
        if st is None:
            return jsonify({"error": "Worker job not found."}), 404
        return jsonify({
            "worker_job_id": st.job_id,
            "status": st.status,
            "stage_key": st.stage_key,
            "progress_pct": st.progress_pct,
            "stage_message": st.stage_message,
            "error": st.error,
        })

    @app.get("/jobs/<job_id>/result")
    def get_job_result(job_id: str):
        with app.config["WORKER_LOCK"]:
            st = app.config["WORKER_JOBS"].get(job_id)
        if st is None:
            return jsonify({"error": "Worker job not found."}), 404
        if st.status != "completed" or st.result is None:
            return jsonify({"error": f"Job not ready (status={st.status!r}).", "status": st.status, "worker_error": st.error}), 409
        return jsonify(st.result)

    @app.post("/translate-note")
    def translate_single_note():
        data = request.get_json(silent=True) or {}
        en_text = str(data.get("english_note", "")).strip()
        if not en_text:
            return jsonify({"error": "english_note cannot be empty."}), 400
        targets = data.get("targets") or ["hi", "ur"]
        if not isinstance(targets, list) or not all(t in SUPPORTED_LANGUAGES and t != "en" for t in targets):
            return jsonify({"error": "targets must be a subset of ['hi', 'ur', 'kn', 'ta', 'ml']."}), 400

        eng = app.config["WORKER_ENGINE"]
        out = {}
        for tgt in targets:
            res = eng.run_translation([en_text], tgt)
            ch = res["chunks"][0]
            out[tgt] = {
                "translated_text": ch["translation"],
                "target_language": res["target_language"],
                "input_tokens": ch["input_tokens"],
                "output_tokens": ch["output_tokens"],
                "hit_max_new_tokens": ch["hit_max_new_tokens"],
                "natural_eos": ch["natural_eos"],
                "model_info": f"{TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION}",
                "is_real_inference": True,
            }
        return jsonify({"translations": out})

    return app


def main() -> None:
    port = int(os.environ.get("LEXITRACE_WORKER_PORT", "8000"))
    app = create_worker_app()
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
