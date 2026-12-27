"""Tests for the provider-independent AI Study-Note Generation Engine, safeguards, and notebook PDF rendering."""

from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from app import create_app
from app.config import AppConfig
from app.db import connect_sqlite
from app.services.diagrams import render_diagram_svg
from app.services.guards import audit_study_notes_quality
from app.services.interfaces import ASRSegmentResult
from app.services.llm_providers import (
    LLMAuthError,
    LLMGenerationConfig,
    build_llm_provider,
)
from app.services.pdf_exporter import render_document_html
from app.services.study_notes import (
    clean_lecture_transcript,
    markdown_to_study_html,
    synthesize_study_sections,
)


class _FakeHTTPResp:
    def __init__(self, body_dict: dict) -> None:
        self._raw = json.dumps(body_dict).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResp":
        return self

    def __exit__(self, *args) -> None:
        return None


class StudyNoteEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.cfg = AppConfig.from_env(appdata_root=Path(self._tmp.name), job_step_delay_sec=0.01)
        self.app = create_app(self.cfg)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_provider_abstraction_retries_cost_and_key_security(self) -> None:
        gemini_calls: list[dict] = []

        def fake_gemini_urlopen(req, timeout=60.0):
            gemini_calls.append({"url": req.full_url, "headers": dict(req.headers)})
            if len(gemini_calls) == 1:
                raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", {}, None)
            payload = {
                "candidates": [{"content": {"parts": [{"text": json.dumps({"detected_profile": "algorithm_notes", "notes": [{"note_title": "Binary Search Bounds", "section_type": "algorithm", "source_segment_indices": [0], "body_markdown": "Definition: Halves sorted search space.\nFormula: T(n) = O(log n)"}]})}]}}],
                "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 180, "totalTokenCount": 680},
            }
            return _FakeHTTPResp(payload)

        prov_gem = build_llm_provider(
            LLMGenerationConfig(provider="gemini", model="gemini-2.5-flash", api_key="test-gem-secret", max_retries=2),
            urlopen_fn=fake_gemini_urlopen,
        )
        parsed_g, res_g = prov_gem.complete_json("sys", "user")
        self.assertEqual(res_g.retries_used, 1)
        self.assertEqual(res_g.total_tokens, 680)
        self.assertGreater(res_g.estimated_cost_usd, 0.0)
        self.assertEqual(parsed_g["notes"][0]["note_title"], "Binary Search Bounds")
        self.assertNotIn("test-gem-secret", gemini_calls[0]["url"])

        def fake_claude_urlopen(req, timeout=60.0):
            return _FakeHTTPResp({
                "content": [{"text": json.dumps({"ok": True})}],
                "usage": {"input_tokens": 300, "output_tokens": 120},
            })

        prov_claude = build_llm_provider(
            LLMGenerationConfig(provider="claude", model="claude-sonnet-4-20250514", api_key="test-claude-secret"),
            urlopen_fn=fake_claude_urlopen,
        )
        parsed_c, res_c = prov_claude.complete_json("sys", "user")
        self.assertTrue(parsed_c["ok"])
        self.assertEqual(res_c.provider, "claude")

        def fake_openai_urlopen(req, timeout=60.0):
            return _FakeHTTPResp({
                "choices": [{"message": {"content": json.dumps({"ok": "openai"})}}],
                "usage": {"prompt_tokens": 250, "completion_tokens": 90, "total_tokens": 340},
            })

        prov_oa = build_llm_provider(
            LLMGenerationConfig(provider="openai", model="gpt-4o-mini", api_key="test-openai-secret"),
            urlopen_fn=fake_openai_urlopen,
        )
        parsed_o, res_o = prov_oa.complete_json("sys", "user")
        self.assertEqual(parsed_o["ok"], "openai")
        self.assertEqual(res_o.total_tokens, 340)

        def fake_auth_fail(req, timeout=60.0):
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

        prov_bad = build_llm_provider(
            LLMGenerationConfig(provider="openai", api_key="bad-key"),
            urlopen_fn=fake_auth_fail,
        )
        with self.assertRaises(LLMAuthError):
            prov_bad.complete_json("sys", "user")

        cfg_res = self.client.post(
            "/api/worker/config",
            json={
                "backend_mode": "auto",
                "llm_provider": "gemini",
                "llm_model": "gemini-2.5-flash",
                "llm_api_key": "ephemeral-secret-key-999",
                "llm_temperature": 0.1,
                "llm_include_optional_supplements": True,
            },
        )
        self.assertEqual(cfg_res.status_code, 200)
        body = cfg_res.get_json()
        self.assertTrue(body["has_llm_api_key"])
        self.assertNotIn("ephemeral-secret-key-999", json.dumps(body))

        sys_body = self.client.get("/api/system").get_json()
        self.assertTrue(sys_body["llm_status"]["active_external_llm"])
        self.assertNotIn("ephemeral-secret-key-999", json.dumps(sys_body))

        with closing(connect_sqlite(self.cfg.db_path)) as conn:
            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
            joined = json.dumps([dict(r) for r in rows])
            self.assertNotIn("ephemeral-secret-key-999", joined)

    def test_02_hierarchical_long_lecture_llm_synthesis_and_diagram_grounding(self) -> None:
        nouns = [
            "cache", "graph", "matrix", "heap", "tree", "queue", "stack", "hash", "trie", "vertex",
            "edge", "array", "tensor", "kernel", "signal", "filter", "vector", "norm", "pivot", "bound",
        ]
        verbs = [
            "optimizes", "partitions", "balances", "converges", "transforms", "projects", "compresses",
            "minimizes", "bounds", "evaluates", "relaxes", "orders", "factors", "tracks", "indexes",
        ]
        contexts = [
            "amortized analysis", "bellman optimality", "singular value decomposition", "fourier transform",
            "topological sorting", "bayesian inference", "dynamic programming", "binary search invariants",
            "markov chains", "montecarlo sampling", "eigenvalue decomposition", "amortized doubling",
        ]
        segs = [
            ASRSegmentResult(0, 0, 0.0, 12.0, "Welcome to MIT OpenCourseWare at ocw.mit.edu. Good morning everyone, homework is due Friday.")
        ]
        idx_s = 1
        for n in nouns:
            for v in verbs[:8]:
                ctx = contexts[(idx_s * 5) % len(contexts)]
                txt = (
                    f"Module {idx_s}: In {ctx}, the {n} structure {v} state transitions with scaling factor "
                    f"gamma={idx_s * 3} and latency {idx_s * 2} ms via bound O(n^{1 + (idx_s % 3)})."
                )
                segs.append(ASRSegmentResult(idx_s // 20, idx_s, float(idx_s * 4), float(idx_s * 4 + 3), txt))
                idx_s += 1
        long_segs = segs
        call_modes: list[str] = []

        def fake_long_llm(req, timeout=60.0):
            payload = json.loads(req.data.decode("utf-8"))
            prompt_txt = payload["contents"][0]["parts"][0]["text"]
            if "Macro-Section" in prompt_txt:
                call_modes.append("extract")
                out = {"topics": [{"title": "Dynamic Programming Foundations", "nature": "algorithmic", "segment_indices": [1], "formulas": ["dp[i] = min(dp[i-1], dp[i-2]) + cost[i]"]}]}
            else:
                call_modes.append("synthesize")
                out = {
                    "detected_profile": "algorithm_notes",
                    "notes": [
                        {
                            "note_title": "Dynamic Programming Core & Recurrence",
                            "section_type": "algorithm",
                            "source_segment_indices": [1],
                            "body_markdown": "Definition: Dynamic programming solves overlapping subproblems via stored states.\nFormula: dp[i] = min(dp[i-1], dp[i-2]) + cost[i]\nOptional Clarification: Bottom-up tabulation avoids recursion stack overhead.",
                            "diagram": {
                                "title": "DP State Transition",
                                "diagram_type": "flowchart",
                                "objects": [
                                    {"id": "d1", "type": "rounded_rect", "x": 60, "y": 110, "w": 180, "h": 80, "text": "Base dp[0], dp[1]"},
                                    {"id": "d2", "type": "rounded_rect", "x": 360, "y": 110, "w": 220, "h": 80, "text": "dp[i] Transition"},
                                    {"id": "e1", "type": "arrow", "from_id": "d1", "to_id": "d2", "text": "iterate i"},
                                ],
                            },
                        },
                        {
                            "note_title": "Worked Staircase Cost Problem",
                            "section_type": "worked_example",
                            "source_segment_indices": [2],
                            "body_markdown": "Given: cost = [10, 15, 20], dp[0] = 0, dp[1] = 10.\n| Step i | Calculation | dp[i] |\n|---|---|---|\n| 2 | min(10, 0) + 15 | 15 |\nFinal Answer: Minimum cost equals 15 in O(n) time.",
                        },
                    ],
                }
            return _FakeHTTPResp({
                "candidates": [{"content": {"parts": [{"text": json.dumps(out)}]}}],
                "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 320, "totalTokenCount": 1220},
            })

        provider = build_llm_provider(
            LLMGenerationConfig(provider="gemini", api_key="test-key", include_optional_supplements=True),
            urlopen_fn=fake_long_llm,
        )
        sections, analysis = synthesize_study_sections(
            long_segs,
            lecture_title="Dynamic Programming",
            llm_provider=provider,
        )
        self.assertGreaterEqual(call_modes.count("extract"), 2)
        self.assertEqual(call_modes[-1], "synthesize")
        self.assertEqual(len(sections), 2)
        self.assertIn("callout-supplement", sections[0]["content_html"])
        self.assertIn("<pre", markdown_to_study_html("```\nfor i in range(n):\n  dp[i] = i\n```"))
        self.assertGreaterEqual(len(analysis.get("llm_diagrams", [])), 1)
        self.assertIn("lt-notebook-grid", analysis["llm_diagrams"][0]["svg_snapshot"])
        self.assertEqual(analysis["llm_usage"]["calls_count"], len(call_modes))
        self.assertNotIn("ocw.mit.edu", sections[0]["english_note"].lower())

    def test_03_transcript_boilerplate_filtering_and_real_corpus_improvement(self) -> None:
        cal_asr = Path("Phase2_Calibration/results/6.0002_L04/asr_natural/asr.json")
        raw_data = json.loads(cal_asr.read_text(encoding="utf-8"))
        raw_segs = [
            ASRSegmentResult(
                chunk_index=i // 20,
                segment_index=i,
                start_sec=float(s.get("start", 0.0)),
                end_sec=float(s.get("end", 0.0)),
                text=str(s.get("text") or ""),
            )
            for i, s in enumerate(raw_data.get("segments", []))
        ]
        cleaned = clean_lecture_transcript(raw_segs)
        self.assertGreater(cleaned.removed_segments_count, 5)
        self.assertNotIn("ocw.mit.edu", cleaned.cleaned_text[:300].lower())
        self.assertNotIn("creative commons", cleaned.cleaned_text[:300].lower())

        sections, analysis = synthesize_study_sections(
            raw_segs,
            template_key="auto",
            is_real_inference=True,
            lecture_title="MIT 6.0002 L04 Stochastic Thinking",
        )
        audit = analysis["study_quality_audit"]
        self.assertGreaterEqual(len(sections), 4)
        self.assertLessEqual(len(sections), 20)
        self.assertGreaterEqual(audit["numerical_preservation_ratio"], 0.70)
        self.assertLess(audit["verbatim_copy_ratio"], 0.65)
        self.assertEqual(audit["repetition_loop_notes"], [])

    def test_04_transcript_note_independence_single_note_regenerate_and_handdrawn_pdf(self) -> None:
        res = self.client.post("/api/lectures/sample", json={"primary_language": "en", "target_note_count": 5})
        self.assertEqual(res.status_code, 201)
        lid = res.get_json()["lecture_id"]
        bundle = self.client.get(f"/api/lectures/{lid}").get_json()
        seg0 = bundle["segments"][0]
        note0 = bundle["notes"][0]

        edit_note = self.client.patch(
            f"/api/notes/{note0['id']}",
            json={"content_html": "<p>Student custom proof notes kept safe.</p>"},
        )
        self.assertEqual(edit_note.status_code, 200)
        after_seg = self.client.get(f"/api/lectures/{lid}").get_json()["segments"][0]
        self.assertEqual(after_seg["edited_text"], seg0["asr_text"])

        blocked = self.client.post(f"/api/notes/{note0['id']}/regenerate", json={"force": False})
        self.assertEqual(blocked.status_code, 409)

        forced = self.client.post(f"/api/notes/{note0['id']}/regenerate", json={"force": True})
        self.assertEqual(forced.status_code, 200)
        self.assertIn("Binary", forced.get_json()["note"]["note_title"] + forced.get_json()["note"]["english_note"])

        svg = render_diagram_svg({
            "width": 920,
            "height": 420,
            "style_mode": "hand_drawn",
            "objects": [
                {"id": "a", "type": "rounded_rect", "x": 40, "y": 80, "w": 180, "h": 70, "text": "Input"},
                {"id": "b", "type": "rounded_rect", "x": 320, "y": 80, "w": 180, "h": 70, "text": "Output"},
                {"id": "e", "type": "arrow", "from_id": "a", "to_id": "b", "text": "step"},
            ],
        })
        self.assertIn("lt-notebook-grid", svg)
        self.assertIn("<path", svg)

        html_doc = render_document_html(
            bundle["lecture"],
            bundle["segments"],
            bundle["notes"],
            bundle["diagrams"],
            selected_only=True,
            language="en",
        )
        self.assertIn("Segoe Print", html_doc)
        self.assertIn("callout-supplement", html_doc)
        self.assertNotIn("SAMPLE STUB TRANSCRIPT", html_doc)

    def test_05_stage_c_quality_audit_guards_preserved(self) -> None:
        raw = "Today welcome to class. Binary search requires sorted array A of length n with complexity O(log n) vs O(n)."
        secs = [
            {
                "note_title": "Binary Search Preconditions & Complexity",
                "english_note": "Definition: Binary search finds target values in sorted array A of length n.\nFormula: Time = O(log n) vs O(n)",
                "content_html": "<p>Binary search on sorted array A of length n.</p>",
            }
        ]
        rep = audit_study_notes_quality(raw, raw, secs)
        self.assertEqual(rep["unsupported_numeric_tokens"], [])
        self.assertEqual(rep["repetition_loop_notes"], [])

    def test_06_gemini_connection_test_without_remote_worker(self) -> None:
        import io as _io

        save_res = self.client.post(
            "/api/worker/config",
            json={
                "backend_mode": "auto",
                "worker_url": "",
                "llm_provider": "gemini",
                "llm_model": "gemini-2.5-flash",
                "llm_api_key": "mock-gemini-inmemory-key-xyz",
            },
        )
        self.assertEqual(save_res.status_code, 200)
        self.assertTrue(save_res.get_json()["has_llm_api_key"])
        self.assertFalse(save_res.get_json()["worker_configured"])

        worker_health = self.client.post("/api/worker/health", json={})
        self.assertEqual(worker_health.status_code, 400)
        self.assertIn("Remote Worker URL", worker_health.get_json()["error"])

        seen_reqs: list[dict] = []

        def fake_gemini_ping(req, timeout=30.0):
            seen_reqs.append({"url": req.full_url, "headers": {k.lower(): v for k, v in req.headers.items()}})
            return _FakeHTTPResp({
                "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
                "usageMetadata": {"promptTokenCount": 9, "candidatesTokenCount": 2, "totalTokenCount": 11},
            })

        with patch("app.services.llm_providers.urllib.request.urlopen", side_effect=fake_gemini_ping):
            llm_ok = self.client.post("/api/llm/health", json={})
        self.assertEqual(llm_ok.status_code, 200, llm_ok.get_data(as_text=True))
        ok_body = llm_ok.get_json()
        self.assertTrue(ok_body["connected"])
        self.assertEqual(ok_body["provider"], "gemini")
        self.assertEqual(ok_body["model"], "gemini-2.5-flash")
        self.assertEqual(ok_body["reply_preview"], "OK")
        self.assertNotIn("mock-gemini-inmemory-key-xyz", json.dumps(ok_body))
        self.assertIn("gemini-2.5-flash:generateContent", seen_reqs[0]["url"])
        self.assertEqual(seen_reqs[0]["headers"].get("x-goog-api-key"), "mock-gemini-inmemory-key-xyz")

        def fake_gemini_invalid_key(req, timeout=30.0):
            body = json.dumps({"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}).encode("utf-8")
            raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, _io.BytesIO(body))

        with patch("app.services.llm_providers.urllib.request.urlopen", side_effect=fake_gemini_invalid_key):
            llm_bad = self.client.post("/api/llm/health", json={})
        self.assertEqual(llm_bad.status_code, 401)
        bad_body = llm_bad.get_json()
        self.assertFalse(bad_body["connected"])
        self.assertIn("API key not valid", bad_body["error"])
        self.assertNotIn("mock-gemini-inmemory-key-xyz", json.dumps(bad_body))

        js_src = Path("app/static/app.js").read_text(encoding="utf-8")
        self.assertIn("/api/llm/health", js_src)
        self.assertIn("isRemoteMode", js_src)

    def test_07_external_llm_skips_local_qwen_youtube_title_and_delete_safety(self) -> None:
        from app.services.hardware import resolve_execution_plan
        from app.services.pipeline import execute_10_stage_pipeline, regenerate_notes_from_transcript
        from app.services.sources import SourceDescriptor, SourceRetrievalResult

        wav_path = self.cfg.uploads_dir / "dummy_lecture.wav"
        wav_path.write_bytes(b"RIFF" + b"\x00" * 100)

        with closing(connect_sqlite(self.cfg.db_path)) as conn:
            cur = conn.execute(
                """
                INSERT INTO lectures (
                    title, document_title, course_tag, intake_mode, source_filename, source_url, normalized_url,
                    source_platform, source_adapter_id, retrieval_status, stored_media_path, media_type,
                    has_video_track, backend_mode, selected_languages_json, primary_language,
                    note_template, target_note_count, processing_options_json, created_at, updated_at
                ) VALUES (?, ?, 'CS-101', 'url_submission', 'yt_abc12345.wav', 'https://www.youtube.com/watch?v=abc12345',
                          'https://www.youtube.com/watch?v=abc12345', 'youtube', 'youtube_adapter_v1',
                          'queued_for_retrieval', '', 'video', 1, 'local_cpu', '["en"]', 'en',
                          'auto', 0, '{"suggest_diagrams": true}', '2026-12-27T00:00:00Z', '2026-12-27T00:00:00Z')
                """,
                ("https://www.youtube.com/watch?v=abc12345", "https://www.youtube.com/watch?v=abc12345"),
            )
            lecture_id = int(cur.lastrowid)
            job_id = "job-skip-qwen-07"
            conn.execute(
                "INSERT INTO processing_jobs (id, lecture_id, status, current_stage_num, progress_pct, stage_message, backend_mode, created_at) VALUES (?, ?, 'queued', 0, 0, 'queued', 'local_cpu', '2026-12-27T00:00:00Z')",
                (job_id, lecture_id),
            )
            conn.commit()

        qwen_called = {"count": 0}
        gemini_prompts: list[str] = []

        def fake_retrieve(self_reg, raw_url, dest_dir, lec_id):
            desc = SourceDescriptor(
                original_url=raw_url,
                normalized_url=raw_url,
                platform="youtube",
                adapter_id="youtube_adapter_v1",
                is_supported=True,
                is_permitted_attempt=True,
                media_type="video",
                external_id="abc12345",
            )
            return SourceRetrievalResult(
                descriptor=desc,
                succeeded=True,
                retrieval_status="downloaded_yt_dlp",
                local_media_path=wav_path,
                file_size_bytes=108,
                content_type="video/wav",
                media_title="Artificial Intelligence vs Machine Learning Lecture",
            )

        def fake_run_asr(self_eng, wpath):
            return {
                "text": "Artificial intelligence includes machine learning and deep learning for pattern recognition.",
                "duration": 65.0,
                "segments": [
                    {"id": 0, "start": 0.0, "end": 30.0, "text": "Artificial intelligence uses explicit rules or data-driven machine learning."},
                    {"id": 1, "start": 30.0, "end": 65.0, "text": "Deep learning is a neural subset of machine learning; subscribe to our channel!"},
                ],
            }

        def fail_if_qwen_called(self_eng, chunks, inputs_sha):
            qwen_called["count"] += 1
            raise AssertionError("Local Qwen must be skipped when active external LLM is configured!")

        def fake_gemini(req, timeout=60.0):
            body = json.loads(req.data.decode("utf-8"))
            sys_txt = body["systemInstruction"]["parts"][0]["text"]
            usr_txt = body["contents"][0]["parts"][0]["text"]
            gemini_prompts.append(sys_txt + "\n" + usr_txt)
            if "Diagram Planning Stage" in usr_txt:
                out = {
                    "diagrams": [
                        {
                            "diagram_id": "diag_1",
                            "title": "AI Hierarchy",
                            "diagram_type": "hierarchy",
                            "rationale": "Shows explicit rules vs machine learning under AI.",
                            "anchor_segment_indices": [0, 1],
                            "objects": [
                                {"id": "a", "type": "rounded_rect", "x": 60, "y": 40, "w": 220, "h": 76, "text": "Artificial Intelligence"},
                                {"id": "b", "type": "rounded_rect", "x": 60, "y": 170, "w": 220, "h": 76, "text": "Machine Learning"},
                                {"id": "e1", "type": "arrow", "from_id": "a", "to_id": "b", "text": "subset"},
                            ],
                        }
                    ]
                }
            else:
                out = {
                    "detected_profile": "detailed_theory",
                    "notes": [
                        {
                            "note_title": "AI Taxonomy: Explicit Rules vs Learning Systems",
                            "section_type": "topic",
                            "source_segment_indices": [0, 1],
                            "planned_diagram_ids": ["diag_1"],
                            "body_markdown": "Machine learning fits parameterized models from examples.\nAcademic Clarification: Neural networks compose weighted layers with nonlinear activations.",
                        }
                    ],
                }
            return _FakeHTTPResp({
                "candidates": [{"content": {"parts": [{"text": json.dumps(out)}]}}],
                "usageMetadata": {"promptTokenCount": 400, "candidatesTokenCount": 220, "totalTokenCount": 620},
            })

        stages_seen: list[tuple[int, str, str]] = []

        def record_update(jid, status, pct, msg, **kw):
            stages_seen.append((int(kw.get("stage_num") or 0), str(status), str(msg)))

        fake_plan = {
            **resolve_execution_plan("sample_stub"),
            "resolved_backend": "local_cpu",
            "asr_device": "cpu",
            "asr_compute_type": "int8",
            "llm_device": "cpu",
            "nllb_device": "cpu",
        }

        with (
            patch("app.services.pipeline.resolve_execution_plan", return_value=fake_plan),
            patch("app.services.pipeline.normalize_audio_to_16k_mono", return_value=(wav_path, "ok")),
            patch("app.services.pipeline.SourceAdapterRegistry.retrieve", fake_retrieve),
            patch("app.services.local_pipeline.LocalModelInferenceEngine.run_asr", fake_run_asr),
            patch("app.services.local_pipeline.LocalModelInferenceEngine.run_summarisation", fail_if_qwen_called),
            patch("app.services.llm_providers.urllib.request.urlopen", side_effect=fake_gemini),
        ):
            execute_10_stage_pipeline(
                self.cfg,
                job_id,
                lecture_id,
                update_fn=record_update,
                pause_fn=lambda: None,
                llm_config=LLMGenerationConfig(provider="gemini", model="gemini-2.5-flash", api_key="gem-secret-07"),
            )

        self.assertEqual(qwen_called["count"], 0)
        self.assertEqual(len(gemini_prompts), 2)
        self.assertIn("Diagram Planning Stage", gemini_prompts[0])
        self.assertIn("diag_1", gemini_prompts[1])
        self.assertIn("Scientific Correction:", gemini_prompts[1])
        self.assertIn("Academic Clarification:", gemini_prompts[1])

        with closing(connect_sqlite(self.cfg.db_path)) as conn:
            lec_row = conn.execute("SELECT title, document_title FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
            self.assertEqual(lec_row["title"], "Artificial Intelligence vs Machine Learning Lecture")
            diag_cnt = conn.execute("SELECT COUNT(*) FROM lecture_diagrams WHERE lecture_id = ?", (lecture_id,)).fetchone()[0]
            self.assertEqual(diag_cnt, 1)

        completed_msgs = [m for (_, st, m) in stages_seen if st == "completed"]
        self.assertTrue(completed_msgs)
        self.assertIn("gemini:gemini-2.5-flash", completed_msgs[-1])
        self.assertNotIn("Qwen2.5-1.5B-Instruct", completed_msgs[-1])

        def delete_mid_regen(*args, **kwargs):
            with closing(connect_sqlite(self.cfg.db_path)) as conn:
                conn.execute("DELETE FROM lectures WHERE id = ?", (lecture_id,))
                conn.commit()
            return ([{
                "chunk_index": 0, "sort_order": 0, "note_title": "Ghost Note", "section_type": "topic",
                "source_segment_ids": [0], "start_sec": 0.0, "end_sec": 10.0,
                "source_asr_excerpt": "test", "english_note": "test", "content_html": "<p>test</p>",
                "preserved_terms": [], "model_info": "test",
            }], {})

        with (
            patch("app.services.pipeline.resolve_execution_plan", return_value=fake_plan),
            patch("app.services.local_pipeline.LocalModelInferenceEngine.run_summarisation", fail_if_qwen_called),
            patch("app.services.pipeline.synthesize_study_sections", side_effect=delete_mid_regen),
        ):
            inserted_after_delete = regenerate_notes_from_transcript(
                self.cfg,
                lecture_id,
                llm_config=LLMGenerationConfig(provider="gemini", model="gemini-2.5-flash", api_key="gem-secret-07"),
            )
        self.assertEqual(inserted_after_delete, 0)

    def test_08_adaptive_topic_sizing_clarifications_corrections_and_diagrams(self) -> None:
        from app.services.study_notes import suggest_diagrams_for_lecture

        html_src = Path("app/templates/index.html").read_text(encoding="utf-8")
        self.assertIn('data-count="auto">Auto (Optimal Topics)</button>', html_src)
        self.assertIn("Auto (Optimal Topics)", html_src)

        auto_up = self.client.post(
            "/api/lectures/upload",
            data={"file": (__import__("io").BytesIO(b"RIFF" + b"\x00" * 64), "short_talk.wav"), "target_note_count": "auto"},
            content_type="multipart/form-data",
        )
        self.assertEqual(auto_up.status_code, 202, auto_up.get_data(as_text=True))
        self.app.extensions["lexitrace_runner"].wait_for_job(auto_up.get_json()["job_id"], timeout=10.0)
        auto_detail = self.client.get(f"/api/lectures/{auto_up.get_json()['lecture_id']}").get_json()
        self.assertNotIn("explicit_target_note_count", auto_detail["lecture"]["processing_options"])

        ai_segs = [
            ASRSegmentResult(0, 0, 0.0, 20.0, "Artificial intelligence enables machines to mimic human intelligence via explicit programming or data-driven learning."),
            ASRSegmentResult(0, 1, 20.0, 48.0, "Machine learning is a subset of AI that finds patterns in tabular data without hardcoded rules."),
            ASRSegmentResult(0, 2, 48.0, 82.0, "Deep learning uses multi-layer neural networks for images, audio, and video and gives them unlimited learning capacity."),
            ASRSegmentResult(0, 3, 82.0, 120.0, "Data science interacts with AI, ML, and deep learning and includes conducting a hypothesis testing."),
            ASRSegmentResult(0, 4, 120.0, 165.0, "Subscribe to our channel and press the like button for more informative videos!"),
        ]
        cleaned = clean_lecture_transcript(ai_segs)
        self.assertNotIn("subscribe to our channel", cleaned.cleaned_text.lower())

        secs, analysis = synthesize_study_sections(
            ai_segs,
            template_key="auto",
            target_note_count=None,
            is_real_inference=True,
            lecture_title="AI vs ML vs Deep Learning vs Data Science",
        )
        self.assertLessEqual(len(secs), 4)
        combined_md = "\n".join(s["english_note"] for s in secs)
        combined_html = "\n".join(s["content_html"] for s in secs)
        self.assertIn("Scientific Correction:", combined_md)
        self.assertIn("Academic Clarification:", combined_md)
        self.assertIn("callout-correction", combined_html)
        self.assertIn("callout-supplement", combined_html)
        self.assertNotIn("subscribe", combined_md.lower())

        diags = suggest_diagrams_for_lecture(secs, analysis, lecture_title="AI vs ML vs Deep Learning vs Data Science")
        self.assertEqual(len(diags), 1)
        self.assertEqual(diags[0]["diagram_type"], "hierarchy")
        node_texts = " ".join(o.get("text", "") for o in diags[0]["objects"])
        self.assertIn("Artificial Intelligence", node_texts)
        self.assertIn("Machine Learning", node_texts)
        self.assertIn("Deep Learning", node_texts)
        self.assertIn("Data Science", node_texts)

        html_doc = render_document_html(
            auto_detail["lecture"],
            [],
            [{**secs[0], "id": 1, "timestamp_range": "00:00-02:00", "is_selected": 1, "note_status": "active", "risk_flags": [], "error_provenance": "None_Flagged"}],
            [{**diags[0], "id": 1, "attached_note_id": 1}],
            selected_only=True,
            language="en",
        )
        self.assertIn("callout-correction", html_doc)

        cal_asr = Path("Phase2_Calibration/results/6.0002_L04/asr_natural/asr.json")
        raw_cal = json.loads(cal_asr.read_text(encoding="utf-8"))
        cal_segs = [
            ASRSegmentResult(i // 20, i, float(s.get("start", 0.0)), float(s.get("end", 0.0)), str(s.get("text") or ""))
            for i, s in enumerate(raw_cal.get("segments", []))
        ]
        cal_secs, _ = synthesize_study_sections(cal_segs, template_key="auto", target_note_count=None, lecture_title="MIT 6.0002 Stochastic Thinking")
        self.assertGreaterEqual(len(cal_secs), 4)
        self.assertLessEqual(len(cal_secs), 16)
        self.assertIn("Academic Clarification:", "\n".join(s["english_note"] for s in cal_secs))

    def test_09_diagram_planner_mindmap_architecture_and_math_notebook_pdf(self) -> None:
        from app.services.exporters import export_lecture_bundle
        from app.services.study_notes import suggest_diagrams_for_lecture

        math_segs = [
            ASRSegmentResult(0, 0, 0.0, 22.0, "Consider gradient descent optimization for a parameterized linear model y_hat = Wx + b."),
            ASRSegmentResult(0, 1, 22.0, 50.0, "Given dataset N=100 points, mean squared error Formula: L(W) = (1/N) * sum((y - y_hat)^2)."),
            ASRSegmentResult(0, 2, 50.0, 82.0, "Architecture pipeline flows from input features through hidden layers to prediction loss."),
            ASRSegmentResult(0, 3, 82.0, 115.0, "Compare batch gradient descent versus stochastic mini-batch updates with learning rate alpha = 0.01."),
        ]
        secs, analysis = synthesize_study_sections(
            math_segs,
            template_key="auto",
            target_note_count=None,
            is_real_inference=True,
            lecture_title="Gradient Optimization & Neural Layer Math",
        )
        diags = suggest_diagrams_for_lecture(secs, analysis, lecture_title="Gradient Optimization & Neural Layer Math")
        self.assertTrue(len(diags) >= 1)
        self.assertIn(diags[0]["diagram_type"], {"architecture", "mind_map", "flowchart", "comparison", "hierarchy", "concept_map"})
        self.assertIn("Ink Free", diags[0]["svg_snapshot"])

        interconnected_segs = [
            ASRSegmentResult(0, 0, 0.0, 25.0, "Graph theory defines vertices V and edges E to model interconnected networks."),
            ASRSegmentResult(0, 1, 25.0, 55.0, "Breadth-first search explores layers uniformly, whereas depth-first search traverses deep branches first."),
            ASRSegmentResult(0, 2, 55.0, 85.0, "Shortest paths generalize BFS via weighted edge relaxation and admissible heuristics."),
        ]
        ic_secs, ic_ana = synthesize_study_sections(
            interconnected_segs,
            template_key="auto",
            target_note_count=None,
            is_real_inference=True,
            lecture_title="Graph Traversals & Shortest Paths",
        )
        ic_diags = suggest_diagrams_for_lecture(ic_secs, ic_ana, lecture_title="Graph Traversals & Shortest Paths")
        self.assertTrue(len(ic_diags) >= 1)

        html_doc = render_document_html(
            {"id": 99, "title": "Gradient Math", "document_title": "Gradient Math Notebook", "course_tag": "CS-229", "duration_sec": 115, "primary_language": "en", "document_order": []},
            [],
            [{**secs[0], "id": 1, "timestamp_range": "00:00-01:55", "is_selected": 1, "note_status": "active", "risk_flags": [], "error_provenance": "None_Flagged"}],
            [{**diags[0], "id": 1, "attached_note_id": 1}],
            selected_only=True,
            language="en",
            images_dir=self.cfg.images_dir,
        )
        self.assertIn("Ink Free", html_doc)
        self.assertIn("LexiTrace Study Notebook", html_doc)
        self.assertIn("repeating-linear-gradient", html_doc)

        if os.environ.get("LEXITRACE_VERIFY_REAL_PDF") == "1":
            pdf_bytes, mime, ext = export_lecture_bundle(
                {"id": 99, "title": "Gradient Math", "document_title": "Gradient Math Notebook", "course_tag": "CS-229", "duration_sec": 115, "primary_language": "en", "document_order": []},
                [],
                [{**secs[0], "id": 1, "timestamp_range": "00:00-01:55", "is_selected": 1, "note_status": "active", "risk_flags": [], "error_provenance": "None_Flagged"}],
                fmt="pdf",
                diagrams=[{**diags[0], "id": 1, "attached_note_id": 1}],
                selected_only=True,
                language="en",
                images_dir=self.cfg.images_dir,
            )
            self.assertEqual(mime, "application/pdf")
            self.assertEqual(ext, "pdf")
            self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

    def test_10_image_paste_upload_resize_reposition_sanitize_and_pdf_embed(self) -> None:
        import base64
        import io as _io

        png_1x1 = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aK1kAAAAASUVORK5CYII="
        )
        sample = self.client.post("/api/lectures/sample", json={"primary_language": "en", "target_note_count": 3})
        self.assertEqual(sample.status_code, 201)
        lec_id = sample.get_json()["lecture_id"]
        bundle = self.client.get(f"/api/lectures/{lec_id}").get_json()
        note_id = bundle["notes"][0]["id"]

        up_file = self.client.post(
            f"/api/lectures/{lec_id}/images",
            data={"image": (_io.BytesIO(png_1x1), "board_sketch.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(up_file.status_code, 201, up_file.get_data(as_text=True))
        img_url = up_file.get_json()["url"]
        self.assertTrue(img_url.startswith(f"/api/lectures/{lec_id}/images/"))

        b64_str = base64.b64encode(png_1x1).decode("ascii")
        up_paste = self.client.post(
            f"/api/lectures/{lec_id}/images",
            json={"data_url": f"data:image/png;base64,{b64_str}"},
        )
        self.assertEqual(up_paste.status_code, 201)
        paste_url = up_paste.get_json()["url"]

        bad_up = self.client.post(
            f"/api/lectures/{lec_id}/images",
            data={"image": (_io.BytesIO(b"not an image"), "fake.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_up.status_code, 400)

        fetched = self.client.get(img_url)
        self.assertEqual(fetched.status_code, 200)
        self.assertTrue(fetched.data.startswith(b"\x89PNG"))
        fetched.close()

        edited_html = (
            f"<p>Lead explanation paragraph.</p>"
            f'<figure class="note-image-figure align-left" data-img-align="left" data-img-width="320" style="width: 320px;">'
            f'<img src="{img_url}" alt="Board diagram" style="width: 100%; height: auto;" onerror="alert(1)" />'
            f"<figcaption>Board capture resized to 320px</figcaption></figure>"
            f'<img src="https://evil.example.com/track.png" alt="blocked" />'
            f'<figure class="note-image-figure align-right" data-img-align="right" data-img-width="260" style="width: 260px;">'
            f'<img src="{paste_url}" alt="Pasted figure" style="width: 100%; height: auto;" /></figure>'
        )
        patch_res = self.client.patch(f"/api/notes/{note_id}", json={"content_html": edited_html})
        self.assertEqual(patch_res.status_code, 200, patch_res.get_data(as_text=True))
        saved_html = patch_res.get_json()["note"]["content_html"]
        self.assertIn(img_url, saved_html)
        self.assertIn(paste_url, saved_html)
        self.assertIn("width: 320px", saved_html)
        self.assertIn('data-img-align="left"', saved_html)
        self.assertNotIn("onerror", saved_html)
        self.assertNotIn("evil.example.com", saved_html)

        reopened = self.client.get(f"/api/lectures/{lec_id}").get_json()
        self.assertIn(img_url, reopened["notes"][0]["content_html"])

        reloaded_preview = self.client.get(f"/api/lectures/{lec_id}/preview?selected_only=1&language=en").get_data(as_text=True)
        self.assertIn(img_url, reloaded_preview)
        self.assertIn("width: 320px", reloaded_preview)

        embedded_html = render_document_html(
            reopened["lecture"],
            reopened["segments"],
            reopened["notes"],
            reopened["diagrams"],
            selected_only=True,
            language="en",
            images_dir=self.cfg.images_dir,
            embed_local_images=True,
        )
        self.assertIn("data:image/png;base64,", embedded_html)
        self.assertNotIn(f'src="{img_url}"', embedded_html)

        if os.environ.get("LEXITRACE_VERIFY_REAL_PDF") == "1":
            pdf_res = self.client.get(f"/api/lectures/{lec_id}/export?format=pdf&selected_only=1&language=en")
            self.assertEqual(pdf_res.status_code, 200)
            self.assertTrue(pdf_res.data.startswith(b"%PDF-"))
            self.assertGreater(len(pdf_res.data), 4000)

        del_res = self.client.delete(f"/api/lectures/{lec_id}")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(list(self.cfg.images_dir.glob(f"lec_{lec_id}_*")), [])

    def test_11_diagram_timestamp_persistence_embedded_pdf_fonts_and_hindi_urdu_rtl(self) -> None:
        import re
        from app.db import connect_sqlite

        with closing(connect_sqlite(self.cfg.db_path)) as conn:
            cols = {row[1] for row in conn.execute("PRAGMA table_info(lecture_diagrams)").fetchall()}
            self.assertIn("timestamp_sec", cols)
            self.assertIn("timestamp_label", cols)

        sample = self.client.post("/api/lectures/sample", json={"primary_language": "en", "target_note_count": 3})
        self.assertEqual(sample.status_code, 201)
        lec_id = sample.get_json()["lecture_id"]
        bundle = self.client.get(f"/api/lectures/{lec_id}").get_json()
        note_id = bundle["notes"][0]["id"]

        bad_ts = self.client.post(
            f"/api/lectures/{lec_id}/diagrams",
            json={"title": "Bad TS", "timestamp_label": "not:a:time:val", "objects": []},
        )
        self.assertEqual(bad_ts.status_code, 400)

        created_attached = self.client.post(
            f"/api/lectures/{lec_id}/diagrams",
            json={
                "title": "Attached Diagram TS",
                "diagram_type": "flowchart",
                "attached_note_id": note_id,
                "placement_mode": "attached",
                "timestamp_sec": 135,
                "objects": [
                    {"id": "n1", "type": "rect", "x": 40, "y": 40, "w": 160, "h": 70, "text": "Input"},
                    {"id": "n2", "type": "rounded_rect", "x": 300, "y": 40, "w": 170, "h": 70, "text": "Output"},
                    {"id": "e1", "type": "arrow", "from_id": "n1", "to_id": "n2", "text": "maps"},
                ],
            },
        )
        self.assertEqual(created_attached.status_code, 201, created_attached.get_data(as_text=True))
        att_diag = created_attached.get_json()["diagram"]
        self.assertEqual(att_diag["timestamp_label"], "02:15")
        self.assertAlmostEqual(float(att_diag["timestamp_sec"]), 135.0, places=2)

        patched = self.client.patch(
            f"/api/diagrams/{att_diag['id']}",
            json={"timestamp_label": "04:20"},
        )
        self.assertEqual(patched.status_code, 200)
        p_diag = patched.get_json()["diagram"]
        self.assertEqual(p_diag["timestamp_label"], "04:20")
        self.assertAlmostEqual(float(p_diag["timestamp_sec"]), 260.0, places=2)

        created_standalone = self.client.post(
            f"/api/lectures/{lec_id}/diagrams",
            json={
                "title": "Standalone Canvas Visual",
                "diagram_type": "architecture",
                "placement_mode": "standalone",
                "timestamp_label": "05:05",
                "objects": [
                    {"id": "s1", "type": "circle", "x": 120, "y": 90, "w": 110, "h": 110, "text": "Core"},
                ],
            },
        )
        self.assertEqual(created_standalone.status_code, 201)

        reopened = self.client.get(f"/api/lectures/{lec_id}").get_json()
        reloaded_titles = {d["title"]: d for d in reopened["diagrams"]}
        self.assertEqual(reloaded_titles["Attached Diagram TS"]["timestamp_label"], "04:20")
        self.assertEqual(reloaded_titles["Standalone Canvas Visual"]["timestamp_label"], "05:05")

        html_en = render_document_html(
            reopened["lecture"],
            reopened["segments"],
            reopened["notes"],
            reopened["diagrams"],
            selected_only=True,
            language="en",
            images_dir=self.cfg.images_dir,
        )
        self.assertIn("data:font/ttf;base64,", html_en)
        self.assertIn("LexiCaveat", html_en)
        self.assertIn("LexiKalam", html_en)
        self.assertIn("@ 04:20", html_en)
        self.assertIn("@ 05:05", html_en)
        self.assertIn("Standalone Canvas Visual", html_en)

        if os.environ.get("LEXITRACE_VERIFY_REAL_PDF") == "1":
            pdf_en = self.client.get(f"/api/lectures/{lec_id}/export?format=pdf&selected_only=1&language=en")
            self.assertEqual(pdf_en.status_code, 200)
            self.assertTrue(pdf_en.data.startswith(b"%PDF-"))
            basefonts = re.findall(rb"/BaseFont\s*/([^\s/\[\]<>()]+)", pdf_en.data)
            joined_fonts = b" ".join(basefonts).lower()
            self.assertTrue(
                b"caveat" in joined_fonts or b"kalam" in joined_fonts,
                f"Expected embedded Caveat/Kalam font in PDF BaseFonts, found: {basefonts}",
            )
            self.assertIn(b"/FontFile2", pdf_en.data)

            pdf_hi = self.client.get(f"/api/lectures/{lec_id}/export?format=pdf&selected_only=1&language=hi")
            self.assertEqual(pdf_hi.status_code, 200)
            self.assertTrue(pdf_hi.data.startswith(b"%PDF-"))
            self.assertIn(b"/FontFile2", pdf_hi.data)

            html_ur = render_document_html(
                reopened["lecture"],
                reopened["segments"],
                reopened["notes"],
                reopened["diagrams"],
                selected_only=True,
                language="ur",
                images_dir=self.cfg.images_dir,
            )
            self.assertIn('dir="rtl"', html_ur)
            self.assertIn("rtl-body", html_ur)
            pdf_ur = self.client.get(f"/api/lectures/{lec_id}/export?format=pdf&selected_only=1&language=ur")
            self.assertEqual(pdf_ur.status_code, 200)
            self.assertTrue(pdf_ur.data.startswith(b"%PDF-"))

    def test_12_numerical_example_preservation_generation_verification_and_guard(self) -> None:
        from unittest.mock import MagicMock
        from app.services.llm_providers import LLMGenerationConfig, LLMCallResult
        from app.services.study_notes import _verify_worked_example_calculations

        explicit_segs = [
            ASRSegmentResult(
                0, 0, 0.0, 25.0,
                "Suppose we evaluate binary classification accuracy on 100 samples with Given N = 100 samples and Formula: Accuracy = (TP + TN) / N.",
                asr_uncertainty_flag=True,
                uncertainty_detail="ASR numeric token check",
                needs_audio_check=True,
            ),
            ASRSegmentResult(
                0, 1, 25.0, 55.0,
                "Step 1 calculate 45 + 35 = 80 correct predictions, so Accuracy = 80 / 100 = 0.80 in the lecture example.",
            ),
        ]
        exp_secs, exp_ana = synthesize_study_sections(
            explicit_segs,
            template_key="auto",
            is_real_inference=True,
            lecture_title="Classifier Accuracy Example",
        )
        exp_md = "\n".join(s["english_note"] for s in exp_secs)
        self.assertIn("Worked Lecture Example (From Transcript):", exp_md)
        self.assertIn("Note on ASR Uncertainty:", exp_md)

        quant_segs = [
            ASRSegmentResult(0, 0, 0.0, 30.0, "Nyquist sampling theorem defines the minimum sampling rate needed to capture continuous signals without aliasing."),
            ASRSegmentResult(0, 1, 30.0, 65.0, "When sampling frequency equals at least twice highest frequency bandwidth, discrete time representation preserves all spectral energy."),
        ]
        q_secs, q_ana = synthesize_study_sections(
            quant_segs,
            template_key="auto",
            is_real_inference=True,
            lecture_title="Signal Sampling & Nyquist Rate",
        )
        q_md = "\n".join(s["english_note"] for s in q_secs)
        self.assertIn("Worked Practice Example (AI-Generated):", q_md)
        for req_lbl in ("Problem:", "Given:", "Formula:", "Step-by-Step Solution:", "Final Answer:", "Interpretation:"):
            self.assertIn(req_lbl, q_md)
        self.assertGreaterEqual(q_ana["numerical_verification"]["verified_count"], 1)
        self.assertEqual(q_ana["numerical_verification"]["mismatch_count"], 0)

        bad_md, checks = _verify_worked_example_calculations(
            "Worked Practice Example (AI-Generated): Test\nStep-by-Step Solution: Multiply 2 * 4000 = 9000 Hz.\nFinal Answer: 2 * 4000 = 9000"
        )
        self.assertTrue(any(c["status"] == "mismatch" for c in checks))
        self.assertIn("Calculation Verification Warning:", bad_md)
        self.assertIn("8000", bad_md)

        mock_provider = MagicMock()
        mock_provider.config = LLMGenerationConfig(provider="gemini", model="gemini-2.5-flash", api_key="k")
        mock_provider.complete_json.side_effect = [
            (
                {"diagrams": []},
                LLMCallResult('{"diagrams": []}', "gemini", "gemini-2.5-flash", 100, 40, 140, 0.0005),
            ),
            (
                {
                    "detected_profile": "formula_sheet",
                    "notes": [
                        {
                            "note_title": "Arithmetic Guard Test",
                            "section_type": "worked_example",
                            "source_segment_indices": [0],
                            "body_markdown": "Worked Practice Example (AI-Generated): Budget\nProblem: Total cost\nGiven: 5 items at 12\nFormula: Total = 5 * 12\nStep-by-Step Solution: 5 * 12 = 75\nFinal Answer: 5 * 12 = 75\nInterpretation: Example",
                        }
                    ],
                },
                LLMCallResult('{"notes": []}', "gemini", "gemini-2.5-flash", 150, 90, 240, 0.0009),
            ),
        ]
        llm_secs, llm_ana = synthesize_study_sections(
            quant_segs,
            template_key="auto",
            lecture_title="Signal Sampling Math",
            llm_provider=mock_provider,
        )
        self.assertGreaterEqual(llm_ana["numerical_verification"]["mismatch_count"], 1)
        self.assertIn("Calculation Verification Warning:", llm_secs[0]["english_note"])
        self.assertIn("60", llm_secs[0]["english_note"])

        ethics_segs = [
            ASRSegmentResult(0, 0, 0.0, 35.0, "AI ethics and institutional data governance establish accountability, transparency, and fairness principles for public policy."),
            ASRSegmentResult(0, 1, 35.0, 70.0, "Stakeholder oversight boards review societal impact, consent documentation, and qualitative audit trails across deployments."),
        ]
        eth_secs, eth_ana = synthesize_study_sections(
            ethics_segs,
            template_key="auto",
            is_real_inference=True,
            lecture_title="AI Ethics, Fairness & Institutional Governance",
        )
        eth_md = "\n".join(s["english_note"] for s in eth_secs)
        self.assertNotIn("Worked Practice Example (AI-Generated):", eth_md)
        self.assertNotIn("Final Answer:", eth_md)


if __name__ == "__main__":
    unittest.main()
