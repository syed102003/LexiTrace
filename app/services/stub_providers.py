"""Explicitly labelled sample/test providers for Milestone 1 without faking real model inference."""

from pathlib import Path
import subprocess
from typing import Sequence
import wave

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
            if seg.chunk_index == 0:
                note = (
                    "- [SAMPLE STUB NOTE] Real Qwen2.5-1.5B-Instruct summarisation is pending GPU/worker integration.\n"
                    "- Upload pipeline, timestamp provenance, and inline note editing are live."
                )
            else:
                note = (
                    "- [SAMPLE STUB NOTE] Slide/board equation reference detected; check video frame if notation is unclear.\n"
                    "- Preserved complexity contrast: O(log n) vs O(n)."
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
        if target_lang == "hin_Deva":
            translated = f"[नमूना/STUB हिंदी अनुवाद — वास्तविक NLLB-200 सक्रिय नहीं है]: {cleaned}"
        elif target_lang == "urd_Arab":
            translated = f"[نمونہ/STUB اردو ترجمہ — حقیقی NLLB-200 فعال نہیں ہے]: {cleaned}"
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
        lang_map = {"hin_Deva": "hi", "urd_Arab": "ur", "hi": "hi", "ur": "ur"}
        if target_lang not in lang_map:
            raise ValueError(f"Unsupported NLLB target language: {target_lang!r}")
        short_code = lang_map[target_lang]
        if not self.worker_url or not self.worker_token:
            raise ColabWorkerDisconnectedError(
                "Colab T4 worker is not configured (missing Worker URL or Bearer token). "
                "Cannot retranslate real-inference notes without an active worker."
            )
        client = ColabRemoteClient(self.worker_url, self.worker_token)
        resp = client.translate_note(english_text, targets=(short_code,))
        entry = (resp.get("translations") or {}).get(short_code) or {}
        text = str(entry.get("translated_text") or "").strip()
        if not text:
            raise ColabWorkerDisconnectedError(
                f"Colab worker returned an empty translation for {target_lang}."
            )
        return TranslationResult(
            target_language=str(entry.get("target_language") or target_lang),
            translated_text=text,
            hit_max_new_tokens=bool(entry.get("hit_max_new_tokens", False)),
            natural_eos=bool(entry.get("natural_eos", True)),
            model_info=str(entry.get("model_info") or f"{TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION}"),
            is_real_inference=True,
        )


def build_pipeline_bundle(
    backend_mode: str = "sample_stub",
    *,
    worker_url: str = "",
    worker_token: str = "",
) -> PipelineBundle:
    if backend_mode == "colab_remote":
        return PipelineBundle(
            backend_mode="colab_remote",
            asr=RemoteColabASRDescriptor(),
            summariser=RemoteColabSummariserDescriptor(),
            translator=RemoteColabTranslationProvider(worker_url=worker_url, worker_token=worker_token),
            slide_extractor=StubSlideFrameExtractor(),
            hardware_notice=(
                "Temporary Colab T4 GPU Inference Mode Active: Executes frozen Stage C models "
                f"({ASR_MODEL_ID}@{ASR_REVISION[:8]}, {SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION[:8]} "
                f"[prompt={QWEN_PROMPT_HASH}], {TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION[:8]}). "
                "Review ASR uncertainty badges and translation quality flags before exporting."
            ),
            target_frozen_stack={
                "asr": f"{ASR_MODEL_ID}@{ASR_REVISION} (CUDA float16 on temporary Colab T4)",
                "summarisation": f"{SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION} (FP16, prompt={QWEN_PROMPT_HASH}, max_new_tokens=256, 180w)",
                "translation": f"{TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION} (eng_Latn -> hin_Deva / urd_Arab, num_beams=1)",
                "slide_hook": "Optional future ffmpeg keyframe + OCR/vision-assisted board disambiguation",
            },
        )
    if backend_mode != "sample_stub":
        raise NotImplementedError(
            f"Backend mode {backend_mode!r} is defined as an interface target only; "
            "live GPU worker integration is not yet connected on this CPU-only machine."
        )
    return PipelineBundle(
        backend_mode="sample_stub",
        asr=SampleStubASRProvider(),
        summariser=SampleStubSummariserProvider(),
        translator=SampleStubTranslationProvider(),
        slide_extractor=StubSlideFrameExtractor(),
        hardware_notice=(
            "Milestone 1 Foundation Active (Sample/Stub Pipeline): CPU-only laptop detected without CUDA GPU. "
            "Real Faster-Whisper large-v3, Qwen2.5-1.5B-Instruct, and NLLB-200 inference are NOT executing locally."
        ),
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
                "source_segment_ids": "0",
                "start_sec": 0.0,
                "end_sec": 62.0,
                "source_asr_excerpt": (
                    "Binary search requires the input array A of length n to be sorted in non-decreasing order. "
                    "At each iteration, we inspect the middle index mid = floor((low + high) / 2)."
                ),
                "english_note": (
                    "- Precondition: Binary search requires array A (length n) to be sorted in non-decreasing order.\n"
                    "- Step: Compare target against midpoint mid = floor((low + high) / 2) and halve the search bounds."
                ),
                "hindi_translation": (
                    "- पूर्वशर्त: बाइनरी सर्च के लिए लंबाई n वाले एरे A का आरोही (नॉन-डिक्रीजिंग) क्रम में सॉर्ट होना आवश्यक है।\n"
                    "- चरण: मध्य सूचकांक mid = floor((low + high) / 2) से तुलना करें और खोज सीमा को आधा करें।"
                ),
                "urdu_translation": (
                    "- پیشگی شرط: بائنری سرچ کے لیے لمبائی n والی ارے A کا غیر گھٹتی ترتیب میں سارٹ ہونا ضروری ہے۔\n"
                    "- مرحلہ: درمیانی انڈیکس mid = floor((low + high) / 2) سے موازنہ کر کے تلاش کی حد کو آدھا کریں۔"
                ),
                "error_provenance": "None_Flagged",
            },
            {
                "chunk_index": 1,
                "source_segment_ids": "1",
                "start_sec": 62.0,
                "end_sec": 130.0,
                "source_asr_excerpt": (
                    "Because each comparison cuts the remaining interval by 1 over 2, after k steps the size is n over 2 to the k. "
                    "Setting n over 2 to the k equal to 1 gives O(log base 2 of n) worst-case steps. Look at this invariant on the slide."
                ),
                "english_note": (
                    "- Recurrence: Interval shrinks to n / 2^k after k iterations; solving n / 2^k = 1 yields O(log2 n) steps.\n"
                    "- Note: Exact loop-invariant inequality appears visually on the slide."
                ),
                "hindi_translation": (
                    "- पुनरावृत्ति संबंध: k चरणों के बाद अंतराल n / 2^k रह जाता है; n / 2^k = 1 हल करने पर O(log2 n) चरण प्राप्त होते हैं।\n"
                    "- टिप्पणी: लूप-इनवेरिएंट असमानता स्लाइड पर दर्शाई गई है।"
                ),
                "urdu_translation": (
                    "- تکرار کا تعلق: k مراحل کے بعد وقفہ n / 2^k رہ جاتا ہے؛ n / 2^k = 1 حل کرنے سے O(log2 n) مراحل حاصل ہوتے ہیں۔\n"
                    "- نوٹ: لوپ انویرینٹ کی مساوات سلائیڈ پر دکھائی گئی ہے۔"
                ),
                "error_provenance": "ASR_Origin",
            },
            {
                "chunk_index": 2,
                "source_segment_ids": "2",
                "start_sec": 130.0,
                "end_sec": 195.0,
                "source_asr_excerpt": (
                    "Students sometimes ask whether unsorted lists work with binary search. They must have different guarantees: "
                    "unsorted arrays require O(n) linear scan, whereas sorted arrays guarantee O(log n)."
                ),
                "english_note": (
                    "- Complexity Distinction: Unsorted arrays require O(n) linear scan; only sorted arrays achieve O(log n) binary search."
                ),
                "hindi_translation": (
                    "- जटिलता भेद: अनसॉर्टेड एरे में O(n) रैखिक खोज लगती है; केवल सॉर्टेड एरे में O(log n) बाइनरी सर्च संभव है।"
                ),
                "urdu_translation": (
                    "- پیچیدگی کا فرق: غیر سارٹ شدہ ارے کے لیے O(n) لکیری سرچ درکار ہے؛ صرف سارٹ شدہ ارے میں O(log n) بائنری سرچ ممکن ہے۔"
                ),
                "error_provenance": "ASR_Origin",
            },
        ],
    }
