# LexiTrace Application Deployment & Configuration Guide (`v0.0.1`)

This guide explains how to run the LexiTrace web application (`app/`) locally, via Docker, or paired with a temporary Google Colab T4 GPU worker.

> **Version Zero Notice:** LexiTrace `v0.0.1` is an early working research-backed release. Generated study notes, equations, diagrams, and translations require human review before academic reliance.

## 1. Runtime Data & Security Isolation

- **Application Code:** `app/`
- **Runtime Data (`LEXITRACE_APPDATA_DIR`):** Stores the SQLite database (`db/lexitrace.db`), uploaded media and 16 kHz mono WAVs (`uploads/`), exported documents (`exports/`), and logs (`logs/lexitrace.log`). Defaults on Windows to `D:\LexiTrace\AppData` (or `/tmp` / configured mount on Linux/Docker).
- **Research Isolation:** Stage A/B/C research datasets, telemetry JSONs, and pinned `frozen_spec.py` constants are strictly separated from user-facing application storage and are never preloaded as default user lectures.
- **Credential Handling:** Bearer tokens for remote GPU workers (`LEXITRACE_WORKER_TOKEN`) are held in process memory only and must never be committed to Git, stored in browser storage, or persisted in SQLite.

## 2. Inference Backends (`LEXITRACE_BACKEND_MODE`)

| Mode | Behaviour | Use Case |
|---|---|---|
| `auto` | Selects `local_gpu` if CUDA + local ML libraries + VRAM are ready; else `remote_worker` if URL + token are configured; else `local_cpu` if local ML packages + RAM suffice; else reports missing runtime clearly | Default local/server setting |
| `local_gpu` | Local CUDA execution (`faster-whisper large-v3`, `Qwen2.5-1.5B`, `NLLB-200`) with CPU fallback warning when CUDA is unavailable | GPU workstations (`>= 6 GiB VRAM`) |
| `local_cpu` | Sequential offline CPU inference | CPU machines with sufficient RAM (note: 16 GB Windows laptops with tight virtual commit space may require Colab T4 instead) |
| `remote_worker` | Sends pre-extracted 16 kHz WAV audio and notes to an authenticated worker server (`app/colab_worker/worker_server.py`) | Local thin client + Google Colab T4 (`app/colab_worker/LexiTrace_Colab_T4_Worker_v2.ipynb`) |
| `sample_stub` | Deterministic offline synthetic lecture fixture | UI testing, CI, environments without ML weights |

## 3. Multilingual Rendering & PDF Export

Supported display and export languages:
1. English (`en` / `eng_Latn`)
2. Hindi (`hi` / `hin_Deva`, Devanagari)
3. Urdu (`ur` / `urd_Arab`, Arabic RTL)
4. Kannada (`kn` / `kan_Knda`)
5. Tamil (`ta` / `tam_Taml`)
6. Malayalam (`ml` / `mal_Mlym`)

PDF generation (`GET /api/lectures/<id>/export?format=pdf`) renders clean single-language study-note HTML/CSS + inline SVG diagrams through headless Microsoft Edge / Google Chrome (`--headless=new --print-to-pdf`), with optional WeasyPrint fallback.
- **Windows:** Auto-detects `msedge.exe` or `chrome.exe`.
- **Linux / Docker:** Uses `/usr/bin/chromium` with Noto font packages configured in `app/Dockerfile`. Override with `LEXITRACE_PDF_BROWSER` if needed.

## 4. Environment Configuration (`app/.env.example`)

Copy `app/.env.example` to `.env` before deployment:
- `LEXITRACE_APPDATA_DIR`: Directory for SQLite DB, media uploads, and exports
- `LEXITRACE_HOST` / `LEXITRACE_PORT`: Web server host (`127.0.0.1`) and port (`5000`)
- `LEXITRACE_SECRET_KEY`: Random production session secret
- `LEXITRACE_BACKEND_MODE`: `auto` | `local_gpu` | `local_cpu` | `remote_worker` | `sample_stub`
- `LEXITRACE_WORKER_URL` / `LEXITRACE_WORKER_TOKEN`: Optional remote Colab T4 / GPU HTTP worker endpoint and Bearer token
- `HF_HOME` / `HF_HUB_CACHE`: Hugging Face weight cache directory
- `LEXITRACE_PDF_BROWSER`: Optional path to Chrome / Edge / Chromium binary
- `LEXITRACE_JOB_STEP_DELAY_SEC`: Background job step delay (`0.15` default)

## 5. Running Locally or via Docker

```bash
# Minimal web + PDF client dependencies
pip install -r app/requirements.txt

# Optional local CPU/GPU ML inference packages
pip install -r app/requirements-ml.txt

# Development launch
python app/run.py

# Windows WSGI launch
waitress-serve --listen=127.0.0.1:5000 app.wsgi:application

# Linux / macOS WSGI launch
gunicorn --bind 0.0.0.0:5000 --workers 2 --threads 4 --timeout 180 app.wsgi:application

# Docker Compose
cd app && docker compose up --build -d
```

- Web UI: `http://localhost:5000`
- System health: `GET /api/system`
- Hardware readiness: `GET /api/hardware`
