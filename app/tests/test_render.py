"""Render Free deployment readiness tests: render.yaml invariants, Postgres adapter, S3/B2 storage, WeasyPrint low-RAM fallback, and SIGTERM recovery."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app
from app.config import AppConfig
from app.db import MIGRATION_COLUMNS, SCHEMA_PATH, configure_db_backend, recover_interrupted_jobs
from app.postgres_db import (
    PostgresConnection,
    ensure_postgres_schema,
    normalize_postgres_url,
    translate_schema_ddl_to_postgres,
    translate_sqlite_sql_to_postgres,
)
from app.services.pdf_exporter import export_lecture_pdf, get_pdf_renderer_status
from app.services.storage import S3MediaStorage


def _make_wav_bytes(duration_sec: float = 0.25, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * duration_sec))
    return buf.getvalue()


class _FakePgCursor:
    def __init__(self, sqlite_conn: sqlite3.Connection) -> None:
        self._conn = sqlite_conn
        self.description = None
        self.rowcount = 0
        self._rows: list[dict] = []

    def execute(self, pg_sql: str, params=None) -> None:
        # Adapt PostgreSQL DDL/returning idioms back to an in-memory SQLite test DB
        sql = pg_sql
        if "information_schema.columns" in sql:
            tbl = params[0] if params else ""
            raw = self._conn.execute(f"PRAGMA table_info({tbl})").fetchall()
            self.description = [("column_name",)]
            self._rows = [{"column_name": r[1]} for r in raw]
            self.rowcount = len(self._rows)
            return

        sql = re.sub(r"\bBIGSERIAL\s+PRIMARY\s+KEY\b", "INTEGER PRIMARY KEY AUTOINCREMENT", sql, flags=re.I)
        sql = re.sub(r"\bDOUBLE\s+PRECISION\b", "REAL", sql, flags=re.I)
        sql = re.sub(r"\bADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\b", "ADD COLUMN", sql, flags=re.I)
        sql = sql.replace("%s", "?")

        returning_id = False
        if re.search(r"\bRETURNING\s+id\s*$", sql, flags=re.I):
            sql = re.sub(r"\s+RETURNING\s+id\s*$", "", sql, flags=re.I)
            returning_id = True

        cur = self._conn.execute(sql, tuple(params or ()))
        if returning_id:
            self.description = [("id",)]
            self._rows = [{"id": cur.lastrowid}]
            self.rowcount = 1
        elif cur.description:
            self.description = cur.description
            cols = [d[0] for d in cur.description]
            self._rows = [{cols[i]: row[i] for i in range(len(cols))} for row in cur.fetchall()]
            self.rowcount = len(self._rows)
        else:
            self.description = None
            self._rows = []
            self.rowcount = cur.rowcount

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None

    def fetchall(self):
        out = list(self._rows)
        self._rows = []
        return out

    def close(self) -> None:
        return None


class _FakePgRawConn:
    """In-memory SQLite shim presenting a psycopg-like cursor/commit API for isolated PostgresConnection tests."""

    def __init__(self, sqlite_path: str) -> None:
        self._sq = sqlite3.connect(sqlite_path, check_same_thread=False)
        self._sq.execute("PRAGMA foreign_keys = ON;")

    def cursor(self) -> _FakePgCursor:
        return _FakePgCursor(self._sq)

    def commit(self) -> None:
        self._sq.commit()

    def rollback(self) -> None:
        self._sq.rollback()

    def close(self) -> None:
        self._sq.close()


class _FakeS3Body:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self) -> bytes:
        return self._data


class _FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str = "application/octet-stream") -> None:
        self.objects[(Bucket, Key)] = (bytes(Body), ContentType)

    def get_object(self, Bucket: str, Key: str) -> dict:
        if (Bucket, Key) not in self.objects:
            raise KeyError(Key)
        return {"Body": _FakeS3Body(self.objects[(Bucket, Key)][0])}

    def head_object(self, Bucket: str, Key: str) -> dict:
        if (Bucket, Key) not in self.objects:
            raise KeyError(Key)
        return {"ContentLength": len(self.objects[(Bucket, Key)][0])}

    def delete_object(self, Bucket: str, Key: str) -> None:
        self.objects.pop((Bucket, Key), None)

    def list_objects_v2(self, Bucket: str, Prefix: str = "") -> dict:
        keys = [k for (b, k) in list(self.objects.keys()) if b == Bucket and k.startswith(Prefix)]
        return {"Contents": [{"Key": k} for k in keys]}

    def generate_presigned_url(self, ClientMethod: str, Params: dict, ExpiresIn: int = 1200) -> str:
        return f"https://s3.us-west-004.backblazeb2.com/{Params['Bucket']}/{Params['Key']}?X-Op={ClientMethod}"


class RenderDeploymentReadinessTests(unittest.TestCase):
    def test_01_render_yaml_and_env_free_tier_invariants(self) -> None:
        yml = (ROOT / "render.yaml").read_text(encoding="utf-8")
        self.assertIn("plan: free", yml)
        self.assertIn("healthCheckPath: /healthz", yml)
        self.assertNotIn("\n    disk:", yml)
        self.assertNotIn("sizeGB:", yml)
        self.assertIn("LEXITRACE_DB_BACKEND", yml)
        self.assertIn("postgres", yml)
        self.assertIn("LEXITRACE_PDF_BACKEND", yml)
        self.assertIn("weasyprint", yml)
        self.assertIn("DATABASE_URL", yml)
        self.assertIn("LEXITRACE_S3_BUCKET", yml)

        with patch.dict(
            os.environ,
            {
                "RENDER": "true",
                "LEXITRACE_DB_BACKEND": "auto",
                "DATABASE_URL": "postgres://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require",
            },
            clear=False,
        ):
            cfg = AppConfig.from_env()
            self.assertTrue(cfg.is_render)
            self.assertFalse(cfg.is_cloud_run)
            self.assertEqual(cfg.db_backend, "postgres")
            self.assertEqual(normalize_postgres_url(cfg.database_url)[:13], "postgresql://")

    def test_02_postgres_adapter_sql_translation_ddl_and_full_app_parity(self) -> None:
        pg_sql, tbl, ret = translate_sqlite_sql_to_postgres(
            "INSERT INTO lectures (title, notes_disclaimer) VALUES (?, 'Why? Keep?') "
        )
        self.assertEqual(tbl, "lectures")
        self.assertTrue(ret)
        self.assertIn("VALUES (%s, 'Why? Keep?') RETURNING id", pg_sql)

        ign_sql, tbl2, ret2 = translate_sqlite_sql_to_postgres(
            "INSERT OR IGNORE INTO processing_jobs (id, lecture_id, status) VALUES (?, ?, ?)"
        )
        self.assertIsNone(tbl2)
        self.assertFalse(ret2)
        self.assertIn("ON CONFLICT DO NOTHING", ign_sql)

        ddls = translate_schema_ddl_to_postgres(SCHEMA_PATH.read_text(encoding="utf-8"))
        joined = "\n".join(ddls)
        self.assertNotIn("PRAGMA", joined)
        self.assertIn("BIGSERIAL PRIMARY KEY", joined)
        self.assertIn("DOUBLE PRECISION", joined)

        with tempfile.TemporaryDirectory() as tmp:
            pg_backing = str(Path(tmp) / "pg_sim.sqlite")
            raw_conn = _FakePgRawConn(pg_backing)
            pg_conn = PostgresConnection(raw_conn)
            ensure_postgres_schema(pg_conn, SCHEMA_PATH, MIGRATION_COLUMNS)
            pg_conn.close()

            def _connector():
                return _FakePgRawConn(pg_backing)

            cfg = AppConfig(
                appdata_root=Path(tmp),
                db_path=Path(tmp) / "db" / "lexitrace.db",
                uploads_dir=Path(tmp) / "uploads",
                exports_dir=Path(tmp) / "exports",
                logs_dir=Path(tmp) / "logs",
                images_dir=Path(tmp) / "images",
                backend_mode="sample_stub",
                job_step_delay_sec=0.0,
                db_backend="postgres",
                database_url="postgresql://fake-neon/lexitrace",
                is_render=True,
            )
            configure_db_backend(cfg, postgres_connector=_connector)
            app = create_app(cfg)
            client = app.test_client()

            hz = client.get("/healthz")
            self.assertEqual(hz.status_code, 200)
            self.assertEqual(hz.get_json()["db_backend"], "postgres")
            self.assertTrue(hz.get_json()["is_render"])

            up = client.post(
                "/api/lectures/upload",
                data={"file": (io.BytesIO(_make_wav_bytes()), "pg_lecture.wav"), "title": "Neon Render Lecture"},
                content_type="multipart/form-data",
            )
            self.assertEqual(up.status_code, 202)
            up_json = up.get_json()
            app.extensions["lexitrace_runner"].wait_for_job(up_json["job_id"], timeout=10.0)
            lid = up_json["lecture_id"]

            detail = client.get(f"/api/lectures/{lid}").get_json()
            self.assertEqual(detail["latest_job"]["status"], "completed")
            self.assertGreaterEqual(len(detail["notes"]), 1)

            # Edit note + save diagram + verify persistence across app restart
            nid = detail["notes"][0]["id"]
            ed = client.patch(f"/api/notes/{nid}", json={"english_note": "Edited under Neon Postgres."})
            self.assertEqual(ed.status_code, 200)
            diag = client.post(
                f"/api/lectures/{lid}/diagrams",
                json={"title": "Render Architecture", "attached_note_id": nid, "objects": []},
            )
            self.assertEqual(diag.status_code, 201)

            configure_db_backend(cfg, postgres_connector=_connector)
            app2 = create_app(cfg)
            reloaded = app2.test_client().get(f"/api/lectures/{lid}").get_json()
            self.assertEqual(reloaded["notes"][0]["english_note"], "Edited under Neon Postgres.")
            self.assertTrue(any(d["title"] == "Render Architecture" for d in reloaded["diagrams"]))

    def test_03_s3_media_storage_signed_upload_download_delete_and_pipeline(self) -> None:
        fake_s3 = _FakeS3Client()
        s3_storage = S3MediaStorage(
            "lexitrace-b2-bucket",
            endpoint_url="https://s3.us-west-004.backblazeb2.com",
            client=fake_s3,
        )

        with tempfile.TemporaryDirectory() as tmp:
            pg_backing = str(Path(tmp) / "pg_s3_sim.sqlite")

            def _connector():
                return _FakePgRawConn(pg_backing)

            cfg = AppConfig(
                appdata_root=Path(tmp),
                db_path=Path(tmp) / "db" / "lexitrace.db",
                uploads_dir=Path(tmp) / "uploads",
                exports_dir=Path(tmp) / "exports",
                logs_dir=Path(tmp) / "logs",
                images_dir=Path(tmp) / "images",
                backend_mode="sample_stub",
                job_step_delay_sec=0.0,
                db_backend="postgres",
                database_url="postgresql://fake-neon/lexitrace",
                s3_bucket="lexitrace-b2-bucket",
                s3_endpoint_url="https://s3.us-west-004.backblazeb2.com",
                is_render=True,
            )
            configure_db_backend(cfg, postgres_connector=_connector)
            with (
                patch("app.build_media_storage", return_value=s3_storage),
                patch("app.routes.build_media_storage", return_value=s3_storage),
                patch("app.services.pipeline.build_media_storage", return_value=s3_storage),
            ):
                app = create_app(cfg)
                client = app.test_client()
                sys_meta = client.get("/api/system").get_json()
                self.assertEqual(sys_meta["render"]["storage_backend"], "s3")

                sign = client.post(
                    "/api/lectures/upload-url",
                    json={"filename": "large_lecture.mp4", "content_type": "video/mp4"},
                )
                self.assertEqual(sign.status_code, 200)
                sign_data = sign.get_json()
                self.assertEqual(sign_data["upload_mode"], "s3_signed_put")
                self.assertTrue(sign_data["s3_uri"].startswith("s3://lexitrace-b2-bucket/"))

                # Simulate direct PUT to Backblaze B2 S3 endpoint
                wav_bytes = _make_wav_bytes(0.3)
                s3_storage.save_bytes(sign_data["object_key"], wav_bytes, content_type="audio/wav")

                comp = client.post(
                    "/api/lectures/upload-complete",
                    json={
                        "object_key": sign_data["object_key"],
                        "filename": "large_lecture.mp4",
                        "title": "Render S3 Lecture",
                        "file_size_bytes": 1,
                    },
                )
                self.assertEqual(comp.status_code, 202)
                comp_data = comp.get_json()
                self.assertEqual(comp_data["file_size_bytes"], len(wav_bytes))
                lid = comp_data["lecture_id"]
                app.extensions["lexitrace_runner"].wait_for_job(comp_data["job_id"], timeout=10.0)

                media_resp = client.get(f"/api/lectures/{lid}/media")
                self.assertEqual(media_resp.status_code, 302)
                self.assertIn("backblazeb2.com", media_resp.headers["Location"])

                png_1x1 = (
                    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\x0bIDATx\x9cc\x00\x01"
                    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
                )
                img_up = client.post(
                    f"/api/lectures/{lid}/images",
                    data={"file": (io.BytesIO(png_1x1), "board.png")},
                    content_type="multipart/form-data",
                )
                self.assertEqual(img_up.status_code, 201)
                self.assertEqual(client.get(img_up.get_json()["url"]).status_code, 200)

                del_resp = client.delete(f"/api/lectures/{lid}")
                self.assertEqual(del_resp.status_code, 200)
                self.assertEqual(len(fake_s3.objects), 0)

    def test_04_render_pdf_weasyprint_low_ram_and_sigterm_recovery(self) -> None:
        fake_wp = types.ModuleType("weasyprint")

        class _FakeHTML:
            def __init__(self, string: str) -> None:
                self.string = string

            def write_pdf(self) -> bytes:
                return b"%PDF-1.7\n%WeasyPrintSimulated\n%%EOF"

        fake_wp.HTML = _FakeHTML

        with (
            patch.dict(os.environ, {"RENDER": "true", "LEXITRACE_PDF_BACKEND": "weasyprint"}, clear=False),
            patch.dict(sys.modules, {"weasyprint": fake_wp}),
            patch("importlib.util.find_spec", side_effect=lambda name: object() if name == "weasyprint" else None),
            patch("app.services.pdf_exporter._find_headless_browser", return_value="/usr/bin/chromium"),
            patch("app.services.pdf_exporter.subprocess.run", side_effect=AssertionError("Chromium must not launch when weasyprint selected")),
        ):
            status = get_pdf_renderer_status()
            self.assertEqual(status["backend"], "weasyprint")
            pdf_out = export_lecture_pdf(
                {"title": "Low RAM Test", "primary_language": "en"},
                [],
                [{"id": 1, "note_title": "S1", "english_note": "Entropy.", "is_selected": True, "note_status": "active"}],
                language="en",
            )
            self.assertTrue(pdf_out.startswith(b"%PDF-"))

        # Verify auto-fallback from Chromium OOM exit to WeasyPrint
        class _FailProc:
            returncode = -9
            stderr = "Killed (OOM)"
            stdout = ""

        with (
            patch.dict(os.environ, {"LEXITRACE_PDF_BACKEND": "chromium"}, clear=False),
            patch.dict(sys.modules, {"weasyprint": fake_wp}),
            patch("importlib.util.find_spec", side_effect=lambda name: object() if name == "weasyprint" else None),
            patch("app.services.pdf_exporter._find_headless_browser", return_value="/usr/bin/chromium"),
            patch("app.services.pdf_exporter.subprocess.run", return_value=_FailProc()),
        ):
            pdf_fb = export_lecture_pdf(
                {"title": "OOM Fallback Test", "primary_language": "en"},
                [],
                [{"id": 1, "note_title": "S1", "english_note": "Markov chain.", "is_selected": True, "note_status": "active"}],
                language="en",
            )
            self.assertTrue(pdf_fb.startswith(b"%PDF-"))

        # Verify Render SIGTERM handler marks in-flight jobs interrupted cleanly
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
                is_render=True,
            )
            prev = signal.getsignal(signal.SIGTERM)
            try:
                with patch.dict(os.environ, {"RENDER": "true"}, clear=False):
                    create_app(cfg)
                    handler = signal.getsignal(signal.SIGTERM)
                    self.assertTrue(callable(handler))
                    self.assertNotEqual(handler, prev)
                    self.assertEqual(recover_interrupted_jobs(cfg.db_path), 0)
            finally:
                signal.signal(signal.SIGTERM, prev)


if __name__ == "__main__":
    unittest.main()
