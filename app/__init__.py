"""LexiTrace Flask application package."""

from pathlib import Path
from flask import Flask

from .config import AppConfig
from .db import close_db, init_db
from .services.job_runner import JobRunner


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

    init_db(cfg.db_path)
    app.extensions["lexitrace_runner"] = JobRunner(cfg)
    app.extensions["colab_runtime"] = {
        "backend_mode": cfg.backend_mode,
        "worker_url": cfg.worker_url,
        "worker_token": cfg.worker_token,
    }
    app.teardown_appcontext(close_db)

    from .routes import bp

    app.register_blueprint(bp)
    return app
