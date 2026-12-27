# LexiTrace Version 2 — Genuinely Free Render Deployment Guide (Zero Credit Card)

This guide runs **LexiTrace Version 2** cleanly on **Render Free** without attaching a credit card, without ephemeral SQLite data loss, and without altering the existing Cloud Run (`Firestore + GCS`) implementation.

---

## 1. Architecture Overview (Zero Credit Card)

| Layer | Service | Why It Fits Without a Credit Card | Verified Limits & Retention Caveats |
|---|---|---|---|
| **Web Service & Docker Runtime** | **Render Free Web Service** (`plan: free`) | No card required at signup. Runs [`app/Dockerfile`](../app/Dockerfile) via [`render.yaml`](../render.yaml). | **512 MB RAM**, **0.1 CPU**, `750` instance-hrs/mo, `5 GB/mo` Hobby outbound bandwidth (service suspends until next month if exceeded without a card; if a card is added, bandwidth overages bill at `$0.15/GB`). Spins down after **15 min** inactivity (`~30–60s` cold start). Local disk (`/tmp`) is **ephemeral**. |
| **Persistent Relational Database** | **Neon Free Postgres** (`LEXITRACE_DB_BACKEND=postgres`) | No credit card required; speaks standard PostgreSQL via [`app/postgres_db.py`](../app/postgres_db.py). | **1 GB** storage, `100` CU-hrs/mo, `5 GB/mo` transfer, `6-hour` PITR history (no long-term automated offsite backups). Compute scales to zero after **5 min** idle and **auto-wakes on next query** (unlike Render Free Postgres, which deletes permanently after **30 days**, and Supabase Free, which pauses projects after **7 days** of inactivity). Exceeding free quotas pauses/throttles queries until reset or cleanup (`$0` without a card). |
| **Persistent Object Storage** | **Backblaze B2 Free Tier** (`S3MediaStorage`) | No credit card required; S3-compatible V4 presigned `PUT`/`GET` URLs via [`app/services/storage.py`](../app/services/storage.py). | **10 GB** permanently free storage; free egress up to **3× average monthly storage** (`1 GB/day` free cap can apply on un-upgraded accounts). *Note: Completely unused free accounts remain subject to standard provider inactivity/ToS policies—keep periodic exports.* |
| **AI Processing (`cloud_api`)** | **Google Gemini API** (`gemini-2.5-flash`) | Free AI Studio API key needs no GCP billing card; replaces local `faster-whisper` + `Qwen` + `NLLB`. | Subject to AI Studio free-tier RPM/TPM/daily quotas and file upload payload constraints (overages return HTTP `429` rate-limit errors unless linked to a paid AI Studio billing account). |
| **Low-RAM PDF Export** | **WeasyPrint** (`LEXITRACE_PDF_BACKEND=weasyprint`) | Installed inside Docker (~`30–50 MB` RAM) with Pango/HarfBuzz + bundled `Caveat` & `Kalam` fonts + Noto Devanagari/Urdu fallback. | Prevents Headless Chromium OOM (`Exit 137`) inside Render's `512 MB` RAM ceiling. *(Cloud Run keeps Chromium on `2 GiB` RAM.)* |

> **Why Render Free Postgres & Cloudflare R2 are NOT used:**
> - **Render Free Postgres** expires **30 days** after creation and permanently deletes data after a 14-day grace period.
> - **Cloudflare R2** requires a credit/debit card on file even for its `10 GB` free tier.
> - **Supabase Free Storage** is an alternative (`500 MB` DB + `1 GB` storage, no card), **but** limits single uploaded files to **`50 MB` max** and pauses the project after **7 days** of inactivity.

---

## 2. Step-by-Step Zero-Card Provisioning

### Step 1: Create Neon Free PostgreSQL Database
1. Sign up at `https://neon.tech` (**no credit card required**).
2. Create a project (e.g. `lexitrace-v2`, region closest to your Render region such as **AWS US East (Ohio / N. Virginia)** or **Oregon**).
3. Copy the pooled or direct **Connection String** (`postgresql://...?sslmode=require`).
4. This becomes `DATABASE_URL` in Render. LexiTrace automatically runs schema creation and migrations on startup via `init_db()`.

### Step 2: Create Backblaze B2 Bucket & CORS Rule (S3-Compatible)
1. Sign up at `https://www.backblaze.com/cloud-storage` (**no credit card required** for the 10 GB Free tier).
2. Create a **Private** bucket (e.g. `lexitrace-v2-media`), and note:
   - **S3 Endpoint** (e.g. `https://s3.us-west-004.backblazeb2.com`) → `LEXITRACE_S3_ENDPOINT_URL`
   - **Region** (e.g. `us-west-004`, middle segment of endpoint) → `LEXITRACE_S3_REGION`
   - **Bucket Name** → `LEXITRACE_S3_BUCKET`
3. Under **App Keys → Add a New Application Key**, create a key scoped to that bucket (Read + Write) and note:
   - `keyID` → `LEXITRACE_S3_ACCESS_KEY_ID`
   - `applicationKey` → `LEXITRACE_S3_SECRET_ACCESS_KEY`
4. Enable **CORS** on the bucket so browser >25 MB uploads (`PUT` presigned URLs) succeed directly from your Render HTTPS URL:
   - In Backblaze B2 **Bucket Settings → CORS Rules**, set B2 CORS via S3 API or CLI (`AllowedOrigins: ["https://<your-render-service>.onrender.com"]`, `AllowedMethods: ["GET", "PUT", "HEAD"]`, `AllowedHeaders: ["*"]`).

### Step 3: End-User AI Keys (BYOK Model)
1. Each end user creates their own free/paid Google AI Studio Gemini API key at `https://aistudio.google.com/apikey` and saves it inside the app under **Settings → AI Provider**.
2. End users **never** need Render, Neon, Backblaze, or server encryption credentials.
3. Keep `LEXITRACE_ALLOW_SHARED_LLM_FALLBACK=0` in production so no shared developer `LEXITRACE_LLM_API_KEY` is ever billed or silently used as a fallback. Keep any existing shared `LEXITRACE_LLM_API_KEY` in place only until live BYOK verification passes, then delete it from Render Environment.

### Step 4: Deploy a Separate Service on Render Free (`render.yaml`)
1. **Protect any existing `v0.0.1` Render service:** Create `lexitrace-v2` as a **separate** Web Service / Blueprint (do not overwrite an existing `v0.0.1` service unless approved, and ensure any `v0.0.1` service has **Auto-Deploy** disabled if it watches `main`).
2. In Render Dashboard, connect `https://github.com/syed102003/LexiTrace` (`main` branch) via **New → Blueprint** using [`render.yaml`](../render.yaml):
   - Service Name: `lexitrace-v2`
   - Runtime: **Docker** (`./app/Dockerfile`, context `.`)
   - Plan: **Free** (do not attach a Render persistent disk)
   - Health Check Path: `/healthz`
3. Configure the secret/external environment variables (`sync: false` in [`render.yaml`](../render.yaml)):
   - `DATABASE_URL` = Neon Postgres URL (`postgresql://...?sslmode=require`)
   - `LEXITRACE_S3_BUCKET` = Backblaze B2 bucket name
   - `LEXITRACE_S3_ENDPOINT_URL` = e.g. `https://s3.us-west-004.backblazeb2.com`
   - `LEXITRACE_S3_REGION` = e.g. `us-west-004`
   - `LEXITRACE_S3_ACCESS_KEY_ID` = B2 keyID
   - `LEXITRACE_S3_SECRET_ACCESS_KEY` = B2 applicationKey
   - `LEXITRACE_SECRET_KEY` = stable random session secret (`generateValue: true` in `render.yaml`)
   - `LEXITRACE_CREDENTIALS_ENCRYPTION_KEY` = stable 32+ character server secret for AES-256-GCM BYOK encryption at rest (`generateValue: true` in `render.yaml`, or `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`). **Keep this value unchanged across deployments** — changing or clearing it invalidates previously stored user API keys.
   - `LEXITRACE_REQUIRE_AUTH` = `"1"` (enforces per-user accounts and lecture/credential isolation on Render)
   - `LEXITRACE_ALLOW_SHARED_LLM_FALLBACK` = `"0"` (ensures missing user credentials never fall back to any shared developer key)
   - `LEXITRACE_LLM_API_KEY` = optional during staged rollout; delete once live BYOK verification passes.

---

## 4. Interview & Live Demonstration Checklist

- **Default operating cost (`$0`):** Keep `lexitrace-v2` on Render **Free**, accepting 15-minute sleep and `~30–60s` cold starts.
- **Before an important interview:**
  1. Optionally upgrade `lexitrace-v2` temporarily to Render **Starter** (`always-on`, no cold starts) inside Render Dashboard → Settings → Instance Type, and confirm `LEXITRACE_CREDENTIALS_ENCRYPTION_KEY` and `LEXITRACE_SECRET_KEY` remain untouched.
  2. Open `https://lexitrace-v2.onrender.com`, sign into your demo account (or create a clean interview account), verify **Settings → AI Provider → Test Key** succeeds, and pre-load/verify one short lecture.
  3. After the interview concludes, downgrade `lexitrace-v2` back to **Free** so no recurring hosting charges accumulate.

---

## 3. Known Free-Tier Limitations & Overage Behavior

- **512 MB RAM / 0.1 CPU ceiling:**
  - `WeasyPrint` (`LEXITRACE_PDF_BACKEND=weasyprint`) + `--threads 4` must remain enabled on Render Free so PDF export does not trigger Chromium OOM (`Exit 137`).
  - Very large raw video files (`>100–150 MB` or 60-min `1080p` videos) require server-side `ffmpeg` extraction (`0.1` shared CPU, `120–180s` subprocess timeouts) and temporary `/tmp` scratch space; prefer **audio uploads (`.mp3` / `.m4a` / `.wav`) or concise lectures (`<= 25–30 min`)** on the free plan.
  - YouTube/URL ingestion (`yt-dlp`) depends on public reachability from Render's IP and `/tmp` scratch headroom.
- **No guaranteed unattended background jobs:** Render Free spins down after **15 minutes** without HTTP requests. Keep the browser tab open (UI polling keeps traffic active); if Render restarts or spins down mid-job, `recover_interrupted_jobs()` marks the job `interrupted` and the UI offers **Retry**.
- **No local GPU/CPU ML models (`faster-whisper` / `Qwen` / `NLLB`):** Disabled on Render Free (`cloud_api` Gemini mode or external Colab `remote_worker` only).
- **Daily/monthly quotas & overage handling:** Keep workspaces without a credit card where possible (Render suspends at `5 GB/mo` or `750` hrs rather than billing, though adding a card enables `$0.15/GB` bandwidth overage billing; Neon caps at `1 GB` / `100 CU-hrs/mo`; Backblaze B2 offers **Caps & Alerts** for `10 GB` storage / daily download caps; Gemini AI Studio rejects over-quota bursts unless linked to billing). Always export important study notes (`PDF`/`Markdown`/`JSON`) as local backups.
