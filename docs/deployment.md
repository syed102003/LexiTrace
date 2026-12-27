# LexiTrace Production Deployment & Configuration Guide (`Version 2`)

This guide documents local, Docker, Render Blueprint, and remote GPU worker deployment for LexiTrace (`app/`).

---

## 1. Production Architecture Considerations

1. **Single-Worker Multi-Threaded WSGI:**
   - LexiTrace stores user-submitted LLM API keys (`LEXITRACE_LLM_API_KEY` / Settings input) and Colab worker Bearer tokens **in process memory only** (never persisted to SQLite or browser storage) and executes lecture jobs via `JobRunner` background threads.
   - Always launch Gunicorn with **`--workers 1 --threads 8 --timeout 300`** (already configured in [`app/Dockerfile`](../app/Dockerfile)) so all HTTP requests share the same memory space and background job registry.
2. **Persistent Storage (`LEXITRACE_APPDATA_DIR`):**
   - Stores SQLite (`db/lexitrace.db` in `WAL` mode), uploaded lecture recordings (`uploads/`), pasted note images (`images/`), exported PDFs/Markdown (`exports/`), and rotating logs (`logs/lexitrace.log`).
   - **Must** be backed by a persistent disk volume (Docker volume or Render Persistent Disk at `/data/AppData`) so uploads, saved diagrams, notes, and exports survive container restarts. Ephemeral free-tier instances wipe `/data/AppData` on sleep/restart.
3. **Long-Running Audio & ML Jobs:**
   - Basic serverless functions cannot run multi-minute FFmpeg/Whisper/LLM jobs reliably.
   - Use a persistent web host (`Gunicorn` / `Waitress`) paired with either external LLM synthesis APIs or a remote CUDA GPU worker (`app/colab_worker/LexiTrace_Colab_T4_Worker_v2.ipynb`).
4. **Startup Crash Recovery:**
   - On server startup, [`app/__init__.py`](../app/__init__.py) calls `recover_interrupted_jobs()`, marking stale `queued` or `running` jobs as `interrupted` so users see an actionable **Retry** option instead of a stuck progress bar.

---

## 2. Environment Variables (`app/.env.example`)

Copy `app/.env.example` to `.env` (never commit `.env`):

| Variable | Purpose | Production Guidance |
|---|---|---|
| `LEXITRACE_APPDATA_DIR` | Root for SQLite DB, uploads, images, exports, logs | Mount persistent disk (`/data/AppData` in Linux/Docker; `D:\LexiTrace\AppData` on Windows) |
| `LEXITRACE_SECRET_KEY` | Flask session secret | Set a cryptographically random value in host secrets |
| `LEXITRACE_BACKEND_MODE` | `auto`, `local_gpu`, `local_cpu`, `remote_worker`, `colab_remote`, `sample_stub` | Use `auto` or `remote_worker` for cloud hosts without local GPUs |
| `LEXITRACE_LLM_PROVIDER` | `none`, `gemini`, `claude`, `openai` | Optional default external LLM provider |
| `LEXITRACE_LLM_MODEL` | Model identifier (e.g. `gemini-2.5-flash`) | Match chosen provider |
| `LEXITRACE_LLM_API_KEY` | Provider key | Set as secret env var on host or pass per-session in Settings |
| `LEXITRACE_WORKER_URL` / `LEXITRACE_WORKER_TOKEN` | Remote Colab T4 HTTP worker endpoint & token | Keep secret; never store in SQLite |
| `LEXITRACE_PDF_BROWSER` | Chromium/Edge binary override | Defaults to `/usr/bin/chromium` in Docker |

---

## 3. Docker Compose (Local Persistent Production)

```bash
cd app
docker compose up --build -d
```
- Mounts persistent named volume `lexitrace_appdata` at `/data/AppData`.
- Installs `ffmpeg`, `chromium`, Noto script fonts, and bundled `Caveat`/`Kalam` fonts from `app/static/fonts/`.
- Health endpoint: `GET /api/system` (HTTP `200`).

---

## 4. Render Blueprint Deployment (`render.yaml`)

The repository includes [`render.yaml`](../render.yaml):
- **Runtime:** Docker (`./app/Dockerfile`), context `.`
- **Health Check:** `/api/system`
- **Persistent Disk:** `10 GB` mounted at `/data/AppData` (`LEXITRACE_APPDATA_DIR=/data/AppData`)

> **Important Hosting Note:** Free-tier Render web services do not support persistent disks and spin down after inactivity. Deploying with full restart persistence across lectures, uploads, saved diagrams, and exports requires a Render plan supporting Persistent Disks (Starter or above) or an equivalent persistent VPS / container host with volume storage.
