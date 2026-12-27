"""LexiTrace Flask application package."""

import logging
import os
from pathlib import Path
import signal
from flask import Flask

from .config import AppConfig, VALID_BACKEND_MODES
from .db import close_db, configure_db_backend, get_app_setting, init_db, recover_interrupted_jobs
from .services.job_runner import JobRunner
from .services.storage import build_media_storage


class _NonLockingRotatingFileHandler(logging.Handler):
    """Append-and-close file log handler avoiding persistent file locks on Windows."""

    def __init__(self, log_path: Path, max_bytes: int = 2 * 1024 * 1024) -> None:
        super().__init__(level=logging.INFO)
        self.log_path = log_path
        self.max_bytes = max_bytes

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record) + "\n"
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            if self.log_path.exists() and self.log_path.stat().st_size >= self.max_bytes:
                backup = self.log_path.with_suffix(".log.1")
                if backup.exists():
                    backup.unlink()
                self.log_path.rename(backup)
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(msg)
        except OSError:
            pass


def _configure_logging(app: Flask, cfg: AppConfig) -> None:
    log_path = cfg.logs_dir / "lexitrace.log"
    if not any(
        isinstance(h, _NonLockingRotatingFileHandler) and h.log_path == log_path
        for h in app.logger.handlers
    ):
        handler = _NonLockingRotatingFileHandler(log_path)
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


def create_app(config: AppConfig | None = None) -> Flask:
    """Application factory creating an isolated Flask + SQLite LexiTrace instance."""
    app_dir = Path(__file__).resolve().parent
    cfg = config or AppConfig.from_env()
    cfg.ensure_directories()

    app = Flask(
        __name__,
        template_folder=str(app_dir / "templates"),
        static_folder=str(app_dir / "static"),
    )
    app.config["LEXITRACE_CONFIG"] = cfg
    app.config["MAX_CONTENT_LENGTH"] = cfg.max_upload_bytes
    app.config["JSON_AS_ASCII"] = False
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    if cfg.is_render or cfg.is_cloud_run:
        app.config["SESSION_COOKIE_SECURE"] = True
    secret_env = os.environ.get("LEXITRACE_SECRET_KEY", "").strip()
    app.config["SECRET_KEY"] = secret_env or os.urandom(24).hex()
    _configure_logging(app, cfg)
    if (cfg.is_cloud_run or cfg.is_render) and not secret_env:
        app.logger.warning("Running on hosted PaaS without LEXITRACE_SECRET_KEY; generated ephemeral session key.")
    if (cfg.is_cloud_run or cfg.is_render) and not getattr(cfg, "credentials_encryption_key", ""):
        app.logger.warning(
            "Running on hosted PaaS without LEXITRACE_CREDENTIALS_ENCRYPTION_KEY; BYOK credential persistence will fail closed."
        )

    configure_db_backend(cfg)
    init_db(cfg.db_path)
    recover_interrupted_jobs(cfg.db_path)
    storage = build_media_storage(cfg)
    app.extensions["media_storage"] = storage
    if cfg.is_render and (cfg.db_backend == "sqlite" or not storage.is_cloud):
        app.logger.warning(
            "Render container detected with db_backend=%s, storage=%s; configure PostgreSQL + S3/B2 for persistent data.",
            cfg.db_backend,
            getattr(storage, "backend_name", "local"),
        )

    if os.environ.get("K_SERVICE") or os.environ.get("RENDER") or os.environ.get("RENDER_SERVICE_ID"):
        try:
            prev_sigterm = signal.getsignal(signal.SIGTERM)

            def _on_sigterm(signum, frame):
                try:
                    recover_interrupted_jobs(cfg.db_path)
                except Exception:
                    pass
                if callable(prev_sigterm) and prev_sigterm is not _on_sigterm:
                    prev_sigterm(signum, frame)

            signal.signal(signal.SIGTERM, _on_sigterm)
        except (ValueError, OSError):
            pass
    env_mode = os.environ.get("LEXITRACE_BACKEND_MODE", "").strip()
    saved_mode = get_app_setting(cfg.db_path, "backend_mode", "").strip()
    initial_mode = (
        env_mode
        if env_mode in VALID_BACKEND_MODES
        else (saved_mode if saved_mode in VALID_BACKEND_MODES else cfg.backend_mode)
    )
    initial_url = cfg.worker_url or get_app_setting(cfg.db_path, "worker_url", "").strip()
    from .services.llm_providers import DEFAULT_LLM_MODELS, VALID_LLM_PROVIDERS

    saved_llm_prov = get_app_setting(cfg.db_path, "llm_provider", "").strip().lower()
    env_llm_prov = os.environ.get("LEXITRACE_LLM_PROVIDER", "").strip().lower()
    initial_llm_prov = (
        env_llm_prov
        if env_llm_prov in VALID_LLM_PROVIDERS
        else (saved_llm_prov if saved_llm_prov in VALID_LLM_PROVIDERS else cfg.llm_provider)
    )
    saved_llm_model = get_app_setting(cfg.db_path, "llm_model", "").strip()
    initial_llm_model = (
        os.environ.get("LEXITRACE_LLM_MODEL", "").strip()
        or saved_llm_model
        or DEFAULT_LLM_MODELS.get(initial_llm_prov, "")
    )
    initial_llm_temp = float(get_app_setting(cfg.db_path, "llm_temperature", str(cfg.llm_temperature)) or cfg.llm_temperature)
    initial_llm_tokens = int(get_app_setting(cfg.db_path, "llm_output_limit", str(cfg.llm_max_output_tokens)) or cfg.llm_max_output_tokens)
    initial_llm_sup = get_app_setting(cfg.db_path, "llm_include_supplements", "1" if cfg.llm_include_supplements else "0") in {"1", "true", "yes"}

    app.extensions["lexitrace_runner"] = JobRunner(cfg)
    app.extensions["colab_runtime"] = {
        "backend_mode": initial_mode,
        "worker_url": initial_url,
        "worker_token": cfg.worker_token,
    }
    app.extensions["llm_runtime"] = {
        "provider": initial_llm_prov,
        "model": initial_llm_model,
        "api_key": cfg.llm_api_key,
        "temperature": initial_llm_temp,
        "max_output_tokens": initial_llm_tokens,
        "include_optional_supplements": initial_llm_sup,
    }
    app.teardown_appcontext(close_db)

    from .routes import bp

    app.register_blueprint(bp)
    return app
