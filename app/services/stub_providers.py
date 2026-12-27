"""Explicitly labelled sample/test providers for Milestone 1 without faking real model inference."""

from pathlib import Path
import subprocess
from typing import Sequence
import wave

from ..config import ALL_TRANSLATION_LANGUAGES, SUPPORTED_LANGUAGES
from .frozen_spec import (
    ASR_MODEL_ID,
    ASR_REVISION,
    QWEN_PROMPT_HASH,
    SUMMARISER_MODEL_ID,
    SUMMARISER_REVISION,
    TRANSLATION_MODEL_ID,
    TRANSLATION_REVISION,
)
from .guards import screen_asr_segment_risks
from .hardware import detect_hardware_profile, resolve_execution_plan
from .llm_providers import LLMGenerationConfig, translate_text_with_llm
from .local_pipeline import LocalModelInferenceEngine, resolve_app_target_lang
from .remote_worker import ColabRemoteClient, ColabWorkerDisconnectedError
from .interfaces import (
    ASRProvider,
    ASRSegmentResult,
    PipelineBundle,
    SlideFrameExtractor,
    SlideFrameReference,
    SummariserProvider,
    SummaryChunkResult,
    TranslationProvider,
    TranslationResult,
)


def fmt_timestamp(sec: float) -> str:
    s = max(0, int(round(sec)))
    h, rem = divmod(s, 3600)
    m, sec_i = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{sec_i:02d}"


def probe_media_duration(media_path: Path | None) -> float | None:
    """Safely read audio/video duration locally if readable, returning None cleanly if unavailable."""
    if not media_path or not media_path.is_file():
        return None
    if media_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(media_path), "rb") as w:
                return round(w.getnframes() / max(1, w.getframerate()), 2)
        except Exception:
            return None
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(media_path)],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return round(float(proc.stdout.strip()), 2)
    except Exception:
        pass
    return None


class SampleStubASRProvider(ASRProvider):
    """Milestone 1 placeholder ASR provider. Explicitly reports stub mode rather than fake transcription."""

    provider_id = "sample_stub_asr_v1"
    is_real_inference = False

    def transcribe(
        self,
        media_path: Path | None,
        duration_sec: float | None = None,
        lecture_title: str = "",
    ) -> list[ASRSegmentResult]:
        dur = duration_sec or probe_media_duration(media_path) or 120.0
        fname = media_path.name if media_path else "uploaded_lecture"
        mid = round(min(dur * 0.5, 45.0), 1)
        end_t = round(max(mid + 15.0, min(dur, 95.0)), 1)
        segments_raw = [
            (
                0,
                0.0,
                mid,
                f"[SAMPLE STUB TRANSCRIPT for '{lecture_title or fname}' | audio_dur={dur:.1f}s] "
                "Real Faster-Whisper large-v3 inference is not active on this CPU-only laptop yet. "
                "You can inspect, edit, and verify this placeholder segment in the workspace.",
            ),
            (
                1,
                mid,
                end_t,
                "[SAMPLE STUB SEGMENT 2] Look at this equation on the slide: runtime O(log n) vs O(n). "
                "Notice ASR risk checks flag numeric bounds and deictic slide references ('on the slide') for human verification.",
            ),
        ]
        results = []
        for idx, (seg_idx, s0, s1, txt) in enumerate(segments_raw):
            flag, detail, needs_check = screen_asr_segment_risks(txt)
            results.append(
                ASRSegmentResult(
                    chunk_index=idx,
                    segment_index=seg_idx,
                    start_sec=s0,
                    end_sec=s1,
                    text=txt,
                    asr_uncertainty_flag=flag,
                    uncertainty_detail=detail,
                    needs_audio_check=needs_check,
                )
            )
        return results


class SampleStubSummariserProvider(SummariserProvider):
    """Milestone 1 placeholder summariser preserving chunk traceability."""

    provider_id = "sample_stub_summariser_v1"
    is_real_inference = False

    def summarise_chunks(self, segments: Sequence[ASRSegmentResult], chunk_words: int = 180) -> list[SummaryChunkResult]:
        out = []
        for seg in segments:
            cleaned = " ".join((seg.text or "").split())
            if seg.chunk_index == 0:
                note = (
                    "## Core Concepts & Explanation\n"
                    f"- {cleaned}\n"
                    "Quick Tip: Edit any section heading, explanation, equation, or table directly in the study document."
                )
            else:
                note = (
                    "## Topic Continuation & Technical Details\n"
                    f"- {cleaned}\n"
                    "Important: Verify numerical values and spoken symbols against the supporting transcript."
                )
            out.append(
                SummaryChunkResult(
                    chunk_index=seg.chunk_index,
                    source_segment_ids=[seg.segment_index],
                    start_sec=seg.start_sec,
                    end_sec=seg.end_sec,
                    source_asr_excerpt=seg.text,
                    english_note=note,
                    hit_max_new_tokens=False,
                    natural_eos=True,
                    model_info="SAMPLE_STUB (Target: Qwen/Qwen2.5-1.5B-Instruct FP16)",
                )
            )
        return out


class SampleStubTranslationProvider(TranslationProvider):
    """Milestone 1 placeholder translator generating clearly labelled EN->HI and EN->UR draft notes."""

    provider_id = "sample_stub_translator_v1"
    is_real_inference = False

    def translate(self, english_text: str, source_lang: str = "eng_Latn", target_lang: str = "hin_Deva") -> TranslationResult:
        cleaned = " ".join(english_text.strip().split())
        if target_lang in {"hin_Deva", "hi"}:
            translated = f"[नमूना/STUB हिंदी अनुवाद — वास्तविक NLLB-200 सक्रिय नहीं है]: {cleaned}"
        elif target_lang in {"urd_Arab", "ur"}:
            translated = f"[نمونہ/STUB اردو ترجمہ — حقیقی NLLB-200 فعال نہیں ہے]: {cleaned}"
        elif target_lang in {"kan_Knda", "kn"}:
            translated = f"[ಮಾದರಿ/STUB ಕನ್ನಡ ಅನುವಾದ — ನಿಜವಾದ NLLB-200 ಸಕ್ರಿಯವಾಗಿಲ್ಲ]: {cleaned}"
        elif target_lang in {"tam_Taml", "ta"}:
            translated = f"[மாதிரி/STUB தமிழ் மொழிபெயர்ப்பு — உண்மையான NLLB-200 இயக்கப்படவில்லை]: {cleaned}"
        elif target_lang in {"mal_Mlym", "ml"}:
            translated = f"[മാതൃക/STUB മലയാളം വിവർത്തനം — യഥാർത്ഥ NLLB-200 സജീവമല്ല]: {cleaned}"
        else:
            translated = f"[STUB {target_lang}]: {cleaned}"
        return TranslationResult(
            target_language=target_lang,
            translated_text=translated,
            hit_max_new_tokens=False,
            natural_eos=True,
            model_info="SAMPLE_STUB (Target: facebook/nllb-200-distilled-600M)",
            is_real_inference=False,
        )


class StubSlideFrameExtractor(SlideFrameExtractor):
    """Placeholder hook ready for future ffmpeg keyframe extraction and OCR/vision disambiguation."""

    provider_id = "stub_slide_hook_v1"
    is_implemented = False

    def extract_candidate_frames(
        self,
        video_path: Path | None,
        timestamps_sec: Sequence[float],
    ) -> list[SlideFrameReference]:
        return [
            SlideFrameReference(
                timestamp_sec=ts,
                timestamp_label=fmt_timestamp(ts),
                frame_path="",
                note="Future video/slide extraction hook (not enabled in Milestone 1).",
            )
            for ts in timestamps_sec
        ]


class RemoteColabASRDescriptor(ASRProvider):
    """Descriptor for Faster-Whisper large-v3 running on the temporary Colab T4 worker."""

    provider_id = f"{ASR_MODEL_ID}@{ASR_REVISION[:8]}"
    is_real_inference = True

    def transcribe(
        self,
        media_path: Path | None,
        duration_sec: float | None = None,
        lecture_title: str = "",
    ) -> list[ASRSegmentResult]:
        raise NotImplementedError(
            "Remote Colab ASR executes inside /jobs/process batch inference on the worker."
        )


class RemoteColabSummariserDescriptor(SummariserProvider):
    """Descriptor for Qwen2.5-1.5B-Instruct running on the temporary Colab T4 worker."""

    provider_id = f"{SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION[:8]}"
    is_real_inference = True

    def summarise_chunks(
        self,
        segments: Sequence[ASRSegmentResult],
        chunk_words: int = 180,
    ) -> list[SummaryChunkResult]:
        raise NotImplementedError(
            "Remote Colab summarisation executes inside /jobs/process batch inference on the worker."
        )


class RemoteColabTranslationProvider(TranslationProvider):
    """Real NLLB-200 single-note translation provider calling the active Colab worker."""

    provider_id = f"{TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION[:8]}"
    is_real_inference = True

    def __init__(self, worker_url: str = "", worker_token: str = "") -> None:
        self.worker_url = worker_url.strip()
        self.worker_token = worker_token.strip()

    def translate(
        self,
        english_text: str,
        source_lang: str = "eng_Latn",
        target_lang: str = "hin_Deva",
    ) -> TranslationResult:
        short_code, nllb_code = resolve_app_target_lang(target_lang)
        if not self.worker_url or not self.worker_token:
            raise ColabWorkerDisconnectedError(
                "Remote inference worker is not configured (missing Worker URL or Bearer token). "
                "Cannot retranslate real-inference notes without an active worker."
            )
        client = ColabRemoteClient(self.worker_url, self.worker_token)
        resp = client.translate_note(english_text, targets=(short_code,))
        entry = (resp.get("translations") or {}).get(short_code) or {}
        text = str(entry.get("translated_text") or "").strip()
        if not text:
            raise ColabWorkerDisconnectedError(
                f"Remote worker returned an empty translation for {nllb_code}."
            )
        return TranslationResult(
            target_language=str(entry.get("target_language") or nllb_code),
            translated_text=text,
            hit_max_new_tokens=bool(entry.get("hit_max_new_tokens", False)),
            natural_eos=bool(entry.get("natural_eos", True)),
            model_info=str(entry.get("model_info") or f"{TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION}"),
            is_real_inference=True,
        )


class LocalTranslationProvider(TranslationProvider):
    """Single-note NLLB-200 translation provider running on resolved local CPU/GPU hardware."""

    provider_id = f"{TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION[:8]}"
    is_real_inference = True

    def __init__(self, plan: dict) -> None:
        self.plan = plan

    def translate(
        self,
        english_text: str,
        source_lang: str = "eng_Latn",
        target_lang: str = "hin_Deva",
    ) -> TranslationResult:
        short_code, nllb_code = resolve_app_target_lang(target_lang)
        eng = LocalModelInferenceEngine(self.plan)
        res = eng.run_translation([english_text], short_code)
        ch = res["chunks"][0]
        return TranslationResult(
            target_language=nllb_code,
            translated_text=str(ch["translation"] or "").strip(),
            hit_max_new_tokens=bool(ch.get("hit_max_new_tokens", False)),
            natural_eos=bool(ch.get("natural_eos", True)),
            model_info=f"LOCAL_{str(self.plan.get('nllb_device', 'cpu')).upper()} ({TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION[:8]})",
            is_real_inference=True,
        )


class CloudLLMTranslationProvider(TranslationProvider):
    """Single-note and batch translation provider via configured external Cloud LLM API."""

    is_real_inference = True

    def __init__(self, llm_config: LLMGenerationConfig) -> None:
        self.llm_config = llm_config.normalized()
        self.provider_id = f"{self.llm_config.provider}:{self.llm_config.model}"

    def translate(
        self,
        english_text: str,
        source_lang: str = "eng_Latn",
        target_lang: str = "hin_Deva",
    ) -> TranslationResult:
        short_code, nllb_code = resolve_app_target_lang(target_lang)
        res = translate_text_with_llm(english_text, short_code, self.llm_config)
        txt = str(res.text or "").strip()
        if not txt:
            raise RuntimeError(f"Cloud LLM returned an empty translation for {nllb_code}.")
        return TranslationResult(
            target_language=nllb_code,
            translated_text=txt,
            hit_max_new_tokens=False,
            natural_eos=True,
            model_info=f"{self.llm_config.provider}:{self.llm_config.model} (cloud_api)",
            is_real_inference=True,
        )


def build_pipeline_bundle(
    backend_mode: str = "sample_stub",
    *,
    worker_url: str = "",
    worker_token: str = "",
    llm_provider: str = "none",
    llm_model: str = "",
    llm_api_key: str = "",
    allow_llm_env_fallback: bool = True,
) -> PipelineBundle:
    if backend_mode in {"colab_remote", "remote_worker"}:
        return PipelineBundle(
            backend_mode=backend_mode,
            asr=RemoteColabASRDescriptor(),
            summariser=RemoteColabSummariserDescriptor(),
            translator=RemoteColabTranslationProvider(worker_url=worker_url, worker_token=worker_token),
            slide_extractor=StubSlideFrameExtractor(),
            hardware_notice=(
                "Remote GPU Inference Worker Active: Executes pinned pipeline "
                f"({ASR_MODEL_ID}@{ASR_REVISION[:8]}, {SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION[:8]} "
                f"[prompt={QWEN_PROMPT_HASH}], {TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION[:8]}) across 6 languages. "
                "Review ASR uncertainty badges and translation freshness before exporting."
            ),
            target_frozen_stack={
                "asr": f"{ASR_MODEL_ID}@{ASR_REVISION} (CUDA float16 on remote worker)",
                "summarisation": f"{SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION} (FP16, prompt={QWEN_PROMPT_HASH}, max_new_tokens=256, 180w)",
                "translation": f"{TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION} (eng_Latn -> hi/ur/kn/ta/ml, num_beams=1)",
                "slide_hook": "Interactive visual diagram & callout studio integrated with notes and PDF export",
            },
        )
    if backend_mode in {"auto", "cloud_api", "local_cpu", "local_gpu"}:
        has_key = bool(str(llm_api_key or "").strip())
        try:
            plan = resolve_execution_plan(
                backend_mode,
                worker_url=worker_url,
                worker_token=worker_token,
                llm_provider=llm_provider,
                llm_has_key=has_key,
            )
            if plan["resolved_backend"] == "remote_worker":
                return build_pipeline_bundle("remote_worker", worker_url=worker_url, worker_token=worker_token)
            if plan["resolved_backend"] == "cloud_api":
                llm_cfg = LLMGenerationConfig(
                    provider=llm_provider,
                    model=llm_model,
                    api_key=llm_api_key,
                    allow_env_fallback=allow_llm_env_fallback,
                )
                tr_provider: TranslationProvider = CloudLLMTranslationProvider(llm_cfg)
                return PipelineBundle(
                    backend_mode=backend_mode,
                    asr=RemoteColabASRDescriptor(),
                    summariser=RemoteColabSummariserDescriptor(),
                    translator=tr_provider,
                    slide_extractor=StubSlideFrameExtractor(),
                    hardware_notice=(
                        f"Cloud API Mode ({llm_provider}:{llm_cfg.normalized().model}): "
                        "Using external multimodal LLM API for transcription, study-note synthesis, and translation (no local GPU needed)."
                    ),
                    target_frozen_stack={
                        "asr": f"{llm_provider}:{llm_cfg.normalized().model} (multimodal audio API)",
                        "summarisation": f"{llm_provider}:{llm_cfg.normalized().model} (structured academic study notes)",
                        "translation": f"{llm_provider}:{llm_cfg.normalized().model} (EN -> HI/UR/KN/TA/ML)",
                        "slide_hook": "Interactive visual diagram & callout studio integrated with notes and PDF export",
                    },
                )
            return PipelineBundle(
                backend_mode=backend_mode,
                asr=RemoteColabASRDescriptor(),
                summariser=RemoteColabSummariserDescriptor(),
                translator=LocalTranslationProvider(plan),
                slide_extractor=StubSlideFrameExtractor(),
                hardware_notice=f"Hardware-Adaptive Local Mode ({plan['resolved_backend']}): {plan['reason']}",
                target_frozen_stack={
                    "asr": f"{ASR_MODEL_ID} ({plan['asr_device']} {plan['asr_compute_type']})",
                    "summarisation": f"{SUMMARISER_MODEL_ID} ({plan['llm_device']})",
                    "translation": f"{TRANSLATION_MODEL_ID} ({plan['nllb_device']}, 6 languages)",
                    "slide_hook": "Interactive visual diagram & callout studio integrated with notes and PDF export",
                },
            )
        except RuntimeError as exc:
            hw = detect_hardware_profile(worker_url=worker_url, worker_token=worker_token)
            return PipelineBundle(
                backend_mode=backend_mode,
                asr=SampleStubASRProvider(),
                summariser=SampleStubSummariserProvider(),
                translator=SampleStubTranslationProvider(),
                slide_extractor=StubSlideFrameExtractor(),
                hardware_notice=(
                    f"{backend_mode.upper()} mode unavailable on current host ({hw['cpu_cores']} CPU cores, "
                    f"{hw['total_ram_gib']} GiB RAM, CUDA={hw['cuda_available']}): {exc}"
                ),
            )
    if backend_mode != "sample_stub":
        raise NotImplementedError(
            f"Backend mode {backend_mode!r} is unsupported."
        )
    return PipelineBundle(
        backend_mode="sample_stub",
        asr=SampleStubASRProvider(),
        summariser=SampleStubSummariserProvider(),
        translator=SampleStubTranslationProvider(),
        slide_extractor=StubSlideFrameExtractor(),
        hardware_notice="Demo processing active. Configure Local CPU/GPU or a remote inference server in Settings to process real audio.",
    )


def get_synthetic_sample_lecture_payload() -> dict:
    """Self-contained synthetic sample lecture (completely separate from all 30 MIT OCW research lectures)."""
    return {
        "title": "Sample Test Lecture: Binary Search & Loop Invariants [Synthetic Demo]",
        "course_tag": "DEMO-101",
        "source_filename": "synthetic_sample_binary_search.wav",
        "media_type": "sample_synthetic",
        "has_video_track": 1,
        "duration_sec": 195.0,
        "notes_disclaimer": (
            "SYNTHETIC SAMPLE DATA FOR WORKSPACE TESTING — Not from the 30 MIT OCW research evaluation lectures "
            "and not generated by live model inference."
        ),
        "segments": [
            {
                "chunk_index": 0,
                "segment_index": 0,
                "start_sec": 0.0,
                "end_sec": 62.0,
                "asr_text": (
                    "Binary search requires the input array A of length n to be sorted in non-decreasing order. "
                    "At each iteration, we inspect the middle index mid = floor((low + high) / 2)."
                ),
                "asr_uncertainty_flag": "Clean",
                "uncertainty_detail": "",
                "needs_audio_check": 0,
            },
            {
                "chunk_index": 1,
                "segment_index": 1,
                "start_sec": 62.0,
                "end_sec": 130.0,
                "asr_text": (
                    "Because each comparison cuts the remaining interval by 1 over 2, after k steps the size is n over 2 to the k. "
                    "Setting n over 2 to the k equal to 1 gives O(log base 2 of n) worst-case steps. Look at this invariant on the slide."
                ),
                "asr_uncertainty_flag": "Numerical_Symbol_Risk",
                "uncertainty_detail": "Spoken fractions/logarithms and deictic slide reference ('this invariant on the slide').",
                "needs_audio_check": 1,
            },
            {
                "chunk_index": 2,
                "segment_index": 2,
                "start_sec": 130.0,
                "end_sec": 195.0,
                "asr_text": (
                    "Students sometimes ask whether unsorted lists work with binary search. They must have different guarantees: "
                    "unsorted arrays require O(n) linear scan, whereas sorted arrays guarantee O(log n)."
                ),
                "asr_uncertainty_flag": "Phonetic_Garble_Suspected",
                "uncertainty_detail": "Contrastive negation check recommended ('unsorted' vs 'sorted', O(n) vs O(log n)).",
                "needs_audio_check": 1,
            },
        ],
        "notes": [
            {
                "chunk_index": 0,
                "note_title": "1. Binary Search Definition & Algorithm Steps",
                "section_type": "algorithm",
                "source_segment_ids": "0",
                "start_sec": 0.0,
                "end_sec": 62.0,
                "source_asr_excerpt": (
                    "Binary search requires the input array A of length n to be sorted in non-decreasing order. "
                    "At each iteration, we inspect the middle index mid = floor((low + high) / 2)."
                ),
                "english_note": (
                    "Definition: Binary search finds a target key in a sorted array A of length n by repeatedly halving the active search interval.\n"
                    "Formula: mid = floor((low + high) / 2)\n"
                    "### Step-by-Step Procedure\n"
                    "1. Initialize bounds: set low = 0 and high = n - 1.\n"
                    "2. Compute midpoint mid = floor((low + high) / 2).\n"
                    "3. Compare target x with A[mid]: return mid if equal, set high = mid - 1 if x < A[mid], else low = mid + 1.\n"
                    "Quick Tip: Always verify the array is sorted in non-decreasing order before applying binary search."
                ),
                "hindi_translation": (
                    "परिभाषा: बाइनरी सर्च क्रमबद्ध एरे A (लंबाई n) में लक्ष्य मान को बार-बार अंतराल आधा करके खोजती है।\n"
                    "सूत्र: mid = floor((low + high) / 2)\n"
                    "1. प्रारंभिक सीमा: low = 0 और high = n - 1 सेट करें।\n"
                    "2. मध्य सूचकांक mid = floor((low + high) / 2) निकालें और A[mid] से तुलना करके सीमा आधी करें।"
                ),
                "urdu_translation": (
                    "تعریف: بائنری سرچ سارٹ شدہ ارے A (لمبائی n) میں مطلوبہ قدر کو بار بار وقفہ آدھا کر کے تلاش کرتی ہے۔\n"
                    "فارمولا: mid = floor((low + high) / 2)\n"
                    "1. ابتدائی حدود low = 0 اور high = n - 1 مقرر کریں۔\n"
                    "2. درمیانی انڈیکس mid = floor((low + high) / 2) سے موازنہ کر کے تلاش کا دائرہ آدھا کریں۔"
                ),
                "kannada_translation": (
                    "ವ್ಯಾಖ್ಯಾನ: ಬೈನರಿ ಹುಡುಕಾಟವು ವಿಂಗಡಿಸಿದ array A (ಉದ್ದ n) ನಲ್ಲಿ ಹುಡುಕಾಟದ ವ್ಯಾಪ್ತಿಯನ್ನು ಅರ್ಧಕ್ಕೆ ಇಳಿಸುತ್ತಾ ಗುರಿಯನ್ನು ಕಂಡುಹಿಡಿಯುತ್ತದೆ.\n"
                    "ಸೂತ್ರ: mid = floor((low + high) / 2)\n"
                    "ಹಂತಗಳು: low = 0, high = n - 1 ಹೊಂದಿಸಿ, mid = floor((low + high) / 2) ನೊಂದಿಗೆ ಹೋಲಿಸಿ ಅರ್ಧ ಭಾಗವನ್ನು ತ್ಯಜಿಸಿ."
                ),
                "tamil_translation": (
                    "வரையறை: பைனரி தேடல் வரிசைப்படுத்தப்பட்ட array A (நீளம் n) இல் தேடல் இடைவெளியை பாதியாக்கி இலக்கை கண்டறிகிறது.\n"
                    "சூத்திரம்: mid = floor((low + high) / 2)\n"
                    "படிகள்: low = 0, high = n - 1 அமைத்து A[mid] உடன் ஒப்பிட்டு வரம்பை பாதியாகக் குறைக்கவும்."
                ),
                "malayalam_translation": (
                    "നിർവചനം: ബൈനറി തിരയൽ ക്രമീകരിച്ച array A (നീളം n) ൽ ഇടവേള പകുതിയാക്കി ലക്ഷ്യ മൂല്യം കണ്ടെത്തുന്നു.\n"
                    "സൂത്രവാക്യം: mid = floor((low + high) / 2)\n"
                    "ഘട്ടങ്ങൾ: low = 0, high = n - 1 ക്രമീകരിച്ച് mid = floor((low + high) / 2) താരതമ്യം ചെയ്യുക."
                ),
                "error_provenance": "None_Flagged",
            },
            {
                "chunk_index": 1,
                "note_title": "2. Worked Numerical Trace & Complexity Recurrence",
                "section_type": "worked_example",
                "source_segment_ids": "1",
                "start_sec": 62.0,
                "end_sec": 130.0,
                "source_asr_excerpt": (
                    "Because each comparison cuts the remaining interval by 1 over 2, after k steps the size is n over 2 to the k. "
                    "Setting n over 2 to the k equal to 1 gives O(log base 2 of n) worst-case steps. Look at this invariant on the slide."
                ),
                "english_note": (
                    "Formula: n / 2^k = 1  =>  k = log2(n) worst-case comparisons  =>  O(log2 n)\n"
                    "### Worked Recurrence & Example Trace (A = [3, 8, 12, 19, 25, 31, 44], target = 25)\n"
                    "| Step | low | high | mid | A[mid] | Decision |\n"
                    "|---|---|---|---|---|---|\n"
                    "| 1 | 0 | 6 | 3 | 19 | 25 > 19 -> set low = 4 |\n"
                    "| 2 | 4 | 6 | 5 | 31 | 25 < 31 -> set high = 4 |\n"
                    "| 3 | 4 | 4 | 4 | 25 | Found at index 4 |\n"
                    "Final Answer: Target 25 located at index 4 in 3 comparisons (bounded by floor(log2 7) + 1 = 3).\n"
                    "Source Note: Exact loop-invariant slide inequality mentioned at 01:02 should be verified visually against the recording."
                ),
                "hindi_translation": (
                    "सूत्र: n / 2^k = 1 => सबसे खराब स्थिति में O(log2 n) चरण।\n"
                    "उदाहरण: प्रत्येक तुलना खोज अंतराल को आधा करती है (A[mid] = 19, 31, फिर 25 इंडेक्स 4 पर मिलता है)।"
                ),
                "urdu_translation": (
                    "فارمولا: n / 2^k = 1 => بدترین حالت میں O(log2 n) مراحل۔\n"
                    "مثال: ہر موازنہ تلاش کے وقفے کو آدھا کرتا ہے اور ہدف انڈیکس 4 پر مل جاتا ہے۔"
                ),
                "kannada_translation": (
                    "ಸೂತ್ರ: n / 2^k = 1 => ಗರಿಷ್ಠ ಹಂತಗಳು O(log2 n). ಪ್ರತಿ ಹಂತದಲ್ಲಿ ಅಂತರವು ಅರ್ಧದಷ್ಟು ಕಡಿಮೆಯಾಗುತ್ತದೆ."
                ),
                "tamil_translation": (
                    "சூத்திரம்: n / 2^k = 1 => அதிகபட்ச படிகள் O(log2 n). ஒவ்வொரு ஒப்பீடும் இடைவெளியை பாதியாக்குகிறது."
                ),
                "malayalam_translation": (
                    "സൂത്രവാക്യം: n / 2^k = 1 => പരമാവധി ഘട്ടങ്ങൾ O(log2 n). ഓരോ താരതമ്യവും ഇടവേള പകുതിയാക്കുന്നു."
                ),
                "error_provenance": "ASR_Origin",
            },
            {
                "chunk_index": 2,
                "note_title": "3. Sorted vs Unsorted Search Comparison & Takeaways",
                "section_type": "comparison",
                "source_segment_ids": "2",
                "start_sec": 130.0,
                "end_sec": 195.0,
                "source_asr_excerpt": (
                    "Students sometimes ask whether unsorted lists work with binary search. They must have different guarantees: "
                    "unsorted arrays require O(n) linear scan, whereas sorted arrays guarantee O(log n)."
                ),
                "english_note": (
                    "### Search Strategy Comparison\n"
                    "| Array Property | Method | Worst-Case Time | Precondition |\n"
                    "|---|---|---|---|\n"
                    "| Unsorted Array | Linear Scan | O(n) | None |\n"
                    "| Sorted Array | Binary Search | O(log n) | Non-decreasing order |\n"
                    "Common Mistake: Applying binary search to an unsorted array breaks correctness because discarded halves can still hold the target.\n"
                    "Key Takeaway: Sorting + binary search pays off when many queries run on the same array."
                ),
                "hindi_translation": (
                    "तुलना: अनसॉर्टेड एरे में O(n) लीनियर स्कैन आवश्यक है, जबकि सॉर्टेड एरे में बाइनरी सर्च O(log n) समय की गारंटी देता है।"
                ),
                "urdu_translation": (
                    "موازنہ: غیر سارٹ شدہ ارے میں O(n) لکیری سرچ درکار ہوتی ہے، جبکہ سارٹ شدہ ارے میں بائنری سرچ O(log n) وقت کی ضمانت دیتی ہے۔"
                ),
                "kannada_translation": (
                    "ಹೋಲಿಕೆ: ವಿಂಗಡಿಸದ array ಗೆ O(n) ರೇಖೀಯ ಹುಡುಕಾಟ ಬೇಕು; ವಿಂಗಡಿಸಿದ array ಗೆ O(log n) ಬೈನರಿ ಹುಡುಕಾಟ ಸಿಗುತ್ತದೆ."
                ),
                "tamil_translation": (
                    "ஒப்பீடு: வரிசைப்படுத்தப்படாத array க்கு O(n) நேரியல் தேடல் தேவை; வரிசைப்படுத்தப்பட்ட array க்கு O(log n) உறுதி."
                ),
                "malayalam_translation": (
                    "താരതമ്യം: ക്രമീകരിക്കാത്ത array യ്ക്ക് O(n) ലീനിയർ തിരയലും ക്രമീകരിച്ച array യ്ക്ക് O(log n) ബൈനറി തിരയലും ലഭിക്കുന്നു."
                ),
                "error_provenance": "ASR_Origin",
            },
        ],
    }
