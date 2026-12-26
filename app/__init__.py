"""LexiTrace Flask application package."""

import logging
import os
from pathlib import Path
from flask import Flask

from .config import AppConfig, VALID_BACKEND_MODES
from .db import close_db, get_app_setting, init_db
from .services.job_runner import JobRunner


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
    app.config["SECRET_KEY"] = os.environ.get("LEXITRACE_SECRET_KEY") or os.urandom(24).hex()
    _configure_logging(app, cfg)

    init_db(cfg.db_path)
    env_mode = os.environ.get("LEXITRACE_BACKEND_MODE", "").strip()
    saved_mode = get_app_setting(cfg.db_path, "backend_mode", "").strip()
    initial_mode = (
        env_mode
        if env_mode in VALID_BACKEND_MODES
        else (saved_mode if saved_mode in VALID_BACKEND_MODES else cfg.backend_mode)
    )
    initial_url = cfg.worker_url or get_app_setting(cfg.db_path, "worker_url", "").strip()

    app.extensions["lexitrace_runner"] = JobRunner(cfg)
    app.extensions["colab_runtime"] = {
        "backend_mode": initial_mode,
        "worker_url": initial_url,
        "worker_token": cfg.worker_token,
    }
    app.teardown_appcontext(close_db)

    from .routes import bp

    app.register_blueprint(bp)
    return app
