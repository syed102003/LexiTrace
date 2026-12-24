"""Isolated application configuration storing runtime data under D:\\LexiTrace\\AppData."""

from dataclasses import dataclass
import os
from pathlib import Path

DEFAULT_APPDATA_ROOT = Path(r"D:\LexiTrace\AppData")

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov"}
ALLOWED_MEDIA_EXTENSIONS = ALLOWED_AUDIO_EXTENSIONS | ALLOWED_VIDEO_EXTENSIONS
ALLOWED_URL_SCHEMES = {"http", "https"}
VALID_BACKEND_MODES = ("sample_stub", "colab_remote")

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
    (1, "media_retrieval", "Media retrieval / upload validation"),
    (2, "audio_extraction", "Audio extraction & 16 kHz mono normalization"),
    (3, "asr_transcription", "ASR transcription (Faster-Whisper large-v3 reference)"),
    (4, "transcript_reliability", "Transcript reliability & speech-gap checks"),
    (5, "english_summarisation", "English summarisation (Qwen2.5-1.5B-Instruct reference)"),
    (6, "concept_integrity", "Concept, numeric/unit & polarity integrity checks"),
    (7, "translation_hi_ur", "Hindi & Urdu translation (NLLB-200-600M reference)"),
    (8, "translation_quality", "Hindi & Urdu translation quality & truncation checks"),
    (9, "user_review", "Ready for user review, editing & provenance sign-off"),
    (10, "export", "Markdown / JSON / TXT export ready"),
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
    max_upload_bytes: int = 1024 * 1024 * 1024  # 1 GiB
    job_step_delay_sec: float = 0.15

    @classmethod
    def from_env(cls, appdata_root: Path | str | None = None, job_step_delay_sec: float | None = None) -> "AppConfig":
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
        return cls(
            appdata_root=root,
            db_path=root / "db" / "lexitrace.db",
            uploads_dir=root / "uploads",
            exports_dir=root / "exports",
            logs_dir=root / "logs",
            backend_mode=mode,
            worker_url=os.environ.get("LEXITRACE_WORKER_URL", "").strip(),
            worker_token=os.environ.get("LEXITRACE_WORKER_TOKEN", "").strip(),
            job_step_delay_sec=delay,
        )

    def ensure_directories(self) -> None:
        for path in (
            self.appdata_root,
            self.db_path.parent,
            self.uploads_dir,
            self.exports_dir,
            self.logs_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
