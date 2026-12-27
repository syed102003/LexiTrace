"""End-to-end test suite for LexiTrace Lecture-to-Study-Notes workspace, diagrams, live preview & PDF."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from app import create_app
from app.config import AppConfig
from app.services.diagrams import align_diagram_objects, get_diagram_template, render_diagram_svg
from app.services.hardware import detect_hardware_profile, resolve_execution_plan
from app.services.interfaces import ASRSegmentResult, SummaryChunkResult
from app.services.study_notes import suggest_diagrams_for_lecture, synthesize_study_sections
from app.tests.test_app import make_test_wav_bytes

class LexiTraceStudyNotesSuiteTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.cfg = AppConfig.from_env(appdata_root=Path(self._tmp.name), job_step_delay_sec=0.01)
        self.app = create_app(self.cfg)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _create_sample_and_wait(
        self,
        *,
        primary_language: str = "en",
        selected_languages: list[str] | None = None,
        note_template: str = "algorithm_notes",
        target_note_count: int = 5,
    ) -> dict:
        payload: dict = {
            "primary_language": primary_language,
            "note_template": note_template,
            "target_note_count": target_note_count,
        }
        if selected_languages is not None:
            payload["selected_languages"] = selected_languages
        res = self.client.post("/api/lectures/sample", json=payload)
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        lecture_id = res.get_json()["lecture_id"]
        for _ in range(80):
            data = self.client.get(f"/api/lectures/{lecture_id}").get_json()
            job = data.get("latest_job") or {}
            if job.get("status") in {"completed", "failed"}:
                self.assertEqual(job.get("status"), "completed")
                return data
            time.sleep(0.05)
        self.fail("Timed out waiting for sample lecture job completion.")

    def test_01_product_ui_amber_theme_and_wsgi_import(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        html = home.get_data(as_text=True)

        self.assertNotIn("ASR Transcripts &rarr; Technical Notes &rarr; Visual Diagrams &rarr; 6-Language PDF Workspace", html)
        self.assertNotIn("ASR Transcripts → Technical Notes → Visual Diagrams → 6-Language PDF Workspace", html)

        for token in (
            "intakeSourceStep",
            "intakeConfigStep",
            "noteCountChips",
            "noteNavList",
            "activeNoteContainer",
            "livePreviewPane",
            "livePreviewSurface",
            "diagramStudioModal",
            "diagramCanvasSvg",
            "exportModal",
            "docPreviewFrame",
            "Kannada",
            "Tamil",
            "Malayalam",
            "Urdu",
            "Hindi",
            "richToolbar",
            "transcriptDrawer",
        ):
            self.assertIn(token, html)

        css_src = Path("app/static/styles.css").read_text(encoding="utf-8")
        self.assertIn("#d97706", css_src)
        self.assertIn("#fef3c7", css_src)

        js_src = Path("app/static/app.js").read_text(encoding="utf-8")
        self.assertNotIn("localStorage", js_src)

        with patch.dict(os.environ, {"LEXITRACE_APPDATA_DIR": self._tmp.name}):
            from app import wsgi

            self.assertIsNotNone(wsgi.application)

    def test_02_five_note_generation_and_note_management_persistence(self) -> None:
        bundle = self._create_sample_and_wait(target_note_count=5)
        lecture_id = bundle["lecture"]["id"]
        self.assertEqual(bundle["lecture"]["target_note_count"], 5)
        self.assertEqual(len(bundle["notes"]), 5)

        add_res = self.client.post(
            f"/api/lectures/{lecture_id}/notes",
            json={
                "note_title": "Note 6: Amortised Cost Summary",
                "content_html": "<p>Additional custom summary with clear worked takeaway.</p>",
            },
        )
        self.assertEqual(add_res.status_code, 201)
        note6_id = add_res.get_json()["note"]["id"]

        note2_id = bundle["notes"][1]["id"]
        rename_res = self.client.patch(
            f"/api/notes/{note2_id}",
            json={"note_title": "Renamed Note 2: Recurrence Trees"},
        )
        self.assertEqual(rename_res.status_code, 200)
        self.assertEqual(rename_res.get_json()["note"]["note_title"], "Renamed Note 2: Recurrence Trees")

        note1_id = bundle["notes"][0]["id"]
        dup_res = self.client.post(f"/api/notes/{note1_id}/duplicate", json={})
        self.assertEqual(dup_res.status_code, 201)
        dup_id = dup_res.get_json()["note"]["id"]
        self.assertIn("(Copy)", dup_res.get_json()["note"]["note_title"])

        current_ids = [n["id"] for n in self.client.get(f"/api/lectures/{lecture_id}").get_json()["notes"]]
        self.assertEqual(len(current_ids), 7)
        reordered = [note6_id] + [nid for nid in current_ids if nid != note6_id]
        ro_res = self.client.post(f"/api/lectures/{lecture_id}/notes/reorder", json={"note_ids": reordered})
        self.assertEqual(ro_res.status_code, 200)

        reopened = self.client.get(f"/api/lectures/{lecture_id}").get_json()
        reopened_ids = [n["id"] for n in reopened["notes"]]
        self.assertEqual(reopened_ids, reordered)
        self.assertEqual(reopened["notes"][0]["note_title"], "Note 6: Amortised Cost Summary")
        self.assertTrue(any(n["id"] == dup_id for n in reopened["notes"]))
        self.assertEqual(
            next(n["note_title"] for n in reopened["notes"] if n["id"] == note2_id),
            "Renamed Note 2: Recurrence Trees",
        )

    def test_03_single_language_default_and_optional_translation_workflow(self) -> None:
        bundle = self._create_sample_and_wait(primary_language="en", selected_languages=["en"], target_note_count=5)
        lecture_id = bundle["lecture"]["id"]
        self.assertEqual(bundle["lecture"]["primary_language"], "en")
        self.assertEqual(bundle["lecture"]["selected_languages"], ["en"])
        self.assertEqual(bundle["notes"][0]["translations"], {})

        tr_res = self.client.post(f"/api/lectures/{lecture_id}/translate", json={"target_language": "kn", "force": False})
        self.assertEqual(tr_res.status_code, 200, tr_res.get_data(as_text=True))
        self.assertEqual(tr_res.get_json()["translated_count"], len(bundle["notes"]))
        self.assertIn("kn", tr_res.get_json()["selected_languages"])

        note_id = bundle["notes"][0]["id"]
        custom_kn = "ಕನ್ನಡ ಮಾನ್ಯುಯಲ್ ಟಿಪ್ಪಣಿ O(log n)"
        p1 = self.client.patch(f"/api/notes/{note_id}", json={"translations": {"kn": custom_kn}})
        self.assertEqual(p1.status_code, 200)
        self.assertTrue(p1.get_json()["note"]["translations"]["kn"]["user_edited"])

        rich_html = '<h3>Updated Binary Search Bound</h3><p>Verified <mark>worst-case</mark> steps.</p><div class="formula-block"><code>k = log2(n)</code></div>'
        p2 = self.client.patch(f"/api/notes/{note_id}", json={"content_html": rich_html})
        self.assertEqual(p2.status_code, 200)
        updated_note = p2.get_json()["note"]
        self.assertIn("formula-block", updated_note["content_html"])
        self.assertIn("k = log2(n)", updated_note["english_note"])
        self.assertTrue(updated_note["translations"]["kn"]["stale"])
        self.assertEqual(updated_note["translations"]["kn"]["text"], custom_kn)

        r1 = self.client.post(f"/api/notes/{note_id}/retranslate", json={"targets": ["kn", "ur"], "force": False})
        self.assertEqual(r1.status_code, 200)
        self.assertIn("kn", r1.get_json()["skipped_user_edited"])
        self.assertIn("ur", r1.get_json()["note"]["translations"])

        r2 = self.client.post(f"/api/notes/{note_id}/retranslate", json={"targets": ["kn"], "force": True})
        self.assertEqual(r2.status_code, 200)
        self.assertFalse(r2.get_json()["note"]["translations"]["kn"]["stale"])

    def test_04_transcript_edit_dirty_flag_and_preserve_manual_notes(self) -> None:
        bundle = self._create_sample_and_wait(primary_language="en", selected_languages=["en"], target_note_count=5)
        lecture_id = bundle["lecture"]["id"]
        seg = bundle["segments"][0]
        seg_id = seg["id"]
        raw_asr = seg["asr_text"]

        bad = self.client.patch(f"/api/segments/{seg_id}", json={"start_sec": 50.0, "end_sec": 20.0})
        self.assertEqual(bad.status_code, 400)

        edited = "Corrected theorem: eigenvalues of symmetric A^T A are real and non-negative."
        ok = self.client.patch(f"/api/segments/{seg_id}", json={"edited_text": edited, "start_sec": 1.5, "end_sec": 19.5})
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.get_json()["segment"]["user_edited"])

        after_seg = self.client.get(f"/api/lectures/{lecture_id}").get_json()
        self.assertTrue(after_seg["lecture"]["transcript_dirty"])
        self.assertTrue(after_seg["notes"][0]["needs_review"])

        custom = self.client.post(
            f"/api/lectures/{lecture_id}/notes",
            json={
                "note_title": "User Proof & Table",
                "content_html": '<table class="study-table"><tr><th>Property</th><th>Sign</th></tr><tr><td>λ_i</td><td>&ge; 0</td></tr></table>',
            },
        )
        self.assertEqual(custom.status_code, 201)
        custom_id = custom.get_json()["note"]["id"]

        regen = self.client.post(f"/api/lectures/{lecture_id}/regenerate-notes")
        self.assertEqual(regen.status_code, 200)
        self.assertIn(custom_id, [n["id"] for n in regen.get_json()["notes"]])

        after_regen = self.client.get(f"/api/lectures/{lecture_id}").get_json()
        self.assertFalse(after_regen["lecture"]["transcript_dirty"])

        rst = self.client.post(f"/api/segments/{seg_id}/reset")
        self.assertEqual(rst.status_code, 200)
        self.assertEqual(rst.get_json()["segment"]["edited_text"], raw_asr)

    def test_05_attached_flowchart_note5_live_preview_and_pdf_export(self) -> None:
        bundle = self._create_sample_and_wait(
            primary_language="en",
            selected_languages=["en", "ur"],
            target_note_count=5,
        )
        lecture_id = bundle["lecture"]["id"]
        note1_id = bundle["notes"][0]["id"]
        note5_id = bundle["notes"][4]["id"]

        flow_tpl = get_diagram_template("flowchart")["objects"]
        aligned = align_diagram_objects(flow_tpl, mode="top")
        svg = render_diagram_svg({"width": 920, "height": 460, "objects": aligned})
        self.assertIn("<svg", svg)

        c5 = self.client.post(
            f"/api/lectures/{lecture_id}/diagrams",
            json={
                "title": "Note 5 Decision Flowchart",
                "diagram_type": "flowchart",
                "attached_note_id": note5_id,
                "placement_mode": "attached",
                "objects": aligned,
            },
        )
        self.assertEqual(c5.status_code, 201)
        diag5_id = c5.get_json()["diagram"]["id"]

        c_rej = self.client.post(
            f"/api/lectures/{lecture_id}/diagrams",
            json={
                "title": "Rejected Suggestion Visual",
                "diagram_type": "concept_map",
                "attached_note_id": note1_id,
                "placement_mode": "attached",
                "suggestion_status": "suggested",
                "objects": get_diagram_template("concept_map")["objects"],
            },
        )
        self.assertEqual(c_rej.status_code, 201)
        rej_id = c_rej.get_json()["diagram"]["id"]
        rej_patch = self.client.patch(f"/api/diagrams/{rej_id}", json={"suggestion_status": "rejected"})
        self.assertEqual(rej_patch.status_code, 200)
        self.assertEqual(rej_patch.get_json()["diagram"]["suggestion_status"], "rejected")

        note5_html = (
            '<p>Updated live paragraph for boundary termination.</p>'
            '<table class="study-table"><thead><tr><th>Step</th><th>Complexity</th></tr></thead>'
            '<tbody><tr><td>Split</td><td>O(1)</td></tr><tr><td>Search</td><td>O(log n)</td></tr></tbody></table>'
            '<div class="formula-block"><code>T(n) = T(n/2) + c</code></div>'
        )
        p5 = self.client.patch(
            f"/api/notes/{note5_id}",
            json={"note_title": "Note 5: Termination Flow", "content_html": note5_html},
        )
        self.assertEqual(p5.status_code, 200)

        prev_n1 = self.client.get(f"/api/lectures/{lecture_id}/preview?note_id={note1_id}")
        self.assertEqual(prev_n1.status_code, 200)
        n1_html = prev_n1.get_data(as_text=True)
        self.assertNotIn("Note 5 Decision Flowchart", n1_html)
        self.assertNotIn("Rejected Suggestion Visual", n1_html)

        prev_n5 = self.client.get(f"/api/lectures/{lecture_id}/preview?note_id={note5_id}")
        self.assertEqual(prev_n5.status_code, 200)
        n5_html = prev_n5.get_data(as_text=True)
        self.assertIn("Updated live paragraph for boundary termination.", n5_html)
        self.assertIn("T(n) = T(n/2) + c", n5_html)
        self.assertIn("Note 5 Decision Flowchart", n5_html)
        self.assertIn("<svg", n5_html)

        upd_d5 = self.client.patch(f"/api/diagrams/{diag5_id}", json={"title": "Note 5 Verified Flowchart"})
        self.assertEqual(upd_d5.status_code, 200)

        full_en = self.client.get(f"/api/lectures/{lecture_id}/preview?selected_only=1&language=en")
        self.assertEqual(full_en.status_code, 200)
        full_html = full_en.get_data(as_text=True)
        self.assertIn("toc-box", full_html)
        self.assertIn("#b45309", full_html)
        self.assertIn("Note 5 Verified Flowchart", full_html)
        self.assertNotIn("Rejected Suggestion Visual", full_html)
        self.assertNotIn("Source Transcript Excerpt:", full_html)

        full_ur = self.client.get(f"/api/lectures/{lecture_id}/preview?selected_only=1&language=ur")
        self.assertEqual(full_ur.status_code, 200)
        ur_html = full_ur.get_data(as_text=True)
        self.assertIn('dir="rtl"', ur_html)

        md_res = self.client.get(f"/api/lectures/{lecture_id}/export?format=md&selected_only=1&language=en")
        self.assertEqual(md_res.status_code, 200)
        after_md = self.client.get(f"/api/lectures/{lecture_id}").get_json()
        self.assertGreaterEqual(len(after_md["lecture"]["export_history"]), 1)
        self.assertEqual(after_md["lecture"]["export_history"][-1]["format"], "md")

        if os.environ.get("LEXITRACE_VERIFY_REAL_PDF") == "1":
            pdf_res = self.client.get(f"/api/lectures/{lecture_id}/export?format=pdf&language=en")
            if pdf_res.status_code != 200:
                self.fail(f"Expected 200 PDF export, got {pdf_res.status_code}: {pdf_res.get_data(as_text=True)}")
            pdf_bytes = pdf_res.get_data()
            self.assertEqual(pdf_res.mimetype, "application/pdf")
            self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
            self.assertGreater(len(pdf_bytes), 4000)

        with patch("app.services.exporters.export_lecture_pdf", return_value=b"%PDF-1.4\n%LexiTraceMock\n%%EOF"):
            mocked_pdf = self.client.get(f"/api/lectures/{lecture_id}/export?format=pdf&selected_only=1&language=ur")
            self.assertEqual(mocked_pdf.status_code, 200)
            self.assertTrue(mocked_pdf.get_data().startswith(b"%PDF-"))

    def test_06_hardware_detection_and_mocked_local_cpu_five_note_pipeline(self) -> None:
        fake_hw_cpu = {
            "platform": "Linux", "machine": "x86_64", "cpu_cores": 8,
            "total_ram_gib": 16.0, "avail_ram_gib": 10.0, "has_ffmpeg": True,
            "packages": {"torch": True, "faster_whisper": True, "transformers": True, "ctranslate2": True},
            "cuda_available": False, "ct2_cuda_devices": 0, "gpu_name": "None", "vram_gib": 0.0,
            "hf_cache_dir": "", "local_ml_ready": True, "local_gpu_ready": False,
            "local_cpu_feasible": True, "remote_worker_configured": False, "warnings": [],
        }
        with patch("app.services.hardware.detect_hardware_profile", return_value=fake_hw_cpu):
            self.assertEqual(resolve_execution_plan("local_gpu")["resolved_backend"], "local_cpu")
            self.assertEqual(resolve_execution_plan("auto")["resolved_backend"], "local_cpu")

        fake_plan = {
            "requested_mode": "local_gpu", "resolved_backend": "local_cpu", "is_real_inference": True,
            "reason": "Mocked local CPU", "asr_device": "cpu", "asr_compute_type": "int8",
            "llm_device": "cpu", "nllb_device": "cpu", "hardware": detect_hardware_profile(),
        }

        class FakeLocalEngine:
            def __init__(self, plan):
                self.plan = plan

            def run_full_lecture(self, audio_path, *, target_languages=(), progress_cb=None):
                from app.services.frozen_spec import CHUNK_WORDS, chunk_asr_words, compute_chunks_sha256

                segs = [
                    {"id": 0, "start": 0.0, "end": 12.0, "text": "Dynamic programming solves overlapping subproblems systematically."},
                    {"id": 1, "start": 12.0, "end": 25.0, "text": "Bellman recurrence: dp[i] = min(dp[i-1], dp[i-2]) + cost[i]."},
                    {"id": 2, "start": 25.0, "end": 38.0, "text": "Base cases establish dp[0] = 0 and dp[1] = cost[1] cleanly."},
                    {"id": 3, "start": 38.0, "end": 50.0, "text": "Compare top-down memoization versus bottom-up tabulation space usage."},
                    {"id": 4, "start": 50.0, "end": 64.0, "text": "Example: for cost = [10, 15, 20], minimum stair cost equals 15."},
                ]
                full_txt = " ".join(s["text"] for s in segs)
                chunks = chunk_asr_words(full_txt, chunk_words=CHUNK_WORDS)
                sha = compute_chunks_sha256(chunks)
                return {
                    "asr": {"text": full_txt, "duration": 64.0, "segments": segs},
                    "chunks_input": {"chunk_words": CHUNK_WORDS, "inputs_sha256": sha, "chunks": [{"index": 0, "source_text": chunks[0]}]},
                    "summary_en": {"chunks": [{"chunk_index": 0, "notes": full_txt, "input_tokens": 55, "output_tokens": 50, "hit_max_new_tokens": False, "natural_eos": True}]},
                    "translations": {},
                }

        wav_bytes = make_test_wav_bytes(duration_sec=2.0)
        with (
            patch("app.services.pipeline.resolve_execution_plan", return_value=fake_plan),
            patch("app.services.pipeline.LocalModelInferenceEngine", FakeLocalEngine),
        ):
            up = self.client.post(
                "/api/lectures/upload",
                data={
                    "title": "Dynamic Programming Notes",
                    "course_tag": "CS-301",
                    "primary_language": "en",
                    "selected_languages": "en",
                    "note_template": "numerical_solutions",
                    "target_note_count": "5",
                    "file": (io.BytesIO(wav_bytes), "dp.wav"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(up.status_code, 202, up.get_data(as_text=True))
            up_data = up.get_json()
            self.assertTrue(self.app.extensions["lexitrace_runner"].wait_for_job(up_data["job_id"], timeout=10.0))
            detail = self.client.get(f"/api/lectures/{up_data['lecture_id']}").get_json()
            self.assertEqual(detail["latest_job"]["status"], "completed")
            self.assertEqual(detail["lecture"]["target_note_count"], 5)
            self.assertEqual(len(detail["notes"]), 5)
            self.assertEqual(detail["notes"][0]["translations"], {})
            joined = "\n".join(n["content_html"] for n in detail["notes"])
            self.assertIn("formula-block", joined)

    def test_07_research_corpus_not_preloaded_and_concept_safeguards(self) -> None:
        lectures = self.client.get("/api/lectures").get_json()["lectures"]
        self.assertEqual(lectures, [])

        segments = [
            ASRSegmentResult(0, 0, 0.0, 45.0, "Banker's Algorithm is defined as deadlock avoidance. Need = Max - Allocation."),
            ASRSegmentResult(1, 1, 45.0, 95.0, "Suppose Available = [3, 3, 2]. Compare Need[i] <= Work; update Work = Work + Allocation[i]."),
            ASRSegmentResult(2, 2, 95.0, 140.0, "Effective Access Time EAT = 122 ns. Look at this comparison table on the slide."),
        ]
        summaries = [
            SummaryChunkResult(0, [0], 0.0, 45.0, segments[0].text, "Banker's Algorithm checks Need = Max - Allocation."),
            SummaryChunkResult(1, [1], 45.0, 95.0, segments[1].text, "Loop Need[i] <= Work and update Work = Work + Allocation[i]."),
            SummaryChunkResult(2, [2], 95.0, 140.0, segments[2].text, "TLB EAT = 122 ns comparison."),
        ]
        sections, analysis = synthesize_study_sections(segments, summaries, template_key="auto", is_real_inference=True, target_note_count=3)
        self.assertEqual(len(sections), 3)
        suggested = suggest_diagrams_for_lecture(sections, analysis, lecture_title="OS Memory & Deadlock")
        self.assertGreaterEqual(len(suggested), 1)
        self.assertEqual(suggested[0]["suggestion_status"], "suggested")
        self.assertIsNotNone(suggested[0]["attached_section_index"])

    def test_08_cuda_gpu_vram_oom_fallback_and_device_reporting(self) -> None:
        from app.services.local_pipeline import LocalModelInferenceEngine

        fake_hw_gpu = {
            "platform": "Linux", "machine": "x86_64", "cpu_cores": 8,
            "total_ram_gib": 16.0, "avail_ram_gib": 12.0, "has_ffmpeg": True,
            "packages": {"torch": True, "faster_whisper": True, "transformers": True, "ctranslate2": True},
            "cuda_available": True, "ct2_cuda_devices": 1, "gpu_name": "Tesla T4", "vram_gib": 15.0,
            "free_vram_gib": 14.2, "hf_cache_dir": "", "local_ml_ready": True, "local_gpu_ready": True,
            "local_cpu_feasible": True, "remote_worker_configured": False, "warnings": [],
        }
        with patch("app.services.hardware.detect_hardware_profile", return_value=fake_hw_gpu):
            plan_auto = resolve_execution_plan("auto")
            self.assertEqual(plan_auto["resolved_backend"], "local_gpu")
            self.assertEqual(plan_auto["asr_device"], "cuda")
            self.assertEqual(resolve_execution_plan("local_gpu")["resolved_backend"], "local_gpu")
            self.client.post("/api/worker/config", json={"backend_mode": "auto"})
            with patch("app.routes.detect_hardware_profile", return_value=fake_hw_gpu):
                sys_res = self.client.get("/api/system").get_json()
                hw_res = self.client.get("/api/hardware").get_json()
            self.assertIn("Tesla T4", sys_res["execution_plan"]["device_label"])
            self.assertEqual(hw_res["execution_plan"]["asr_device"], "cuda")

        fake_hw_low_vram = {
            **fake_hw_gpu,
            "gpu_name": "NVIDIA GTX 1650",
            "vram_gib": 4.0,
            "free_vram_gib": 3.1,
            "local_gpu_ready": False,
        }
        with patch("app.services.hardware.detect_hardware_profile", return_value=fake_hw_low_vram):
            self.assertEqual(resolve_execution_plan("auto")["resolved_backend"], "local_cpu")
            low_plan = resolve_execution_plan("local_gpu")
            self.assertEqual(low_plan["resolved_backend"], "local_cpu")
            self.assertIn("VRAM insufficient", low_plan["reason"])

        fake_fw_calls: list[tuple[str, str]] = []

        class _FakeWhisperModel:
            def __init__(self, model_id, *, device, compute_type, download_root=None):
                fake_fw_calls.append((device, compute_type))
                if device == "cuda":
                    raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")

            def transcribe(self, path, **kwargs):
                class _Seg:
                    start = 0.0
                    end = 1.5
                    text = "Recovered on CPU after CUDA OOM."

                class _Info:
                    duration_after_vad = 1.5
                    language = "en"

                return [_Seg()], _Info()

        import sys as _sys
        import types

        fake_fw_mod = types.ModuleType("faster_whisper")
        fake_fw_mod.__version__ = "1.0.0"
        fake_fw_mod.WhisperModel = _FakeWhisperModel
        fake_ct2_mod = types.ModuleType("ctranslate2")
        fake_ct2_mod.__version__ = "4.0.0"

        wav_file = self.app.config["LEXITRACE_CONFIG"].uploads_dir / "oom_probe.wav"
        wav_file.parent.mkdir(parents=True, exist_ok=True)
        wav_file.write_bytes(make_test_wav_bytes(duration_sec=0.5))

        engine = LocalModelInferenceEngine({
            "resolved_backend": "local_gpu",
            "asr_device": "cuda",
            "asr_compute_type": "float16",
            "llm_device": "cuda",
            "nllb_device": "cuda",
            "hardware": fake_hw_gpu,
        })
        with patch.dict(_sys.modules, {"faster_whisper": fake_fw_mod, "ctranslate2": fake_ct2_mod}):
            asr_out = engine.run_asr(wav_file)
        self.assertEqual(fake_fw_calls, [("cuda", "float16"), ("cpu", "int8")])
        self.assertEqual(asr_out["device"], "cpu")
        self.assertEqual(asr_out["compute_type"], "int8")
        self.assertIn("Recovered on CPU", asr_out["text"])

if __name__ == "__main__":
    unittest.main()
