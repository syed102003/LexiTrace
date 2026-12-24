"""HTTP API and UI routes for the isolated LexiTrace application (Milestone 2)."""

import json
import os
from pathlib import Path
from urllib.parse import urlparse
import uuid
from flask import Blueprint, Response, current_app, jsonify, render_template, request
from werkzeug.utils import secure_filename

from .config import (
    ALLOWED_MEDIA_EXTENSIONS,
    ALLOWED_VIDEO_EXTENSIONS,
    ASR_UNCERTAINTY_LABELS,
    PIPELINE_STAGES,
    PROVENANCE_LABELS,
    VALID_BACKEND_MODES,
    VERIFICATION_STATES,
)
from .db import get_db, utc_now_iso
from .services.exporters import export_lecture_bundle
from .services.guards import assess_note_risks, extract_math_terms
from .services.remote_worker import (
    ColabRemoteClient,
    ColabWorkerAuthError,
    ColabWorkerDisconnectedError,
    ColabWorkerError,
    validate_worker_url,
)
from .services.sources import SourceAdapterRegistry
from .services.stub_providers import (
    build_pipeline_bundle,
    fmt_timestamp,
    get_synthetic_sample_lecture_payload,
)

bp = Blueprint("lexitrace", __name__)


def _parse_json_field(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def _serialize_lecture(row) -> dict:
    d = dict(row)
    d["has_video_track"] = bool(d.get("has_video_track", 0))
    d["is_sample_demo"] = bool(d.get("is_sample_demo", 0))
    d["stage_telemetry"] = _parse_json_field(d.pop("stage_telemetry_json", "{}"), {})
    return d


def _serialize_job(row) -> dict:
    d = dict(row)
    d["stage_log"] = _parse_json_field(d.pop("stage_log_json", "[]"), [])
    return d


def _serialize_note(row) -> dict:
    d = dict(row)
    d["risk_flags"] = _parse_json_field(d.pop("risk_flags_json", "[]"), [])
    d["terminology_terms"] = _parse_json_field(d.pop("terminology_terms_json", "[]"), [])
    d["translation_metrics"] = _parse_json_field(d.pop("translation_metrics_json", "{}"), {})
    for k in (
        "is_selected",
        "user_edited_en",
        "user_edited_hi",
        "user_edited_ur",
        "translation_stale_hi",
        "translation_stale_ur",
    ):
        d[k] = bool(d.get(k, 0))
    return d


def _serialize_segment(row) -> dict:
    d = dict(row)
    d["needs_audio_check"] = bool(d.get("needs_audio_check", 0))
    return d


def _record_revision(db, note_id: int, stage: str, previous_value: str, new_value: str) -> None:
    if previous_value == new_value:
        return
    db.execute(
        "INSERT INTO note_revisions (note_id, stage, previous_value, new_value, created_at) VALUES (?, ?, ?, ?, ?)",
        (note_id, stage, previous_value, new_value, utc_now_iso()),
    )


def _get_runtime_worker_config() -> dict:
    cfg = current_app.config["LEXITRACE_CONFIG"]
    rt = current_app.extensions.setdefault(
        "colab_runtime",
        {
            "backend_mode": cfg.backend_mode,
            "worker_url": cfg.worker_url,
            "worker_token": cfg.worker_token,
        },
    )
    return rt


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/api/system")
def api_system():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    rt = _get_runtime_worker_config()
    mode = rt["backend_mode"]
    bundle = build_pipeline_bundle(
        mode,
        worker_url=rt["worker_url"],
        worker_token=rt["worker_token"],
    )
    return jsonify({
        "backend_mode": mode,
        "appdata_root": str(cfg.appdata_root),
        "hardware_notice": bundle.hardware_notice,
        "is_real_model_inference": mode == "colab_remote",
        "worker_configured": bool(rt["worker_url"] and rt["worker_token"]),
        "worker_url": rt["worker_url"],
        "has_worker_token": bool(rt["worker_token"]),
        "valid_backend_modes": list(VALID_BACKEND_MODES),
        "providers": {
            "asr": {"id": bundle.asr.provider_id, "is_real_inference": bundle.asr.is_real_inference},
            "summariser": {"id": bundle.summariser.provider_id, "is_real_inference": bundle.summariser.is_real_inference},
            "translation": {"id": bundle.translator.provider_id, "is_real_inference": bundle.translator.is_real_inference},
            "slide_extractor": {"id": bundle.slide_extractor.provider_id, "is_implemented": bundle.slide_extractor.is_implemented},
        },
        "source_adapters": [
            {"id": "youtube_adapter_v1", "platform": "youtube", "notes": "Recognizes YouTube links; requires local yt-dlp & never bypasses DRM/bot gates."},
            {"id": "google_drive_adapter_v1", "platform": "google_drive", "notes": "Recognizes shared Drive file links; rejects folders & private login gates."},
            {"id": "university_lecture_adapter_v1", "platform": "university_site", "notes": "Distinguishes open CC media (MIT OCW / Archive.org) from authenticated LMS/DRM portals."},
            {"id": "direct_media_adapter_v1", "platform": "direct_media", "notes": "Permitted public HTTP(S) direct media files (.mp4, .wav, .mp3, etc.)."},
        ],
        "pipeline_stages": [
            {"stage_num": n, "key": k, "label": lbl} for n, k, lbl in PIPELINE_STAGES
        ],
        "target_frozen_stack": bundle.target_frozen_stack,
        "allowed_extensions": sorted(ALLOWED_MEDIA_EXTENSIONS),
        "provenance_labels": list(PROVENANCE_LABELS),
        "asr_uncertainty_labels": list(ASR_UNCERTAINTY_LABELS),
        "verification_states": list(VERIFICATION_STATES),
    })


@bp.get("/api/worker/config")
def api_get_worker_config():
    rt = _get_runtime_worker_config()
    return jsonify({
        "backend_mode": rt["backend_mode"],
        "worker_url": rt["worker_url"],
        "has_worker_token": bool(rt["worker_token"]),
        "worker_configured": bool(rt["worker_url"] and rt["worker_token"]),
        "valid_backend_modes": list(VALID_BACKEND_MODES),
    })


@bp.post("/api/worker/config")
def api_set_worker_config():
    rt = _get_runtime_worker_config()
    data = request.get_json(silent=True) or {}

    mode = str(data.get("backend_mode", rt["backend_mode"])).strip()
    if mode not in VALID_BACKEND_MODES:
        return jsonify({"error": f"Unsupported backend_mode {mode!r}."}), 400

    raw_url = str(data.get("worker_url", rt["worker_url"])).strip()
    if raw_url:
        try:
            raw_url = validate_worker_url(raw_url)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    if data.get("clear_token"):
        token = ""
    elif "worker_token" in data and str(data["worker_token"]).strip():
        token = str(data["worker_token"]).strip()
    else:
        token = rt["worker_token"]

    if mode == "colab_remote" and (not raw_url or not token):
        return jsonify({
            "error": "colab_remote mode requires both a valid Colab Worker URL and a non-empty Bearer token."
        }), 400

    rt["backend_mode"] = mode
    rt["worker_url"] = raw_url
    rt["worker_token"] = token
    return jsonify({
        "backend_mode": rt["backend_mode"],
        "worker_url": rt["worker_url"],
        "has_worker_token": bool(rt["worker_token"]),
        "worker_configured": bool(rt["worker_url"] and rt["worker_token"]),
    })


@bp.route("/api/worker/health", methods=["GET", "POST"])
def api_check_worker_health():
    rt = _get_runtime_worker_config()
    data = request.get_json(silent=True) or {} if request.method == "POST" else {}
    url = str(data.get("worker_url") or rt["worker_url"] or "").strip()
    token = str(data.get("worker_token") or rt["worker_token"] or "").strip()
    if not url or not token:
        return jsonify({
            "connected": False,
            "error": "Colab Worker URL and Bearer token are not configured yet.",
        }), 400
    try:
        client = ColabRemoteClient(url, token)
        health = client.check_health()
        return jsonify({"connected": True, "worker_url": client.cfg.normalized_url, "health": health})
    except ValueError as exc:
        return jsonify({"connected": False, "error": str(exc)}), 400
    except ColabWorkerAuthError as exc:
        return jsonify({"connected": False, "error": str(exc)}), 401
    except (ColabWorkerDisconnectedError, ColabWorkerError) as exc:
        return jsonify({"connected": False, "error": str(exc)}), 503


@bp.get("/api/lectures")
def api_list_lectures():
    db = get_db()
    rows = db.execute(
        """
        SELECT l.*,
               (SELECT COUNT(*) FROM lecture_notes n WHERE n.lecture_id = l.id AND n.note_status = 'active') AS active_note_count,
               (SELECT COUNT(*) FROM lecture_notes n WHERE n.lecture_id = l.id AND n.note_status = 'active' AND n.is_selected = 1) AS selected_note_count
        FROM lectures l
        ORDER BY l.id DESC
        """
    ).fetchall()
    items = []
    for r in rows:
        d = _serialize_lecture(r)
        job = db.execute(
            "SELECT * FROM processing_jobs WHERE lecture_id = ? ORDER BY created_at DESC LIMIT 1",
            (d["id"],),
        ).fetchone()
        d["latest_job"] = _serialize_job(job) if job else None
        items.append(d)
    return jsonify({"lectures": items})


@bp.post("/api/lectures/inspect-url")
def api_inspect_url():
    data = request.get_json(silent=True) or {}
    raw_url = str(data.get("url", ""))
    allow_loopback = os.environ.get("LEXITRACE_ALLOW_LOOPBACK_URLS", "0") == "1"
    desc = SourceAdapterRegistry(allow_loopback=allow_loopback).inspect_url(raw_url)
    return jsonify({
        "original_url": desc.original_url,
        "normalized_url": desc.normalized_url,
        "platform": desc.platform,
        "adapter_id": desc.adapter_id,
        "is_supported": desc.is_supported,
        "is_permitted_attempt": desc.is_permitted_attempt,
        "media_type": desc.media_type,
        "external_id": desc.external_id,
        "accessibility_note": desc.accessibility_note,
        "error_code": desc.error_code,
    })


@bp.post("/api/lectures/url")
def api_submit_url_lecture():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    data = request.get_json(silent=True) or {}
    raw_url = str(data.get("url", "")).strip()
    allow_loopback = os.environ.get("LEXITRACE_ALLOW_LOOPBACK_URLS", "0") == "1"
    desc = SourceAdapterRegistry(allow_loopback=allow_loopback).inspect_url(raw_url)

    if not desc.is_supported or not desc.is_permitted_attempt:
        return jsonify({
            "error": desc.accessibility_note,
            "error_code": desc.error_code or "unsupported_source",
            "platform": desc.platform,
            "adapter_id": desc.adapter_id,
            "normalized_url": desc.normalized_url,
        }), 422

    parsed_norm = urlparse(desc.normalized_url)
    inferred_name = Path(parsed_norm.path).name or f"{desc.platform}_{desc.external_id or 'lecture'}"
    title = (str(data.get("title") or "").strip()) or inferred_name
    course_tag = (str(data.get("course_tag") or "").strip()) or "General"

    rt = _get_runtime_worker_config()
    requested_mode = str(data.get("backend_mode") or rt["backend_mode"]).strip()
    if requested_mode not in VALID_BACKEND_MODES:
        return jsonify({"error": f"Unsupported backend_mode {requested_mode!r}."}), 400
    if requested_mode == "colab_remote" and (not rt["worker_url"] or not rt["worker_token"]):
        return jsonify({
            "error": "Colab T4 worker mode is active, but Worker URL or Bearer token is missing. Configure the Colab worker first."
        }), 400

    db = get_db()
    now = utc_now_iso()
    cur = db.execute(
        """
        INSERT INTO lectures (
            title, course_tag, intake_mode, source_filename, source_url, normalized_url,
            source_platform, source_adapter_id, retrieval_status, retrieval_error,
            stored_media_path, media_type, has_video_track, file_size_bytes,
            is_sample_demo, backend_mode, notes_disclaimer, created_at, updated_at
        ) VALUES (?, ?, 'url_submission', ?, ?, ?, ?, ?, 'queued_for_retrieval', '', '', ?, ?, 0, 0, ?, ?, ?, ?)
        """,
        (
            title,
            course_tag,
            inferred_name,
            desc.original_url,
            desc.normalized_url,
            desc.platform,
            desc.adapter_id,
            desc.media_type,
            1 if desc.has_video_track else 0,
            requested_mode,
            "URL submitted; queued for Stage 1 permitted media retrieval.",
            now,
            now,
        ),
    )
    lecture_id = cur.lastrowid

    job_id = str(uuid.uuid4())
    db.execute(
        """
        INSERT INTO processing_jobs (
            id, lecture_id, status, current_stage_num, progress_pct, stage_message, backend_mode, created_at
        ) VALUES (?, ?, 'media_retrieval', 1, 5, ?, ?, ?)
        """,
        (job_id, lecture_id, f"Stage 1/10: Queued {desc.platform} URL via {desc.adapter_id}.", requested_mode, now),
    )
    db.commit()

    runner = current_app.extensions["lexitrace_runner"]
    runner.start_job(
        job_id,
        lecture_id,
        worker_url=rt["worker_url"],
        worker_token=rt["worker_token"],
    )

    return jsonify({
        "lecture_id": lecture_id,
        "job_id": job_id,
        "title": title,
        "platform": desc.platform,
        "adapter_id": desc.adapter_id,
        "normalized_url": desc.normalized_url,
        "backend_mode": requested_mode,
        "status": "media_retrieval",
    }), 202


@bp.post("/api/lectures/sample")
def api_create_sample_lecture():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    payload = get_synthetic_sample_lecture_payload()
    db = get_db()
    now = utc_now_iso()
    cur = db.execute(
        """
        INSERT INTO lectures (
            title, course_tag, intake_mode, source_filename, source_platform, source_adapter_id,
            retrieval_status, stored_media_path, media_type, has_video_track,
            file_size_bytes, duration_sec, is_sample_demo, backend_mode, notes_disclaimer,
            stage_telemetry_json, created_at, updated_at
        ) VALUES (?, ?, 'sample_synthetic', ?, 'synthetic_demo', 'synthetic_sample_seed', 'sample_ready', '', ?, ?, 0, ?, 1, ?, ?, ?, ?, ?)
        """,
        (
            payload["title"],
            payload["course_tag"],
            payload["source_filename"],
            payload["media_type"],
            payload["has_video_track"],
            payload["duration_sec"],
            cfg.backend_mode,
            payload["notes_disclaimer"],
            json.dumps({"pipeline_stages_completed": 10, "is_real_inference": False, "is_sample_demo": True}),
            now,
            now,
        ),
    )
    lecture_id = cur.lastrowid

    job_id = str(uuid.uuid4())
    db.execute(
        """
        INSERT INTO processing_jobs (
            id, lecture_id, status, current_stage_num, progress_pct, stage_message, backend_mode, started_at, finished_at, created_at
        ) VALUES (?, ?, 'completed', 10, 100, 'Synthetic sample test workspace loaded cleanly.', ?, ?, ?, ?)
        """,
        (job_id, lecture_id, cfg.backend_mode, now, now, now),
    )

    seg_flag_map = {}
    for seg in payload["segments"]:
        seg_flag_map[seg["chunk_index"]] = seg["asr_uncertainty_flag"]
        db.execute(
            """
            INSERT INTO transcript_segments (
                lecture_id, chunk_index, segment_index, start_sec, end_sec, timestamp_label,
                asr_text, edited_text, asr_uncertainty_flag, uncertainty_detail, needs_audio_check, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lecture_id,
                seg["chunk_index"],
                seg["segment_index"],
                seg["start_sec"],
                seg["end_sec"],
                f"{fmt_timestamp(seg['start_sec'])}-{fmt_timestamp(seg['end_sec'])}",
                seg["asr_text"],
                seg["asr_text"],
                seg["asr_uncertainty_flag"],
                seg["uncertainty_detail"],
                seg["needs_audio_check"],
                now,
            ),
        )

    for note in payload["notes"]:
        risks, auto_prov, tr_metrics = assess_note_risks(
            note["source_asr_excerpt"],
            note["english_note"],
            note["hindi_translation"],
            note["urdu_translation"],
            asr_uncertainty_flag=seg_flag_map.get(note["chunk_index"], "Clean"),
            has_video_track=True,
        )
        prov = note.get("error_provenance") or auto_prov
        math_terms = extract_math_terms(note["source_asr_excerpt"])
        db.execute(
            """
            INSERT INTO lecture_notes (
                lecture_id, chunk_index, source_segment_ids, start_sec, end_sec, timestamp_range,
                source_asr_excerpt, english_note, hindi_translation, urdu_translation,
                terminology_terms_json, translation_metrics_json, verification_state,
                is_selected, note_status, risk_flags_json, error_provenance, pipeline_model_info, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unreviewed_heuristic', 1, 'active', ?, ?, ?, ?)
            """,
            (
                lecture_id,
                note["chunk_index"],
                note["source_segment_ids"],
                note["start_sec"],
                note["end_sec"],
                f"{fmt_timestamp(note['start_sec'])}-{fmt_timestamp(note['end_sec'])}",
                note["source_asr_excerpt"],
                note["english_note"],
                note["hindi_translation"],
                note["urdu_translation"],
                json.dumps(math_terms, ensure_ascii=False),
                json.dumps(tr_metrics, ensure_ascii=False),
                json.dumps(risks, ensure_ascii=False),
                prov,
                "SYNTHETIC_SAMPLE_TEST_DATA (No real model execution)",
                now,
            ),
        )

    db.commit()
    return jsonify({"lecture_id": lecture_id, "job_id": job_id, "is_sample_demo": True}), 201


@bp.post("/api/lectures/upload")
def api_upload_lecture():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    if "file" not in request.files:
        return jsonify({"error": "No media file provided in 'file' field."}), 400
    uploaded = request.files["file"]
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "Uploaded filename is empty."}), 400

    safe_name = secure_filename(uploaded.filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_MEDIA_EXTENSIONS:
        return jsonify({
            "error": f"Unsupported file extension {ext!r}. Allowed: {sorted(ALLOWED_MEDIA_EXTENSIONS)}"
        }), 400

    title = (request.form.get("title") or Path(safe_name).stem).strip() or "Untitled Lecture"
    course_tag = (request.form.get("course_tag") or "General").strip() or "General"
    media_type = "video" if ext in ALLOWED_VIDEO_EXTENSIONS else "audio"
    has_video_track = 1 if ext in ALLOWED_VIDEO_EXTENSIONS else 0

    rt = _get_runtime_worker_config()
    requested_mode = (request.form.get("backend_mode") or rt["backend_mode"]).strip()
    if requested_mode not in VALID_BACKEND_MODES:
        return jsonify({"error": f"Unsupported backend_mode {requested_mode!r}."}), 400
    if requested_mode == "colab_remote" and (not rt["worker_url"] or not rt["worker_token"]):
        return jsonify({
            "error": "Colab T4 worker mode is active, but Worker URL or Bearer token is missing. Configure the Colab worker first."
        }), 400

    stored_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    stored_path = cfg.uploads_dir / stored_name
    uploaded.save(str(stored_path))
    file_size = stored_path.stat().st_size

    db = get_db()
    now = utc_now_iso()
    cur = db.execute(
        """
        INSERT INTO lectures (
            title, course_tag, intake_mode, source_filename, source_platform, source_adapter_id,
            retrieval_status, stored_media_path, media_type, has_video_track,
            file_size_bytes, is_sample_demo, backend_mode, notes_disclaimer, created_at, updated_at
        ) VALUES (?, ?, 'file_upload', ?, 'local_upload', 'local_file_upload', 'stored_local', ?, ?, ?, ?, 0, ?, ?, ?, ?)
        """,
        (
            title,
            course_tag,
            safe_name,
            str(stored_path),
            media_type,
            has_video_track,
            file_size,
            requested_mode,
            "Queued for 10-stage processing using current pipeline mode.",
            now,
            now,
        ),
    )
    lecture_id = cur.lastrowid

    job_id = str(uuid.uuid4())
    db.execute(
        """
        INSERT INTO processing_jobs (
            id, lecture_id, status, current_stage_num, progress_pct, stage_message, backend_mode, created_at
        ) VALUES (?, ?, 'queued', 1, 5, 'Upload saved under D:\\LexiTrace\\AppData; queued for 10-stage pipeline.', ?, ?)
        """,
        (job_id, lecture_id, requested_mode, now),
    )
    db.commit()

    runner = current_app.extensions["lexitrace_runner"]
    runner.start_job(
        job_id,
        lecture_id,
        worker_url=rt["worker_url"],
        worker_token=rt["worker_token"],
    )

    return jsonify({
        "lecture_id": lecture_id,
        "job_id": job_id,
        "title": title,
        "media_type": media_type,
        "file_size_bytes": file_size,
        "backend_mode": requested_mode,
        "status": "queued",
    }), 202


@bp.get("/api/lectures/<int:lecture_id>")
def api_get_lecture(lecture_id: int):
    db = get_db()
    lec = db.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    lec_dict = _serialize_lecture(lec)

    jobs = [
        _serialize_job(r)
        for r in db.execute(
            "SELECT * FROM processing_jobs WHERE lecture_id = ? ORDER BY created_at DESC",
            (lecture_id,),
        ).fetchall()
    ]
    segments = [
        _serialize_segment(r)
        for r in db.execute(
            "SELECT * FROM transcript_segments WHERE lecture_id = ? ORDER BY chunk_index, segment_index",
            (lecture_id,),
        ).fetchall()
    ]
    include_deleted = request.args.get("include_deleted", "0") == "1"
    if include_deleted:
        note_rows = db.execute(
            "SELECT * FROM lecture_notes WHERE lecture_id = ? ORDER BY chunk_index, id",
            (lecture_id,),
        ).fetchall()
    else:
        note_rows = db.execute(
            "SELECT * FROM lecture_notes WHERE lecture_id = ? AND note_status = 'active' ORDER BY chunk_index, id",
            (lecture_id,),
        ).fetchall()
    notes = [_serialize_note(r) for r in note_rows]
    return jsonify({
        "lecture": lec_dict,
        "latest_job": jobs[0] if jobs else None,
        "jobs": jobs,
        "segments": segments,
        "notes": notes,
    })


@bp.delete("/api/lectures/<int:lecture_id>")
def api_delete_lecture(lecture_id: int):
    db = get_db()
    lec = db.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    stored = Path(lec["stored_media_path"]) if lec["stored_media_path"] else None
    norm = Path(lec["normalized_audio_path"]) if lec["normalized_audio_path"] else None
    db.execute("DELETE FROM lectures WHERE id = ?", (lecture_id,))
    db.commit()
    for p in (stored, norm):
        if p and p.is_file():
            try:
                p.unlink()
            except OSError:
                pass
    return jsonify({"deleted_lecture_id": lecture_id})


@bp.get("/api/jobs/<job_id>")
def api_get_job(job_id: str):
    db = get_db()
    job = db.execute("SELECT * FROM processing_jobs WHERE id = ?", (job_id,)).fetchone()
    if job is None:
        return jsonify({"error": "Job not found."}), 404
    return jsonify({"job": _serialize_job(job)})


@bp.patch("/api/segments/<int:segment_id>")
def api_update_segment(segment_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    seg = db.execute("SELECT * FROM transcript_segments WHERE id = ?", (segment_id,)).fetchone()
    if seg is None:
        return jsonify({"error": "Transcript segment not found."}), 404

    edited_text = data.get("edited_text", seg["edited_text"])
    uncertainty_flag = data.get("asr_uncertainty_flag", seg["asr_uncertainty_flag"])
    if uncertainty_flag not in ASR_UNCERTAINTY_LABELS:
        return jsonify({"error": f"Invalid asr_uncertainty_flag: {uncertainty_flag!r}"}), 400
    uncertainty_detail = data.get("uncertainty_detail", seg["uncertainty_detail"])
    needs_audio_check = 1 if data.get("needs_audio_check", bool(seg["needs_audio_check"])) else 0
    now = utc_now_iso()

    db.execute(
        """
        UPDATE transcript_segments
        SET edited_text = ?, asr_uncertainty_flag = ?, uncertainty_detail = ?, needs_audio_check = ?, updated_at = ?
        WHERE id = ?
        """,
        (edited_text, uncertainty_flag, uncertainty_detail, needs_audio_check, now, segment_id),
    )
    db.commit()
    updated = db.execute("SELECT * FROM transcript_segments WHERE id = ?", (segment_id,)).fetchone()
    return jsonify({"segment": _serialize_segment(updated)})


@bp.patch("/api/notes/<int:note_id>")
def api_update_note(note_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    row = db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Note not found."}), 404

    lec = db.execute("SELECT has_video_track FROM lectures WHERE id = ?", (row["lecture_id"],)).fetchone()
    has_video = bool(lec["has_video_track"]) if lec else False

    english_note = row["english_note"]
    hindi_translation = row["hindi_translation"]
    urdu_translation = row["urdu_translation"]
    is_selected = row["is_selected"]
    user_edited_en = row["user_edited_en"]
    user_edited_hi = row["user_edited_hi"]
    user_edited_ur = row["user_edited_ur"]
    stale_hi = row["translation_stale_hi"]
    stale_ur = row["translation_stale_ur"]
    provenance = row["error_provenance"]
    verification_state = row["verification_state"]

    if "english_note" in data:
        new_en = str(data["english_note"]).strip()
        if not new_en:
            return jsonify({"error": "english_note cannot be empty."}), 400
        if new_en != english_note:
            _record_revision(db, note_id, "en_edit", english_note, new_en)
            english_note = new_en
            user_edited_en = 1
            stale_hi = 1
            stale_ur = 1

    if "hindi_translation" in data:
        new_hi = str(data["hindi_translation"]).strip()
        if new_hi != hindi_translation:
            _record_revision(db, note_id, "hi_edit", hindi_translation, new_hi)
            hindi_translation = new_hi
            user_edited_hi = 1
            stale_hi = 0

    if "urdu_translation" in data:
        new_ur = str(data["urdu_translation"]).strip()
        if new_ur != urdu_translation:
            _record_revision(db, note_id, "ur_edit", urdu_translation, new_ur)
            urdu_translation = new_ur
            user_edited_ur = 1
            stale_ur = 0

    if "is_selected" in data:
        is_selected = 1 if data["is_selected"] else 0

    if "verification_state" in data:
        req_vs = str(data["verification_state"])
        if req_vs not in VERIFICATION_STATES:
            return jsonify({"error": f"Invalid verification_state: {req_vs!r}"}), 400
        verification_state = req_vs

    seg = db.execute(
        "SELECT asr_uncertainty_flag FROM transcript_segments WHERE lecture_id = ? AND chunk_index = ? LIMIT 1",
        (row["lecture_id"], row["chunk_index"]),
    ).fetchone()
    upstream_flag = seg["asr_uncertainty_flag"] if seg else "Clean"
    risks, auto_prov, tr_metrics = assess_note_risks(
        row["source_asr_excerpt"],
        english_note,
        hindi_translation,
        urdu_translation,
        asr_uncertainty_flag=upstream_flag,
        has_video_track=has_video,
    )

    if "error_provenance" in data:
        req_prov = str(data["error_provenance"])
        if req_prov not in PROVENANCE_LABELS:
            return jsonify({"error": f"Invalid error_provenance: {req_prov!r}"}), 400
        if req_prov != provenance:
            _record_revision(db, note_id, "provenance_update", provenance, req_prov)
            provenance = req_prov
    elif provenance == "None_Flagged":
        provenance = auto_prov

    now = utc_now_iso()
    db.execute(
        """
        UPDATE lecture_notes
        SET english_note = ?, hindi_translation = ?, urdu_translation = ?,
            translation_metrics_json = ?, verification_state = ?,
            is_selected = ?, user_edited_en = ?, user_edited_hi = ?, user_edited_ur = ?,
            translation_stale_hi = ?, translation_stale_ur = ?,
            risk_flags_json = ?, error_provenance = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            english_note,
            hindi_translation,
            urdu_translation,
            json.dumps(tr_metrics, ensure_ascii=False),
            verification_state,
            is_selected,
            user_edited_en,
            user_edited_hi,
            user_edited_ur,
            stale_hi,
            stale_ur,
            json.dumps(risks, ensure_ascii=False),
            provenance,
            now,
            note_id,
        ),
    )
    db.commit()
    updated = db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
    return jsonify({"note": _serialize_note(updated)})


@bp.post("/api/notes/<int:note_id>/retranslate")
def api_retranslate_note(note_id: int):
    data = request.get_json(silent=True) or {}
    targets = data.get("targets") or ["hi", "ur"]
    if not isinstance(targets, list) or not all(t in ("hi", "ur") for t in targets):
        return jsonify({"error": "targets must be a subset of ['hi', 'ur']."}), 400

    cfg = current_app.config["LEXITRACE_CONFIG"]
    db = get_db()
    row = db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Note not found."}), 404

    rt = _get_runtime_worker_config()
    lec = db.execute("SELECT backend_mode, has_video_track FROM lectures WHERE id = ?", (row["lecture_id"],)).fetchone()
    note_mode = lec["backend_mode"] if lec else rt["backend_mode"]
    bundle = build_pipeline_bundle(
        note_mode,
        worker_url=rt["worker_url"],
        worker_token=rt["worker_token"],
    )

    hindi_translation = row["hindi_translation"]
    urdu_translation = row["urdu_translation"]
    user_edited_hi = row["user_edited_hi"]
    user_edited_ur = row["user_edited_ur"]
    stale_hi = row["translation_stale_hi"]
    stale_ur = row["translation_stale_ur"]
    hi_cap, hi_eos = False, True
    ur_cap, ur_eos = False, True

    try:
        if "hi" in targets:
            res_hi = bundle.translator.translate(row["english_note"], target_lang="hin_Deva")
            _record_revision(db, note_id, "hi_retranslate", hindi_translation, res_hi.translated_text)
            hindi_translation = res_hi.translated_text
            hi_cap, hi_eos = res_hi.hit_max_new_tokens, res_hi.natural_eos
            user_edited_hi = 0
            stale_hi = 0

        if "ur" in targets:
            res_ur = bundle.translator.translate(row["english_note"], target_lang="urd_Arab")
            _record_revision(db, note_id, "ur_retranslate", urdu_translation, res_ur.translated_text)
            urdu_translation = res_ur.translated_text
            ur_cap, ur_eos = res_ur.hit_max_new_tokens, res_ur.natural_eos
            user_edited_ur = 0
            stale_ur = 0
    except ColabWorkerAuthError as exc:
        return jsonify({"error": str(exc)}), 401
    except ColabWorkerDisconnectedError as exc:
        return jsonify({"error": f"Colab worker unreachable for NLLB retranslation (no stub fallback): {exc}"}), 503
    except ColabWorkerError as exc:
        return jsonify({"error": str(exc)}), 502

    seg = db.execute(
        "SELECT asr_uncertainty_flag FROM transcript_segments WHERE lecture_id = ? AND chunk_index = ? LIMIT 1",
        (row["lecture_id"], row["chunk_index"]),
    ).fetchone()
    risks, _, tr_metrics = assess_note_risks(
        row["source_asr_excerpt"],
        row["english_note"],
        hindi_translation,
        urdu_translation,
        asr_uncertainty_flag=seg["asr_uncertainty_flag"] if seg else "Clean",
        has_video_track=bool(lec["has_video_track"]) if lec else False,
        hi_hit_cap=hi_cap,
        hi_natural_eos=hi_eos,
        ur_hit_cap=ur_cap,
        ur_natural_eos=ur_eos,
    )

    now = utc_now_iso()
    db.execute(
        """
        UPDATE lecture_notes
        SET hindi_translation = ?, urdu_translation = ?,
            translation_metrics_json = ?,
            user_edited_hi = ?, user_edited_ur = ?,
            translation_stale_hi = ?, translation_stale_ur = ?,
            risk_flags_json = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            hindi_translation,
            urdu_translation,
            json.dumps(tr_metrics, ensure_ascii=False),
            user_edited_hi,
            user_edited_ur,
            stale_hi,
            stale_ur,
            json.dumps(risks, ensure_ascii=False),
            now,
            note_id,
        ),
    )
    db.commit()
    updated = db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
    return jsonify({
        "note": _serialize_note(updated),
        "is_real_inference": bundle.translator.is_real_inference,
    })


@bp.delete("/api/notes/<int:note_id>")
def api_delete_note(note_id: int):
    hard = request.args.get("hard", "0") == "1"
    db = get_db()
    row = db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Note not found."}), 404
    if hard:
        db.execute("DELETE FROM lecture_notes WHERE id = ?", (note_id,))
    else:
        db.execute(
            "UPDATE lecture_notes SET note_status = 'deleted', is_selected = 0, updated_at = ? WHERE id = ?",
            (utc_now_iso(), note_id),
        )
    db.commit()
    return jsonify({"deleted_note_id": note_id, "hard": hard})


@bp.post("/api/notes/<int:note_id>/restore")
def api_restore_note(note_id: int):
    db = get_db()
    row = db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Note not found."}), 404
    db.execute(
        "UPDATE lecture_notes SET note_status = 'active', is_selected = 1, updated_at = ? WHERE id = ?",
        (utc_now_iso(), note_id),
    )
    db.commit()
    updated = db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
    return jsonify({"note": _serialize_note(updated)})


@bp.post("/api/lectures/<int:lecture_id>/notes/selection")
def api_bulk_select_notes(lecture_id: int):
    data = request.get_json(silent=True) or {}
    select_all = bool(data.get("select_all", True))
    db = get_db()
    db.execute(
        "UPDATE lecture_notes SET is_selected = ?, updated_at = ? WHERE lecture_id = ? AND note_status = 'active'",
        (1 if select_all else 0, utc_now_iso(), lecture_id),
    )
    db.commit()
    return jsonify({"lecture_id": lecture_id, "selected": select_all})


@bp.get("/api/lectures/<int:lecture_id>/export")
def api_export_lecture(lecture_id: int):
    fmt = request.args.get("format", "md")
    selected_only = request.args.get("selected_only", "1") == "1"
    db = get_db()
    lec = db.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    segments = [
        _serialize_segment(r)
        for r in db.execute(
            "SELECT * FROM transcript_segments WHERE lecture_id = ? ORDER BY chunk_index, segment_index",
            (lecture_id,),
        ).fetchall()
    ]
    notes = [
        _serialize_note(r)
        for r in db.execute(
            "SELECT * FROM lecture_notes WHERE lecture_id = ? ORDER BY chunk_index, id",
            (lecture_id,),
        ).fetchall()
    ]
    try:
        content, mimetype, ext = export_lecture_bundle(
            _serialize_lecture(lec),
            segments,
            notes,
            fmt=fmt,
            selected_only=selected_only,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    safe_stem = secure_filename(lec["title"]) or f"lecture_{lecture_id}"
    filename = f"{safe_stem}_lexitrace.{ext}"
    return Response(
        content,
        mimetype=mimetype,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
