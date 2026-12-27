"""Isolated application configuration storing runtime data under D:\\LexiTrace\\AppData."""

from dataclasses import dataclass
import os
from pathlib import Path
import tempfile

DEFAULT_APPDATA_ROOT = (
    Path(r"D:\LexiTrace\AppData")
    if os.name == "nt"
    else Path(tempfile.gettempdir()) / "lexitrace_appdata"
)

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov"}
ALLOWED_MEDIA_EXTENSIONS = ALLOWED_AUDIO_EXTENSIONS | ALLOWED_VIDEO_EXTENSIONS
ALLOWED_URL_SCHEMES = {"http", "https"}
VALID_BACKEND_MODES = (
    "sample_stub",
    "auto",
    "cloud_api",
    "local_cpu",
    "local_gpu",
    "remote_worker",
    "colab_remote",
)

SUPPORTED_LANGUAGES: dict[str, dict[str, str]] = {
    "en": {
        "key": "en",
        "name": "English",
        "native_name": "English",
        "nllb_code": "eng_Latn",
        "dir": "ltr",
        "script": "Latin",
    },
    "hi": {
        "key": "hi",
        "name": "Hindi",
        "native_name": "हिन्दी",
        "nllb_code": "hin_Deva",
        "dir": "ltr",
        "script": "Devanagari",
    },
    "ur": {
        "key": "ur",
        "name": "Urdu",
        "native_name": "اردو",
        "nllb_code": "urd_Arab",
        "dir": "rtl",
        "script": "Arabic",
    },
    "kn": {
        "key": "kn",
        "name": "Kannada",
        "native_name": "ಕನ್ನಡ",
        "nllb_code": "kan_Knda",
        "dir": "ltr",
        "script": "Kannada",
    },
    "ta": {
        "key": "ta",
        "name": "Tamil",
        "native_name": "தமிழ்",
        "nllb_code": "tam_Taml",
        "dir": "ltr",
        "script": "Tamil",
    },
    "ml": {
        "key": "ml",
        "name": "Malayalam",
        "native_name": "മലയാളം",
        "nllb_code": "mal_Mlym",
        "dir": "ltr",
        "script": "Malayalam",
    },
}

DEFAULT_PRIMARY_LANGUAGE = "en"
DEFAULT_TRANSLATION_LANGUAGES = ("hi", "ur")
ALL_TRANSLATION_LANGUAGES = ("hi", "ur", "kn", "ta", "ml")

NOTE_TEMPLATES: dict[str, dict[str, str]] = {
    "auto": {
        "key": "auto",
        "label": "Auto-Detect Best Structure",
        "description": "Adapts sections automatically to theory, numerical solutions, algorithms, or mixed lectures.",
    },
    "general": {
        "key": "general",
        "label": "General Study Notes",
        "description": "Clear topic headings, definitions, explanations, examples, and key takeaways.",
    },
    "detailed_theory": {
        "key": "detailed_theory",
        "label": "Detailed Theory Notes",
        "description": "Deep conceptual definitions, principles, comparisons, examples, and exam caveats.",
    },
    "numerical_solutions": {
        "key": "numerical_solutions",
        "label": "Numerical Solutions",
        "description": "Problem statements, given values, formulas, step-by-step calculations, tables, and final answers.",
    },
    "algorithm_notes": {
        "key": "algorithm_notes",
        "label": "Algorithm Notes",
        "description": "Purpose, inputs/outputs, step-by-step procedure, trace examples, and supported complexity notes.",
    },
    "exam_revision": {
        "key": "exam_revision",
        "label": "Exam Revision Notes",
        "description": "High-yield definitions, key differences, quick tips, common mistakes, and revision checklist.",
    },
    "formula_sheet": {
        "key": "formula_sheet",
        "label": "Formula & Concept Sheet",
        "description": "Core equations, symbol definitions, units, assumptions, and quick reference callouts.",
    },
    "concept_map": {
        "key": "concept_map",
        "label": "Concept Map / Visual Notes",
        "description": "Topic hierarchy paired with editable concept maps, process flows, and comparison blocks.",
    },
}

CALLOUT_PRESETS = (
    "Quick Tip",
    "Important",
    "Remember",
    "Key Concept",
    "Warning",
    "Example",
    "Definition",
    "Exam Tip",
    "Formula",
    "Note",
)

DIAGRAM_TYPES = (
    "concept_map",
    "flowchart",
    "process",
    "hierarchy",
    "mind_map",
    "architecture",
    "comparison",
    "cause_effect",
    "step_by_step",
    "relationship",
    "annotation",
)

PROVENANCE_LABELS = (
    "None_Flagged",
    "ASR_Origin",
    "Summarisation_Origin",
    "Translation_Origin_HI",
    "Translation_Origin_UR",
    "Multiple_Compounded",
    "User_Verified",
)

ASR_UNCERTAINTY_LABELS = (
    "Clean",
    "Numerical_Symbol_Risk",
    "Phonetic_Garble_Suspected",
    "Repetition_Loop_Suspected",
    "Contrast_Polarity_Risk",
    "Potential_VAD_Gap_Omission",
    "Slide_Context_Missing",
)

VERIFICATION_STATES = (
    "unreviewed_heuristic",
    "confirmed_error",
    "user_verified_accurate",
)

PIPELINE_STAGES = (
    (1, "media_retrieval", "Uploading and validating lecture recording"),
    (2, "audio_extraction", "Preparing lecture audio stream"),
    (3, "asr_transcription", "Transcribing lecture speech"),
    (4, "transcript_reliability", "Checking transcript clarity & gaps"),
    (5, "english_summarisation", "Understanding lecture structure & organising topics"),
    (6, "concept_integrity", "Generating structured study notes, formulas & tables"),
    (7, "translation_hi_ur", "Applying selected study language"),
    (8, "translation_quality", "Checking technical terms & numerical accuracy"),
    (9, "user_review", "Preparing editable study document"),
    (10, "export", "Document & PDF export ready"),
)

@dataclass(frozen=True)
class AppConfig:
    appdata_root: Path
    db_path: Path
    uploads_dir: Path
    exports_dir: Path
    logs_dir: Path
    backend_mode: str = "sample_stub"
    worker_url: str = ""
    worker_token: str = ""
    llm_provider: str = "none"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_temperature: float = 0.15
    llm_max_output_tokens: int = 4096
    llm_include_supplements: bool = False
    max_upload_bytes: int = 1024 * 1024 * 1024
    job_step_delay_sec: float = 0.15
    images_dir: Path = DEFAULT_APPDATA_ROOT / "images"
    db_backend: str = "sqlite"
    firestore_project: str = ""
    firestore_database: str = ""
    firestore_prefix: str = ""
    database_url: str = ""
    gcs_bucket: str = ""
    gcs_prefix: str = ""
    s3_bucket: str = ""
    s3_endpoint_url: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_region: str = "us-west-004"
    s3_prefix: str = ""
    pdf_backend: str = "auto"
    credentials_encryption_key: str = ""
    require_auth: bool = False
    allow_shared_llm_fallback: bool = True
    is_cloud_run: bool = False
    is_render: bool = False

    @classmethod
    def from_env(cls, appdata_root: Path | str | None = None, job_step_delay_sec: float | None = None) -> "AppConfig":
        from .services.llm_providers import (
            DEFAULT_LLM_MODELS,
            VALID_LLM_PROVIDERS,
            detect_default_llm_provider,
            resolve_provider_api_key,
        )

        is_cloud_run = bool(os.environ.get("K_SERVICE", "").strip())
        is_render = bool(os.environ.get("RENDER", "").strip() or os.environ.get("RENDER_SERVICE_ID", "").strip())
        raw_root = appdata_root or os.environ.get("LEXITRACE_APPDATA_DIR") or str(DEFAULT_APPDATA_ROOT)
        root = Path(raw_root)
        delay = (
            float(job_step_delay_sec)
            if job_step_delay_sec is not None
            else float(os.environ.get("LEXITRACE_JOB_STEP_DELAY_SEC", "0.15"))
        )
        mode = os.environ.get("LEXITRACE_BACKEND_MODE", "sample_stub").strip() or "sample_stub"
        if mode not in VALID_BACKEND_MODES:
            raise ValueError(f"Invalid LEXITRACE_BACKEND_MODE={mode!r}; expected one of {VALID_BACKEND_MODES}.")

        llm_prov = detect_default_llm_provider()
        if llm_prov not in VALID_LLM_PROVIDERS:
            llm_prov = "none"
        llm_model = os.environ.get("LEXITRACE_LLM_MODEL", "").strip() or DEFAULT_LLM_MODELS.get(llm_prov, "")
        llm_key = resolve_provider_api_key(llm_prov) if llm_prov != "none" else ""
        llm_temp = float(os.environ.get("LEXITRACE_LLM_TEMPERATURE", "0.15"))
        llm_max_tok = int(os.environ.get("LEXITRACE_LLM_MAX_TOKENS", "4096"))
        llm_sup = os.environ.get("LEXITRACE_LLM_INCLUDE_SUPPLEMENTS", "0").strip().lower() in {"1", "true", "yes"}

        fs_proj = (
            os.environ.get("LEXITRACE_FIRESTORE_PROJECT", "").strip()
            or os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
        )
        fs_db = os.environ.get("LEXITRACE_FIRESTORE_DATABASE", "").strip()
        fs_prefix = os.environ.get("LEXITRACE_FIRESTORE_PREFIX", "").strip()
        database_url = (
            os.environ.get("LEXITRACE_DATABASE_URL", "").strip()
            or os.environ.get("DATABASE_URL", "").strip()
        )
        raw_db_backend = os.environ.get("LEXITRACE_DB_BACKEND", "sqlite").strip().lower() or "sqlite"
        if raw_db_backend == "auto":
            if is_cloud_run and fs_proj:
                db_backend = "firestore"
            elif database_url:
                db_backend = "postgres"
            else:
                db_backend = "sqlite"
        elif raw_db_backend in {"sqlite", "firestore", "postgres"}:
            db_backend = raw_db_backend
        else:
            raise ValueError(
                f"Invalid LEXITRACE_DB_BACKEND={raw_db_backend!r}; expected 'sqlite', 'firestore', 'postgres', or 'auto'."
            )

        gcs_bucket = os.environ.get("LEXITRACE_GCS_BUCKET", "").strip()
        gcs_prefix = os.environ.get("LEXITRACE_GCS_PREFIX", "").strip()
        s3_bucket = os.environ.get("LEXITRACE_S3_BUCKET", "").strip()
        s3_endpoint_url = os.environ.get("LEXITRACE_S3_ENDPOINT_URL", "").strip()
        s3_access_key_id = os.environ.get("LEXITRACE_S3_ACCESS_KEY_ID", "").strip()
        s3_secret_access_key = os.environ.get("LEXITRACE_S3_SECRET_ACCESS_KEY", "").strip()
        s3_region = os.environ.get("LEXITRACE_S3_REGION", "").strip() or "us-west-004"
        s3_prefix = os.environ.get("LEXITRACE_S3_PREFIX", "").strip()
        pdf_backend = os.environ.get("LEXITRACE_PDF_BACKEND", "auto").strip().lower() or "auto"
        creds_enc_key = os.environ.get("LEXITRACE_CREDENTIALS_ENCRYPTION_KEY", "").strip()
        raw_req_auth = os.environ.get("LEXITRACE_REQUIRE_AUTH", "").strip().lower()
        require_auth = (
            raw_req_auth in {"1", "true", "yes"}
            if raw_req_auth
            else bool(is_render or is_cloud_run)
        )
        raw_shared_fb = os.environ.get("LEXITRACE_ALLOW_SHARED_LLM_FALLBACK", "").strip().lower()
        if is_render or is_cloud_run:
            allow_shared_fallback = False
        elif raw_shared_fb:
            allow_shared_fallback = raw_shared_fb in {"1", "true", "yes"}
        else:
            allow_shared_fallback = not require_auth

        return cls(
            appdata_root=root,
            db_path=root / "db" / "lexitrace.db",
            uploads_dir=root / "uploads",
            exports_dir=root / "exports",
            logs_dir=root / "logs",
            backend_mode=mode,
            worker_url=os.environ.get("LEXITRACE_WORKER_URL", "").strip(),
            worker_token=os.environ.get("LEXITRACE_WORKER_TOKEN", "").strip(),
            llm_provider=llm_prov,
            llm_model=llm_model,
            llm_api_key=llm_key if allow_shared_fallback else "",
            llm_temperature=llm_temp,
            llm_max_output_tokens=llm_max_tok,
            llm_include_supplements=llm_sup,
            job_step_delay_sec=delay,
            images_dir=root / "images",
            db_backend=db_backend,
            firestore_project=fs_proj,
            firestore_database=fs_db,
            firestore_prefix=fs_prefix,
            database_url=database_url,
            gcs_bucket=gcs_bucket,
            gcs_prefix=gcs_prefix,
            s3_bucket=s3_bucket,
            s3_endpoint_url=s3_endpoint_url,
            s3_access_key_id=s3_access_key_id,
            s3_secret_access_key=s3_secret_access_key,
            s3_region=s3_region,
            s3_prefix=s3_prefix,
            pdf_backend=pdf_backend,
            credentials_encryption_key=creds_enc_key,
            require_auth=require_auth,
            allow_shared_llm_fallback=allow_shared_fallback,
            is_cloud_run=is_cloud_run,
            is_render=is_render,
        )

    def ensure_directories(self) -> None:
        for path in (
            self.appdata_root,
            self.db_path.parent,
            self.uploads_dir,
            self.exports_dir,
            self.logs_dir,
            self.images_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
