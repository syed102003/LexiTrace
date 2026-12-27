# LexiTrace Production Deployment & Configuration Guide (`Version 2`)

This guide documents **Google Cloud Run** deployment (lowest-cost / Always-Free-aligned serverless architecture), local Docker Compose, Render Blueprint, and optional Colab GPU worker attachment for LexiTrace (`app/`).

---

## 1. Google Cloud Run Architecture (Near-₹0 Target)

```mermaid
flowchart LR
    U[Browser / Worldwide HTTPS User] -->|HTTPS <= 32 MB API| CR[Google Cloud Run Service<br/>Flask + Gunicorn 1w x 8t + Chromium + FFmpeg<br/>min-instances=0, --no-cpu-throttling]
    U -->|Direct V4 Signed PUT > 25 MB| GCS[(Google Cloud Storage<br/>Always Free 5 GB US region<br/>uploads/ + images/)]
    CR -->|Read / Write / Signed URLs| GCS
    CR -->|Persistent Records| FS[(Google Cloud Firestore Native<br/>Always Free 1 GiB, 50k reads/day, 20k writes/day)]
    CR -->|Audio ASR + Notes + HI/UR Translation| GEM[Google Gemini API<br/>gemini-2.5-flash]
    CR -.->|Optional Frozen Research Mode| COL[Remote Colab T4 Worker<br/>Faster-Whisper + Qwen2.5 + NLLB-200]
```

### Why This Architecture Is Used for Cloud Run
1. **Stateless Container + Persistent Managed Storage:** Cloud Run containers use in-memory temporary disk (`/tmp`). Storing SQLite or uploads inside the container loses data on restart and risks OOM kills. Setting `LEXITRACE_DB_BACKEND=auto` (resolving to `firestore` on Cloud Run) and `LEXITRACE_GCS_BUCKET` persists all lectures, notes, transcripts, diagrams, uploaded audio/video, and note images outside the container.
2. **Bypassing Cloud Run's `32 MB` Request Cap:** Requests above `25 MB` (when GCS is enabled) automatically request a V4 Signed `PUT` URL via `POST /api/lectures/upload-url`, upload straight from browser to GCS, and complete registration via `POST /api/lectures/upload-complete`.
3. **Background Jobs (`JobRunner`) Without Paid Worker VMs:** LexiTrace runs 10-stage pipelines via background threads and stores user-entered API keys in memory. Launching Cloud Run with **`--min-instances=0 --max-instances=1 --no-cpu-throttling`** scales to zero (`₹0` idle) while keeping CPU allocated while requests/UI polling are active. Note that `--no-cpu-throttling` **does not guarantee** job completion if a container scales down or receives `SIGTERM` (Cloud Run gives `10s` before `SIGKILL`). On `SIGTERM`, LexiTrace invokes `recover_interrupted_jobs()` and chains Gunicorn's shutdown handler so interrupted jobs surface a clean **Retry** button. For guaranteed unattended multi-minute jobs without an open browser tab, migrate `JobRunner` to **Cloud Run Jobs** (which shares the same `240,000` vCPU-s / `450,000` GiB-s Always Free pool).
4. **Zero-GPU AI Processing (`cloud_api`):** When no local GPU or Colab worker is attached and a Gemini API key is configured, `auto` / `cloud_api` mode uses Gemini multimodal audio transcription (`generateContent` inline or Gemini Files API), Gemini study-note synthesis, and Gemini Hindi/Urdu translation.
5. **Containerized Headless PDF Export:** `app/services/pdf_exporter.py` launches Debian `chromium` with `--no-sandbox --disable-dev-shm-usage`, embeds base64 SIL-OFL handwriting fonts (`Caveat`, `Kalam`), and reads pasted note images directly from GCS.

---

## 2. Google Cloud Services, Free-Tier Allowances & Cost Risks

> **Critical Billing Warning:** Google Cloud **Budget Alerts notify you by email—they are NOT hard spending caps.** Services continue billing past Always Free limits unless disabled or deleted.

| Service | Configuration | Always Free Allowance (per Billing Account) | Cost Risks to Watch |
|---|---|---|---|
| **Cloud Run** | `us-central1`, `1 vCPU`, `2 GiB` (for Chromium + FFmpeg), `--min-instances=0`, `--max-instances=1`, `--no-cpu-throttling`, `--timeout=900` | Instance-based (`--no-cpu-throttling`): `240,000` vCPU-s, `450,000` GiB-s, zero request fee; `1 GiB` NA outbound internet egress/mo *(request-based `--cpu-throttling` uses a separate `180k` vCPU-s / `360k` GiB-s / `2M` requests pool)* | `--no-cpu-throttling` bills continuously while the container stays warm (~15 min idle window after the last request), drawing faster from the `450k` GiB-s pool at `2 GiB` RAM (`2x` GiB-s/sec). Excess outbound PDF/egress traffic beyond `1 GiB/mo` is billed pay-as-you-go. |
| **Cloud Firestore (Native)** | `nam5` or `us-central1` | `1 GiB` storage, `50,000` reads/day, `20,000` writes/day, `20,000` deletes/day, `10 GiB` egress/mo | Exceeding daily ops or enabling automated backups/PITR incurs pay-as-you-go charges. |
| **Cloud Storage** | Regional bucket in `us-central1` (`Standard` class) | `5 GB-months`, `5,000` Class A ops, `50,000` Class B ops, `100 GB` NA egress/mo | Do NOT use Multi-Region (`US`) or non-US regions (`asia-south1`), which lack the `5 GB` Always Free storage tier. Deleting old lectures frees GCS blobs automatically. |
| **Artifact Registry** | Docker repo in `us-central1` | `0.5 GB` (`512 MB`) storage/mo | **Important:** Our `python:3.11-slim` + `chromium` + `ffmpeg` container image (even with unused `fonts-noto-cjk` omitted) still exceeds `512 MB` compressed, incurring ~**\$0.03–\$0.08/month** (`~₹3–₹7/month`) per retained image at `\$0.10/GiB/month`. Add a cleanup policy keeping only the latest 1–2 tags and keep Vulnerability Scanning **disabled**. |
| **Cloud Build** | Default `e2-standard-2` pool | `2,500` build-minutes/mo | Only charges if custom machine pools or >2,500 min/mo are used. |
| **Secret Manager** | Optional (`--set-secrets`) | `6` active secret versions, `10,000` access ops/mo | Keep <= 6 secret versions (`GEMINI_API_KEY`, `LEXITRACE_SECRET_KEY`). |
| **Gemini API** | `gemini-2.5-flash` (Google AI Studio key) | Free tier rate-limited quota; pay-as-you-go if billing linked in AI Studio | Heavy 60-min video audio uploads on a paid AI Studio key incur per-token input/output charges. |

*(Cloud SQL is deliberately **not** used because it has no Always Free tier after 30-day/\$300 trial expiration.)*

---

## 3. Environment Variables (`app/.env.example`)

| Variable | Cloud Run Value | Purpose |
|---|---|---|
| `PORT` / `LEXITRACE_PORT` | `8080` (injected by Cloud Run) | Bound HTTP port (`0.0.0.0:$PORT`) |
| `LEXITRACE_DB_BACKEND` | `auto` (resolves to `firestore` when `K_SERVICE` + project set) | `sqlite` locally; `firestore` on Cloud Run |
| `LEXITRACE_FIRESTORE_PROJECT` | `<YOUR_GCP_PROJECT_ID>` | Explicit GCP project ID for Firestore |
| `LEXITRACE_GCS_BUCKET` | `<YOUR_GCS_BUCKET_NAME>` | Persistent GCS bucket for uploads & note images |
| `LEXITRACE_SIGNER_SERVICE_ACCOUNT` | `<SA_EMAIL>` (optional if metadata email resolves) | Service account for GCS V4 Signed URLs via IAM `signBlob` |
| `LEXITRACE_SECRET_KEY` | Secret (`>= 32` random hex bytes) | Flask session signing key |
| `LEXITRACE_BACKEND_MODE` | `auto` | Uses `cloud_api` on Cloud Run, or remote Colab worker if set |
| `LEXITRACE_LLM_PROVIDER` | `gemini` | Default zero-GPU Cloud LLM provider |
| `LEXITRACE_LLM_MODEL` | `gemini-2.5-flash` | Gemini model ID |
| `LEXITRACE_LLM_API_KEY` | Secret (from Google AI Studio) | Server-side Gemini API key (or omit to let users enter per-session in Settings) |
| `LEXITRACE_PDF_BROWSER` | `/usr/bin/chromium` | Pre-set in `app/Dockerfile` |
| `LEXITRACE_APPDATA_DIR` | `/tmp/lexitrace_appdata` | Ephemeral working dir for temp audio/PDF conversion (auto-cleaned) |

---

## 4. Exact Google Cloud Run Setup & Deployment Commands

> Run these manually after authenticating `gcloud` on your machine (`gcloud auth login`). Never run against a billing account without reviewing the budget alert step first.

### Step 1: Project, Billing Budget Alert, and Required APIs
```bash
export PROJECT_ID="lexitrace-prod"          # Replace with your globally unique project ID
export REGION="us-central1"                 # Required for Cloud Run / GCS / Firestore Always Free alignment
export BUCKET_NAME="${PROJECT_ID}-media"
export SA_NAME="lexitrace-runner"
export SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud config set project "$PROJECT_ID"
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  firestore.googleapis.com \
  storage.googleapis.com \
  secretmanager.googleapis.com \
  iamcredentials.googleapis.com
```
*Configure a billing budget alert immediately in **Cloud Console -> Billing -> Budgets & alerts** (e.g., `₹100` / `$2` monthly threshold with alerts at `50%`, `90%`, `100%`).*

### Step 2: Create Always-Free-Aligned Firestore, GCS Bucket & CORS
```bash
# 1. Firestore Native mode database in us-central1 (1 GiB Always Free)
gcloud firestore databases create --location="$REGION" --type=firestore-native

# 2. GCS Regional bucket in us-central1 (5 GB Always Free)
gcloud storage buckets create "gs://${BUCKET_NAME}" --location="$REGION" --uniform-bucket-level-access

# 3. Allow browser direct V4 Signed PUT uploads (>25 MB files) via CORS
cat > /tmp/gcs_cors.json <<'EOF'
[
  {
    "origin": ["*"],
    "method": ["GET", "PUT", "HEAD", "OPTIONS"],
    "responseHeader": ["Content-Type", "Content-Length"],
    "maxAgeSeconds": 3600
  }
]
EOF
gcloud storage buckets update "gs://${BUCKET_NAME}" --cors-file=/tmp/gcs_cors.json
```
*(After Cloud Run gives your exact `https://*.run.app` URL, restrict `"origin"` in `gcs_cors.json` to that exact HTTPS origin.)*

### Step 3: Service Account & Least-Privilege IAM Permissions
```bash
gcloud iam service-accounts create "$SA_NAME" --display-name="LexiTrace Cloud Run Runtime"

# Firestore read/write
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/datastore.user"

# GCS bucket object access
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET_NAME}" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/storage.objectAdmin"

# Allow Cloud Run service account to sign V4 GCS upload/read URLs without JSON keyfiles
gcloud iam service-accounts add-iam-policy-binding "$SA_EMAIL" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/iam.serviceAccountTokenCreator"
```

### Step 4: Store Secrets & Create Cleanup-Managed Artifact Registry Repo
```bash
# Store Flask secret key & Gemini API key in Secret Manager (within 6-version Always Free allowance)
python3 -c "import secrets; print(secrets.token_hex(32), end='')" | \
  gcloud secrets create LEXITRACE_SECRET_KEY --data-file=-

printf '%s' "YOUR_GEMINI_API_KEY" | \
  gcloud secrets create LEXITRACE_LLM_API_KEY --data-file=-

gcloud secrets add-iam-policy-binding LEXITRACE_SECRET_KEY \
  --member="serviceAccount:${SA_EMAIL}" --role="roles/secretmanager.secretAccessor"
gcloud secrets add-iam-policy-binding LEXITRACE_LLM_API_KEY \
  --member="serviceAccount:${SA_EMAIL}" --role="roles/secretmanager.secretAccessor"

# Artifact Registry repository (prune old images so storage stays minimal)
gcloud artifacts repositories create lexitrace-repo \
  --repository-format=docker --location="$REGION"
```

### Step 5: Build Image & Deploy to Cloud Run
```bash
IMAGE_URI="${REGION}-docker.pkg.dev/${PROJECT_ID}/lexitrace-repo/lexitrace:v2"

# Build from repository root using app/Dockerfile (Cloud Build config or temporary cloudbuild.yaml)
gcloud builds submit --tag "$IMAGE_URI" --dockerfile=app/Dockerfile . || \
  gcloud builds submit --config /dev/stdin . <<EOF
steps:
- name: 'gcr.io/cloud-builders/docker'
  args: ['build', '-f', 'app/Dockerfile', '-t', '${IMAGE_URI}', '.']
images: ['${IMAGE_URI}']
EOF

gcloud run deploy lexitrace \
  --image="$IMAGE_URI" \
  --region="$REGION" \
  --platform=managed \
  --allow-unauthenticated \
  --service-account="$SA_EMAIL" \
  --port=8080 \
  --cpu=1 \
  --memory=2Gi \
  --min-instances=0 \
  --max-instances=1 \
  --concurrency=20 \
  --timeout=900 \
  --no-cpu-throttling \
  --set-env-vars="LEXITRACE_DB_BACKEND=firestore,LEXITRACE_FIRESTORE_PROJECT=${PROJECT_ID},LEXITRACE_GCS_BUCKET=${BUCKET_NAME},LEXITRACE_SIGNER_SERVICE_ACCOUNT=${SA_EMAIL},LEXITRACE_BACKEND_MODE=auto,LEXITRACE_LLM_PROVIDER=gemini,LEXITRACE_LLM_MODEL=gemini-2.5-flash" \
  --set-secrets="LEXITRACE_SECRET_KEY=LEXITRACE_SECRET_KEY:latest,LEXITRACE_LLM_API_KEY=LEXITRACE_LLM_API_KEY:latest"
```
Verify startup after deployment:
```bash
SERVICE_URL=$(gcloud run services describe lexitrace --region="$REGION" --format='value(status.url)')
curl -fsS "${SERVICE_URL}/healthz"
```

---

## 5. Updating, Redeploying & Backup/Recovery

- **Redeploying future versions:** Rebuild and redeploy the updated `main` commit using Step 5, then delete older image digests in Artifact Registry to avoid storage accumulation:
  ```bash
  gcloud artifacts docker images list "${REGION}-docker.pkg.dev/${PROJECT_ID}/lexitrace-repo/lexitrace" --include-tags
  gcloud artifacts docker images delete "${REGION}-docker.pkg.dev/${PROJECT_ID}/lexitrace-repo/lexitrace@sha256:<OLD_DIGEST>" --quiet
  ```
- **Backing up Firestore & Cloud Storage:**
  - Export Firestore collections into your existing GCS bucket (`gcloud firestore export gs://${BUCKET_NAME}/backups/$(date +%F)` — note small Class A/storage usage).
  - Sync GCS uploads/images locally for archive: `gcloud storage rsync -r "gs://${BUCKET_NAME}/uploads" ./backup_uploads` and `./backup_images`.
  - Restore Firestore from export if needed: `gcloud firestore import gs://${BUCKET_NAME}/backups/<DATE>`.

---

## 6. Local Docker Compose & Legacy Render Blueprint

- **Docker Compose (`app/docker-compose.yml`):** Mounts named volume `lexitrace_appdata` at `/data/AppData` (`LEXITRACE_DB_BACKEND=sqlite`) on port `5000`:
  ```bash
  cd app
  docker compose up --build -d
  ```
- **Render (`render.yaml`):** Kept for reference; free-tier Render services lack persistent disks and wipe local SQLite/uploads on sleep.
