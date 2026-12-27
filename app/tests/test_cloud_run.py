"""Cloud Run readiness tests: /healthz, Firestore DB parity, GCS storage/signed upload, restart persistence, and Cloud API pipeline."""

from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app
from app.config import AppConfig
from app.db import configure_db_backend, connect_sqlite, recover_interrupted_jobs
from app.services.storage import GCSMediaStorage


class _FakeSnap:
    def __init__(self, doc_id: str, data: dict | None) -> None:
        self.id = doc_id
        self._data = data

    @property
    def exists(self) -> bool:
        return self._data is not None

    def to_dict(self) -> dict | None:
        return dict(self._data) if self._data is not None else None


class _FakeDocRef:
    def __init__(self, store: dict[str, dict[str, dict]], col: str, doc_id: str) -> None:
        self._store = store
        self._col = col
        self._doc_id = doc_id

    def get(self, transaction=None) -> _FakeSnap:
        return _FakeSnap(self._doc_id, self._store.setdefault(self._col, {}).get(self._doc_id))

    def set(self, data: dict) -> None:
        self._store.setdefault(self._col, {})[self._doc_id] = dict(data)

    def delete(self) -> None:
        self._store.setdefault(self._col, {}).pop(self._doc_id, None)


class _FakeCollection:
    def __init__(
        self,
        store: dict[str, dict[str, dict]],
        name: str,
        counters: dict[str, int] | None = None,
    ) -> None:
        self._store = store
        self._name = name
        self._counters = counters

    def document(self, doc_id: str) -> _FakeDocRef:
        return _FakeDocRef(self._store, self._name, str(doc_id))

    def where(self, field: str, op: str, value) -> "_FakeFilteredQuery":
        return _FakeFilteredQuery(self._store, self._name, field, op, value, self._counters)

    def stream(self):
        if self._counters is not None:
            self._counters["full_stream"] = self._counters.get("full_stream", 0) + 1
        return [_FakeSnap(k, v) for k, v in list(self._store.setdefault(self._name, {}).items())]


class _FakeFilteredQuery:
    def __init__(self, store, name: str, field: str, op: str, value, counters: dict[str, int] | None) -> None:
        self._store = store
        self._name = name
        self._field = field
        self._op = op
        self._value = value
        self._counters = counters

    def stream(self):
        if self._counters is not None:
            self._counters["where_stream"] = self._counters.get("where_stream", 0) + 1
        return [
            _FakeSnap(k, v)
            for k, v in list(self._store.setdefault(self._name, {}).items())
            if self._op == "==" and v.get(self._field) == self._value
        ]


class _FakeFirestoreClient:
    def __init__(self) -> None:
        self._store: dict[str, dict[str, dict]] = {}
        self.counters: dict[str, int] = {}

    def collection(self, name: str) -> _FakeCollection:
        return _FakeCollection(self._store, name, self.counters)

    def transaction(self):
        return object()


class _FakeBlob:
    def __init__(self, blobs: dict[str, tuple[bytes, str]], name: str) -> None:
        self._blobs = blobs
        self.name = name

    def exists(self) -> bool:
        return self.name in self._blobs

    def upload_from_string(self, data: bytes | str, content_type: str = "application/octet-stream") -> None:
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        self._blobs[self.name] = (raw, content_type)

    def upload_from_filename(self, filename: str, content_type: str = "application/octet-stream") -> None:
        self._blobs[self.name] = (Path(filename).read_bytes(), content_type)

    def download_as_bytes(self) -> bytes:
        return self._blobs[self.name][0]

    def download_to_filename(self, filename: str) -> None:
        Path(filename).write_bytes(self._blobs[self.name][0])

    def delete(self) -> None:
        self._blobs.pop(self.name, None)

    def generate_signed_url(self, **kwargs) -> str:
        method = kwargs.get("method", "GET")
        return f"https://storage.googleapis.com/fake-bucket/{self.name}?X-Goog-Method={method}"


class _FakeBucket:
    def __init__(self, blobs: dict[str, tuple[bytes, str]]) -> None:
        self._blobs = blobs

    def blob(self, name: str) -> _FakeBlob:
        return _FakeBlob(self._blobs, name)


class _FakeGCSClient:
    def __init__(self) -> None:
        self._blobs: dict[str, tuple[bytes, str]] = {}

    def bucket(self, _name: str) -> _FakeBucket:
        return _FakeBucket(self._blobs)

    def list_blobs(self, _bucket_name: str, prefix: str = ""):
        return [_FakeBlob(self._blobs, k) for k in list(self._blobs.keys()) if k.startswith(prefix)]


def _make_wav_bytes(duration_sec: float = 0.5) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * duration_sec))
    return buf.getvalue()


class CloudRunReadinessTests(unittest.TestCase):
    def test_01_healthz_and_cloud_run_system_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env(appdata_root=tmp, job_step_delay_sec=0.0)
            app = create_app(cfg)
            client = app.test_client()

            hz = client.get("/healthz")
            self.assertEqual(hz.status_code, 200)
            self.assertEqual(hz.get_json()["status"], "ok")

            sys_resp = client.get("/api/system")
            self.assertEqual(sys_resp.status_code, 200)
            body = sys_resp.get_json()
            self.assertIn("cloud_run", body)
            self.assertIn("db_backend", body["cloud_run"])
            self.assertIn("storage_backend", body["cloud_run"])

    def test_02_firestore_and_gcs_full_lifecycle_and_restart_persistence(self) -> None:
        fake_fs = _FakeFirestoreClient()
        fake_gcs_client = _FakeGCSClient()
        gcs_storage = GCSMediaStorage("lexitrace-test-bucket", client=fake_gcs_client)

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(
                appdata_root=Path(tmp),
                db_path=Path(tmp) / "db" / "lexitrace.db",
                uploads_dir=Path(tmp) / "uploads",
                exports_dir=Path(tmp) / "exports",
                logs_dir=Path(tmp) / "logs",
                images_dir=Path(tmp) / "images",
                backend_mode="sample_stub",
                job_step_delay_sec=0.0,
                db_backend="firestore",
                gcs_bucket="lexitrace-test-bucket",
                is_cloud_run=True,
            )
            configure_db_backend(cfg, firestore_client=fake_fs)
            with (
                patch("app.build_media_storage", return_value=gcs_storage),
                patch("app.routes.build_media_storage", return_value=gcs_storage),
                patch("app.services.pipeline.build_media_storage", return_value=gcs_storage),
            ):
                app = create_app(cfg)
                client = app.test_client()

                # Signed upload URL flow bypassing Cloud Run 32 MB request limit
                sign_resp = client.post(
                    "/api/lectures/upload-url",
                    json={"filename": "lecture_big.wav", "content_type": "audio/wav"},
                )
                self.assertEqual(sign_resp.status_code, 200)
                sign_data = sign_resp.get_json()
                self.assertEqual(sign_data["upload_mode"], "gcs_signed_put")

                # Simulate browser PUT straight to GCS
                gcs_storage.save_bytes(sign_data["object_key"], _make_wav_bytes(), content_type="audio/wav")

                comp = client.post(
                    "/api/lectures/upload-complete",
                    json={
                        "object_key": sign_data["object_key"],
                        "filename": "lecture_big.wav",
                        "title": "Cloud Run Lecture",
                        "course_tag": "CLOUD-101",
                        "file_size_bytes": 16044,
                        "primary_language": "en",
                        "selected_languages": ["en", "hi", "ur"],
                    },
                )
                self.assertEqual(comp.status_code, 202)
                comp_data = comp.get_json()
                lid = comp_data["lecture_id"]
                app.extensions["lexitrace_runner"].wait_for_job(comp_data["job_id"], timeout=10.0)

                # Upload PNG image to GCS and attach to note
                png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
                img_resp = client.post(
                    f"/api/lectures/{lid}/images",
                    json={"data_url": "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")},
                )
                self.assertEqual(img_resp.status_code, 201)
                img_url = img_resp.get_json()["url"]

                lec_detail = client.get(f"/api/lectures/{lid}").get_json()
                self.assertGreaterEqual(len(lec_detail["notes"]), 1)
                nid = lec_detail["notes"][0]["id"]
                upd = client.patch(
                    f"/api/notes/{nid}",
                    json={"content_html": f'<p>Cloud note</p><img src="{img_url}" alt="fig" />'},
                )
                self.assertEqual(upd.status_code, 200)

                # Save diagram with timestamp
                diag = client.post(
                    f"/api/lectures/{lid}/diagrams",
                    json={"title": "Architecture", "diagram_type": "flowchart", "timestamp_sec": 42, "objects": []},
                )
                self.assertEqual(diag.status_code, 201)

                # Simulate container restart (brand-new create_app sharing same Firestore & GCS, new /tmp!)
                with tempfile.TemporaryDirectory() as tmp2:
                    cfg2 = AppConfig(
                        appdata_root=Path(tmp2),
                        db_path=cfg.db_path,
                        uploads_dir=Path(tmp2) / "uploads",
                        exports_dir=Path(tmp2) / "exports",
                        logs_dir=Path(tmp2) / "logs",
                        images_dir=Path(tmp2) / "images",
                        backend_mode="sample_stub",
                        job_step_delay_sec=0.0,
                        db_backend="firestore",
                        gcs_bucket="lexitrace-test-bucket",
                        is_cloud_run=True,
                    )
                    tmp2_obj = cfg2  # reuse patch for restart app
                with (
                    patch("app.build_media_storage", return_value=gcs_storage),
                    patch("app.routes.build_media_storage", return_value=gcs_storage),
                    patch("app.services.pipeline.build_media_storage", return_value=gcs_storage),
                ):
                    app2 = create_app(tmp2_obj)
                    client2 = app2.test_client()

                    # Verify lecture, notes, diagrams (auto + saved with timestamp), media redirect, image serving & PDF export survive restart
                    after = client2.get(f"/api/lectures/{lid}")
                    self.assertEqual(after.status_code, 200)
                    after_json = after.get_json()
                    self.assertEqual(after_json["lecture"]["title"], "Cloud Run Lecture")
                    self.assertGreaterEqual(len(after_json["diagrams"]), 2)
                    self.assertTrue(any(d["title"] == "Architecture" and float(d.get("timestamp_sec") or 0) == 42.0 for d in after_json["diagrams"]))

                    # Verify restart recovery marks stale running jobs interrupted in Firestore
                    with connect_sqlite(cfg2.db_path) as conn2:
                        conn2.execute(
                            "INSERT INTO processing_jobs (id, lecture_id, status, current_stage_num, progress_pct, stage_message, backend_mode, created_at) VALUES (?, ?, 'running', 3, 35, 'Active', 'cloud_api', '2026-12-27T00:00:00+00:00')",
                            ("stale-fs-job", lid),
                        )
                        conn2.commit()
                    recovered = recover_interrupted_jobs(cfg2.db_path)
                    self.assertEqual(recovered, 1)
                    stale_job = client2.get("/api/jobs/stale-fs-job").get_json()["job"]
                    self.assertEqual(stale_job["status"], "interrupted")

                    media_resp = client2.get(f"/api/lectures/{lid}/media")
                    self.assertEqual(media_resp.status_code, 302)
                    self.assertIn("storage.googleapis.com", media_resp.headers["Location"])

                    img_fetch = client2.get(img_url)
                    self.assertEqual(img_fetch.status_code, 200)
                    self.assertEqual(img_fetch.data, png_bytes)

                    prev_resp = client2.get(f"/api/lectures/{lid}/preview?language=en")
                    self.assertEqual(prev_resp.status_code, 200)

                    pdf_resp = client2.get(f"/api/lectures/{lid}/export?format=pdf&language=en")
                    self.assertEqual(pdf_resp.status_code, 200)
                    self.assertTrue(pdf_resp.data.startswith(b"%PDF-"))
                    self.assertIn(b"/FontFile2", pdf_resp.data)

                    # Clean delete removes GCS objects and Firestore records
                    del_resp = client2.delete(f"/api/lectures/{lid}")
                    self.assertEqual(del_resp.status_code, 200)
                    self.assertEqual(len(fake_gcs_client._blobs), 0)
                    self.assertEqual(client2.get(f"/api/lectures/{lid}").status_code, 404)

    def test_03_cloud_api_zero_gpu_gemini_pipeline(self) -> None:
        class _MockResp:
            def __init__(self, payload: dict) -> None:
                self._raw = json.dumps(payload).encode("utf-8")
                self.headers = {}

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def _fake_urlopen(req, timeout=60):
            body = json.loads((req.data or b"{}").decode("utf-8"))
            txt = json.dumps(body)
            if "Transcribe this educational lecture verbatim" in txt:
                out = json.dumps({
                    "segments": [
                        {"start_sec": 0.0, "end_sec": 25.0, "text": "Gradient descent updates theta := theta - alpha grad J(theta)."},
                        {"start_sec": 25.0, "end_sec": 50.0, "text": "Convex objectives guarantee convergence to a global minimum."},
                    ]
                })
            elif "Translate these English university lecture study notes" in txt:
                out = "ग्रेडिएंट डिसेंट थीटा को अपडेट करता है।" if "Hindi" in txt else "گریڈینٹ ڈیسنٹ تھیٹا کو اپ ڈیٹ کرتا ہے۔"
            else:
                out = json.dumps({
                    "detected_profile": "algorithm_theory",
                    "sections": [
                        {
                            "note_title": "1. Gradient Descent Update Rule",
                            "section_type": "formula",
                            "start_sec": 0.0,
                            "end_sec": 50.0,
                            "content_markdown": "Formula: `theta := theta - alpha * grad J(theta)` for convex optimization.",
                            "preserved_terms": ["gradient descent", "convex"],
                        }
                    ],
                })
            return _MockResp({
                "candidates": [{"content": {"parts": [{"text": out}]}}],
                "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 40, "totalTokenCount": 90},
            })

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(
                os.environ,
                {
                    "LEXITRACE_BACKEND_MODE": "auto",
                    "LEXITRACE_LLM_PROVIDER": "gemini",
                    "LEXITRACE_LLM_MODEL": "gemini-2.5-flash",
                    "LEXITRACE_LLM_API_KEY": "AIzaSy-test-key",
                },
                clear=False,
            ):
                cfg = AppConfig.from_env(appdata_root=tmp, job_step_delay_sec=0.0)
                with (
                    patch("app.services.hardware.detect_hardware_profile", return_value={
                        "platform": "Linux", "machine": "x86_64", "cpu_cores": 1, "total_ram_gib": 1.0,
                        "avail_ram_gib": 0.8, "has_ffmpeg": True,
                        "packages": {"torch": False, "faster_whisper": False, "transformers": False, "ctranslate2": False},
                        "cuda_available": False, "ct2_cuda_devices": 0, "gpu_name": "None", "vram_gib": 0.0,
                        "hf_cache_dir": "", "local_ml_ready": False, "local_gpu_ready": False,
                        "local_cpu_feasible": False, "remote_worker_configured": False, "warnings": [],
                    }),
                    patch("urllib.request.urlopen", side_effect=_fake_urlopen),
                ):
                    app = create_app(cfg)
                    client = app.test_client()
                    sys_data = client.get("/api/system").get_json()
                    self.assertTrue(sys_data["is_real_model_inference"])

                    up = client.post(
                        "/api/lectures/upload",
                        data={
                            "file": (io.BytesIO(_make_wav_bytes(0.4)), "gd_lecture.wav"),
                            "title": "Gradient Descent Zero GPU",
                            "primary_language": "en",
                            "selected_languages": "en,hi,ur",
                        },
                        content_type="multipart/form-data",
                    )
                    self.assertEqual(up.status_code, 202)
                    up_json = up.get_json()
                    app.extensions["lexitrace_runner"].wait_for_job(up_json["job_id"], timeout=10.0)

                    detail = client.get(f"/api/lectures/{up_json['lecture_id']}").get_json()
                    self.assertEqual(detail["latest_job"]["status"], "completed")
                    self.assertIn("Gradient descent", detail["segments"][0]["asr_text"])
                    self.assertGreaterEqual(len(detail["notes"]), 1)
                    self.assertTrue(detail["notes"][0]["hindi_translation"])
                    self.assertTrue(detail["notes"][0]["urdu_translation"])

                    # Retranslate single note via Cloud LLM
                    nid = detail["notes"][0]["id"]
                    re_tr = client.post(f"/api/notes/{nid}/retranslate", json={"targets": ["hi"], "force": True})
                    self.assertEqual(re_tr.status_code, 200)
                    self.assertTrue(re_tr.get_json()["is_real_inference"])

    def test_04_firestore_point_lookup_and_signed_url_fallback(self) -> None:
        fake_fs = _FakeFirestoreClient()
        fake_gcs = _FakeGCSClient()
        gcs_storage = GCSMediaStorage("lexitrace-test-bucket", client=fake_gcs)

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(
                appdata_root=Path(tmp),
                db_path=Path(tmp) / "db" / "lexitrace.db",
                uploads_dir=Path(tmp) / "uploads",
                exports_dir=Path(tmp) / "exports",
                logs_dir=Path(tmp) / "logs",
                images_dir=Path(tmp) / "images",
                backend_mode="sample_stub",
                job_step_delay_sec=0.0,
                db_backend="firestore",
                gcs_bucket="lexitrace-test-bucket",
                is_cloud_run=True,
            )
            configure_db_backend(cfg, firestore_client=fake_fs)
            with (
                patch("app.build_media_storage", return_value=gcs_storage),
                patch("app.routes.build_media_storage", return_value=gcs_storage),
                patch("app.services.pipeline.build_media_storage", return_value=gcs_storage),
            ):
                app = create_app(cfg)
                client = app.test_client()

                up = client.post(
                    "/api/lectures/upload",
                    data={"file": (io.BytesIO(_make_wav_bytes()), "point_test.wav"), "title": "Point Lookup"},
                    content_type="multipart/form-data",
                )
                self.assertEqual(up.status_code, 202)
                up_json = up.get_json()
                lid = up_json["lecture_id"]
                app.extensions["lexitrace_runner"].wait_for_job(up_json["job_id"], timeout=10.0)

                # Reset scan counters before point-lookup GET & DELETE
                fake_fs.counters.clear()
                detail = client.get(f"/api/lectures/{lid}")
                self.assertEqual(detail.status_code, 200)
                self.assertEqual(fake_fs.counters.get("full_stream", 0), 0)
                self.assertGreater(fake_fs.counters.get("where_stream", 0), 0)

                # Signed URL signBlob failure should gracefully fall back instead of returning HTTP 500
                with patch.object(GCSMediaStorage, "_signing_kwargs", side_effect=PermissionError("signBlob denied")):
                    sign_resp = client.post(
                        "/api/lectures/upload-url",
                        json={"filename": "fallback.wav", "content_type": "audio/wav"},
                    )
                    self.assertEqual(sign_resp.status_code, 200)
                    self.assertEqual(sign_resp.get_json()["upload_mode"], "direct_multipart")

                # Cascade delete must also avoid full-collection scans
                fake_fs.counters.clear()
                del_resp = client.delete(f"/api/lectures/{lid}")
                self.assertEqual(del_resp.status_code, 200)
                self.assertEqual(fake_fs.counters.get("full_stream", 0), 0)


if __name__ == "__main__":
    unittest.main()
