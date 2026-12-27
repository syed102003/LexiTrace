"""End-to-end API, database, async job, RTL, guardrail, and export tests for LexiTrace app."""

from contextlib import closing
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import wave

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app
from app.config import AppConfig
from app.db import connect_sqlite
from app.services.guards import assess_note_risks, detect_repetition_loop

def make_test_wav_bytes(duration_sec: float = 2.0, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(b"\x00\x00" * int(duration_sec * sample_rate))
    return buf.getvalue()

class TestLexiTraceApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = AppConfig.from_env(appdata_root=Path(self.tmp.name) / "AppData", job_step_delay_sec=0.02)
        self.app = create_app(self.cfg)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_system_info_and_clean_initial_state(self):
        res = self.client.get("/api/system")
        self.assertEqual(res.status_code, 200)
        sys_data = res.get_json()
        self.assertEqual(sys_data["backend_mode"], "sample_stub")
        self.assertFalse(sys_data["is_real_model_inference"])
        self.assertFalse(sys_data["providers"]["asr"]["is_real_inference"])

        lecs = self.client.get("/api/lectures").get_json()["lectures"]
        self.assertEqual(lecs, [])

        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("LexiTrace", html)

    def test_02_sample_workspace_edit_retranslate_delete_select_export(self):
        created = self.client.post("/api/lectures/sample").get_json()
        lid = created["lecture_id"]

        detail = self.client.get(f"/api/lectures/{lid}").get_json()
        self.assertTrue(detail["lecture"]["is_sample_demo"])
        self.assertEqual(len(detail["segments"]), 3)
        self.assertEqual(len(detail["notes"]), 3)

        note0 = detail["notes"][0]
        nid0 = note0["id"]

        patch = self.client.patch(
            f"/api/notes/{nid0}",
            json={
                "english_note": "- Precondition updated: array size n >= 2 sorted before midpoint search.",
                "error_provenance": "User_Verified",
            },
        ).get_json()["note"]
        self.assertTrue(patch["user_edited_en"])
        self.assertTrue(patch["translation_stale_hi"])
        self.assertTrue(patch["translation_stale_ur"])
        self.assertEqual(patch["error_provenance"], "User_Verified")

        re_hi = self.client.post(f"/api/notes/{nid0}/retranslate", json={"targets": ["hi"]}).get_json()["note"]
        self.assertFalse(re_hi["translation_stale_hi"])
        self.assertTrue(re_hi["translation_stale_ur"])
        self.assertIn("array size", re_hi["hindi_translation"])

        re_ur = self.client.post(f"/api/notes/{nid0}/retranslate", json={"targets": ["ur"]}).get_json()["note"]
        self.assertFalse(re_ur["translation_stale_ur"])
        self.assertIn("array size", re_ur["urdu_translation"])

        seg0_id = detail["segments"][0]["id"]
        seg_up = self.client.patch(
            f"/api/segments/{seg0_id}",
            json={
                "edited_text": "Edited ASR segment text verified against audio.",
                "asr_uncertainty_flag": "Clean",
                "needs_audio_check": False,
            },
        ).get_json()["segment"]
        self.assertEqual(seg_up["edited_text"], "Edited ASR segment text verified against audio.")

        nid1 = detail["notes"][1]["id"]
        nid2 = detail["notes"][2]["id"]
        self.client.patch(f"/api/notes/{nid1}", json={"is_selected": False})
        self.client.delete(f"/api/notes/{nid2}")

        active_after = self.client.get(f"/api/lectures/{lid}").get_json()["notes"]
        self.assertEqual(len(active_after), 2)

        with_deleted = self.client.get(f"/api/lectures/{lid}?include_deleted=1").get_json()["notes"]
        self.assertEqual(len(with_deleted), 3)

        exp_md = self.client.get(f"/api/lectures/{lid}/export?format=md&selected_only=1")
        self.assertEqual(exp_md.status_code, 200)
        md_text = exp_md.get_data(as_text=True)
        self.assertIn('dir="rtl" lang="ur"', md_text)
        self.assertIn("Note 1", md_text)
        self.assertNotIn("Note 2", md_text)

        exp_json = self.client.get(f"/api/lectures/{lid}/export?format=json&selected_only=0")
        parsed = json.loads(exp_json.get_data(as_text=True))
        self.assertEqual(parsed["note_count"], 2)

        exp_txt = self.client.get(f"/api/lectures/{lid}/export?format=txt&selected_only=1")
        self.assertEqual(exp_txt.status_code, 200)
        self.assertIn("LEXITRACE EXPORT", exp_txt.get_data(as_text=True))

        self.client.post(f"/api/notes/{nid2}/restore")
        with closing(connect_sqlite(self.cfg.db_path)) as conn:
            rev_count = conn.execute("SELECT COUNT(*) FROM note_revisions WHERE note_id = ?", (nid0,)).fetchone()[0]
            self.assertGreaterEqual(rev_count, 3)

    def test_03_upload_async_job_and_cleanup(self):
        bad = self.client.post(
            "/api/lectures/upload",
            data={"title": "Invalid", "file": (io.BytesIO(b"hello"), "malware.exe")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad.status_code, 400)

        wav_bytes = make_test_wav_bytes(duration_sec=2.0)
        up = self.client.post(
            "/api/lectures/upload",
            data={
                "title": "Uploaded Graph Lecture",
                "course_tag": "CS-302",
                "file": (io.BytesIO(wav_bytes), "graph_demo.wav"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(up.status_code, 202)
        up_data = up.get_json()
        lid = up_data["lecture_id"]
        job_id = up_data["job_id"]

        finished = self.app.extensions["lexitrace_runner"].wait_for_job(job_id, timeout=10.0)
        self.assertTrue(finished)

        job = self.client.get(f"/api/jobs/{job_id}").get_json()["job"]
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["progress_pct"], 100)

        detail = self.client.get(f"/api/lectures/{lid}").get_json()
        self.assertFalse(detail["lecture"]["is_sample_demo"])
        self.assertAlmostEqual(detail["lecture"]["duration_sec"], 2.0, places=1)
        self.assertEqual(len(detail["segments"]), 2)
        self.assertEqual(len(detail["notes"]), 2)
        stored_media = Path(detail["lecture"]["stored_media_path"])
        self.assertTrue(stored_media.is_file())

        del_res = self.client.delete(f"/api/lectures/{lid}")
        self.assertEqual(del_res.status_code, 200)
        self.assertFalse(stored_media.exists())

    def test_04_guards_unicode_hindi_and_numeric_drift(self):
        normal_hi = (
            "कंप्यूटर केवल वही करता है जो उसे कहा जाता है और प्रोग्रामिंग में निर्देश लिखने की प्रक्रिया शामिल है "
            "जिससे डेटा प्रकार मान और अभिव्यक्तियाँ स्पष्ट रूप से परिभाषित होती हैं।"
        )
        self.assertFalse(detect_repetition_loop(normal_hi))
        risks, prov, metrics = assess_note_risks(
            "After k steps we have n over 2 to the k equals 1 giving 100 steps.",
            "After k steps we reach 10 steps.",
            asr_uncertainty_flag="Numerical_Symbol_Risk",
        )
        codes = {r["code"] for r in risks}
        self.assertIn("asr_uncertainty_propagated", codes)
        self.assertIn("numeric_token_drift", codes)
        self.assertTrue(all(r["classification_type"] == "heuristic_warning" for r in risks))
        self.assertEqual(prov, "Multiple_Compounded")
        self.assertEqual(metrics["hi"], {})

    def test_05_url_source_adapters_and_permitted_local_retrieval(self):
        yt = self.client.post("/api/lectures/inspect-url", json={"url": "https://youtu.be/dQw4w9WgXcQ"}).get_json()
        self.assertEqual(yt["platform"], "youtube")
        self.assertEqual(yt["normalized_url"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

        gd = self.client.post(
            "/api/lectures/inspect-url",
            json={"url": "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrSt/view?usp=sharing"},
        ).get_json()
        self.assertEqual(gd["platform"], "google_drive")
        self.assertTrue(gd["is_supported"])
        self.assertIn("export=download", gd["normalized_url"])

        for bad_url, expected_code in (
            ("https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOp", "gdrive_folder_unsupported"),
            ("https://canvas.mit.edu/courses/101/files/999", "lms_auth_or_drm_restricted"),
            ("https://example.com/lecture/playlist.m3u8", "drm_or_streaming_manifest"),
            ("ftp://example.com/lecture.mp4", "unsupported_scheme"),
            ("https://ocw.mit.edu/courses/6-0001/lec02/", "course_page_needs_direct_media_link"),
        ):
            r = self.client.post("/api/lectures/url", json={"url": bad_url})
            self.assertEqual(r.status_code, 422, f"Expected 422 for {bad_url}, got {r.status_code}")
            body = r.get_json()
            self.assertEqual(body["error_code"], expected_code)
            self.assertTrue(body["error"])

        serve_dir = Path(self.tmp.name) / "http_root"
        serve_dir.mkdir(parents=True, exist_ok=True)
        (serve_dir / "sample_direct.wav").write_bytes(make_test_wav_bytes(duration_sec=1.5))
        (serve_dir / "paywall.html").write_text("<html>Login required</html>", encoding="utf-8")

        handler = partial(SimpleHTTPRequestHandler, directory=str(serve_dir))
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        prev_env = os.environ.get("LEXITRACE_ALLOW_LOOPBACK_URLS")
        os.environ["LEXITRACE_ALLOW_LOOPBACK_URLS"] = "1"
        try:
            sub = self.client.post(
                "/api/lectures/url",
                json={"url": f"http://127.0.0.1:{port}/sample_direct.wav", "title": "Direct WAV Lecture", "course_tag": "EE-101"},
            )
            self.assertEqual(sub.status_code, 202)
            sub_data = sub.get_json()
            self.assertEqual(sub_data["platform"], "direct_media")
            lid = sub_data["lecture_id"]
            job_id = sub_data["job_id"]
            self.assertTrue(self.app.extensions["lexitrace_runner"].wait_for_job(job_id, timeout=15.0))

            detail = self.client.get(f"/api/lectures/{lid}").get_json()
            self.assertEqual(detail["latest_job"]["status"], "completed")
            self.assertEqual(detail["latest_job"]["current_stage_num"], 10)
            self.assertGreaterEqual(len(detail["latest_job"]["stage_log"]), 8)
            self.assertEqual(detail["lecture"]["intake_mode"], "url_submission")
            self.assertEqual(detail["lecture"]["retrieval_status"], "downloaded_permitted")
            self.assertAlmostEqual(detail["lecture"]["duration_sec"], 1.5, places=1)
            self.assertEqual(len(detail["notes"]), 2)

            nid = detail["notes"][0]["id"]
            up_note = self.client.patch(f"/api/notes/{nid}", json={"verification_state": "confirmed_error"}).get_json()["note"]
            self.assertEqual(up_note["verification_state"], "confirmed_error")

            bad_sub = self.client.post(
                "/api/lectures/url",
                json={"url": f"http://127.0.0.1:{port}/missing_expired.mp4", "title": "Expired MP4"},
            ).get_json()
            self.assertTrue(self.app.extensions["lexitrace_runner"].wait_for_job(bad_sub["job_id"], timeout=10.0))
            bad_job = self.client.get(f"/api/jobs/{bad_sub['job_id']}").get_json()["job"]
            self.assertEqual(bad_job["status"], "failed")
            self.assertIn("404", bad_job["error_message"])
        finally:
            if prev_env is None:
                os.environ.pop("LEXITRACE_ALLOW_LOOPBACK_URLS", None)
            else:
                os.environ["LEXITRACE_ALLOW_LOOPBACK_URLS"] = prev_env
            httpd.shutdown()
            httpd.server_close()

    def test_06_restart_recovery_and_wal_persistence(self):
        sample = self.client.post("/api/lectures/sample").get_json()
        lid = sample["lecture_id"]

        with closing(connect_sqlite(self.cfg.db_path)) as conn:
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(journal_mode).lower(), "wal")
            conn.execute(
                "INSERT INTO processing_jobs (id, lecture_id, status, current_stage_num, progress_pct, stage_message, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("stale-job-001", lid, "running", 4, 42, "Transcribing audio", "2026-12-27T00:00:00Z"),
            )
            conn.commit()

        restarted_app = create_app(self.cfg)
        restarted_app.config["TESTING"] = True
        restarted_client = restarted_app.test_client()

        job_res = restarted_client.get("/api/jobs/stale-job-001")
        self.assertEqual(job_res.status_code, 200)
        job = job_res.get_json()["job"]
        self.assertEqual(job["status"], "interrupted")
        self.assertIn("restarted", job["stage_message"].lower())

        persisted = restarted_client.get(f"/api/lectures/{lid}")
        self.assertEqual(persisted.status_code, 200)
        self.assertEqual(len(persisted.get_json()["notes"]), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
