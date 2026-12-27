"""HTTP API and UI routes for the complete LexiTrace application."""

import base64
import binascii
import json
import mimetypes
import os
from pathlib import Path
import re
from urllib.parse import urlparse
import uuid
from flask import Blueprint, Response, current_app, g, jsonify, redirect, render_template, request, send_file, session
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from .config import (
    ALL_TRANSLATION_LANGUAGES,
    ALLOWED_MEDIA_EXTENSIONS,
    ALLOWED_VIDEO_EXTENSIONS,
    ASR_UNCERTAINTY_LABELS,
    CALLOUT_PRESETS,
    DEFAULT_PRIMARY_LANGUAGE,
    DIAGRAM_TYPES,
    NOTE_TEMPLATES,
    PIPELINE_STAGES,
    PROVENANCE_LABELS,
    SUPPORTED_LANGUAGES,
    VALID_BACKEND_MODES,
    VERIFICATION_STATES,
)
from .db import get_db, is_integrity_error, set_app_setting, utc_now_iso
from .services.diagrams import (
    align_diagram_objects,
    get_diagram_template,
    render_diagram_svg,
    sanitize_diagram_objects,
)
from .services.exporters import export_lecture_bundle
from .services.guards import extract_math_terms, extract_preserved_terms
from .services.hardware import detect_hardware_profile, format_execution_device_label, resolve_execution_plan
from .services.note_ops import (
    build_sample_note_translations_json,
    merge_note_rows,
    normalize_note_translations,
    recompute_note_risks_and_sync_cols,
    serialize_diagram,
    serialize_job,
    serialize_lecture,
    serialize_note,
    serialize_segment,
)
from .services.llm_providers import (
    DEFAULT_LLM_MODELS,
    PROVIDER_METADATA,
    VALID_LLM_PROVIDERS,
    LLMAuthError,
    LLMGenerationConfig,
    LLMOutageError,
    LLMProviderError,
    LLMQuotaError,
    LLMRateLimitError,
    resolve_provider_api_key,
    test_llm_connection,
)
from .services.credentials import (
    delete_user_ai_credential,
    encryption_key_configured,
    get_user_ai_provider_status,
    resolve_user_ai_credentials,
    save_user_ai_credential,
)
from .services.crypto import CredentialEncryptionError
from .services.pdf_exporter import get_pdf_renderer_status, render_document_html
from .services.pipeline import regenerate_notes_from_transcript, regenerate_single_note_from_transcript
from .services.remote_worker import (
    ColabRemoteClient,
    ColabWorkerAuthError,
    ColabWorkerDisconnectedError,
    ColabWorkerError,
    validate_worker_url,
)
from .services.sources import SourceAdapterRegistry
from .services.storage import build_media_storage, is_cloud_uri
from .services.stub_providers import (
    build_pipeline_bundle,
    fmt_timestamp,
    get_synthetic_sample_lecture_payload,
)
from .services.study_notes import (
    markdown_to_study_html,
    sanitize_study_html,
    study_html_to_text,
    synthesize_study_sections,
)
from .services.interfaces import ASRSegmentResult, SummaryChunkResult

bp = Blueprint("lexitrace", __name__)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_AUTH_EXEMPT_ENDPOINTS = frozenset({
    "lexitrace.index",
    "lexitrace.healthz",
    "lexitrace.api_system",
    "lexitrace.api_hardware",
    "lexitrace.api_auth_me",
    "lexitrace.api_auth_register",
    "lexitrace.api_auth_login",
    "lexitrace.api_auth_logout",
    "lexitrace.api_get_diagram_template",
    "static",
})


def _serialize_user(row) -> dict:
    return {
        "id": int(row["id"]),
        "email": str(row["email"]),
        "display_name": str(row["display_name"] or ""),
        "created_at": row["created_at"],
    }


def _current_user_id() -> int | None:
    user = getattr(g, "current_user", None)
    return int(user["id"]) if user is not None else None


def _is_auth_required() -> bool:
    cfg = current_app.config["LEXITRACE_CONFIG"]
    return bool(getattr(cfg, "require_auth", False))


@bp.before_app_request
def _load_authenticated_user():
    g.current_user = None
    raw_uid = session.get("user_id")
    if raw_uid is not None:
        try:
            uid = int(raw_uid)
            row = get_db().execute("SELECT id, email, display_name, created_at FROM users WHERE id = ?", (uid,)).fetchone()
            if row is not None:
                g.current_user = _serialize_user(row)
            else:
                session.pop("user_id", None)
        except Exception:
            session.pop("user_id", None)

    if (
        request.path.startswith("/api/")
        and request.endpoint not in _AUTH_EXEMPT_ENDPOINTS
        and _is_auth_required()
        and g.current_user is None
    ):
        return jsonify({"error": "Sign in required to access LexiTrace.", "auth_required": True}), 401
    return None


def _lecture_belongs_to_caller(lec_row) -> bool:
    if lec_row is None:
        return False
    owner_uid = lec_row.get("user_id") if isinstance(lec_row, dict) else (lec_row["user_id"] if "user_id" in lec_row.keys() else None)
    caller_uid = _current_user_id()
    if caller_uid is not None:
        return owner_uid is not None and int(owner_uid) == int(caller_uid)
    return owner_uid is None


def _get_owned_lecture(db, lecture_id: int):
    lec = db.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
    if lec is None or not _lecture_belongs_to_caller(lec):
        return None
    return lec


def _get_owned_note(db, note_id: int):
    row = db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
    if row is None or _get_owned_lecture(db, int(row["lecture_id"])) is None:
        return None
    return row


def _get_owned_diagram(db, diagram_id: int):
    row = db.execute("SELECT * FROM lecture_diagrams WHERE id = ?", (diagram_id,)).fetchone()
    if row is None or _get_owned_lecture(db, int(row["lecture_id"])) is None:
        return None
    return row


def _get_owned_segment(db, segment_id: int):
    row = db.execute("SELECT * FROM transcript_segments WHERE id = ?", (segment_id,)).fetchone()
    if row is None or _get_owned_lecture(db, int(row["lecture_id"])) is None:
        return None
    return row


def _get_owned_job(db, job_id: str):
    row = db.execute("SELECT * FROM processing_jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None or _get_owned_lecture(db, int(row["lecture_id"])) is None:
        return None
    return row


def _classify_llm_error(exc: Exception, *, provider: str = "gemini", model: str = "") -> tuple[dict, int]:
    if isinstance(exc, CredentialEncryptionError):
        return {
            "connected": False,
            "provider": provider,
            "model": model,
            "error_code": "encryption_unconfigured",
            "error": str(exc),
        }, 503
    if isinstance(exc, LLMQuotaError):
        return {
            "connected": False,
            "provider": provider,
            "model": model,
            "error_code": "quota_exceeded",
            "error": str(exc),
        }, 429
    if isinstance(exc, LLMRateLimitError):
        return {
            "connected": False,
            "provider": provider,
            "model": model,
            "error_code": "rate_limited",
            "error": str(exc),
        }, 429
    if isinstance(exc, LLMAuthError):
        msg = str(exc)
        is_missing = "missing" in msg.lower()
        return {
            "connected": False,
            "provider": provider,
            "model": model,
            "error_code": "missing_user_credentials" if is_missing else "invalid_api_key",
            "error": msg,
        }, 400 if is_missing else 401
    if isinstance(exc, LLMOutageError):
        return {
            "connected": False,
            "provider": provider,
            "model": model,
            "error_code": "provider_outage",
            "error": str(exc),
        }, 503
    if isinstance(exc, ValueError):
        msg = str(exc)
        return {
            "connected": False,
            "provider": provider,
            "model": model,
            "error_code": "missing_user_credentials" if "api key" in msg.lower() or "missing" in msg.lower() else "invalid_request",
            "error": msg,
        }, 400
    return {
        "connected": False,
        "provider": provider,
        "model": model,
        "error_code": "provider_error",
        "error": str(exc),
    }, 502


def _record_revision(db, note_id: int, stage: str, previous_value: str, new_value: str) -> None:
    if previous_value == new_value:
        return
    db.execute(
        "INSERT INTO note_revisions (note_id, stage, previous_value, new_value, created_at) VALUES (?, ?, ?, ?, ?)",
        (note_id, stage, previous_value, new_value, utc_now_iso()),
    )


def _get_runtime_worker_config() -> dict:
    cfg = current_app.config["LEXITRACE_CONFIG"]
    return current_app.extensions.setdefault(
        "colab_runtime",
        {
            "backend_mode": cfg.backend_mode,
            "worker_url": cfg.worker_url,
            "worker_token": cfg.worker_token,
        },
    )


def _get_runtime_llm_config() -> dict:
    cfg = current_app.config["LEXITRACE_CONFIG"]
    return current_app.extensions.setdefault(
        "llm_runtime",
        {
            "provider": cfg.llm_provider,
            "model": cfg.llm_model,
            "api_key": cfg.llm_api_key,
            "temperature": cfg.llm_temperature,
            "max_output_tokens": cfg.llm_max_output_tokens,
            "include_optional_supplements": cfg.llm_include_supplements,
        },
    )


def _build_runtime_llm_generation_config(owner_user_id: int | None = None) -> LLMGenerationConfig:
    cfg = current_app.config["LEXITRACE_CONFIG"]
    rt = _get_runtime_llm_config()
    prov = str(rt.get("provider") or "none").strip().lower()
    uid = owner_user_id if owner_user_id is not None else _current_user_id()

    if uid is not None:
        target_prov = "gemini" if prov in {"none", "gemini"} else prov
        user_key, user_model = resolve_user_ai_credentials(cfg, uid, provider=target_prov)
        eff_prov = target_prov if (prov == "none" and user_key) else prov
        eff_model = (
            user_model
            if (eff_prov == target_prov and user_model)
            else str(rt.get("model") or DEFAULT_LLM_MODELS.get(eff_prov, "")).strip()
        )
        return LLMGenerationConfig(
            provider=eff_prov,
            model=eff_model,
            api_key=user_key,
            temperature=float(rt.get("temperature", 0.15)),
            max_output_tokens=int(rt.get("max_output_tokens", 4096)),
            include_optional_supplements=bool(rt.get("include_optional_supplements", False)),
            allow_env_fallback=False,
        )

    allow_fb = bool(getattr(cfg, "allow_shared_llm_fallback", True))
    key = ""
    if allow_fb:
        key = str(rt.get("api_key") or "").strip() or (resolve_provider_api_key(prov) if prov != "none" else "")
    return LLMGenerationConfig(
        provider=prov,
        model=str(rt.get("model") or DEFAULT_LLM_MODELS.get(prov, "")).strip(),
        api_key=key,
        temperature=float(rt.get("temperature", 0.15)),
        max_output_tokens=int(rt.get("max_output_tokens", 4096)),
        include_optional_supplements=bool(rt.get("include_optional_supplements", False)),
        allow_env_fallback=allow_fb,
    )


def _get_media_storage():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    return current_app.extensions.setdefault("media_storage", build_media_storage(cfg))


def _build_active_pipeline_bundle(mode: str, *, owner_user_id: int | None = None):
    rt = _get_runtime_worker_config()
    llm_cfg = _build_runtime_llm_generation_config(owner_user_id=owner_user_id)
    return build_pipeline_bundle(
        mode,
        worker_url=rt["worker_url"],
        worker_token=rt["worker_token"],
        llm_provider=llm_cfg.provider,
        llm_model=llm_cfg.model,
        llm_api_key=llm_cfg.api_key,
        allow_llm_env_fallback=llm_cfg.allow_env_fallback,
    )


def _parse_target_note_count(raw_val) -> int | None:
    if raw_val is None or raw_val == "":
        return None
    if isinstance(raw_val, str) and raw_val.strip().lower() in {"auto", "optimal", "none", "null"}:
        return None
    val = int(raw_val)
    if val < 1 or val > 50:
        raise ValueError("target_note_count must be between 1 and 50.")
    return val


def _parse_intake_language_and_template(raw_selected, raw_primary, raw_template, *, legacy_default_tri: bool = True):
    primary_lang = str(raw_primary or "").strip().lower()
    if primary_lang and primary_lang not in SUPPORTED_LANGUAGES:
        raise ValueError(f"Unsupported primary_language: {primary_lang!r}")
    if raw_selected is not None and raw_selected != "":
        langs = _parse_selected_languages(raw_selected)
        if not primary_lang:
            primary_lang = langs[0] if langs else DEFAULT_PRIMARY_LANGUAGE
    elif primary_lang:
        langs = ["en"] if primary_lang == "en" else ["en", primary_lang]
    else:
        primary_lang = DEFAULT_PRIMARY_LANGUAGE
        langs = ["en", "hi", "ur"] if legacy_default_tri else ["en"]
    note_template = str(raw_template or "auto").strip() or "auto"
    if note_template not in NOTE_TEMPLATES:
        note_template = "auto"
    return langs, primary_lang, note_template


def _parse_selected_languages(raw_val) -> list[str]:
    if raw_val is None or raw_val == "":
        return ["en", "hi", "ur"]
    if isinstance(raw_val, str):
        stripped = raw_val.strip()
        if stripped.startswith("["):
            try:
                raw_val = json.loads(stripped)
            except json.JSONDecodeError:
                raw_val = [x.strip() for x in stripped.split(",")]
        else:
            raw_val = [x.strip() for x in stripped.split(",")]
    if not isinstance(raw_val, list):
        raise ValueError("selected_languages must be a list of supported language codes.")
    cleaned: list[str] = ["en"]
    for item in raw_val:
        code = str(item).strip().lower()
        if code not in SUPPORTED_LANGUAGES:
            raise ValueError(f"Unsupported language code: {code!r}")
        if code not in cleaned:
            cleaned.append(code)
    return cleaned


def _safe_load_lecture_assets(db, lecture_id: int, include_deleted: bool = False):
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return None, [], [], []
    segments = [
        serialize_segment(r)
        for r in db.execute(
            "SELECT * FROM transcript_segments WHERE lecture_id = ? ORDER BY chunk_index, segment_index, id",
            (lecture_id,),
        ).fetchall()
    ]
    sql_notes = (
        "SELECT * FROM lecture_notes WHERE lecture_id = ? ORDER BY sort_order, chunk_index, id"
        if include_deleted
        else "SELECT * FROM lecture_notes WHERE lecture_id = ? AND note_status = 'active' ORDER BY sort_order, chunk_index, id"
    )
    notes = [serialize_note(r) for r in db.execute(sql_notes, (lecture_id,)).fetchall()]
    diagrams = [
        serialize_diagram(r)
        for r in db.execute(
            "SELECT * FROM lecture_diagrams WHERE lecture_id = ? ORDER BY sort_order, id",
            (lecture_id,),
        ).fetchall()
    ]
    return lec, segments, notes, diagrams


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/healthz")
def healthz():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    storage = _get_media_storage()
    store_backend = getattr(storage, "backend_name", "gcs" if storage.is_cloud else "local")
    return jsonify({
        "status": "ok",
        "db_backend": cfg.db_backend,
        "storage_backend": store_backend,
        "is_render": cfg.is_render,
        "is_cloud_run": cfg.is_cloud_run,
    })


@bp.get("/api/auth/me")
def api_auth_me():
    return jsonify({
        "authenticated": g.current_user is not None,
        "auth_required": _is_auth_required(),
        "user": g.current_user,
    })


@bp.post("/api/auth/register")
def api_auth_register():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    display_name = str(data.get("display_name") or "").strip()
    if not _EMAIL_RE.match(email):
        return jsonify({"error": "Enter a valid email address."}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters long."}), 400

    db = get_db()
    if db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone() is not None:
        return jsonify({"error": "An account with that email already exists."}), 409

    now = utc_now_iso()
    pw_hash = generate_password_hash(password)
    name = display_name or email.split("@", 1)[0]
    try:
        cur = db.execute(
            """
            INSERT INTO users (email, display_name, password_hash, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (email, name, pw_hash, now, now),
        )
        db.commit()
    except Exception as exc:
        if is_integrity_error(exc):
            db.rollback()
            return jsonify({"error": "An account with that email already exists."}), 409
        raise
    user_row = db.execute("SELECT id, email, display_name, created_at FROM users WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    user = _serialize_user(user_row)
    session.clear()
    session["user_id"] = user["id"]
    g.current_user = user
    return jsonify({"authenticated": True, "auth_required": _is_auth_required(), "user": user}), 201


@bp.post("/api/auth/login")
def api_auth_login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    db = get_db()
    row = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if row is None or not check_password_hash(str(row["password_hash"] or ""), password):
        return jsonify({"error": "Invalid email or password."}), 401

    user = _serialize_user(row)
    session.clear()
    session["user_id"] = user["id"]
    g.current_user = user
    return jsonify({"authenticated": True, "auth_required": _is_auth_required(), "user": user})


@bp.post("/api/auth/logout")
def api_auth_logout():
    session.clear()
    g.current_user = None
    return jsonify({"authenticated": False, "auth_required": _is_auth_required(), "user": None})


@bp.get("/api/settings/ai-provider")
def api_get_ai_provider():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    uid = _current_user_id()
    prov = str(request.args.get("provider") or "gemini").strip().lower() or "gemini"
    if uid is not None:
        status = get_user_ai_provider_status(cfg, uid, provider=prov)
        status["key_source"] = "user" if status["configured"] else "none"
        return jsonify(status)
    if _is_auth_required():
        return jsonify({"error": "Sign in required.", "auth_required": True}), 401
    rt_llm = _get_runtime_llm_config()
    allow_fb = bool(getattr(cfg, "allow_shared_llm_fallback", True))
    has_shared = bool(allow_fb and (str(rt_llm.get("api_key") or "").strip() or resolve_provider_api_key(prov)))
    return jsonify({
        "provider": prov,
        "model": str(rt_llm.get("model") or DEFAULT_LLM_MODELS.get(prov, "gemini-2.5-flash")),
        "configured": has_shared,
        "key_source": "env_shared_dev" if has_shared else "none",
        "encryption_ready": encryption_key_configured(cfg),
        "updated_at": None,
    })


@bp.route("/api/settings/ai-provider", methods=["PUT", "POST"])
def api_save_ai_provider():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    uid = _current_user_id()
    if uid is None:
        return jsonify({"error": "Sign in required to save a personal AI provider credential.", "auth_required": True}), 401
    data = request.get_json(silent=True) or {}
    prov = str(data.get("provider") or "gemini").strip().lower()
    if prov != "gemini":
        return jsonify({"error": "BYOK credential storage currently supports Google Gemini ('gemini')."}), 400
    model = str(data.get("model") or DEFAULT_LLM_MODELS["gemini"]).strip() or DEFAULT_LLM_MODELS["gemini"]
    raw_key = data.get("api_key")
    if raw_key is not None:
        raw_key = str(raw_key).strip()
    try:
        status = save_user_ai_credential(cfg, uid, provider=prov, model=model, api_key=raw_key)
    except (ValueError, CredentialEncryptionError) as exc:
        body, code = _classify_llm_error(exc, provider=prov, model=model)
        return jsonify(body), code
    status["key_source"] = "user" if status["configured"] else "none"
    return jsonify(status)


@bp.delete("/api/settings/ai-provider")
def api_delete_ai_provider():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    uid = _current_user_id()
    if uid is None:
        return jsonify({"error": "Sign in required to remove credentials.", "auth_required": True}), 401
    prov = str(request.args.get("provider") or "gemini").strip().lower() or "gemini"
    removed = delete_user_ai_credential(cfg, uid, provider=prov)
    status = get_user_ai_provider_status(cfg, uid, provider=prov)
    status["removed"] = removed
    status["key_source"] = "none"
    return jsonify(status)


@bp.post("/api/settings/ai-provider/test")
def api_test_ai_provider():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    uid = _current_user_id()
    data = request.get_json(silent=True) or {}
    prov = str(data.get("provider") or "gemini").strip().lower() or "gemini"
    if prov not in VALID_LLM_PROVIDERS or prov == "none":
        return jsonify({"connected": False, "error_code": "invalid_request", "error": "Select a valid AI provider."}), 400

    inline_key = str(data.get("api_key") or "").strip()
    req_model = str(data.get("model") or "").strip()
    resolved_key = inline_key
    resolved_model = req_model or DEFAULT_LLM_MODELS.get(prov, "")

    try:
        if uid is not None:
            if not resolved_key:
                stored_key, stored_model = resolve_user_ai_credentials(cfg, uid, provider=prov)
                resolved_key = stored_key
                if not req_model and stored_model:
                    resolved_model = stored_model
        elif _is_auth_required():
            return jsonify({"connected": False, "error": "Sign in required.", "auth_required": True}), 401
        elif not resolved_key and getattr(cfg, "allow_shared_llm_fallback", True):
            rt_llm = _get_runtime_llm_config()
            resolved_key = str(rt_llm.get("api_key") or "").strip() or resolve_provider_api_key(prov)

        if not resolved_key:
            return jsonify({
                "connected": False,
                "provider": prov,
                "model": resolved_model,
                "error_code": "missing_user_credentials",
                "error": "No Gemini API key configured for your account. Add your personal Gemini API key in Settings -> AI Provider.",
            }), 400

        llm_cfg = LLMGenerationConfig(
            provider=prov,
            model=resolved_model,
            api_key=resolved_key,
            allow_env_fallback=False,
        )
        result = test_llm_connection(llm_cfg)
        result["key_source"] = "inline" if inline_key else ("user" if uid is not None else "env_shared_dev")
        return jsonify(result)
    except Exception as exc:
        body, code = _classify_llm_error(exc, provider=prov, model=resolved_model)
        return jsonify(body), code


def _build_execution_plan_summary(mode: str, *, llm_provider: str, llm_has_key: bool, hw: dict) -> dict:
    rt = _get_runtime_worker_config()
    try:
        plan = resolve_execution_plan(
            mode,
            worker_url=rt["worker_url"],
            worker_token=rt["worker_token"],
            llm_provider=llm_provider,
            llm_has_key=llm_has_key,
        )
    except Exception as exc:
        plan = {
            "requested_mode": mode,
            "resolved_backend": "unconfigured" if mode != "sample_stub" else "sample_stub",
            "is_real_inference": False,
            "reason": str(exc),
            "asr_device": "none",
            "asr_compute_type": "none",
            "llm_device": "none",
            "nllb_device": "none",
            "hardware": hw,
        }
    return {
        "requested_mode": plan.get("requested_mode", mode),
        "resolved_backend": plan.get("resolved_backend", mode),
        "device_label": format_execution_device_label(plan),
        "reason": plan.get("reason", ""),
        "asr_device": plan.get("asr_device", "none"),
        "llm_device": plan.get("llm_device", "none"),
        "nllb_device": plan.get("nllb_device", "none"),
    }


@bp.get("/api/system")
def api_system():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    storage = _get_media_storage()
    store_backend = getattr(storage, "backend_name", "gcs" if storage.is_cloud else "local")
    rt = _get_runtime_worker_config()
    mode = rt["backend_mode"]
    uid = _current_user_id()
    try:
        bundle = _build_active_pipeline_bundle(mode, owner_user_id=uid)
    except CredentialEncryptionError:
        bundle = build_pipeline_bundle(
            mode,
            worker_url=rt["worker_url"],
            worker_token=rt["worker_token"],
            allow_llm_env_fallback=False,
        )
    hw = detect_hardware_profile(worker_url=rt["worker_url"], worker_token=rt["worker_token"])
    rt_llm = _get_runtime_llm_config()
    llm_prov = str(rt_llm.get("provider") or "none")
    eff_model = str(rt_llm.get("model") or "")
    llm_has_key = False
    if uid is not None:
        target_prov = "gemini" if llm_prov in {"none", "gemini"} else llm_prov
        try:
            u_status = get_user_ai_provider_status(cfg, uid, provider=target_prov)
        except Exception:
            u_status = {"configured": False, "model": DEFAULT_LLM_MODELS.get(target_prov, "")}
        llm_has_key = bool(u_status.get("configured"))
        if llm_has_key and llm_prov == "none":
            llm_prov = target_prov
        if u_status.get("model"):
            eff_model = str(u_status["model"])
    elif not _is_auth_required() and getattr(cfg, "allow_shared_llm_fallback", True):
        llm_has_key = bool(str(rt_llm.get("api_key") or "").strip() or (resolve_provider_api_key(llm_prov) if llm_prov != "none" else ""))

    is_real_active = (
        mode in {"colab_remote", "remote_worker"}
        or (mode == "cloud_api" and llm_prov != "none" and llm_has_key)
        or (mode in {"local_cpu", "local_gpu"} and hw["local_ml_ready"])
        or (mode == "auto" and (hw["local_gpu_ready"] or hw["remote_worker_configured"] or hw["local_cpu_feasible"] or (llm_prov != "none" and llm_has_key)))
    )
    hide_infra_secrets = _is_auth_required()
    exec_plan = _build_execution_plan_summary(mode, llm_provider=llm_prov, llm_has_key=llm_has_key, hw=hw)
    return jsonify({
        "backend_mode": mode,
        "appdata_root": str(cfg.appdata_root),
        "auth": {
            "required": _is_auth_required(),
            "authenticated": g.current_user is not None,
            "user": g.current_user,
            "byok_encryption_ready": encryption_key_configured(cfg),
            "shared_fallback_enabled": bool(getattr(cfg, "allow_shared_llm_fallback", False)),
        },
        "cloud_run": {
            "is_cloud_run": cfg.is_cloud_run,
            "db_backend": cfg.db_backend,
            "storage_backend": store_backend,
            "gcs_bucket": cfg.gcs_bucket,
            "direct_upload_limit_bytes": 30 * 1024 * 1024 if cfg.is_cloud_run else cfg.max_upload_bytes,
        },
        "render": {
            "is_render": cfg.is_render,
            "db_backend": cfg.db_backend,
            "storage_backend": store_backend,
            "s3_bucket": cfg.s3_bucket,
            "pdf_backend": cfg.pdf_backend,
        },
        "storage": {
            "is_cloud": storage.is_cloud,
            "backend": store_backend,
        },
        "hardware_notice": bundle.hardware_notice,
        "execution_plan": exec_plan,
        "is_real_model_inference": is_real_active,
        "worker_configured": bool(rt["worker_url"] and rt["worker_token"]),
        "worker_url": "" if hide_infra_secrets else rt["worker_url"],
        "has_worker_token": False if hide_infra_secrets else bool(rt["worker_token"]),
        "valid_backend_modes": list(VALID_BACKEND_MODES),
        "llm_status": {
            "provider": llm_prov,
            "model": eff_model,
            "has_api_key": llm_has_key,
            "active_external_llm": bool(llm_prov != "none" and llm_has_key),
            "temperature": rt_llm.get("temperature", 0.15),
            "max_output_tokens": rt_llm.get("max_output_tokens", 4096),
            "include_optional_supplements": bool(rt_llm.get("include_optional_supplements", False)),
            "providers_info": list(PROVIDER_METADATA.values()),
        },
        "hardware_profile": hw,
        "pdf_renderer": get_pdf_renderer_status(),
        "supported_languages": list(SUPPORTED_LANGUAGES.values()),
        "default_primary_language": DEFAULT_PRIMARY_LANGUAGE,
        "note_templates": list(NOTE_TEMPLATES.values()),
        "all_translation_languages": list(ALL_TRANSLATION_LANGUAGES),
        "callout_presets": list(CALLOUT_PRESETS),
        "diagram_types": list(DIAGRAM_TYPES),
        "providers": {
            "asr": {"id": bundle.asr.provider_id, "is_real_inference": bundle.asr.is_real_inference},
            "summariser": {"id": bundle.summariser.provider_id, "is_real_inference": bundle.summariser.is_real_inference},
            "translation": {"id": bundle.translator.provider_id, "is_real_inference": bundle.translator.is_real_inference},
            "slide_extractor": {"id": bundle.slide_extractor.provider_id, "is_implemented": True},
        },
        "source_adapters": [
            {"id": "youtube_adapter_v1", "platform": "youtube", "notes": "Permitted public YouTube links via yt-dlp without bypassing DRM/login gates."},
            {"id": "google_drive_adapter_v1", "platform": "google_drive", "notes": "Shared Drive file links; rejects folders & private login gates."},
            {"id": "university_lecture_adapter_v1", "platform": "university_site", "notes": "Open CC media (MIT OCW / Archive.org); rejects authenticated LMS/DRM portals."},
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


@bp.get("/api/hardware")
def api_hardware():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    rt = _get_runtime_worker_config()
    hw = detect_hardware_profile(worker_url=rt["worker_url"], worker_token=rt["worker_token"])
    rt_llm = _get_runtime_llm_config()
    llm_prov = str(rt_llm.get("provider") or "none")
    uid = _current_user_id()
    llm_has_key = False
    if uid is not None:
        target_prov = "gemini" if llm_prov in {"none", "gemini"} else llm_prov
        try:
            u_status = get_user_ai_provider_status(cfg, uid, provider=target_prov)
        except Exception:
            u_status = {"configured": False}
        llm_has_key = bool(u_status.get("configured"))
        if llm_has_key and llm_prov == "none":
            llm_prov = target_prov
    elif not _is_auth_required() and getattr(cfg, "allow_shared_llm_fallback", True):
        llm_has_key = bool(str(rt_llm.get("api_key") or "").strip() or (resolve_provider_api_key(llm_prov) if llm_prov != "none" else ""))
    exec_plan = _build_execution_plan_summary(rt["backend_mode"], llm_provider=llm_prov, llm_has_key=llm_has_key, hw=hw)
    return jsonify({
        "backend_mode": rt["backend_mode"],
        "hardware": hw,
        "execution_plan": exec_plan,
        "pdf_renderer": get_pdf_renderer_status(),
    })


@bp.get("/api/worker/config")
def api_get_worker_config():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    rt = _get_runtime_worker_config()
    rt_llm = _get_runtime_llm_config()
    llm_prov = str(rt_llm.get("provider") or "none")
    eff_model = str(rt_llm.get("model") or "")
    uid = _current_user_id()
    llm_has_key = False
    if uid is not None:
        target_prov = "gemini" if llm_prov in {"none", "gemini"} else llm_prov
        try:
            u_status = get_user_ai_provider_status(cfg, uid, provider=target_prov)
        except Exception:
            u_status = {"configured": False, "model": DEFAULT_LLM_MODELS.get(target_prov, "")}
        llm_has_key = bool(u_status.get("configured"))
        if llm_has_key and llm_prov == "none":
            llm_prov = target_prov
        if u_status.get("model"):
            eff_model = str(u_status["model"])
    elif not _is_auth_required() and getattr(cfg, "allow_shared_llm_fallback", True):
        llm_has_key = bool(str(rt_llm.get("api_key") or "").strip() or (resolve_provider_api_key(llm_prov) if llm_prov != "none" else ""))
    hide_infra_secrets = _is_auth_required()
    return jsonify({
        "backend_mode": rt["backend_mode"],
        "worker_url": "" if hide_infra_secrets else rt["worker_url"],
        "has_worker_token": False if hide_infra_secrets else bool(rt["worker_token"]),
        "worker_configured": bool(rt["worker_url"] and rt["worker_token"]),
        "valid_backend_modes": list(VALID_BACKEND_MODES),
        "llm_provider": llm_prov,
        "llm_model": eff_model,
        "has_llm_api_key": llm_has_key,
        "llm_temperature": rt_llm.get("temperature", 0.15),
        "llm_max_output_tokens": rt_llm.get("max_output_tokens", 4096),
        "llm_include_optional_supplements": bool(rt_llm.get("include_optional_supplements", False)),
        "valid_llm_providers": list(VALID_LLM_PROVIDERS),
        "llm_providers_info": list(PROVIDER_METADATA.values()),
    })


@bp.post("/api/worker/config")
def api_set_worker_config():
    if _is_auth_required():
        return jsonify({
            "error": "Infrastructure processing mode and remote worker settings are managed by the site administrator. Configure your personal Gemini key in Settings -> AI Provider."
        }), 403
    cfg = current_app.config["LEXITRACE_CONFIG"]
    rt = _get_runtime_worker_config()
    rt_llm = _get_runtime_llm_config()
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

    if mode in {"colab_remote", "remote_worker"} and (not raw_url or not token):
        return jsonify({
            "error": f"{mode} mode requires both a valid Worker URL and a non-empty Bearer token."
        }), 400

    llm_prov = str(data.get("llm_provider", rt_llm.get("provider", "none"))).strip().lower()
    if llm_prov not in VALID_LLM_PROVIDERS:
        return jsonify({"error": f"Unsupported llm_provider {llm_prov!r}."}), 400
    llm_model = str(data.get("llm_model", rt_llm.get("model") or DEFAULT_LLM_MODELS.get(llm_prov, ""))).strip()
    if llm_prov != "none" and not llm_model:
        llm_model = DEFAULT_LLM_MODELS.get(llm_prov, "")

    uid = _current_user_id()
    llm_temp = max(0.0, min(1.0, float(data.get("llm_temperature", rt_llm.get("temperature", 0.15)))))
    llm_max_tok = max(256, min(16384, int(data.get("llm_max_output_tokens", rt_llm.get("max_output_tokens", 4096)))))
    llm_sup = bool(data.get("llm_include_optional_supplements", rt_llm.get("include_optional_supplements", False)))

    llm_has_key = False
    if uid is not None:
        if data.get("clear_llm_api_key"):
            delete_user_ai_credential(cfg, uid, provider="gemini" if llm_prov == "none" else llm_prov)
        elif "llm_api_key" in data and str(data["llm_api_key"]).strip():
            target_p = "gemini" if llm_prov == "none" else llm_prov
            if target_p != "gemini":
                return jsonify({"error": "Only Gemini BYOK encrypted credential storage is supported."}), 400
            try:
                save_user_ai_credential(cfg, uid, provider=target_p, model=llm_model, api_key=str(data["llm_api_key"]).strip())
            except (ValueError, CredentialEncryptionError) as exc:
                body, code = _classify_llm_error(exc, provider=target_p, model=llm_model)
                return jsonify(body), code
        u_status = get_user_ai_provider_status(cfg, uid, provider="gemini" if llm_prov in {"none", "gemini"} else llm_prov)
        llm_has_key = bool(u_status.get("configured"))
    else:
        if _is_auth_required():
            return jsonify({"error": "Sign in required.", "auth_required": True}), 401
        if data.get("clear_llm_api_key"):
            llm_key = ""
        elif "llm_api_key" in data and str(data["llm_api_key"]).strip():
            llm_key = str(data["llm_api_key"]).strip()
        else:
            llm_key = str(rt_llm.get("api_key") or "")
        rt_llm["api_key"] = llm_key
        llm_has_key = bool(llm_key or (getattr(cfg, "allow_shared_llm_fallback", True) and llm_prov != "none" and resolve_provider_api_key(llm_prov)))

    rt["backend_mode"] = mode
    rt["worker_url"] = raw_url
    rt["worker_token"] = token
    set_app_setting(cfg.db_path, "backend_mode", mode)
    set_app_setting(cfg.db_path, "worker_url", raw_url)

    rt_llm["provider"] = llm_prov
    rt_llm["model"] = llm_model
    rt_llm["temperature"] = llm_temp
    rt_llm["max_output_tokens"] = llm_max_tok
    rt_llm["include_optional_supplements"] = llm_sup
    set_app_setting(cfg.db_path, "llm_provider", llm_prov)
    set_app_setting(cfg.db_path, "llm_model", llm_model)
    set_app_setting(cfg.db_path, "llm_temperature", str(llm_temp))
    set_app_setting(cfg.db_path, "llm_output_limit", str(llm_max_tok))
    set_app_setting(cfg.db_path, "llm_include_supplements", "1" if llm_sup else "0")

    return jsonify({
        "backend_mode": rt["backend_mode"],
        "worker_url": rt["worker_url"],
        "has_worker_token": bool(rt["worker_token"]),
        "worker_configured": bool(rt["worker_url"] and rt["worker_token"]),
        "llm_provider": llm_prov,
        "llm_model": llm_model,
        "has_llm_api_key": llm_has_key,
        "llm_temperature": llm_temp,
        "llm_max_output_tokens": llm_max_tok,
        "llm_include_optional_supplements": llm_sup,
    })


@bp.route("/api/worker/health", methods=["GET", "POST"])
def api_check_worker_health():
    rt = _get_runtime_worker_config()
    data = request.get_json(silent=True) or {} if request.method == "POST" else {}
    url = str(data.get("worker_url") or rt["worker_url"] or "").strip()
    token = str(data.get("worker_token") or rt["worker_token"] or "").strip()
    if not url or not token:
        return jsonify({"connected": False, "error": "Remote Worker URL and Bearer token are not configured yet."}), 400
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


@bp.post("/api/llm/health")
def api_check_llm_health():
    app_cfg = current_app.config["LEXITRACE_CONFIG"]
    rt_llm = _get_runtime_llm_config()
    data = request.get_json(silent=True) or {}
    prov = str(data.get("llm_provider", rt_llm.get("provider", "none"))).strip().lower()
    if prov not in VALID_LLM_PROVIDERS:
        return jsonify({"connected": False, "error": f"Unsupported llm_provider {prov!r}."}), 400
    if prov == "none":
        return jsonify({"connected": False, "error": "Select an external LLM provider (Gemini, Claude, or OpenAI) first."}), 400

    model = str(data.get("llm_model") or rt_llm.get("model") or DEFAULT_LLM_MODELS.get(prov, "")).strip()
    raw_key = str(data.get("llm_api_key") or "").strip()
    uid = _current_user_id()
    try:
        if not raw_key:
            if uid is not None:
                raw_key, user_model = resolve_user_ai_credentials(app_cfg, uid, provider=prov)
                if not data.get("llm_model") and user_model:
                    model = user_model
            elif not _is_auth_required() and getattr(app_cfg, "allow_shared_llm_fallback", True):
                if prov == str(rt_llm.get("provider") or "").strip().lower() and str(rt_llm.get("api_key") or "").strip():
                    raw_key = str(rt_llm["api_key"]).strip()
                else:
                    raw_key = resolve_provider_api_key(prov)

        if not raw_key:
            return jsonify({
                "connected": False,
                "provider": prov,
                "model": model,
                "error_code": "missing_user_credentials",
                "error": f"No {prov} API key configured for your account. Add your personal key in Settings -> AI Provider.",
            }), 400

        cfg = LLMGenerationConfig(
            provider=prov,
            model=model,
            api_key=raw_key,
            allow_env_fallback=False,
        )
        result = test_llm_connection(cfg)
        return jsonify(result)
    except Exception as exc:
        body, code = _classify_llm_error(exc, provider=prov, model=model)
        return jsonify(body), code


@bp.get("/api/lectures")
def api_list_lectures():
    db = get_db()
    uid = _current_user_id()
    if uid is not None:
        rows = db.execute(
            """
            SELECT l.*,
                   (SELECT COUNT(*) FROM lecture_notes n WHERE n.lecture_id = l.id AND n.note_status = 'active') AS active_note_count,
                   (SELECT COUNT(*) FROM lecture_notes n WHERE n.lecture_id = l.id AND n.note_status = 'active' AND n.is_selected = 1) AS selected_note_count,
                   (SELECT COUNT(*) FROM lecture_diagrams d WHERE d.lecture_id = l.id) AS diagram_count
            FROM lectures l
            WHERE l.user_id = ?
            ORDER BY l.id DESC
            """,
            (uid,),
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT l.*,
                   (SELECT COUNT(*) FROM lecture_notes n WHERE n.lecture_id = l.id AND n.note_status = 'active') AS active_note_count,
                   (SELECT COUNT(*) FROM lecture_notes n WHERE n.lecture_id = l.id AND n.note_status = 'active' AND n.is_selected = 1) AS selected_note_count,
                   (SELECT COUNT(*) FROM lecture_diagrams d WHERE d.lecture_id = l.id) AS diagram_count
            FROM lectures l
            WHERE l.user_id IS NULL
            ORDER BY l.id DESC
            """
        ).fetchall()
    items = []
    for r in rows:
        d = serialize_lecture(r)
        job = db.execute(
            "SELECT * FROM processing_jobs WHERE lecture_id = ? ORDER BY created_at DESC LIMIT 1",
            (d["id"],),
        ).fetchone()
        d["latest_job"] = serialize_job(job) if job else None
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

    try:
        selected_langs, primary_lang, note_template = _parse_intake_language_and_template(
            data.get("selected_languages"),
            data.get("primary_language"),
            data.get("note_template"),
            legacy_default_tri=True,
        )
        explicit_count = _parse_target_note_count(data.get("target_note_count"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    proc_opts = data.get("processing_options") if isinstance(data.get("processing_options"), dict) else {"suggest_diagrams": True}
    if explicit_count is not None:
        proc_opts["explicit_target_note_count"] = explicit_count
    stored_count = explicit_count if explicit_count is not None else 0

    parsed_norm = urlparse(desc.normalized_url)
    inferred_name = Path(parsed_norm.path).name or f"{desc.platform}_{desc.external_id or 'lecture'}"
    title = (str(data.get("title") or "").strip()) or inferred_name
    course_tag = (str(data.get("course_tag") or "").strip()) or "General"

    rt = _get_runtime_worker_config()
    requested_mode = str(data.get("backend_mode") or rt["backend_mode"]).strip()
    if requested_mode not in VALID_BACKEND_MODES:
        return jsonify({"error": f"Unsupported backend_mode {requested_mode!r}."}), 400
    if requested_mode in {"colab_remote", "remote_worker"} and (not rt["worker_url"] or not rt["worker_token"]):
        return jsonify({
            "error": "Remote worker mode is active, but Worker URL or Bearer token is missing. Configure the remote worker first."
        }), 400

    db = get_db()
    now = utc_now_iso()
    uid = _current_user_id()
    llm_cfg = _build_runtime_llm_generation_config(owner_user_id=uid)
    if requested_mode == "cloud_api" and not llm_cfg.api_key:
        return jsonify({
            "error_code": "missing_user_credentials",
            "error": "No Gemini API key configured for your account. Add your personal key in Settings -> AI Provider first.",
        }), 400
    cur = db.execute(
        """
        INSERT INTO lectures (
            user_id, title, document_title, course_tag, intake_mode, source_filename, source_url, normalized_url,
            source_platform, source_adapter_id, retrieval_status, retrieval_error,
            stored_media_path, media_type, has_video_track, file_size_bytes,
            is_sample_demo, backend_mode, selected_languages_json, primary_language, note_template,
            target_note_count, processing_options_json, notes_disclaimer, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'url_submission', ?, ?, ?, ?, ?, 'queued_for_retrieval', '', '', ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            uid,
            title,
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
            json.dumps(selected_langs),
            primary_lang,
            note_template,
            stored_count,
            json.dumps(proc_opts),
            "Queued for transcription and structured study-note generation.",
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
        llm_config=llm_cfg,
    )

    return jsonify({
        "lecture_id": lecture_id,
        "job_id": job_id,
        "title": title,
        "platform": desc.platform,
        "adapter_id": desc.adapter_id,
        "normalized_url": desc.normalized_url,
        "backend_mode": requested_mode,
        "selected_languages": selected_langs,
        "status": "media_retrieval",
    }), 202


@bp.post("/api/lectures/sample")
def api_create_sample_lecture():
    cfg = current_app.config["LEXITRACE_CONFIG"]
    req_data = request.get_json(silent=True) or {}
    payload = get_synthetic_sample_lecture_payload()
    db = get_db()
    now = utc_now_iso()
    if "selected_languages" in req_data or "primary_language" in req_data:
        try:
            all_langs, primary_lang, note_template = _parse_intake_language_and_template(
                req_data.get("selected_languages"),
                req_data.get("primary_language"),
                req_data.get("note_template"),
                legacy_default_tri=False,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    else:
        all_langs = ["en", "hi", "ur", "kn", "ta", "ml"]
        primary_lang = "en"
        note_template = str(req_data.get("note_template") or "algorithm_notes")

    try:
        req_count = _parse_target_note_count(req_data.get("target_note_count"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    uid = _current_user_id()
    cur = db.execute(
        """
        INSERT INTO lectures (
            user_id, title, document_title, course_tag, intake_mode, source_filename, source_platform, source_adapter_id,
            retrieval_status, stored_media_path, media_type, has_video_track,
            file_size_bytes, duration_sec, is_sample_demo, backend_mode, selected_languages_json,
            primary_language, note_template, target_note_count, notes_disclaimer, stage_telemetry_json, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'sample_synthetic', ?, 'synthetic_demo', 'synthetic_sample_seed', 'sample_ready', '', ?, ?, 0, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            uid,
            payload["title"],
            payload["title"],
            payload["course_tag"],
            payload["source_filename"],
            payload["media_type"],
            payload["has_video_track"],
            payload["duration_sec"],
            cfg.backend_mode,
            json.dumps(all_langs),
            primary_lang,
            note_template,
            req_count or 3,
            payload["notes_disclaimer"],
            json.dumps({"pipeline_stages_completed": 10, "is_real_inference": False, "is_sample_demo": True, "selected_languages": all_langs, "primary_language": primary_lang}),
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
        ) VALUES (?, ?, 'completed', 10, 100, 'Synthetic 6-language sample workspace loaded cleanly.', ?, ?, ?, ?)
        """,
        (job_id, lecture_id, cfg.backend_mode, now, now, now),
    )

    seg_flag_map = {}
    for seg in payload["segments"]:
        seg_flag_map[seg["chunk_index"]] = seg["asr_uncertainty_flag"]
        db.execute(
            """
            INSERT INTO transcript_segments (
                lecture_id, chunk_index, segment_index, start_sec, end_sec,
                orig_start_sec, orig_end_sec, timestamp_label,
                asr_text, edited_text, user_edited, asr_uncertainty_flag, uncertainty_detail, needs_audio_check, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                lecture_id,
                seg["chunk_index"],
                seg["segment_index"],
                seg["start_sec"],
                seg["end_sec"],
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

    note_rows_to_insert = payload["notes"]
    if req_count is not None and req_count != len(note_rows_to_insert):
        asr_segs = [
            ASRSegmentResult(
                chunk_index=int(sg["chunk_index"]),
                segment_index=int(sg["segment_index"]),
                start_sec=float(sg["start_sec"]),
                end_sec=float(sg["end_sec"]),
                text=str(sg["asr_text"]),
                asr_uncertainty_flag=str(sg["asr_uncertainty_flag"]),
            )
            for sg in payload["segments"]
        ]
        chunk_sums = [
            SummaryChunkResult(
                chunk_index=int(nt["chunk_index"]),
                source_segment_ids=[int(x) for x in str(nt["source_segment_ids"]).split(",") if x.strip()],
                start_sec=float(nt["start_sec"]),
                end_sec=float(nt["end_sec"]),
                source_asr_excerpt=str(nt["source_asr_excerpt"]),
                english_note=str(nt["english_note"]),
                model_info="SYNTHETIC_SAMPLE_TEST_DATA",
            )
            for nt in payload["notes"]
        ]
        synth_secs, _ = synthesize_study_sections(
            asr_segs,
            chunk_sums,
            template_key=note_template,
            target_note_count=req_count,
            is_real_inference=False,
        )
        bundle_s = build_pipeline_bundle(cfg.backend_mode)
        note_rows_to_insert = []
        for s_item in synth_secs:
            tr_map_s = {}
            for lk in all_langs:
                if lk != "en":
                    tr_res_s = bundle_s.translator.translate(s_item["english_note"], target_lang=SUPPORTED_LANGUAGES[lk]["nllb_code"])
                    col_k = {"hi": "hindi_translation", "ur": "urdu_translation", "kn": "kannada_translation", "ta": "tamil_translation", "ml": "malayalam_translation"}.get(lk)
                    if col_k:
                        tr_map_s[col_k] = tr_res_s.translated_text
            note_rows_to_insert.append({
                "chunk_index": s_item["chunk_index"],
                "note_title": s_item["note_title"],
                "section_type": s_item["section_type"],
                "content_html": s_item["content_html"],
                "source_segment_ids": ",".join(str(x) for x in s_item["source_segment_ids"]),
                "start_sec": s_item["start_sec"],
                "end_sec": s_item["end_sec"],
                "source_asr_excerpt": s_item["source_asr_excerpt"],
                "english_note": s_item["english_note"],
                **tr_map_s,
                "error_provenance": "None_Flagged",
            })

    for idx, note in enumerate(note_rows_to_insert):
        tr_json = {
            k: v for k, v in build_sample_note_translations_json(note, now).items()
            if k in all_langs
        }
        risks, auto_prov, tr_metrics = recompute_note_risks_and_sync_cols(
            note["source_asr_excerpt"],
            note["english_note"],
            tr_json,
            asr_uncertainty_flag=seg_flag_map.get(note["chunk_index"], "Clean"),
            has_video_track=True,
        )
        prov = note.get("error_provenance") or auto_prov
        math_terms = extract_math_terms(note["source_asr_excerpt"])
        pres_terms = extract_preserved_terms(f"{note['source_asr_excerpt']}\n{note['english_note']}")
        content_html = note.get("content_html") or sanitize_study_html(markdown_to_study_html(note["english_note"]))
        db.execute(
            """
            INSERT INTO lecture_notes (
                lecture_id, chunk_index, sort_order, note_title, section_type, content_html, is_ai_suggested,
                source_segment_ids, start_sec, end_sec, timestamp_range,
                source_asr_excerpt, english_note, hindi_translation, urdu_translation,
                translations_json, terminology_terms_json, preserved_terms_json,
                translation_metrics_json, verification_state,
                is_selected, note_status, risk_flags_json, error_provenance, pipeline_model_info, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unreviewed_heuristic', 1, 'active', ?, ?, ?, ?)
            """,
            (
                lecture_id,
                note["chunk_index"],
                idx,
                note.get("note_title") or f"Section {idx + 1}: Binary Search",
                note.get("section_type") or "topic",
                content_html,
                note["source_segment_ids"],
                note["start_sec"],
                note["end_sec"],
                f"{fmt_timestamp(note['start_sec'])}-{fmt_timestamp(note['end_sec'])}",
                note["source_asr_excerpt"],
                note["english_note"],
                (tr_json.get("hi") or {}).get("text", ""),
                (tr_json.get("ur") or {}).get("text", ""),
                json.dumps(tr_json, ensure_ascii=False),
                json.dumps(math_terms, ensure_ascii=False),
                json.dumps(pres_terms, ensure_ascii=False),
                json.dumps(tr_metrics, ensure_ascii=False),
                json.dumps(risks, ensure_ascii=False),
                prov,
                "SYNTHETIC_SAMPLE_TEST_DATA (No real model execution)",
                now,
            ),
        )

    starter = get_diagram_template("flowchart")
    starter_objs = sanitize_diagram_objects(starter["objects"])
    starter_svg = render_diagram_svg({"width": 920, "height": 420, "objects": starter_objs})
    db.execute(
        """
        INSERT INTO lecture_diagrams (
            lecture_id, attached_note_id, title, diagram_type, placement_mode,
            sort_order, is_selected, width, height, objects_json, svg_snapshot, created_at, updated_at
        ) VALUES (?, NULL, ?, ?, 'standalone', 0, 1, 920, 420, ?, ?, ?, ?)
        """,
        (
            lecture_id,
            "Binary Search Flow & Complexity Bounds",
            "flowchart",
            json.dumps(starter_objs, ensure_ascii=False),
            starter_svg,
            now,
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

    try:
        selected_langs, primary_lang, note_template = _parse_intake_language_and_template(
            request.form.get("selected_languages"),
            request.form.get("primary_language"),
            request.form.get("note_template"),
            legacy_default_tri=True,
        )
        explicit_count = _parse_target_note_count(request.form.get("target_note_count"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    raw_opts = request.form.get("processing_options", "")
    try:
        proc_opts = json.loads(raw_opts) if raw_opts else {"suggest_diagrams": True}
    except json.JSONDecodeError:
        proc_opts = {"suggest_diagrams": True}
    if explicit_count is not None:
        proc_opts["explicit_target_note_count"] = explicit_count
    stored_count = explicit_count if explicit_count is not None else 0

    title = (request.form.get("title") or Path(safe_name).stem).strip() or "Untitled Lecture"
    course_tag = (request.form.get("course_tag") or "General").strip() or "General"
    media_type = "video" if ext in ALLOWED_VIDEO_EXTENSIONS else "audio"
    has_video_track = 1 if ext in ALLOWED_VIDEO_EXTENSIONS else 0

    rt = _get_runtime_worker_config()
    requested_mode = (request.form.get("backend_mode") or rt["backend_mode"]).strip()
    if requested_mode not in VALID_BACKEND_MODES:
        return jsonify({"error": f"Unsupported backend_mode {requested_mode!r}."}), 400
    if requested_mode in {"colab_remote", "remote_worker"} and (not rt["worker_url"] or not rt["worker_token"]):
        return jsonify({
            "error": "Remote worker mode is active, but Worker URL or Bearer token is missing. Configure the remote worker first."
        }), 400

    uid = _current_user_id()
    try:
        llm_cfg = _build_runtime_llm_generation_config(owner_user_id=uid)
    except CredentialEncryptionError as exc:
        body, code = _classify_llm_error(exc, provider="gemini")
        return jsonify(body), code
    if requested_mode == "cloud_api" and not llm_cfg.api_key:
        return jsonify({
            "error_code": "missing_user_credentials",
            "error": "No Gemini API key configured for your account. Add your personal key in Settings -> AI Provider first.",
        }), 400

    storage = _get_media_storage()
    stored_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    if storage.is_cloud:
        raw_upload = uploaded.read()
        file_size = len(raw_upload)
        mime_type = uploaded.mimetype or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
        stored_ref = storage.save_bytes(f"uploads/{stored_name}", raw_upload, content_type=mime_type)
    else:
        stored_path = cfg.uploads_dir / stored_name
        uploaded.save(str(stored_path))
        file_size = stored_path.stat().st_size
        stored_ref = str(stored_path)

    db = get_db()
    now = utc_now_iso()
    cur = db.execute(
        """
        INSERT INTO lectures (
            user_id, title, document_title, course_tag, intake_mode, source_filename, source_platform, source_adapter_id,
            retrieval_status, stored_media_path, media_type, has_video_track,
            file_size_bytes, is_sample_demo, backend_mode, selected_languages_json,
            primary_language, note_template, target_note_count, processing_options_json, notes_disclaimer, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'file_upload', ?, 'local_upload', 'local_file_upload', 'stored_local', ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            uid,
            title,
            title,
            course_tag,
            safe_name,
            stored_ref,
            media_type,
            has_video_track,
            file_size,
            requested_mode,
            json.dumps(selected_langs),
            primary_lang,
            note_template,
            stored_count,
            json.dumps(proc_opts),
            "Queued for transcription and structured study-note generation.",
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
        ) VALUES (?, ?, 'queued', 1, 5, 'Upload saved under AppData; queued for 10-stage pipeline.', ?, ?)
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
        llm_config=llm_cfg,
    )

    return jsonify({
        "lecture_id": lecture_id,
        "job_id": job_id,
        "title": title,
        "media_type": media_type,
        "file_size_bytes": file_size,
        "backend_mode": requested_mode,
        "selected_languages": selected_langs,
        "status": "queued",
    }), 202


@bp.post("/api/lectures/upload-url")
def api_request_signed_upload_url():
    """Issue a signed PUT URL (GCS or S3/B2) so large uploads bypass app server memory/body limits."""
    data = request.get_json(silent=True) or {}
    raw_name = str(data.get("filename") or "").strip()
    if not raw_name:
        return jsonify({"error": "filename is required."}), 400
    safe_name = secure_filename(raw_name)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_MEDIA_EXTENSIONS:
        return jsonify({"error": f"Unsupported file extension {ext!r}. Allowed: {sorted(ALLOWED_MEDIA_EXTENSIONS)}"}), 400
    rt = _get_runtime_worker_config()
    requested_mode = str(data.get("backend_mode") or rt["backend_mode"]).strip()
    if requested_mode == "cloud_api":
        uid = _current_user_id()
        try:
            llm_cfg = _build_runtime_llm_generation_config(owner_user_id=uid)
        except CredentialEncryptionError as exc:
            body, code = _classify_llm_error(exc, provider="gemini")
            return jsonify(body), code
        if not llm_cfg.api_key:
            return jsonify({
                "error_code": "missing_user_credentials",
                "error": "No Gemini API key configured for your account. Add your personal key in Settings -> AI Provider first.",
            }), 400
    storage = _get_media_storage()
    if not storage.is_cloud:
        return jsonify({"upload_mode": "direct_multipart"})
    store_kind = getattr(storage, "backend_name", "gcs")
    content_type = str(data.get("content_type") or "").strip() or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    object_key = f"uploads/{uuid.uuid4().hex[:12]}_{safe_name}"
    signed_url = storage.create_signed_upload_url(object_key, content_type=content_type)
    if not signed_url:
        return jsonify({"upload_mode": "direct_multipart"})
    uri = storage.to_uri(object_key)
    payload = {
        "upload_mode": "s3_signed_put" if store_kind == "s3" else "gcs_signed_put",
        "signed_url": signed_url,
        "object_key": object_key,
        "safe_filename": safe_name,
        "content_type": content_type,
        "media_uri": uri,
    }
    if store_kind == "s3":
        payload["s3_uri"] = uri
    else:
        payload["gs_uri"] = uri
    return jsonify(payload)


@bp.post("/api/lectures/upload-complete")
def api_complete_signed_upload():
    """Create the lecture & queued job after a browser finished uploading directly to GCS."""
    data = request.get_json(silent=True) or {}
    object_key = str(data.get("object_key") or "").strip()
    raw_name = str(data.get("filename") or Path(object_key).name).strip()
    safe_name = secure_filename(raw_name)
    ext = Path(safe_name).suffix.lower()
    if not object_key or ext not in ALLOWED_MEDIA_EXTENSIONS:
        return jsonify({"error": "Invalid uploaded object_key or file extension."}), 400
    storage = _get_media_storage()
    if not storage.is_cloud or not storage.exists(object_key):
        return jsonify({"error": "Uploaded object not found in Cloud Storage."}), 404
    try:
        selected_langs, primary_lang, note_template = _parse_intake_language_and_template(
            data.get("selected_languages"),
            data.get("primary_language"),
            data.get("note_template"),
            legacy_default_tri=True,
        )
        explicit_count = _parse_target_note_count(data.get("target_note_count"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    proc_opts = data.get("processing_options") if isinstance(data.get("processing_options"), dict) else {"suggest_diagrams": True}
    if explicit_count is not None:
        proc_opts["explicit_target_note_count"] = explicit_count
    stored_count = explicit_count if explicit_count is not None else 0
    title = (str(data.get("title") or "").strip() or Path(safe_name).stem) or "Untitled Lecture"
    course_tag = (str(data.get("course_tag") or "").strip()) or "General"
    media_type = "video" if ext in ALLOWED_VIDEO_EXTENSIONS else "audio"
    has_video_track = 1 if ext in ALLOWED_VIDEO_EXTENSIONS else 0
    gcs_size = storage.get_size(object_key) if hasattr(storage, "get_size") else None
    file_size = gcs_size if gcs_size is not None else int(data.get("file_size_bytes") or 0)

    rt = _get_runtime_worker_config()
    requested_mode = str(data.get("backend_mode") or rt["backend_mode"]).strip()
    if requested_mode not in VALID_BACKEND_MODES:
        return jsonify({"error": f"Unsupported backend_mode {requested_mode!r}."}), 400

    store_kind = getattr(storage, "backend_name", "gcs")
    adapter_id = "s3_signed_upload" if store_kind == "s3" else "gcs_signed_upload"
    ret_status = "stored_s3" if store_kind == "s3" else "stored_gcs"
    stored_ref = storage.to_uri(object_key) if hasattr(storage, "to_uri") else object_key
    db = get_db()
    now = utc_now_iso()
    uid = _current_user_id()
    llm_cfg = _build_runtime_llm_generation_config(owner_user_id=uid)
    if requested_mode == "cloud_api" and not llm_cfg.api_key:
        return jsonify({
            "error_code": "missing_user_credentials",
            "error": "No Gemini API key configured for your account. Add your personal key in Settings -> AI Provider first.",
        }), 400
    cur = db.execute(
        """
        INSERT INTO lectures (
            user_id, title, document_title, course_tag, intake_mode, source_filename, source_platform, source_adapter_id,
            retrieval_status, stored_media_path, media_type, has_video_track,
            file_size_bytes, is_sample_demo, backend_mode, selected_languages_json,
            primary_language, note_template, target_note_count, processing_options_json, notes_disclaimer, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'file_upload', ?, 'local_upload', ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            uid,
            title,
            title,
            course_tag,
            safe_name,
            adapter_id,
            ret_status,
            stored_ref,
            media_type,
            has_video_track,
            file_size,
            requested_mode,
            json.dumps(selected_langs),
            primary_lang,
            note_template,
            stored_count,
            json.dumps(proc_opts),
            "Queued for transcription and structured study-note generation.",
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
        ) VALUES (?, ?, 'queued', 1, 5, 'Uploaded directly to Cloud Storage; queued for 10-stage pipeline.', ?, ?)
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
        llm_config=llm_cfg,
    )
    return jsonify({
        "lecture_id": lecture_id,
        "job_id": job_id,
        "title": title,
        "media_type": media_type,
        "file_size_bytes": file_size,
        "backend_mode": requested_mode,
        "selected_languages": selected_langs,
        "status": "queued",
    }), 202


@bp.get("/api/lectures/<int:lecture_id>")
def api_get_lecture(lecture_id: int):
    db = get_db()
    include_deleted = request.args.get("include_deleted", "0") == "1"
    lec, segments, notes, diagrams = _safe_load_lecture_assets(db, lecture_id, include_deleted=include_deleted)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    jobs = [
        serialize_job(r)
        for r in db.execute(
            "SELECT * FROM processing_jobs WHERE lecture_id = ? ORDER BY created_at DESC",
            (lecture_id,),
        ).fetchall()
    ]
    return jsonify({
        "lecture": serialize_lecture(lec),
        "latest_job": jobs[0] if jobs else None,
        "jobs": jobs,
        "segments": segments,
        "notes": notes,
        "diagrams": diagrams,
    })


@bp.patch("/api/lectures/<int:lecture_id>")
def api_update_lecture(lecture_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404

    doc_title = str(data.get("document_title", lec["document_title"] or lec["title"])).strip() or lec["title"]
    title = str(data.get("title", lec["title"])).strip() or lec["title"]
    course_tag = str(data.get("course_tag", lec["course_tag"])).strip() or lec["course_tag"]
    sel_langs_json = lec["selected_languages_json"]
    if "selected_languages" in data:
        try:
            sel_langs_json = json.dumps(_parse_selected_languages(data["selected_languages"]))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    doc_order_json = lec["document_order_json"]
    if "document_order" in data:
        if not isinstance(data["document_order"], list):
            return jsonify({"error": "document_order must be a list of {type, id} entries."}), 400
        doc_order_json = json.dumps(data["document_order"])

    db.execute(
        """
        UPDATE lectures
        SET title = ?, document_title = ?, course_tag = ?, selected_languages_json = ?, document_order_json = ?, updated_at = ?
        WHERE id = ?
        """,
        (title, doc_title, course_tag, sel_langs_json, doc_order_json, utc_now_iso(), lecture_id),
    )
    db.commit()
    return jsonify({"lecture": serialize_lecture(db.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone())})


@bp.post("/api/lectures/<int:lecture_id>/retry")
def api_retry_lecture(lecture_id: int):
    db = get_db()
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    rt = _get_runtime_worker_config()
    mode = lec["backend_mode"]
    if mode in {"colab_remote", "remote_worker"} and (not rt["worker_url"] or not rt["worker_token"]):
        return jsonify({"error": "Cannot retry remote worker job without configured Worker URL and Bearer token."}), 400
    owner_uid = lec.get("user_id") if isinstance(lec, dict) else (lec["user_id"] if "user_id" in lec.keys() else None)
    llm_cfg = _build_runtime_llm_generation_config(owner_user_id=owner_uid)
    if mode == "cloud_api" and not llm_cfg.api_key:
        return jsonify({
            "error_code": "missing_user_credentials",
            "error": "No Gemini API key configured for your account. Add your personal key in Settings -> AI Provider first.",
        }), 400

    job_id = str(uuid.uuid4())
    now = utc_now_iso()
    db.execute(
        """
        INSERT INTO processing_jobs (
            id, lecture_id, status, current_stage_num, progress_pct, stage_message, backend_mode, created_at
        ) VALUES (?, ?, 'queued', 1, 5, 'Retrying lecture processing job...', ?, ?)
        """,
        (job_id, lecture_id, mode, now),
    )
    db.commit()
    runner = current_app.extensions["lexitrace_runner"]
    runner.start_job(
        job_id,
        lecture_id,
        worker_url=rt["worker_url"],
        worker_token=rt["worker_token"],
        llm_config=llm_cfg,
    )
    return jsonify({"lecture_id": lecture_id, "job_id": job_id, "status": "queued"}), 202


@bp.post("/api/lectures/<int:lecture_id>/regenerate-notes")
def api_regenerate_notes(lecture_id: int):
    cfg = current_app.config["LEXITRACE_CONFIG"]
    rt = _get_runtime_worker_config()
    db = get_db()
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    owner_uid = lec.get("user_id") if isinstance(lec, dict) else (lec["user_id"] if "user_id" in lec.keys() else None)
    llm_cfg = _build_runtime_llm_generation_config(owner_user_id=owner_uid)
    try:
        count = regenerate_notes_from_transcript(
            cfg,
            lecture_id,
            worker_url=rt["worker_url"],
            worker_token=rt["worker_token"],
            llm_config=llm_cfg,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404 if "not found" in str(exc).lower() else 400
    except ColabWorkerDisconnectedError as exc:
        return jsonify({"error": str(exc)}), 503
    except LLMProviderError as exc:
        body, code = _classify_llm_error(exc, provider=llm_cfg.provider, model=llm_cfg.model)
        return jsonify(body), code
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 400

    _, _, notes, _ = _safe_load_lecture_assets(db, lecture_id)
    return jsonify({"lecture_id": lecture_id, "regenerated_count": count, "notes": notes})


@bp.post("/api/notes/<int:note_id>/regenerate")
def api_regenerate_single_note(note_id: int):
    cfg = current_app.config["LEXITRACE_CONFIG"]
    rt = _get_runtime_worker_config()
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force", False))
    db = get_db()
    note_row = _get_owned_note(db, note_id)
    if note_row is None:
        return jsonify({"error": "Note not found."}), 404
    lec = _get_owned_lecture(db, int(note_row["lecture_id"]))
    owner_uid = lec.get("user_id") if isinstance(lec, dict) else (lec["user_id"] if "user_id" in lec.keys() else None)
    llm_cfg = _build_runtime_llm_generation_config(owner_user_id=owner_uid)
    try:
        regenerate_single_note_from_transcript(
            cfg,
            note_id,
            force=force,
            worker_url=rt["worker_url"],
            worker_token=rt["worker_token"],
            llm_config=llm_cfg,
        )
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else (409 if "protected" in msg.lower() else 400)
        return jsonify({"error": msg}), code
    except ColabWorkerDisconnectedError as exc:
        return jsonify({"error": str(exc)}), 503
    except LLMProviderError as exc:
        body, code = _classify_llm_error(exc, provider=llm_cfg.provider, model=llm_cfg.model)
        return jsonify(body), code
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 400

    row = db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
    return jsonify({"note": serialize_note(row)})


@bp.get("/api/lectures/<int:lecture_id>/media")
def api_stream_lecture_media(lecture_id: int):
    db = get_db()
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    storage = _get_media_storage()
    for raw_p in (lec["normalized_audio_path"], lec["stored_media_path"]):
        if not raw_p:
            continue
        if is_cloud_uri(raw_p):
            signed = storage.create_signed_read_url(str(raw_p))
            if signed:
                return redirect(signed, code=302)
            blob_bytes = storage.read_bytes(str(raw_p))
            if blob_bytes is not None:
                mime = mimetypes.guess_type(str(raw_p))[0] or "application/octet-stream"
                return Response(blob_bytes, mimetype=mime)
        p = Path(raw_p)
        if p.is_file():
            return send_file(str(p), conditional=True)
    return jsonify({"error": "No stored audio/video file is available for this lecture."}), 404


@bp.delete("/api/lectures/<int:lecture_id>")
def api_delete_lecture(lecture_id: int):
    db = get_db()
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    raw_stored = str(lec["stored_media_path"] or "")
    raw_norm = str(lec["normalized_audio_path"] or "")
    stored = Path(raw_stored) if (raw_stored and not is_cloud_uri(raw_stored)) else None
    norm = Path(raw_norm) if (raw_norm and not is_cloud_uri(raw_norm)) else None
    db.execute("DELETE FROM lectures WHERE id = ?", (lecture_id,))
    db.commit()
    storage = _get_media_storage()
    for raw_ref in (raw_stored, raw_norm):
        if is_cloud_uri(raw_ref):
            storage.delete(raw_ref)
    if storage.is_cloud:
        storage.delete_prefix(f"images/lec_{lecture_id}_")
    for p in (stored, norm):
        if p and p.is_file():
            try:
                p.unlink()
            except OSError:
                pass
    cfg = current_app.config["LEXITRACE_CONFIG"]
    if cfg.images_dir.is_dir():
        for img_p in cfg.images_dir.glob(f"lec_{lecture_id}_*"):
            try:
                img_p.unlink()
            except OSError:
                pass
    return jsonify({"deleted_lecture_id": lecture_id})


_NOTE_IMAGE_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
_DATA_IMAGE_URL_RE = re.compile(r"^data:(image/(?:png|jpeg|jpg|webp|gif));base64,([A-Za-z0-9+/=\s]+)$", re.I)
_MAX_NOTE_IMAGE_BYTES = 10 * 1024 * 1024


def _detect_note_image_ext(raw_bytes: bytes) -> tuple[str, str] | None:
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return ".webp", "image/webp"
    if raw_bytes.startswith((b"GIF87a", b"GIF89a")):
        return ".gif", "image/gif"
    return None


@bp.post("/api/lectures/<int:lecture_id>/images")
def api_upload_note_image(lecture_id: int):
    db = get_db()
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404

    raw_bytes = b""
    if "file" in request.files or "image" in request.files:
        uploaded = request.files.get("file") or request.files.get("image")
        if not uploaded or not uploaded.filename:
            return jsonify({"error": "Uploaded image file is empty."}), 400
        raw_bytes = uploaded.read(_MAX_NOTE_IMAGE_BYTES + 1)
    else:
        data = request.get_json(silent=True) or {}
        data_url = str(data.get("data_url") or "").strip()
        m = _DATA_IMAGE_URL_RE.match(data_url)
        if not m:
            return jsonify({"error": "Provide a multipart image file or valid base64 PNG/JPEG/WEBP/GIF data_url."}), 400
        try:
            raw_bytes = base64.b64decode(m.group(2), validate=True)
        except (binascii.Error, ValueError):
            return jsonify({"error": "Invalid base64 image payload."}), 400

    if not raw_bytes:
        return jsonify({"error": "Image payload is empty."}), 400
    if len(raw_bytes) > _MAX_NOTE_IMAGE_BYTES:
        return jsonify({"error": "Image exceeds maximum allowed size of 10 MB."}), 400

    detected = _detect_note_image_ext(raw_bytes)
    if detected is None:
        return jsonify({"error": "Unsupported or invalid image bytes. Allowed formats: PNG, JPEG, WEBP, GIF."}), 400
    ext, mime = detected

    cfg = current_app.config["LEXITRACE_CONFIG"]
    storage = _get_media_storage()
    fname = f"lec_{lecture_id}_{uuid.uuid4().hex[:12]}{ext}"
    if storage.is_cloud:
        storage.save_bytes(f"images/{fname}", raw_bytes, content_type=mime)
    else:
        cfg.images_dir.mkdir(parents=True, exist_ok=True)
        dest_path = cfg.images_dir / fname
        dest_path.write_bytes(raw_bytes)
    return jsonify({
        "url": f"/api/lectures/{lecture_id}/images/{fname}",
        "filename": fname,
        "mime_type": mime,
        "size_bytes": len(raw_bytes),
    }), 201


@bp.get("/api/lectures/<int:lecture_id>/images/<path:filename>")
def api_serve_note_image(lecture_id: int, filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        return jsonify({"error": "Invalid image filename."}), 400
    safe_name = secure_filename(filename)
    if not safe_name or not safe_name.startswith(f"lec_{lecture_id}_"):
        return jsonify({"error": "Image does not belong to this lecture."}), 404
    if _get_owned_lecture(get_db(), lecture_id) is None:
        return jsonify({"error": "Image not found."}), 404
    cfg = current_app.config["LEXITRACE_CONFIG"]
    mime = _NOTE_IMAGE_MIME_BY_EXT.get(Path(safe_name).suffix.lower(), "application/octet-stream")
    storage = _get_media_storage()
    if storage.is_cloud:
        raw_bytes = storage.read_bytes(f"images/{safe_name}")
        if raw_bytes is not None:
            return Response(raw_bytes, mimetype=mime)
    img_path = cfg.images_dir / safe_name
    if not img_path.is_file():
        return jsonify({"error": "Image not found."}), 404
    return send_file(str(img_path), mimetype=mime, conditional=True)


@bp.get("/api/jobs/<job_id>")
def api_get_job(job_id: str):
    db = get_db()
    job = _get_owned_job(db, job_id)
    if job is None:
        return jsonify({"error": "Job not found."}), 404
    return jsonify({"job": serialize_job(job)})


@bp.patch("/api/segments/<int:segment_id>")
def api_update_segment(segment_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    seg = _get_owned_segment(db, segment_id)
    if seg is None:
        return jsonify({"error": "Transcript segment not found."}), 404

    edited_text = str(data.get("edited_text", seg["edited_text"]))
    start_sec = float(data.get("start_sec", seg["start_sec"]))
    end_sec = float(data.get("end_sec", seg["end_sec"]))
    if start_sec < 0 or end_sec < start_sec:
        return jsonify({"error": "Invalid segment timestamps: require 0 <= start_sec <= end_sec."}), 400

    uncertainty_flag = data.get("asr_uncertainty_flag", seg["asr_uncertainty_flag"])
    if uncertainty_flag not in ASR_UNCERTAINTY_LABELS:
        return jsonify({"error": f"Invalid asr_uncertainty_flag: {uncertainty_flag!r}"}), 400
    uncertainty_detail = str(data.get("uncertainty_detail", seg["uncertainty_detail"]))
    needs_audio_check = 1 if data.get("needs_audio_check", bool(seg["needs_audio_check"])) else 0
    orig_start = float(seg["orig_start_sec"] or seg["start_sec"])
    orig_end = float(seg["orig_end_sec"] or seg["end_sec"])
    user_edited = 1 if (edited_text != seg["asr_text"] or abs(start_sec - orig_start) > 1e-3 or abs(end_sec - orig_end) > 1e-3) else 0
    now = utc_now_iso()

    db.execute(
        """
        UPDATE transcript_segments
        SET edited_text = ?, start_sec = ?, end_sec = ?, timestamp_label = ?,
            orig_start_sec = ?, orig_end_sec = ?, user_edited = ?,
            asr_uncertainty_flag = ?, uncertainty_detail = ?, needs_audio_check = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            edited_text,
            start_sec,
            end_sec,
            f"{fmt_timestamp(start_sec)}-{fmt_timestamp(end_sec)}",
            orig_start,
            orig_end,
            user_edited,
            uncertainty_flag,
            uncertainty_detail,
            needs_audio_check,
            now,
            segment_id,
        ),
    )
    if edited_text != seg["edited_text"]:
        db.execute("UPDATE lectures SET transcript_dirty = 1, updated_at = ? WHERE id = ?", (now, seg["lecture_id"]))
        db.execute(
            "UPDATE lecture_notes SET needs_review = 1, updated_at = ? WHERE lecture_id = ? AND chunk_index = ?",
            (now, seg["lecture_id"], seg["chunk_index"]),
        )
    db.commit()
    updated = db.execute("SELECT * FROM transcript_segments WHERE id = ?", (segment_id,)).fetchone()
    return jsonify({"segment": serialize_segment(updated)})


@bp.post("/api/segments/<int:segment_id>/reset")
def api_reset_segment(segment_id: int):
    db = get_db()
    seg = _get_owned_segment(db, segment_id)
    if seg is None:
        return jsonify({"error": "Transcript segment not found."}), 404
    orig_s = float(seg["orig_start_sec"] or seg["start_sec"])
    orig_e = float(seg["orig_end_sec"] or seg["end_sec"])
    db.execute(
        """
        UPDATE transcript_segments
        SET edited_text = asr_text, start_sec = ?, end_sec = ?, timestamp_label = ?, user_edited = 0, updated_at = ?
        WHERE id = ?
        """,
        (orig_s, orig_e, f"{fmt_timestamp(orig_s)}-{fmt_timestamp(orig_e)}", utc_now_iso(), segment_id),
    )
    db.commit()
    return jsonify({"segment": serialize_segment(db.execute("SELECT * FROM transcript_segments WHERE id = ?", (segment_id,)).fetchone())})


@bp.post("/api/lectures/<int:lecture_id>/notes")
def api_create_custom_note(lecture_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404

    raw_html = str(data.get("content_html") or "").strip()
    english_note = str(data.get("english_note") or "").strip()
    if raw_html:
        content_html = sanitize_study_html(raw_html)
        if not english_note:
            english_note = study_html_to_text(content_html)
    else:
        content_html = sanitize_study_html(markdown_to_study_html(english_note))
    if not english_note:
        return jsonify({"error": "Note content cannot be empty."}), 400
    start_sec = float(data.get("start_sec", 0.0))
    end_sec = float(data.get("end_sec", start_sec))
    if start_sec < 0 or end_sec < start_sec:
        return jsonify({"error": "Invalid timestamps: require 0 <= start_sec <= end_sec."}), 400

    max_row = db.execute(
        "SELECT COALESCE(MAX(sort_order), -1) AS ms, COALESCE(MAX(chunk_index), -1) AS mc FROM lecture_notes WHERE lecture_id = ?",
        (lecture_id,),
    ).fetchone()
    next_order = int(max_row["ms"]) + 1
    next_chunk = int(max_row["mc"]) + 1
    note_title = str(data.get("note_title") or f"Section {next_chunk + 1}").strip()
    section_type = str(data.get("section_type") or "topic").strip() or "topic"
    src_excerpt = str(data.get("source_asr_excerpt") or english_note).strip()
    now = utc_now_iso()

    tr_map: dict[str, dict] = {}
    if isinstance(data.get("translations"), dict):
        for lk, raw_txt in data["translations"].items():
            if lk in ALL_TRANSLATION_LANGUAGES and str(raw_txt).strip():
                tr_map[lk] = {
                    "text": str(raw_txt).strip(),
                    "nllb_code": SUPPORTED_LANGUAGES[lk]["nllb_code"],
                    "stale": False,
                    "user_edited": True,
                    "updated_at": now,
                }

    risks, auto_prov, tr_metrics = recompute_note_risks_and_sync_cols(
        src_excerpt, english_note, tr_map, has_video_track=bool(lec["has_video_track"])
    )
    cur = db.execute(
        """
        INSERT INTO lecture_notes (
            lecture_id, chunk_index, sort_order, note_title, section_type, content_html, is_ai_suggested, needs_review,
            source_segment_ids, start_sec, end_sec, timestamp_range, source_asr_excerpt, english_note,
            hindi_translation, urdu_translation, translations_json,
            terminology_terms_json, preserved_terms_json, translation_metrics_json,
            verification_state, is_selected, note_status, user_edited_en,
            risk_flags_json, error_provenance, pipeline_model_info, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'user_verified_accurate', 1, 'active', 1, ?, ?, 'USER_AUTHORED', ?)
        """,
        (
            lecture_id,
            next_chunk,
            next_order,
            note_title,
            section_type,
            content_html,
            str(data.get("source_segment_ids") or ""),
            start_sec,
            end_sec,
            f"{fmt_timestamp(start_sec)}-{fmt_timestamp(end_sec)}",
            src_excerpt,
            english_note,
            (tr_map.get("hi") or {}).get("text", ""),
            (tr_map.get("ur") or {}).get("text", ""),
            json.dumps(tr_map, ensure_ascii=False),
            json.dumps(extract_math_terms(src_excerpt), ensure_ascii=False),
            json.dumps(extract_preserved_terms(f"{src_excerpt}\n{english_note}"), ensure_ascii=False),
            json.dumps(tr_metrics, ensure_ascii=False),
            json.dumps(risks, ensure_ascii=False),
            auto_prov,
            now,
        ),
    )
    db.commit()
    return jsonify({"note": serialize_note(db.execute("SELECT * FROM lecture_notes WHERE id = ?", (cur.lastrowid,)).fetchone())}), 201


@bp.patch("/api/notes/<int:note_id>")
def api_update_note(note_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    row = _get_owned_note(db, note_id)
    if row is None:
        return jsonify({"error": "Note not found."}), 404

    lec = db.execute("SELECT has_video_track FROM lectures WHERE id = ?", (row["lecture_id"],)).fetchone()
    has_video = bool(lec["has_video_track"]) if lec else False

    row_dict = dict(row)
    tr_map = normalize_note_translations(row_dict)

    note_title = str(data.get("note_title", row_dict.get("note_title") or f"Section {int(row['chunk_index']) + 1}")).strip()
    section_type = str(data.get("section_type", row_dict.get("section_type") or "topic")).strip() or "topic"
    needs_review = 1 if data.get("needs_review", bool(row_dict.get("needs_review", 0))) else 0
    start_sec = float(data.get("start_sec", row["start_sec"]))
    end_sec = float(data.get("end_sec", row["end_sec"]))
    if start_sec < 0 or end_sec < start_sec:
        return jsonify({"error": "Invalid timestamps: require 0 <= start_sec <= end_sec."}), 400

    english_note = row["english_note"]
    content_html = str(row_dict.get("content_html") or sanitize_study_html(markdown_to_study_html(english_note)))
    is_selected = row["is_selected"]
    user_edited_en = row["user_edited_en"]
    provenance = row["error_provenance"]
    verification_state = row["verification_state"]
    now = utc_now_iso()

    if "content_html" in data and str(data["content_html"]).strip():
        new_html = sanitize_study_html(str(data["content_html"]))
        derived_text = str(data.get("english_note") or study_html_to_text(new_html)).strip()
        if not derived_text:
            return jsonify({"error": "Note content cannot be empty."}), 400
        if new_html != content_html or derived_text != english_note:
            _record_revision(db, note_id, "en_edit", english_note, derived_text)
            content_html = new_html
            english_note = derived_text
            user_edited_en = 1
            needs_review = 0
            for lk in tr_map:
                if tr_map[lk].get("text"):
                    tr_map[lk]["stale"] = True
    elif "english_note" in data:
        new_en = str(data["english_note"]).strip()
        if not new_en:
            return jsonify({"error": "english_note cannot be empty."}), 400
        if new_en != english_note:
            _record_revision(db, note_id, "en_edit", english_note, new_en)
            english_note = new_en
            content_html = sanitize_study_html(markdown_to_study_html(new_en))
            user_edited_en = 1
            needs_review = 0
            for lk in tr_map:
                if tr_map[lk].get("text"):
                    tr_map[lk]["stale"] = True

    def _apply_tr_edit(lk: str, raw_txt: str) -> None:
        new_txt = str(raw_txt).strip()
        prev_txt = str((tr_map.get(lk) or {}).get("text") or "")
        if new_txt != prev_txt:
            _record_revision(db, note_id, f"{lk}_edit", prev_txt, new_txt)
        tr_map[lk] = {
            **(tr_map.get(lk) or {}),
            "text": new_txt,
            "nllb_code": SUPPORTED_LANGUAGES[lk]["nllb_code"],
            "user_edited": True,
            "stale": False,
            "updated_at": now,
        }

    if "hindi_translation" in data:
        _apply_tr_edit("hi", data["hindi_translation"])
    if "urdu_translation" in data:
        _apply_tr_edit("ur", data["urdu_translation"])
    if isinstance(data.get("translations"), dict):
        for lk, raw_val in data["translations"].items():
            if lk not in ALL_TRANSLATION_LANGUAGES:
                return jsonify({"error": f"Unsupported translation language: {lk!r}"}), 400
            txt_val = raw_val.get("text", "") if isinstance(raw_val, dict) else raw_val
            _apply_tr_edit(lk, txt_val)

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
    risks, auto_prov, tr_metrics = recompute_note_risks_and_sync_cols(
        row["source_asr_excerpt"],
        english_note,
        tr_map,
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

    hi_e = tr_map.get("hi") or {}
    ur_e = tr_map.get("ur") or {}

    db.execute(
        """
        UPDATE lecture_notes
        SET note_title = ?, section_type = ?, content_html = ?, needs_review = ?, start_sec = ?, end_sec = ?, timestamp_range = ?,
            english_note = ?, hindi_translation = ?, urdu_translation = ?,
            translations_json = ?, terminology_terms_json = ?, preserved_terms_json = ?,
            translation_metrics_json = ?, verification_state = ?,
            is_selected = ?, user_edited_en = ?, user_edited_hi = ?, user_edited_ur = ?,
            translation_stale_hi = ?, translation_stale_ur = ?,
            risk_flags_json = ?, error_provenance = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            note_title,
            section_type,
            content_html,
            needs_review,
            start_sec,
            end_sec,
            f"{fmt_timestamp(start_sec)}-{fmt_timestamp(end_sec)}",
            english_note,
            hi_e.get("text", ""),
            ur_e.get("text", ""),
            json.dumps(tr_map, ensure_ascii=False),
            json.dumps(extract_math_terms(row["source_asr_excerpt"]), ensure_ascii=False),
            json.dumps(extract_preserved_terms(f"{row['source_asr_excerpt']}\n{english_note}"), ensure_ascii=False),
            json.dumps(tr_metrics, ensure_ascii=False),
            verification_state,
            is_selected,
            user_edited_en,
            1 if hi_e.get("user_edited") else 0,
            1 if ur_e.get("user_edited") else 0,
            1 if hi_e.get("stale") else 0,
            1 if ur_e.get("stale") else 0,
            json.dumps(risks, ensure_ascii=False),
            provenance,
            now,
            note_id,
        ),
    )
    db.commit()
    return jsonify({"note": serialize_note(db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone())})


@bp.post("/api/notes/<int:note_id>/retranslate")
def api_retranslate_note(note_id: int):
    data = request.get_json(silent=True) or {}
    targets = data.get("targets") or ["hi", "ur"]
    force = bool(data.get("force", False))
    if not isinstance(targets, list) or not all(t in ALL_TRANSLATION_LANGUAGES for t in targets):
        return jsonify({"error": f"targets must be a subset of {list(ALL_TRANSLATION_LANGUAGES)}."}), 400

    db = get_db()
    row = _get_owned_note(db, note_id)
    if row is None:
        return jsonify({"error": "Note not found."}), 404

    rt = _get_runtime_worker_config()
    lec = _get_owned_lecture(db, int(row["lecture_id"]))
    note_mode = lec["backend_mode"] if lec else rt["backend_mode"]
    owner_uid = lec.get("user_id") if isinstance(lec, dict) else (lec["user_id"] if lec and "user_id" in lec.keys() else None)
    llm_cfg = _build_runtime_llm_generation_config(owner_user_id=owner_uid)
    bundle = _build_active_pipeline_bundle(note_mode, owner_user_id=owner_uid)

    row_dict = dict(row)
    tr_map = normalize_note_translations(row_dict)
    skipped_user_edited: list[str] = []
    now = utc_now_iso()

    try:
        for lk in targets:
            existing = tr_map.get(lk) or {}
            if existing.get("user_edited") and not force:
                skipped_user_edited.append(lk)
                continue
            nllb_code = SUPPORTED_LANGUAGES[lk]["nllb_code"]
            res = bundle.translator.translate(row["english_note"], target_lang=nllb_code)
            prev_txt = str(existing.get("text") or "")
            _record_revision(db, note_id, f"{lk}_retranslate", prev_txt, res.translated_text)
            tr_map[lk] = {
                "text": res.translated_text,
                "nllb_code": nllb_code,
                "stale": False,
                "user_edited": False,
                "hit_max_new_tokens": res.hit_max_new_tokens,
                "natural_eos": res.natural_eos,
                "model_info": res.model_info,
                "updated_at": now,
            }
    except ColabWorkerAuthError as exc:
        return jsonify({"error": str(exc)}), 401
    except ColabWorkerDisconnectedError as exc:
        return jsonify({"error": f"Remote worker unreachable for translation (no stub fallback): {exc}"}), 503
    except LLMProviderError as exc:
        body, code = _classify_llm_error(exc, provider=llm_cfg.provider, model=llm_cfg.model)
        return jsonify(body), code
    except (ColabWorkerError, RuntimeError) as exc:
        return jsonify({"error": str(exc)}), 502

    seg = db.execute(
        "SELECT asr_uncertainty_flag FROM transcript_segments WHERE lecture_id = ? AND chunk_index = ? LIMIT 1",
        (row["lecture_id"], row["chunk_index"]),
    ).fetchone()
    risks, _, tr_metrics = recompute_note_risks_and_sync_cols(
        row["source_asr_excerpt"],
        row["english_note"],
        tr_map,
        asr_uncertainty_flag=seg["asr_uncertainty_flag"] if seg else "Clean",
        has_video_track=bool(lec["has_video_track"]) if lec else False,
    )
    hi_e = tr_map.get("hi") or {}
    ur_e = tr_map.get("ur") or {}

    db.execute(
        """
        UPDATE lecture_notes
        SET hindi_translation = ?, urdu_translation = ?, translations_json = ?,
            translation_metrics_json = ?,
            user_edited_hi = ?, user_edited_ur = ?,
            translation_stale_hi = ?, translation_stale_ur = ?,
            risk_flags_json = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            hi_e.get("text", ""),
            ur_e.get("text", ""),
            json.dumps(tr_map, ensure_ascii=False),
            json.dumps(tr_metrics, ensure_ascii=False),
            1 if hi_e.get("user_edited") else 0,
            1 if ur_e.get("user_edited") else 0,
            1 if hi_e.get("stale") else 0,
            1 if ur_e.get("stale") else 0,
            json.dumps(risks, ensure_ascii=False),
            now,
            note_id,
        ),
    )
    db.commit()
    return jsonify({
        "note": serialize_note(db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()),
        "is_real_inference": bundle.translator.is_real_inference,
        "skipped_user_edited": skipped_user_edited,
    })


@bp.post("/api/notes/<int:note_id>/split")
def api_split_note(note_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    row = _get_owned_note(db, note_id)
    if row is None:
        return jsonify({"error": "Note not found."}), 404

    en_text = str(row["english_note"] or "").strip()
    split_pos = data.get("split_index")
    if isinstance(split_pos, int) and 0 < split_pos < len(en_text):
        part1 = en_text[:split_pos].strip()
        part2 = en_text[split_pos:].strip()
    else:
        lines = [ln for ln in en_text.splitlines() if ln.strip()]
        if len(lines) >= 2:
            mid_l = len(lines) // 2
            part1 = "\n".join(lines[:mid_l]).strip()
            part2 = "\n".join(lines[mid_l:]).strip()
        else:
            words = en_text.split()
            if len(words) < 4:
                return jsonify({"error": "Note is too short to split into two distinct notes."}), 400
            mid_w = len(words) // 2
            part1 = " ".join(words[:mid_w]).strip()
            part2 = " ".join(words[mid_w:]).strip()

    if not part1 or not part2:
        return jsonify({"error": "Could not produce two non-empty split parts."}), 400

    s_sec = float(row["start_sec"])
    e_sec = float(row["end_sec"])
    mid_sec = round((s_sec + e_sec) / 2.0, 2)
    cur_order = int(row["sort_order"] if "sort_order" in row.keys() else row["chunk_index"])
    now = utc_now_iso()

    db.execute(
        "UPDATE lecture_notes SET sort_order = sort_order + 1 WHERE lecture_id = ? AND sort_order > ?",
        (row["lecture_id"], cur_order),
    )
    row_dict = dict(row)
    tr_map = normalize_note_translations(row_dict)
    for lk in tr_map:
        if tr_map[lk].get("text"):
            tr_map[lk]["stale"] = True
    hi_e = tr_map.get("hi") or {}
    ur_e = tr_map.get("ur") or {}

    base_title = row_dict.get("note_title") or f"Note {int(row['chunk_index']) + 1}"
    db.execute(
        """
        UPDATE lecture_notes
        SET note_title = ?, end_sec = ?, timestamp_range = ?, english_note = ?,
            translations_json = ?, translation_stale_hi = ?, translation_stale_ur = ?, user_edited_en = 1, updated_at = ?
        WHERE id = ?
        """,
        (
            f"{base_title} (Part A)",
            mid_sec,
            f"{fmt_timestamp(s_sec)}-{fmt_timestamp(mid_sec)}",
            part1,
            json.dumps(tr_map, ensure_ascii=False),
            1 if hi_e.get("text") else 0,
            1 if ur_e.get("text") else 0,
            now,
            note_id,
        ),
    )
    cur = db.execute(
        """
        INSERT INTO lecture_notes (
            lecture_id, chunk_index, sort_order, note_title, source_segment_ids,
            start_sec, end_sec, timestamp_range, source_asr_excerpt, english_note,
            hindi_translation, urdu_translation, translations_json,
            terminology_terms_json, preserved_terms_json, translation_metrics_json,
            verification_state, is_selected, note_status, user_edited_en,
            risk_flags_json, error_provenance, pipeline_model_info, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', '', '{}', ?, ?, '{}', ?, ?, 'active', 1, ?, ?, ?, ?)
        """,
        (
            row["lecture_id"],
            row["chunk_index"],
            cur_order + 1,
            f"{base_title} (Part B)",
            row["source_segment_ids"],
            mid_sec,
            e_sec,
            f"{fmt_timestamp(mid_sec)}-{fmt_timestamp(e_sec)}",
            row["source_asr_excerpt"],
            part2,
            row["terminology_terms_json"],
            json.dumps(extract_preserved_terms(f"{row['source_asr_excerpt']}\n{part2}"), ensure_ascii=False),
            row["verification_state"],
            row["is_selected"],
            row["risk_flags_json"],
            row["error_provenance"],
            row["pipeline_model_info"],
            now,
        ),
    )
    db.commit()
    return jsonify({
        "first_note": serialize_note(db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()),
        "second_note": serialize_note(db.execute("SELECT * FROM lecture_notes WHERE id = ?", (cur.lastrowid,)).fetchone()),
    }), 201


@bp.post("/api/lectures/<int:lecture_id>/notes/merge")
def api_merge_notes(lecture_id: int):
    data = request.get_json(silent=True) or {}
    raw_ids = data.get("note_ids") or []
    if not isinstance(raw_ids, list) or len(raw_ids) < 2:
        return jsonify({"error": "note_ids must contain at least 2 note IDs to combine."}), 400
    db = get_db()
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    try:
        merged = merge_note_rows(db, lecture_id, [int(x) for x in raw_ids], bool(lec["has_video_track"]))
        return jsonify({"note": merged})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@bp.post("/api/lectures/<int:lecture_id>/notes/reorder")
def api_reorder_notes(lecture_id: int):
    data = request.get_json(silent=True) or {}
    note_ids = data.get("note_ids") or []
    if not isinstance(note_ids, list):
        return jsonify({"error": "note_ids must be a list."}), 400
    db = get_db()
    if _get_owned_lecture(db, lecture_id) is None:
        return jsonify({"error": "Lecture not found."}), 404
    now = utc_now_iso()
    for pos, nid in enumerate(note_ids):
        db.execute(
            "UPDATE lecture_notes SET sort_order = ?, updated_at = ? WHERE id = ? AND lecture_id = ?",
            (pos, now, int(nid), lecture_id),
        )
    db.commit()
    return jsonify({"lecture_id": lecture_id, "order": note_ids})


@bp.delete("/api/notes/<int:note_id>")
def api_delete_note(note_id: int):
    hard = request.args.get("hard", "0") == "1"
    db = get_db()
    row = _get_owned_note(db, note_id)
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


@bp.post("/api/notes/<int:note_id>/duplicate")
def api_duplicate_note(note_id: int):
    db = get_db()
    row = _get_owned_note(db, note_id)
    if row is None:
        return jsonify({"error": "Note not found."}), 404
    now = utc_now_iso()
    new_order = int(row["sort_order"]) + 1
    db.execute(
        "UPDATE lecture_notes SET sort_order = sort_order + 1 WHERE lecture_id = ? AND sort_order >= ?",
        (row["lecture_id"], new_order),
    )
    copy_title = f"{row['note_title']} (Copy)" if row["note_title"] else "Copied Study Note"
    cur = db.execute(
        """
        INSERT INTO lecture_notes (
            lecture_id, chunk_index, sort_order, note_title, section_type, content_html, is_ai_suggested, needs_review,
            source_segment_ids, start_sec, end_sec, timestamp_range, source_asr_excerpt, english_note,
            hindi_translation, urdu_translation, translations_json, terminology_terms_json, preserved_terms_json,
            translation_metrics_json, verification_state, is_selected, note_status, user_edited_en,
            user_edited_hi, user_edited_ur, translation_stale_hi, translation_stale_ur,
            risk_flags_json, error_provenance, pipeline_model_info, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', 1, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["lecture_id"],
            row["chunk_index"],
            new_order,
            copy_title,
            row["section_type"],
            row["content_html"],
            row["source_segment_ids"],
            row["start_sec"],
            row["end_sec"],
            row["timestamp_range"],
            row["source_asr_excerpt"],
            row["english_note"],
            row["hindi_translation"],
            row["urdu_translation"],
            row["translations_json"],
            row["terminology_terms_json"],
            row["preserved_terms_json"],
            row["translation_metrics_json"],
            row["verification_state"],
            row["is_selected"],
            row["user_edited_hi"],
            row["user_edited_ur"],
            row["translation_stale_hi"],
            row["translation_stale_ur"],
            row["risk_flags_json"],
            row["error_provenance"],
            "USER_DUPLICATED",
            now,
        ),
    )
    new_note_id = int(cur.lastrowid)
    attached_rows = db.execute("SELECT * FROM lecture_diagrams WHERE attached_note_id = ?", (note_id,)).fetchall()
    for d in attached_rows:
        db.execute(
            """
            INSERT INTO lecture_diagrams (
                lecture_id, attached_note_id, title, diagram_type, placement_mode, suggestion_status,
                sort_order, is_selected, width, height, objects_json, svg_snapshot, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'attached', 'accepted', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                d["lecture_id"],
                new_note_id,
                d["title"],
                d["diagram_type"],
                d["sort_order"],
                d["is_selected"],
                d["width"],
                d["height"],
                d["objects_json"],
                d["svg_snapshot"],
                now,
                now,
            ),
        )
    db.commit()
    return jsonify({"note": serialize_note(db.execute("SELECT * FROM lecture_notes WHERE id = ?", (new_note_id,)).fetchone())}), 201


@bp.post("/api/notes/<int:note_id>/restore")
def api_restore_note(note_id: int):
    db = get_db()
    row = _get_owned_note(db, note_id)
    if row is None:
        return jsonify({"error": "Note not found."}), 404
    db.execute(
        "UPDATE lecture_notes SET note_status = 'active', is_selected = 1, updated_at = ? WHERE id = ?",
        (utc_now_iso(), note_id),
    )
    db.commit()
    return jsonify({"note": serialize_note(db.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone())})


@bp.post("/api/lectures/<int:lecture_id>/notes/selection")
def api_bulk_select_notes(lecture_id: int):
    data = request.get_json(silent=True) or {}
    select_all = bool(data.get("select_all", True))
    db = get_db()
    if _get_owned_lecture(db, lecture_id) is None:
        return jsonify({"error": "Lecture not found."}), 404
    db.execute(
        "UPDATE lecture_notes SET is_selected = ?, updated_at = ? WHERE lecture_id = ? AND note_status = 'active'",
        (1 if select_all else 0, utc_now_iso(), lecture_id),
    )
    db.commit()
    return jsonify({"lecture_id": lecture_id, "selected": select_all})


@bp.get("/api/diagrams/templates/<template_key>")
def api_get_diagram_template(template_key: str):
    return jsonify(get_diagram_template(template_key))


@bp.get("/api/lectures/<int:lecture_id>/diagrams")
def api_list_diagrams(lecture_id: int):
    db = get_db()
    if _get_owned_lecture(db, lecture_id) is None:
        return jsonify({"error": "Lecture not found."}), 404
    rows = db.execute(
        "SELECT * FROM lecture_diagrams WHERE lecture_id = ? ORDER BY sort_order, id",
        (lecture_id,),
    ).fetchall()
    return jsonify({"diagrams": [serialize_diagram(r) for r in rows]})


def _parse_diagram_timestamp(data: dict) -> tuple[float | None, str]:
    raw_sec = data.get("timestamp_sec")
    raw_lbl = str(data.get("timestamp_label") or "").strip()
    if raw_sec is not None and raw_sec != "":
        sec = float(raw_sec)
        if sec < 0:
            raise ValueError("Diagram timestamp_sec must be non-negative.")
        sec_i = max(0, int(round(sec)))
        hrs, rem = divmod(sec_i, 3600)
        mins, rem_s = divmod(rem, 60)
        lbl = raw_lbl or (f"{hrs:02d}:{mins:02d}:{rem_s:02d}" if hrs > 0 else f"{mins:02d}:{rem_s:02d}")
        return round(sec, 2), lbl
    if raw_lbl:
        parts = raw_lbl.split(":")
        try:
            if len(parts) == 1:
                sec = float(parts[0])
            elif len(parts) == 2:
                sec = int(parts[0]) * 60 + float(parts[1])
            elif len(parts) == 3:
                sec = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            else:
                raise ValueError("Invalid timestamp format.")
        except ValueError as exc:
            raise ValueError("Diagram timestamp_label must be MM:SS, HH:MM:SS, or seconds.") from exc
        if sec < 0:
            raise ValueError("Diagram timestamp must be non-negative.")
        sec_i = max(0, int(round(sec)))
        hrs, rem = divmod(sec_i, 3600)
        mins, rem_s = divmod(rem, 60)
        clean_lbl = f"{hrs:02d}:{mins:02d}:{rem_s:02d}" if hrs > 0 else f"{mins:02d}:{rem_s:02d}"
        return round(sec, 2), clean_lbl
    return None, ""


@bp.post("/api/lectures/<int:lecture_id>/diagrams")
def api_create_diagram(lecture_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    if _get_owned_lecture(db, lecture_id) is None:
        return jsonify({"error": "Lecture not found."}), 404

    title = str(data.get("title") or "Untitled Diagram").strip()
    dtype = str(data.get("diagram_type") or "concept_map").strip()
    if dtype not in DIAGRAM_TYPES:
        dtype = "concept_map"
    attached_note_id = data.get("attached_note_id")
    if attached_note_id is not None and attached_note_id != "":
        attached_note_id = int(attached_note_id)
        if db.execute("SELECT id FROM lecture_notes WHERE id = ? AND lecture_id = ?", (attached_note_id, lecture_id)).fetchone() is None:
            return jsonify({"error": "attached_note_id does not belong to this lecture."}), 400
    else:
        attached_note_id = None

    try:
        ts_sec, ts_label = _parse_diagram_timestamp(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    placement_mode = "attached" if attached_note_id is not None else str(data.get("placement_mode") or "standalone")
    width = max(320, int(data.get("width", 920)))
    height = max(200, int(data.get("height", 480)))
    try:
        objects = sanitize_diagram_objects(data.get("objects") or [])
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    svg_snap = render_diagram_svg({"width": width, "height": height, "objects": objects})
    sort_order = int(data.get("sort_order") or 0)
    is_selected = 1 if data.get("is_selected", True) else 0
    sugg_status = str(data.get("suggestion_status") or "accepted").strip().lower()
    if sugg_status not in {"suggested", "accepted", "rejected"}:
        sugg_status = "accepted"
    now = utc_now_iso()

    cur = db.execute(
        """
        INSERT INTO lecture_diagrams (
            lecture_id, attached_note_id, title, diagram_type, placement_mode, suggestion_status,
            sort_order, is_selected, timestamp_sec, timestamp_label, width, height, objects_json, svg_snapshot, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            lecture_id,
            attached_note_id,
            title,
            dtype,
            placement_mode,
            sugg_status,
            sort_order,
            is_selected,
            ts_sec,
            ts_label,
            width,
            height,
            json.dumps(objects, ensure_ascii=False),
            svg_snap,
            now,
            now,
        ),
    )
    db.commit()
    return jsonify({"diagram": serialize_diagram(db.execute("SELECT * FROM lecture_diagrams WHERE id = ?", (cur.lastrowid,)).fetchone())}), 201


@bp.patch("/api/diagrams/<int:diagram_id>")
def api_update_diagram(diagram_id: int):
    data = request.get_json(silent=True) or {}
    db = get_db()
    row = _get_owned_diagram(db, diagram_id)
    if row is None:
        return jsonify({"error": "Diagram not found."}), 404

    title = str(data.get("title", row["title"])).strip() or row["title"]
    dtype = str(data.get("diagram_type", row["diagram_type"])).strip()
    if dtype not in DIAGRAM_TYPES:
        dtype = row["diagram_type"]
    attached_note_id = row["attached_note_id"]
    if "attached_note_id" in data:
        raw_att = data["attached_note_id"]
        if raw_att is None or raw_att == "":
            attached_note_id = None
        else:
            attached_note_id = int(raw_att)
            if db.execute("SELECT id FROM lecture_notes WHERE id = ? AND lecture_id = ?", (attached_note_id, row["lecture_id"])).fetchone() is None:
                return jsonify({"error": "attached_note_id does not belong to this lecture."}), 400
    ts_sec = row["timestamp_sec"]
    ts_label = str(row["timestamp_label"] or "")
    if "timestamp_sec" in data or "timestamp_label" in data:
        try:
            ts_sec, ts_label = _parse_diagram_timestamp(data)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    placement_mode = "attached" if attached_note_id is not None else str(data.get("placement_mode", row["placement_mode"]))
    width = max(320, int(data.get("width", row["width"])))
    height = max(200, int(data.get("height", row["height"])))
    sort_order = int(data.get("sort_order", row["sort_order"]))
    is_selected = 1 if data.get("is_selected", bool(row["is_selected"])) else 0
    sugg_status = str(data.get("suggestion_status") or row["suggestion_status"] or "accepted").strip().lower()
    if sugg_status not in {"suggested", "accepted", "rejected"}:
        sugg_status = "accepted"
    if sugg_status == "rejected":
        is_selected = 0

    if "objects" in data:
        try:
            objects = sanitize_diagram_objects(data["objects"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    else:
        objects = json.loads(row["objects_json"] or "[]")

    svg_snap = render_diagram_svg({"width": width, "height": height, "objects": objects})
    db.execute(
        """
        UPDATE lecture_diagrams
        SET attached_note_id = ?, title = ?, diagram_type = ?, placement_mode = ?, suggestion_status = ?,
            sort_order = ?, is_selected = ?, timestamp_sec = ?, timestamp_label = ?, width = ?, height = ?,
            objects_json = ?, svg_snapshot = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            attached_note_id,
            title,
            dtype,
            placement_mode,
            sugg_status,
            sort_order,
            is_selected,
            ts_sec,
            ts_label,
            width,
            height,
            json.dumps(objects, ensure_ascii=False),
            svg_snap,
            utc_now_iso(),
            diagram_id,
        ),
    )
    db.commit()
    return jsonify({"diagram": serialize_diagram(db.execute("SELECT * FROM lecture_diagrams WHERE id = ?", (diagram_id,)).fetchone())})


@bp.delete("/api/diagrams/<int:diagram_id>")
def api_delete_diagram(diagram_id: int):
    db = get_db()
    if _get_owned_diagram(db, diagram_id) is None:
        return jsonify({"error": "Diagram not found."}), 404
    db.execute("DELETE FROM lecture_diagrams WHERE id = ?", (diagram_id,))
    db.commit()
    return jsonify({"deleted_diagram_id": diagram_id})


@bp.post("/api/lectures/<int:lecture_id>/translate")
def api_translate_lecture(lecture_id: int):
    """Optionally translate all active study sections of a lecture into a chosen supported language."""
    data = request.get_json(silent=True) or {}
    target = str(data.get("target_language") or "").strip().lower()
    force = bool(data.get("force", False))
    if target not in ALL_TRANSLATION_LANGUAGES:
        return jsonify({"error": f"target_language must be one of {list(ALL_TRANSLATION_LANGUAGES)}."}), 400

    db = get_db()
    lec = _get_owned_lecture(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404

    owner_uid = lec.get("user_id") if isinstance(lec, dict) else (lec["user_id"] if "user_id" in lec.keys() else None)
    llm_cfg = _build_runtime_llm_generation_config(owner_user_id=owner_uid)
    bundle = _build_active_pipeline_bundle(lec["backend_mode"], owner_user_id=owner_uid)
    rows = db.execute(
        "SELECT * FROM lecture_notes WHERE lecture_id = ? AND note_status = 'active' ORDER BY sort_order, chunk_index, id",
        (lecture_id,),
    ).fetchall()

    now = utc_now_iso()
    translated_count = 0
    skipped_ids: list[int] = []
    nllb_code = SUPPORTED_LANGUAGES[target]["nllb_code"]

    try:
        for row in rows:
            row_dict = dict(row)
            tr_map = normalize_note_translations(row_dict)
            existing = tr_map.get(target) or {}
            if existing.get("user_edited") and not force:
                skipped_ids.append(int(row["id"]))
                continue
            res = bundle.translator.translate(row["english_note"], target_lang=nllb_code)
            prev_txt = str(existing.get("text") or "")
            _record_revision(db, row["id"], f"{target}_retranslate", prev_txt, res.translated_text)
            tr_map[target] = {
                "text": res.translated_text,
                "nllb_code": nllb_code,
                "stale": False,
                "user_edited": False,
                "hit_max_new_tokens": res.hit_max_new_tokens,
                "natural_eos": res.natural_eos,
                "model_info": res.model_info,
                "updated_at": now,
            }
            risks, _, tr_metrics = recompute_note_risks_and_sync_cols(
                row["source_asr_excerpt"],
                row["english_note"],
                tr_map,
                has_video_track=bool(lec["has_video_track"]),
            )
            hi_e = tr_map.get("hi") or {}
            ur_e = tr_map.get("ur") or {}
            db.execute(
                """
                UPDATE lecture_notes
                SET hindi_translation = ?, urdu_translation = ?, translations_json = ?,
                    translation_metrics_json = ?, user_edited_hi = ?, user_edited_ur = ?,
                    translation_stale_hi = ?, translation_stale_ur = ?, risk_flags_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    hi_e.get("text", ""),
                    ur_e.get("text", ""),
                    json.dumps(tr_map, ensure_ascii=False),
                    json.dumps(tr_metrics, ensure_ascii=False),
                    1 if hi_e.get("user_edited") else 0,
                    1 if ur_e.get("user_edited") else 0,
                    1 if hi_e.get("stale") else 0,
                    1 if ur_e.get("stale") else 0,
                    json.dumps(risks, ensure_ascii=False),
                    now,
                    row["id"],
                ),
            )
            translated_count += 1
    except ColabWorkerAuthError as exc:
        return jsonify({"error": str(exc)}), 401
    except ColabWorkerDisconnectedError as exc:
        return jsonify({"error": f"Remote worker unreachable for translation: {exc}"}), 503
    except LLMProviderError as exc:
        body, code = _classify_llm_error(exc, provider=llm_cfg.provider, model=llm_cfg.model)
        return jsonify(body), code
    except (ColabWorkerError, RuntimeError) as exc:
        return jsonify({"error": str(exc)}), 502

    try:
        langs_list = json.loads(lec["selected_languages_json"] or '["en"]')
    except json.JSONDecodeError:
        langs_list = ["en"]
    if target not in langs_list:
        langs_list.append(target)
    db.execute(
        "UPDATE lectures SET selected_languages_json = ?, updated_at = ? WHERE id = ?",
        (json.dumps(langs_list), now, lecture_id),
    )
    db.commit()
    return jsonify({
        "lecture_id": lecture_id,
        "target_language": target,
        "translated_count": translated_count,
        "skipped_user_edited_ids": skipped_ids,
        "selected_languages": langs_list,
    })


@bp.get("/api/lectures/<int:lecture_id>/preview")
def api_preview_lecture(lecture_id: int):
    selected_only = request.args.get("selected_only", "1") == "1"
    raw_note_id = request.args.get("note_id")
    only_note_id = int(raw_note_id) if raw_note_id and raw_note_id.isdigit() else None
    raw_lang = request.args.get("language")
    raw_langs = request.args.get("languages")
    langs = None
    single_lang = None
    if raw_lang:
        if raw_lang not in SUPPORTED_LANGUAGES:
            return jsonify({"error": f"Unsupported language: {raw_lang!r}"}), 400
        single_lang = raw_lang
    elif raw_langs:
        try:
            langs = _parse_selected_languages(raw_langs)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    db = get_db()
    lec, segments, notes, diagrams = _safe_load_lecture_assets(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    cfg = current_app.config["LEXITRACE_CONFIG"]
    html_str = render_document_html(
        serialize_lecture(lec),
        segments,
        notes,
        diagrams,
        selected_only=selected_only,
        languages=langs,
        language=single_lang,
        only_note_id=only_note_id,
        images_dir=cfg.images_dir,
        storage=_get_media_storage(),
    )
    return Response(html_str, mimetype="text/html; charset=utf-8")


@bp.get("/api/lectures/<int:lecture_id>/export")
def api_export_lecture(lecture_id: int):
    fmt = request.args.get("format", "md")
    selected_only = request.args.get("selected_only", "1") == "1"
    raw_lang = request.args.get("language")
    raw_langs = request.args.get("languages")
    langs = None
    single_lang = None
    if raw_lang:
        if raw_lang not in SUPPORTED_LANGUAGES:
            return jsonify({"error": f"Unsupported language: {raw_lang!r}"}), 400
        single_lang = raw_lang
        langs = ["en"] if single_lang == "en" else ["en", single_lang]
    elif raw_langs:
        try:
            langs = _parse_selected_languages(raw_langs)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    db = get_db()
    lec, segments, notes, diagrams = _safe_load_lecture_assets(db, lecture_id)
    if lec is None:
        return jsonify({"error": "Lecture not found."}), 404
    cfg = current_app.config["LEXITRACE_CONFIG"]
    try:
        content, mimetype, ext = export_lecture_bundle(
            serialize_lecture(lec),
            segments,
            notes,
            fmt=fmt,
            selected_only=selected_only,
            diagrams=diagrams,
            languages=langs,
            language=single_lang,
            images_dir=cfg.images_dir,
            storage=_get_media_storage(),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503

    try:
        hist = json.loads(lec["export_history_json"] or "[]")
        if not isinstance(hist, list):
            hist = []
    except Exception:
        hist = []
    hist.append({
        "format": ext,
        "language": single_lang or lec["primary_language"] or "en",
        "selected_only": selected_only,
        "exported_at": utc_now_iso(),
    })
    db.execute(
        "UPDATE lectures SET export_history_json = ?, updated_at = ? WHERE id = ?",
        (json.dumps(hist[-20:]), utc_now_iso(), lecture_id),
    )
    db.commit()

    safe_stem = secure_filename(lec["document_title"] or lec["title"]) or f"lecture_{lecture_id}"
    filename = f"{safe_stem}_lexitrace.{ext}"
    return Response(
        content,
        mimetype=mimetype,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
