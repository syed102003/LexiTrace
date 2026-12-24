"""Local development server runner for LexiTrace."""

import os
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app


def main() -> None:
    host = os.environ.get("LEXITRACE_HOST", "127.0.0.1")
    port = int(os.environ.get("LEXITRACE_PORT", "5000"))
    app = create_app()
    app.run(host=host, port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
