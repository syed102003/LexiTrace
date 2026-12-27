"""Production WSGI entrypoint for LexiTrace (Gunicorn / Waitress / container runtimes)."""

from __future__ import annotations

import os
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app

application = create_app()
app = application

if __name__ == "__main__":
    host = os.environ.get("LEXITRACE_HOST", "0.0.0.0")
    port = int(os.environ.get("PORT") or os.environ.get("LEXITRACE_PORT", "8080"))
    application.run(host=host, port=port, debug=False, use_reloader=False)
