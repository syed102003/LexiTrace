"""Replaceable interfaces separating UI/orchestration from model execution backends."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence


@dataclass(frozen=True)
class ASRSegmentResult:
    chunk_index: int
    segment_index: int
    start_sec: float
    end_sec: float
    text: str
    asr_uncertainty_flag: str = "Clean"
    uncertainty_detail: str = ""
    needs_audio_check: bool = False


@dataclass(frozen=True)
class SummaryChunkResult:
    chunk_index: int
    source_segment_ids: list[int]
    start_sec: float
    end_sec: float
    source_asr_excerpt: str
    english_note: str
    hit_max_new_tokens: bool = False
    natural_eos: bool = True
    model_info: str = ""


@dataclass(frozen=True)
class TranslationResult:
    target_language: str
    translated_text: str
    hit_max_new_tokens: bool = False
    natural_eos: bool = True
    model_info: str = ""
    is_real_inference: bool = False


@dataclass(frozen=True)
class SlideFrameReference:
    timestamp_sec: float
    timestamp_label: str
    frame_path: str
    note: str = ""


class ASRProvider(ABC):
    """Interface for speech-to-text transcription backends (e.g., Faster-Whisper large-v3)."""

    provider_id: str = "abstract_asr"
    is_real_inference: bool = False

    @abstractmethod
    def transcribe(
        self,
        media_path: Path | None,
        duration_sec: float | None = None,
        lecture_title: str = "",
    ) -> list[ASRSegmentResult]:
        """Return timestamped ASR segments."""


class SummariserProvider(ABC):
    """Interface for structured lecture note summarisation (e.g., Qwen2.5-1.5B-Instruct)."""

    provider_id: str = "abstract_summariser"
    is_real_inference: bool = False

    @abstractmethod
    def summarise_chunks(self, segments: Sequence[ASRSegmentResult], chunk_words: int = 180) -> list[SummaryChunkResult]:
        """Generate structured, concept-preserving English notes per source chunk."""


class TranslationProvider(ABC):
    """Interface for multilingual translation (e.g., NLLB-200 distilled 600M)."""

    provider_id: str = "abstract_translator"
    is_real_inference: bool = False

    @abstractmethod
    def translate(self, english_text: str, source_lang: str = "eng_Latn", target_lang: str = "hin_Deva") -> TranslationResult:
        """Translate English lecture notes into Hindi (hin_Deva) or Urdu (urd_Arab)."""


class SlideFrameExtractor(ABC):
    """Optional future hook for extracting keyframes when audio references unseen slides/boards."""

    provider_id: str = "abstract_slide_extractor"
    is_implemented: bool = False

    @abstractmethod
    def extract_candidate_frames(
        self,
        video_path: Path | None,
        timestamps_sec: Sequence[float],
    ) -> list[SlideFrameReference]:
        """Extract candidate visual frames aligned to deictic lecture timestamps."""


@dataclass
class PipelineBundle:
    backend_mode: str
    asr: ASRProvider
    summariser: SummariserProvider
    translator: TranslationProvider
    slide_extractor: SlideFrameExtractor
    hardware_notice: str
    target_frozen_stack: dict = field(
        default_factory=lambda: {
            "asr": "Systran/faster-whisper-large-v3 (CUDA float16 on worker; unavailable on local CPU-only laptop)",
            "summarisation": "Qwen/Qwen2.5-1.5B-Instruct (CUDA float16, max_new_tokens=256, do_sample=False, 180w chunks)",
            "translation": "facebook/nllb-200-distilled-600M (eng_Latn -> hin_Deva / urd_Arab, num_beams=1, do_sample=False)",
            "slide_hook": "Optional future ffmpeg keyframe + OCR/vision-assisted board disambiguation",
        }
    )
