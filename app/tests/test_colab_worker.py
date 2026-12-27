"""Milestone 3 tests for the frozen Stage C Colab T4 worker integration."""

from __future__ import annotations

from contextlib import closing
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave
from werkzeug.serving import make_server

from app import create_app
from app.colab_worker.worker_server import create_worker_app
from app.config import AppConfig
from app.db import connect_sqlite, set_app_setting
from app.services import sources as sources_mod
from app.services.sources import YouTubeSourceAdapter
from app.services.frozen_spec import (
    ASR_MODEL_ID,
    ASR_REVISION,
    CHUNK_WORDS,
    NLLB_TARGETS,
    QWEN_PROMPT_HASH,
    SUMMARISER_MODEL_ID,
    SUMMARISER_REVISION,
    TRANSLATION_MODEL_ID,
    TRANSLATION_REVISION,
    chunk_asr_words,
    compute_chunks_sha256,
)

def _write_test_wav(path: Path, seconds: float = 18.0, sample_rate: int = 16000) -> None:
    """Create a valid 16 kHz mono PCM WAV with an audible speech-like gap between 5s and 10s."""
    path.parent.mkdir(parents=True, exist_ok=True)
    total_frames = int(seconds * sample_rate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        parts = []
        for i in range(total_frames):
            t_sec = i / sample_rate
            audible = (t_sec <= 4.0) or (5.0 <= t_sec <= 10.0) or (12.0 <= t_sec <= 16.0)
            val = int(5000 * math.sin(2.0 * math.pi * 440.0 * t_sec)) if audible else 0
            parts.append(struct.pack("<h", val))
        w.writeframes(b"".join(parts))

class MockFrozenEngine:
    """Deterministic local mock of FrozenColabPipelineEngine matching exact Colab T4 schemas."""

    def __init__(self, fail_on_summarisation: bool = False) -> None:
        self.fail_on_summarisation = fail_on_summarisation
        self.retranslate_calls: list[tuple[str, str]] = []

    def get_hardware_status(self) -> dict:
        return {
            "cuda_available": True,
            "gpu_name": "Tesla T4 (Mocked for Local Unit Test)",
            "vram_total_gib": 15.0,
            "packages": {"torch": "2.5.1+cu121"},
        }

    def run_asr(self, wav_path: Path) -> dict:
        with wave.open(str(wav_path), "rb") as w:
            assert w.getframerate() == 16000
            assert w.getnchannels() == 1
            dur = round(w.getnframes() / w.getframerate(), 3)

        seg0 = (
            "Polynomials with different roots must not be confused with identical factors. "
            + " ".join(f"term{chr(65 + (i % 26))}{chr(97 + ((i // 26) % 26))}" for i in range(175))
        )
        seg1 = "This step repeats cleanly. This step repeats cleanly. This step repeats cleanly."
        seg2 = "Look at the matrix on the slide with scaling factor 1/2 and O(n log n)."
        return {
            "model": ASR_MODEL_ID,
            "revision": ASR_REVISION,
            "duration": dur,
            "duration_after_vad": dur,
            "language": "en",
            "language_probability": 0.99,
            "text": f"{seg0} {seg1} {seg2}",
            "segments": [
                {"id": 0, "start": 0.0, "end": 4.0, "text": seg0},
                {"id": 1, "start": 12.0, "end": 14.0, "text": seg1},
                {"id": 2, "start": 14.0, "end": 16.0, "text": seg2},
            ],
            "timings": {"model_load_sec": 0.1, "inference_sec": 0.2},
        }

    def run_summarisation(self, chunks: list[str], inputs_sha256: str) -> dict:
        if self.fail_on_summarisation:
            raise RuntimeError("Simulated CUDA OOM during Qwen2.5-1.5B summarisation.")
        notes = [
            "- Distinct vs identical polynomial roots require separate factorization checks.",
            "- Scaling factor 1/2 applies to the O(n log n) recurrence shown on the lecture slide.",
        ]
        out_chunks = []
        for idx, src in enumerate(chunks):
            txt = notes[idx % len(notes)]
            out_chunks.append({
                "index": idx,
                "source_text": src,
                "notes": txt,
                "inputs_sha256": inputs_sha256,
                "input_tokens": len(src.split()) + 60,
                "output_tokens": 24,
                "hit_max_new_tokens": False,
                "natural_eos": True,
                "likely_forced_cutoff": False,
            })
        return {
            "model": SUMMARISER_MODEL_ID,
            "revision": SUMMARISER_REVISION,
            "prompt_hash": QWEN_PROMPT_HASH,
            "inputs_sha256": inputs_sha256,
            "timings": {"model_load_sec": 0.1, "inference_sec": 0.2},
            "chunks": out_chunks,
        }

    def run_translation(self, english_notes_list: list[str], target_key: str, inputs_sha256: str = "") -> dict:
        out_chunks = []
        for idx, en in enumerate(english_notes_list):
            self.retranslate_calls.append((target_key, en))
            if target_key == "hi":
                translated = f"हिंदी अनुवाद ({idx}): {en[:48]}।"
            elif target_key == "ur":
                translated = f"اردو ترجمہ ({idx}): {en[:48]}۔"
            else:
                raise ValueError(target_key)
            out_chunks.append({
                "index": idx,
                "english_notes": en,
                "translation": translated,
                "inputs_sha256": inputs_sha256,
                "input_tokens": 20,
                "input_truncated": False,
                "output_tokens": 28,
                "hit_max_new_tokens": False,
                "natural_eos": True,
            })
        return {
            "model": TRANSLATION_MODEL_ID,
            "revision": TRANSLATION_REVISION,
            "source_language": "eng_Latn",
            "target_language": NLLB_TARGETS[target_key]["code"],
            "forced_bos_token_id": NLLB_TARGETS[target_key]["forced_bos_token_id"],
            "inputs_sha256": inputs_sha256,
            "timings": {"model_load_sec": 0.1, "inference_sec": 0.15},
            "chunks": out_chunks,
        }

class ColabWorkerIntegrationTests(unittest.TestCase):
    TOKEN = "test-lexitrace-worker-token-2026"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.appdata = self.root / "AppData"
        self.cfg = AppConfig.from_env(appdata_root=self.appdata, job_step_delay_sec=0.0)
        self.app = create_app(self.cfg)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

        self.mock_engine = MockFrozenEngine()
        self.worker_app = create_worker_app(
            auth_token=self.TOKEN,
            engine=self.mock_engine,
            work_dir=self.root / "worker_tmp",
        )
        self.worker_server = make_server("127.0.0.1", 0, self.worker_app, threaded=True)
        self.worker_url = f"http://127.0.0.1:{self.worker_server.server_port}"
        self.worker_thread = threading.Thread(target=self.worker_server.serve_forever, daemon=True)
        self.worker_thread.start()

    def tearDown(self) -> None:
        try:
            self.worker_server.shutdown()
            self.worker_server.server_close()
        except Exception:
            pass
        self._tmp.cleanup()

    def test_01_frozen_spec_and_notebook_invariants(self) -> None:
        self.assertEqual(ASR_MODEL_ID, "Systran/faster-whisper-large-v3")
        self.assertEqual(ASR_REVISION, "edaa852ec7e145841d8ffdb056a99866b5f0a478")
        self.assertEqual(SUMMARISER_MODEL_ID, "Qwen/Qwen2.5-1.5B-Instruct")
        self.assertEqual(SUMMARISER_REVISION, "989aa7980e4cf806f80c7fef2b1adb7bc71aa306")
        self.assertEqual(QWEN_PROMPT_HASH, "bf05deba60")
        self.assertEqual(TRANSLATION_MODEL_ID, "facebook/nllb-200-distilled-600M")
        self.assertEqual(TRANSLATION_REVISION, "f8d333a098d19b4fd9a8b18f94170487ad3f821d")
        self.assertEqual(CHUNK_WORDS, 180)
        self.assertEqual(NLLB_TARGETS["hi"]["forced_bos_token_id"], 256068)
        self.assertEqual(NLLB_TARGETS["ur"]["forced_bos_token_id"], 256190)

        chunks = chunk_asr_words(" ".join(["term"] * 181), chunk_words=180)
        self.assertEqual(len(chunks), 2)
        self.assertEqual(compute_chunks_sha256(chunks), compute_chunks_sha256(chunks))

        nb_path = Path(__file__).resolve().parents[1] / "colab_worker" / "LexiTrace_Colab_T4_Worker.ipynb"
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb["nbformat"], 4)
        self.assertGreaterEqual(len(nb["cells"]), 6)

    def test_02_worker_auth_guards(self) -> None:
        with self.assertRaises(ValueError):
            create_worker_app(auth_token="short", engine=self.mock_engine)

        wc = self.worker_app.test_client()
        r_no_auth = wc.get("/health")
        self.assertEqual(r_no_auth.status_code, 401)

        r_bad = wc.get("/health", headers={"Authorization": "Bearer wrong-token-1234567890"})
        self.assertEqual(r_bad.status_code, 403)

        r_ok = wc.get("/health", headers={"Authorization": f"Bearer {self.TOKEN}"})
        self.assertEqual(r_ok.status_code, 200)
        body = r_ok.get_json()
        self.assertEqual(body["frozen_revisions"]["prompt_hash"], "bf05deba60")

    def test_03_colab_config_validation_and_missing_creds_rejection(self) -> None:
        r_bad = self.client.post(
            "/api/worker/config",
            json={"backend_mode": "colab_remote", "worker_url": ""},
        )
        self.assertEqual(r_bad.status_code, 400)

        wav_path = self.root / "sample_16k.wav"
        _write_test_wav(wav_path, seconds=2.0)
        with wav_path.open("rb") as fh:
            r_upload_rejected = self.client.post(
                "/api/lectures/upload",
                data={"title": "Missing Creds", "backend_mode": "colab_remote", "file": (fh, "sample_16k.wav")},
                content_type="multipart/form-data",
            )
        self.assertEqual(r_upload_rejected.status_code, 400)

    def test_04_end_to_end_colab_worker_pipeline_and_retranslate(self) -> None:
        cfg_res = self.client.post(
            "/api/worker/config",
            json={
                "backend_mode": "colab_remote",
                "worker_url": self.worker_url,
                "worker_token": self.TOKEN,
            },
        )
        self.assertEqual(cfg_res.status_code, 200)

        health_res = self.client.post("/api/worker/health", json={})
        self.assertEqual(health_res.status_code, 200)
        self.assertTrue(health_res.get_json()["connected"])

        sys_res = self.client.get("/api/system").get_json()
        self.assertEqual(sys_res["backend_mode"], "colab_remote")
        self.assertTrue(sys_res["is_real_model_inference"])
        self.assertTrue(sys_res["worker_configured"])
        self.assertNotIn("worker_token", sys_res)

        wav_path = self.root / "lecture_30s.wav"
        _write_test_wav(wav_path, seconds=30.0)
        with wav_path.open("rb") as fh:
            up_res = self.client.post(
                "/api/lectures/upload",
                data={"title": "Algebraic Polynomials", "course_tag": "CS-301", "file": (fh, "lecture_30s.wav")},
                content_type="multipart/form-data",
            )
        self.assertEqual(up_res.status_code, 202)
        up_json = up_res.get_json()
        lecture_id = up_json["lecture_id"]
        job_id = up_json["job_id"]

        runner = self.app.extensions["lexitrace_runner"]
        self.assertTrue(runner.wait_for_job(job_id, timeout=15.0))

        detail = self.client.get(f"/api/lectures/{lecture_id}").get_json()
        lec = detail["lecture"]
        job = detail["latest_job"]
        self.assertEqual(job["status"], "completed")
        self.assertTrue(bool(job["remote_job_id"]))
        self.assertTrue(lec["stage_telemetry"]["is_real_inference"])
        self.assertEqual(lec["stage_telemetry"]["prompt_hash"], "bf05deba60")
        self.assertGreaterEqual(lec["stage_telemetry"]["speech_gap_audit"]["gap_count"], 1)

        segs = detail["segments"]
        notes = detail["notes"]
        self.assertEqual(len(segs), 3)
        self.assertEqual(len(notes), 2)
        self.assertEqual(segs[0]["asr_uncertainty_flag"], "Contrast_Polarity_Risk")
        self.assertEqual(segs[1]["asr_uncertainty_flag"], "Repetition_Loop_Suspected")
        self.assertEqual(segs[2]["asr_uncertainty_flag"], "Slide_Context_Missing")

        note1_codes = {f["code"] for f in notes[1]["risk_flags"]}
        self.assertIn("missing_slide_context", note1_codes)
        self.assertIn("COLAB_T4_REAL", notes[0]["pipeline_model_info"])
        self.assertIn("hi", notes[0]["translation_metrics"])
        self.assertIn("word_count", notes[0]["translation_metrics"]["hi"])

        note_id = notes[0]["id"]
        patch_res = self.client.patch(
            f"/api/notes/{note_id}",
            json={"english_note": "- Distinct vs identical polynomial roots require 2 separate checks."},
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertTrue(patch_res.get_json()["note"]["translation_stale_hi"])

        retrans_res = self.client.post(f"/api/notes/{note_id}/retranslate", json={"targets": ["hi", "ur"]})
        self.assertEqual(retrans_res.status_code, 200)
        rt_json = retrans_res.get_json()
        self.assertTrue(rt_json["is_real_inference"])
        self.assertFalse(rt_json["note"]["translation_stale_hi"])
        self.assertIn("हिंदी अनुवाद", rt_json["note"]["hindi_translation"])
        self.assertIn("اردو ترجمہ", rt_json["note"]["urdu_translation"])

        self.worker_server.shutdown()
        self.worker_server.server_close()
        retrans_down = self.client.post(f"/api/notes/{note_id}/retranslate", json={"targets": ["hi"]})
        self.assertEqual(retrans_down.status_code, 503)

    def test_05_worker_disconnect_marks_job_interrupted_without_stub_fallback(self) -> None:
        self.worker_server.shutdown()
        self.worker_server.server_close()

        self.app.extensions["colab_runtime"] = {
            "backend_mode": "colab_remote",
            "worker_url": self.worker_url,
            "worker_token": self.TOKEN,
        }

        health_down = self.client.post("/api/worker/health", json={})
        self.assertEqual(health_down.status_code, 503)
        self.assertFalse(health_down.get_json()["connected"])

        wav_path = self.root / "drop_test.wav"
        _write_test_wav(wav_path, seconds=2.0)
        with wav_path.open("rb") as fh:
            up_res = self.client.post(
                "/api/lectures/upload",
                data={"title": "Disconnect Test", "file": (fh, "drop_test.wav")},
                content_type="multipart/form-data",
            )
        self.assertEqual(up_res.status_code, 202)
        lecture_id = up_res.get_json()["lecture_id"]
        job_id = up_res.get_json()["job_id"]

        runner = self.app.extensions["lexitrace_runner"]
        self.assertTrue(runner.wait_for_job(job_id, timeout=15.0))

        detail = self.client.get(f"/api/lectures/{lecture_id}").get_json()
        self.assertEqual(detail["latest_job"]["status"], "interrupted")
        self.assertEqual(detail["notes"], [])
        self.assertIn("unreachable", detail["latest_job"]["error_message"].lower())

        with closing(connect_sqlite(self.cfg.db_path)) as conn:
            row = conn.execute("SELECT status FROM processing_jobs WHERE id = ?", (job_id,)).fetchone()
            self.assertEqual(row["status"], "interrupted")

    def test_06_youtube_yt_dlp_retrieval_handoff_and_error_cases(self) -> None:
        cfg_res = self.client.post(
            "/api/worker/config",
            json={
                "backend_mode": "colab_remote",
                "worker_url": self.worker_url,
                "worker_token": self.TOKEN,
            },
        )
        self.assertEqual(cfg_res.status_code, 200)

        captured_cmds: list[list[str]] = []

        def fake_yt_dlp_success(cmd, **kwargs):
            captured_cmds.append(list(cmd))
            out_idx = cmd.index("--output") + 1
            out_path = Path(cmd[out_idx].replace("%(id)s", "4RixMPF4xis").replace("%(ext)s", "wav"))
            _write_test_wav(out_path, seconds=18.0)
            return subprocess.CompletedProcess(cmd, 0, stdout="100% downloaded", stderr="")

        with patch("app.services.sources._find_yt_dlp_command", return_value=["yt-dlp"]), patch(
            "app.services.sources.subprocess.run", side_effect=fake_yt_dlp_success
        ):
            insp = self.client.post(
                "/api/lectures/inspect-url",
                json={"url": "https://www.youtube.com/watch?v=4RixMPF4xis"},
            ).get_json()
            self.assertEqual(insp["platform"], "youtube")
            self.assertTrue(insp["is_permitted_attempt"])

            sub = self.client.post(
                "/api/lectures/url",
                json={"url": "https://www.youtube.com/watch?v=4RixMPF4xis", "title": "AI vs ML Lecture"},
            )
            self.assertEqual(sub.status_code, 202)
            sub_json = sub.get_json()
            self.assertEqual(sub_json["backend_mode"], "colab_remote")

            runner = self.app.extensions["lexitrace_runner"]
            self.assertTrue(runner.wait_for_job(sub_json["job_id"], timeout=15.0))

        self.assertEqual(len(captured_cmds), 1)
        self.assertIn("--no-playlist", captured_cmds[0])
        self.assertNotIn("--cookies-from-browser", captured_cmds[0])

        detail = self.client.get(f"/api/lectures/{sub_json['lecture_id']}").get_json()
        self.assertEqual(detail["lecture"]["backend_mode"], "colab_remote")
        self.assertEqual(detail["lecture"]["retrieval_status"], "downloaded_yt_dlp")
        self.assertEqual(detail["latest_job"]["status"], "completed")
        self.assertTrue(detail["lecture"]["stage_telemetry"]["is_real_inference"])
        self.assertEqual(len(detail["notes"]), 2)

        sys_after = self.client.get("/api/system").get_json()
        self.assertEqual(sys_after["backend_mode"], "colab_remote")
        self.assertEqual(sys_after["worker_url"], self.worker_url)
        self.assertTrue(sys_after["has_worker_token"])

        adapter = YouTubeSourceAdapter()
        desc = adapter.inspect_and_normalize(
            "https://www.youtube.com/watch?v=4RixMPF4xis",
            __import__("urllib.parse").parse.urlparse("https://www.youtube.com/watch?v=4RixMPF4xis"),
        )
        from dataclasses import replace

        perm_desc = replace(desc, is_supported=True, is_permitted_attempt=True)

        for stderr_msg, expected_status in (
            ("ERROR: Private video. Sign in if you've been granted access", "access_restricted"),
            ("ERROR: This video uses Widevine DRM protection", "drm_protected"),
            ("ERROR: Video unavailable", "video_unavailable"),
            ("ERROR: Requested format is not available", "unsupported_format"),
        ):
            with patch.object(sources_mod, "_find_yt_dlp_command", return_value=["yt-dlp"]), patch.object(
                sources_mod.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(["yt-dlp"], 1, stdout="", stderr=stderr_msg),
            ):
                res = adapter.retrieve_media(perm_desc, self.root / "yt_err", 99)
                self.assertFalse(res.succeeded)
                self.assertEqual(res.retrieval_status, expected_status)

        with patch.object(sources_mod, "_find_yt_dlp_command", return_value=["yt-dlp"]), patch.object(
            sources_mod.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired(["yt-dlp"], 300),
        ):
            res_to = adapter.retrieve_media(perm_desc, self.root / "yt_err", 100)
            self.assertFalse(res_to.succeeded)
            self.assertEqual(res_to.retrieval_status, "download_timeout")

    def test_07_colab_config_persists_across_reload_without_token_leak(self) -> None:
        with self.assertRaises(ValueError):
            set_app_setting(self.cfg.db_path, "worker_token", "should-never-save")

        save_res = self.client.post(
            "/api/worker/config",
            json={
                "backend_mode": "colab_remote",
                "worker_url": self.worker_url,
                "worker_token": self.TOKEN,
            },
        )
        self.assertEqual(save_res.status_code, 200)

        reloaded_app = create_app(self.cfg)
        reloaded_app.config["TESTING"] = True
        reloaded_client = reloaded_app.test_client()

        sys_reloaded = reloaded_client.get("/api/system").get_json()
        self.assertEqual(sys_reloaded["backend_mode"], "colab_remote")
        self.assertEqual(sys_reloaded["worker_url"], self.worker_url)
        self.assertFalse(sys_reloaded["has_worker_token"])
        self.assertFalse(sys_reloaded["worker_configured"])
        self.assertNotIn(self.TOKEN, json.dumps(sys_reloaded))

        with closing(connect_sqlite(self.cfg.db_path)) as conn:
            rows = dict(conn.execute("SELECT key, value FROM app_settings").fetchall())
        self.assertEqual(rows.get("backend_mode"), "colab_remote")
        self.assertEqual(rows.get("worker_url"), self.worker_url)
        self.assertFalse(any("token" in k.lower() for k in rows))
        self.assertNotIn(self.TOKEN, json.dumps(rows))

        no_tok_url = reloaded_client.post(
            "/api/lectures/url",
            json={"url": "https://www.youtube.com/watch?v=4RixMPF4xis"},
        )
        self.assertEqual(no_tok_url.status_code, 400)
        self.assertIn("token", no_tok_url.get_json()["error"].lower())

        html = reloaded_client.get("/").get_data(as_text=True)
        self.assertNotIn(self.TOKEN, html)
        js_src = (Path(__file__).resolve().parents[1] / "static" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("localStorage", js_src)
        self.assertNotIn("sessionStorage", js_src)

        sample = reloaded_client.post("/api/lectures/sample")
        self.assertEqual(sample.status_code, 201)
        self.assertTrue(sample.get_json()["is_sample_demo"])

if __name__ == "__main__":
    unittest.main()
