"""Isolated application configuration storing runtime data under D:\\LexiTrace\\AppData."""

from dataclasses import dataclass
import os
from pathlib import Path

DEFAULT_APPDATA_ROOT = Path(r"D:\LexiTrace\AppData")

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov"}
ALLOWED_MEDIA_EXTENSIONS = ALLOWED_AUDIO_EXTENSIONS | ALLOWED_VIDEO_EXTENSIONS
ALLOWED_URL_SCHEMES = {"http", "https"}
VALID_BACKEND_MODES = (
    "sample_stub",
    "auto",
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
    max_upload_bytes: int = 1024 * 1024 * 1024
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
