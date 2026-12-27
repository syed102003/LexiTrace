"""BYOK Gemini credentials, multi-user isolation, AEAD encryption at rest, error handling, and migration regression tests."""

from __future__ import annotations

from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app
from app.config import AppConfig
from app.db import MIGRATION_COLUMNS, SCHEMA_PATH, configure_db_backend, connect_sqlite, init_db
from app.postgres_db import PostgresConnection, ensure_postgres_schema
from app.services.crypto import CredentialEncryptionError, decrypt_user_secret, encrypt_user_secret
from app.services.llm_providers import LLMGenerationConfig
from app.tests.test_render import _FakePgRawConn


def _make_wav_bytes(duration_sec: float = 0.25, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * duration_sec))
    return buf.getvalue()


class _MockHTTPResp:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False


class ByokMultiUserTests(unittest.TestCase):
    def test_01_aead_encryption_at_rest_and_cross_user_tamper_rejection(self) -> None:
        enc_secret = "render-byok-aead-master-secret-key-001"
        raw_api_key = "AIzaSy-PERSONAL-USER-KEY-SECRET-987654"
        ct = encrypt_user_secret(raw_api_key, user_id=101, provider="gemini", encryption_secret=enc_secret)
        self.assertTrue(ct.startswith("v1:"))
        self.assertNotIn("AIzaSy", ct)
        self.assertNotIn("987654", ct)

        pt = decrypt_user_secret(ct, user_id=101, provider="gemini", encryption_secret=enc_secret)
        self.assertEqual(pt, raw_api_key)

        with self.assertRaises(CredentialEncryptionError):
            decrypt_user_secret(ct, user_id=102, provider="gemini", encryption_secret=enc_secret)
        with self.assertRaises(CredentialEncryptionError):
            decrypt_user_secret(ct, user_id=101, provider="gemini", encryption_secret="different-master-secret-002")
        with self.assertRaises(CredentialEncryptionError):
            encrypt_user_secret(raw_api_key, user_id=101, provider="gemini", encryption_secret="")

    def test_02_two_users_registration_login_isolation_restart_and_full_workflow(self) -> None:
        captured_keys: list[str] = []

        def _fake_urlopen(req, timeout=30):
            hdrs = {k.lower(): v for k, v in req.header_items()}
            if "x-goog-api-key" in hdrs:
                captured_keys.append(hdrs["x-goog-api-key"])
            body = json.loads((req.data or b"{}").decode("utf-8")) if req.data else {}
            parts = ((body.get("contents") or [{}])[0].get("parts") or [])
            prompt_txt = " ".join(str(p.get("text") or "") for p in parts)
            if "Reply briefly with OK" in prompt_txt or "Confirm connectivity" in prompt_txt:
                out = "OK"
            elif "Transcribe this educational lecture" in prompt_txt:
                out = json.dumps({
                    "segments": [
                        {"start_sec": 0.0, "end_sec": 18.0, "text": "Shannon entropy H(X) measures expected information, not variance."},
                        {"start_sec": 18.0, "end_sec": 40.0, "text": "Unlike variance, entropy depends only on outcome probabilities p_i."},
                    ]
                })
            elif "Translate these English university lecture study notes" in prompt_txt:
                if "Hindi" in prompt_txt:
                    out = "शैनन एन्ट्रॉपी H(X) अपेक्षित सूचना को मापती है, प्रसरण (variance) को नहीं।"
                else:
                    out = "شینی اینٹروپی H(X) متوقع معلومات کی پیمائش کرتی ہے، ویریئنس کی نہیں۔"
            elif "Diagram" in prompt_txt or "diagram" in prompt_txt:
                out = json.dumps({"diagrams": []})
            else:
                out = json.dumps({
                    "detected_profile": "algorithm_theory",
                    "sections": [
                        {
                            "note_title": "1. Shannon Entropy Definition",
                            "section_type": "formula",
                            "start_sec": 0.0,
                            "end_sec": 40.0,
                            "content_markdown": "Formula: `H(X) = -sum p_i log2(p_i)`. Measures expected surprise, not variance.",
                            "preserved_terms": ["Shannon entropy", "variance"],
                        }
                    ],
                })
            return _MockHTTPResp({
                "candidates": [{"content": {"parts": [{"text": out}]}}],
                "usageMetadata": {"promptTokenCount": 45, "candidatesTokenCount": 35, "totalTokenCount": 80},
            })

        with tempfile.TemporaryDirectory() as tmp:
            pg_backing = str(Path(tmp) / "pg_byok.sqlite")

            def _connector():
                return _FakePgRawConn(pg_backing)

            with patch.dict(
                os.environ,
                {
                    "RENDER": "true",
                    "LEXITRACE_LLM_API_KEY": "AIzaSy-SHARED-DEVELOPER-KEY-FORBIDDEN",
                    "LEXITRACE_CREDENTIALS_ENCRYPTION_KEY": "dedicated-test-aead-encryption-secret-xyz",
                },
                clear=False,
            ):
                cfg = AppConfig(
                    appdata_root=Path(tmp),
                    db_path=Path(tmp) / "db" / "lexitrace.db",
                    uploads_dir=Path(tmp) / "uploads",
                    exports_dir=Path(tmp) / "exports",
                    logs_dir=Path(tmp) / "logs",
                    images_dir=Path(tmp) / "images",
                    backend_mode="cloud_api",
                    llm_provider="gemini",
                    llm_model="gemini-2.5-flash",
                    job_step_delay_sec=0.0,
                    db_backend="postgres",
                    database_url="postgresql://fake-neon/lexitrace",
                    credentials_encryption_key="dedicated-test-aead-encryption-secret-xyz",
                    require_auth=True,
                    allow_shared_llm_fallback=False,
                    is_render=True,
                )
                configure_db_backend(cfg, postgres_connector=_connector)
                app = create_app(cfg)
                client_a = app.test_client()
                client_b = app.test_client()

                # Unauthenticated requests must be rejected cleanly
                self.assertEqual(client_a.get("/api/lectures").status_code, 401)
                self.assertEqual(client_a.get("/api/settings/ai-provider").status_code, 401)

                # Register two independent users
                reg_a = client_a.post(
                    "/api/auth/register",
                    json={"email": "alice@uni.edu", "password": "password-alice-1", "display_name": "Alice"},
                )
                self.assertEqual(reg_a.status_code, 201)
                reg_b = client_b.post(
                    "/api/auth/register",
                    json={"email": "bob@uni.edu", "password": "password-bob-2", "display_name": "Bob"},
                )
                self.assertEqual(reg_b.status_code, 201)

                # Configure separate encrypted Gemini keys
                key_a1 = "AIzaSy-ALICE-KEY-1111111111"
                key_a2 = "AIzaSy-ALICE-UPDATED-222222"
                key_b1 = "AIzaSy-BOB-KEY-333333333333"

                put_a = client_a.put(
                    "/api/settings/ai-provider",
                    json={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": key_a1},
                )
                self.assertEqual(put_a.status_code, 200)
                self.assertTrue(put_a.get_json()["configured"])
                self.assertNotIn("ALICE", json.dumps(put_a.get_json()))

                put_b = client_b.put(
                    "/api/settings/ai-provider",
                    json={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": key_b1},
                )
                self.assertEqual(put_b.status_code, 200)
                self.assertTrue(put_b.get_json()["configured"])

                # Update Alice's key
                upd_a = client_a.put(
                    "/api/settings/ai-provider",
                    json={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": key_a2},
                )
                self.assertEqual(upd_a.status_code, 200)

                # Verify raw DB holds ciphertext only, never plaintext keys
                with closing(connect_sqlite(cfg.db_path)) as conn:
                    cred_rows = conn.execute("SELECT user_id, provider, encrypted_api_key FROM user_llm_credentials").fetchall()
                self.assertEqual(len(cred_rows), 2)
                for cr in cred_rows:
                    enc_val = str(cr["encrypted_api_key"])
                    self.assertTrue(enc_val.startswith("v1:"))
                    self.assertNotIn("AIzaSy", enc_val)

                # Simulate application restart cleanly (new Flask instance against same DB)
                configure_db_backend(cfg, postgres_connector=_connector)
                app2 = create_app(cfg)
                c_a2 = app2.test_client()
                c_b2 = app2.test_client()
                self.assertEqual(c_a2.post("/api/auth/login", json={"email": "alice@uni.edu", "password": "password-alice-1"}).status_code, 200)
                self.assertEqual(c_b2.post("/api/auth/login", json={"email": "bob@uni.edu", "password": "password-bob-2"}).status_code, 200)

                self.assertTrue(c_a2.get("/api/settings/ai-provider").get_json()["configured"])
                self.assertTrue(c_b2.get("/api/settings/ai-provider").get_json()["configured"])

                with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                    captured_keys.clear()
                    self.assertEqual(c_a2.post("/api/settings/ai-provider/test", json={"provider": "gemini"}).status_code, 200)
                    self.assertEqual(captured_keys[-1], key_a2)

                    self.assertEqual(c_b2.post("/api/settings/ai-provider/test", json={"provider": "gemini"}).status_code, 200)
                    self.assertEqual(captured_keys[-1], key_b1)
                    self.assertNotIn("AIzaSy-SHARED-DEVELOPER-KEY-FORBIDDEN", captured_keys)

                    # Alice uploads & runs full Gemini lecture workflow (EN + HI + UR)
                    captured_keys.clear()
                    up = c_a2.post(
                        "/api/lectures/upload",
                        data={
                            "file": (io.BytesIO(_make_wav_bytes(0.4)), "entropy.wav"),
                            "title": "Information Theory",
                            "primary_language": "en",
                            "selected_languages": "en,hi,ur",
                        },
                        content_type="multipart/form-data",
                    )
                    self.assertEqual(up.status_code, 202)
                    up_json = up.get_json()
                    lid = up_json["lecture_id"]
                    jid = up_json["job_id"]
                    app2.extensions["lexitrace_runner"].wait_for_job(jid, timeout=10.0)

                    self.assertTrue(captured_keys)
                    self.assertTrue(all(k == key_a2 for k in captured_keys))

                alice_detail = c_a2.get(f"/api/lectures/{lid}").get_json()
                self.assertEqual(alice_detail["latest_job"]["status"], "completed")
                self.assertGreaterEqual(len(alice_detail["notes"]), 1)
                self.assertTrue(alice_detail["notes"][0]["hindi_translation"])
                self.assertTrue(alice_detail["notes"][0]["urdu_translation"])
                nid = alice_detail["notes"][0]["id"]

                # Bob must NEVER access Alice's lecture, notes, jobs, media, or exports
                self.assertEqual(c_b2.get("/api/lectures").get_json()["lectures"], [])
                self.assertEqual(c_b2.get(f"/api/lectures/{lid}").status_code, 404)
                self.assertEqual(c_b2.get(f"/api/jobs/{jid}").status_code, 404)
                self.assertEqual(c_b2.patch(f"/api/notes/{nid}", json={"english_note": "Tamper"}).status_code, 404)
                self.assertEqual(c_b2.post(f"/api/notes/{nid}/retranslate", json={"targets": ["hi"]}).status_code, 404)
                self.assertEqual(c_b2.get(f"/api/lectures/{lid}/export?format=md").status_code, 404)
                self.assertEqual(c_b2.delete(f"/api/lectures/{lid}").status_code, 404)

                # Alice removes her personal key cleanly
                del_a = c_a2.delete("/api/settings/ai-provider?provider=gemini")
                self.assertEqual(del_a.status_code, 200)
                self.assertFalse(del_a.get_json()["configured"])
                self.assertTrue(del_a.get_json()["removed"])

                # Log file must not contain plaintext user keys
                log_file = cfg.logs_dir / "lexitrace.log"
                if log_file.is_file():
                    log_txt = log_file.read_text(encoding="utf-8", errors="replace")
                    self.assertNotIn(key_a1, log_txt)
                    self.assertNotIn(key_a2, log_txt)
                    self.assertNotIn(key_b1, log_txt)

    def test_03_missing_user_credentials_never_fall_back_to_shared_env_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(
                os.environ,
                {
                    "RENDER": "true",
                    "LEXITRACE_BACKEND_MODE": "cloud_api",
                    "LEXITRACE_LLM_PROVIDER": "gemini",
                    "LEXITRACE_LLM_API_KEY": "AIzaSy-DEVELOPER-SHARED-KEY-9999",
                    "LEXITRACE_CREDENTIALS_ENCRYPTION_KEY": "dedicated-test-aead-encryption-secret-xyz",
                },
                clear=False,
            ):
                cfg = AppConfig.from_env(appdata_root=tmp, job_step_delay_sec=0.0)
                self.assertFalse(cfg.allow_shared_llm_fallback)
                self.assertEqual(cfg.llm_api_key, "")

                # Direct LLMGenerationConfig normalization with fallback disabled
                direct_norm = LLMGenerationConfig(provider="gemini", allow_env_fallback=False).normalized()
                self.assertEqual(direct_norm.api_key, "")

                app = create_app(cfg)
                client = app.test_client()
                self.assertEqual(
                    client.post("/api/auth/register", json={"email": "charlie@uni.edu", "password": "password-charlie-3"}).status_code,
                    201,
                )

                st = client.get("/api/settings/ai-provider").get_json()
                self.assertFalse(st["configured"])
                self.assertEqual(st["key_source"], "none")

                sys_meta = client.get("/api/system").get_json()
                self.assertFalse(sys_meta["llm_status"]["has_api_key"])
                self.assertFalse(sys_meta["auth"]["shared_fallback_enabled"])

                with patch("urllib.request.urlopen", side_effect=AssertionError("Shared key HTTP call must never happen!")):
                    t_res = client.post("/api/settings/ai-provider/test", json={"provider": "gemini"})
                    self.assertEqual(t_res.status_code, 400)
                    self.assertEqual(t_res.get_json()["error_code"], "missing_user_credentials")

                    h_res = client.post("/api/llm/health", json={"llm_provider": "gemini"})
                    self.assertEqual(h_res.status_code, 400)
                    self.assertEqual(h_res.get_json()["error_code"], "missing_user_credentials")

                    up_res = client.post(
                        "/api/lectures/upload",
                        data={"file": (io.BytesIO(_make_wav_bytes()), "c.wav"), "title": "Should Block"},
                        content_type="multipart/form-data",
                    )
                    self.assertEqual(up_res.status_code, 400)
                    self.assertEqual(up_res.get_json()["error_code"], "missing_user_credentials")

    def test_04_gemini_error_classification_and_non_destructive_schema_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(
                appdata_root=Path(tmp),
                db_path=Path(tmp) / "db" / "lexitrace.db",
                uploads_dir=Path(tmp) / "uploads",
                exports_dir=Path(tmp) / "exports",
                logs_dir=Path(tmp) / "logs",
                images_dir=Path(tmp) / "images",
                backend_mode="cloud_api",
                llm_provider="gemini",
                job_step_delay_sec=0.0,
                credentials_encryption_key="dedicated-test-aead-encryption-secret-xyz",
                require_auth=True,
                allow_shared_llm_fallback=False,
                is_render=True,
            )
            app = create_app(cfg)
            client = app.test_client()
            client.post("/api/auth/register", json={"email": "dana@uni.edu", "password": "password-dana-4"})

            def _http_err(code: int, body_obj: dict):
                return urllib.error.HTTPError(
                    "https://generativelanguage.googleapis.com",
                    code,
                    "err",
                    {},
                    io.BytesIO(json.dumps(body_obj).encode("utf-8")),
                )

            with patch("urllib.request.urlopen", side_effect=_http_err(400, {"error": {"message": "API key not valid", "status": "INVALID_ARGUMENT"}})):
                r1 = client.post("/api/settings/ai-provider/test", json={"provider": "gemini", "api_key": "AIzaSy-BAD"})
                self.assertEqual(r1.status_code, 401)
                self.assertEqual(r1.get_json()["error_code"], "invalid_api_key")

            with patch("urllib.request.urlopen", side_effect=_http_err(429, {"error": {"message": "You exceeded your current quota", "status": "RESOURCE_EXHAUSTED"}})):
                r2 = client.post("/api/settings/ai-provider/test", json={"provider": "gemini", "api_key": "AIzaSy-QUOTA"})
                self.assertEqual(r2.status_code, 429)
                self.assertEqual(r2.get_json()["error_code"], "quota_exceeded")

            with patch("urllib.request.urlopen", side_effect=_http_err(429, {"error": {"message": "Too many requests per minute"}})):
                r3 = client.post("/api/settings/ai-provider/test", json={"provider": "gemini", "api_key": "AIzaSy-RATE"})
                self.assertEqual(r3.status_code, 429)
                self.assertEqual(r3.get_json()["error_code"], "rate_limited")

            with patch("urllib.request.urlopen", side_effect=_http_err(503, {"error": {"message": "Service unavailable"}})):
                r4 = client.post("/api/settings/ai-provider/test", json={"provider": "gemini", "api_key": "AIzaSy-DOWN"})
                self.assertEqual(r4.status_code, 503)
                self.assertEqual(r4.get_json()["error_code"], "provider_outage")

            # Non-destructive Postgres migration check: legacy DB lacking users/user_llm_credentials/lectures.user_id
            legacy_pg = str(Path(tmp) / "legacy_pg.sqlite")
            raw_legacy = _FakePgRawConn(legacy_pg)
            raw_legacy._sq.executescript(
                """
                CREATE TABLE lectures (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    source_filename TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                INSERT INTO lectures (title, source_filename, created_at, updated_at)
                VALUES ('Legacy Render Lecture', 'old.wav', '2026-12-26T00:00:00Z', '2026-12-26T00:00:00Z');
                """
            )
            raw_legacy.commit()
            ensure_postgres_schema(PostgresConnection(raw_legacy), SCHEMA_PATH, MIGRATION_COLUMNS)
            lec_cols = {r["column_name"] for r in PostgresConnection(raw_legacy).execute("SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = ?", ("lectures",)).fetchall()}
            self.assertIn("user_id", lec_cols)
            kept = PostgresConnection(raw_legacy).execute("SELECT title FROM lectures").fetchone()
            self.assertEqual(kept["title"], "Legacy Render Lecture")
            raw_legacy.close()

            # Legacy unowned lectures (user_id IS NULL) must never leak to authenticated users,
            # cloud_api uploads without user keys must fail before writing to storage,
            # and global server worker config mutation must be rejected when require_auth=True.
            sys_resp = client.get("/api/system")
            self.assertEqual(sys_resp.status_code, 200)
            self.assertEqual(client.get("/api/lectures").get_json()["lectures"], [])

            deny_worker = client.post("/api/worker/config", json={"backend_mode": "sample_stub", "worker_url": "https://evil.example"})
            self.assertEqual(deny_worker.status_code, 403)

            deny_sign = client.post("/api/lectures/upload-url", json={"filename": "lecture.wav", "content_type": "audio/wav"})
            self.assertEqual(deny_sign.status_code, 400)
            self.assertEqual(deny_sign.get_json()["error_code"], "missing_user_credentials")

            deny_up = client.post(
                "/api/lectures/upload",
                data={"file": (io.BytesIO(_make_wav_bytes(0.1)), "should_not_persist.wav"), "title": "Rejected Upload"},
                content_type="multipart/form-data",
            )
            self.assertEqual(deny_up.status_code, 400)
            self.assertEqual(deny_up.get_json()["error_code"], "missing_user_credentials")
            self.assertEqual(list((Path(tmp) / "uploads").glob("*should_not_persist*")), [])


if __name__ == "__main__":
    unittest.main()
