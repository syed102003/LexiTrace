"""10-stage LexiTrace processing orchestrator decoupling source adapters from model backends."""

import inspect
import json
import sqlite3
import subprocess
from pathlib import Path
import wave

from ..config import ALL_TRANSLATION_LANGUAGES, AppConfig, SUPPORTED_LANGUAGES
from ..db import connect_sqlite, is_integrity_error, utc_now_iso
from .frozen_spec import (
    ASR_MODEL_ID,
    ASR_REVISION,
    QWEN_PROMPT_HASH,
    SUMMARISER_MODEL_ID,
    SUMMARISER_REVISION,
    TRANSLATION_MODEL_ID,
    TRANSLATION_REVISION,
)
from .guards import (
    assess_note_risks,
    extract_math_terms,
    extract_preserved_terms,
    scan_wav_speech_gaps,
    screen_asr_segment_risks,
)
from .hardware import resolve_execution_plan
from .interfaces import ASRSegmentResult, SummaryChunkResult, TranslationResult
from .llm_providers import LLMGenerationConfig, transcribe_audio_with_gemini
from .local_pipeline import LocalModelInferenceEngine
from .remote_worker import ColabRemoteClient, ColabWorkerDisconnectedError
from .sources import SourceAdapterRegistry
from .storage import build_media_storage, is_cloud_uri
from .stub_providers import build_pipeline_bundle, fmt_timestamp, probe_media_duration
from .study_notes import regenerate_single_study_note, suggest_diagrams_for_lecture, synthesize_study_sections


def _default_llm_config(config: AppConfig, override: LLMGenerationConfig | None = None) -> LLMGenerationConfig:
    if override is not None:
        return override
    allow_fb = bool(getattr(config, "allow_shared_llm_fallback", True))
    return LLMGenerationConfig(
        provider=config.llm_provider,
        model=config.llm_model,
        api_key=config.llm_api_key if allow_fb else "",
        temperature=config.llm_temperature,
        max_output_tokens=config.llm_max_output_tokens,
        include_optional_supplements=config.llm_include_supplements,
        allow_env_fallback=allow_fb,
    )

def _is_16k_mono_wav(wav_path: Path) -> bool:
    try:
        with wave.open(str(wav_path), "rb") as w:
            return w.getframerate() == 16000 and w.getnchannels() == 1
    except Exception:
        return False

def normalize_audio_to_16k_mono(
    media_path: Path | None,
    dest_wav: Path,
    *,
    strict_wav: bool = False,
) -> tuple[Path | None, str]:
    """Stage 2: Extract/normalize audio to 16 kHz mono PCM WAV."""
    if not media_path or not media_path.is_file():
        return None, "No local media path to normalize."
    if media_path.suffix.lower() == ".wav" and _is_16k_mono_wav(media_path):
        return media_path, "Uploaded 16 kHz mono WAV verified directly."
    if media_path.suffix.lower() == ".wav" and not strict_wav:
        return media_path, "Uploaded WAV used directly for duration inspection."
    dest_wav.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", str(media_path), "-vn", "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le", str(dest_wav)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode == 0 and dest_wav.is_file() and dest_wav.stat().st_size > 44 and _is_16k_mono_wav(dest_wav):
            return dest_wav, "Audio extracted and normalized to 16 kHz mono PCM WAV."
        if strict_wav:
            raise RuntimeError(
                f"Colab T4 worker requires 16 kHz mono PCM WAV, and ffmpeg normalization failed: {proc.stderr.strip()[:240]}"
            )
        return media_path, "ffmpeg audio normalization skipped or failed; retaining original uploaded media."
    except RuntimeError:
        raise
    except Exception as exc:
        if strict_wav:
            raise RuntimeError(
                f"Colab T4 worker requires 16 kHz mono PCM WAV and ffmpeg is unavailable: {exc}"
            ) from exc
        return media_path, "ffmpeg unavailable in environment; retaining uploaded media metadata."

def _align_worker_asr_and_chunks(
    worker_result: dict,
    *,
    model_prefix: str = "COLAB_T4_REAL",
) -> tuple[list[ASRSegmentResult], list[SummaryChunkResult], dict[int, dict[str, TranslationResult]], dict]:
    """Convert real remote/local engine JSON outputs into aligned LexiTrace segment/note dataclasses."""
    asr_payload = worker_result.get("asr") or {}
    chunks_input = (worker_result.get("chunks_input") or {}).get("chunks") or []
    sum_payload = worker_result.get("summary_en") or {}
    sum_chunks = sum_payload.get("chunks") or []
    summarisation_skipped = bool(worker_result.get("summarisation_skipped") or sum_payload.get("skipped"))
    translations_dict = worker_result.get("translations") or {}

    if not chunks_input:
        raise ValueError("Worker output missing chunks_input.")
    if not summarisation_skipped:
        if len(chunks_input) != len(sum_chunks):
            raise ValueError(
                f"Worker output chunk parity mismatch: inputs={len(chunks_input)}, summary_en={len(sum_chunks)}."
            )
        for lk, tpayload in translations_dict.items():
            tchunks = (tpayload or {}).get("chunks") or []
            if len(tchunks) != len(sum_chunks):
                raise ValueError(
                    f"Worker translation parity mismatch for {lk}: summary={len(sum_chunks)}, {lk}={len(tchunks)}."
                )

    chunk_words = int((worker_result.get("chunks_input") or {}).get("chunk_words") or 180)
    raw_segments = asr_payload.get("segments") or []

    segments: list[ASRSegmentResult] = []
    chunk_seg_map: dict[int, list[ASRSegmentResult]] = {}
    word_cursor = 0
    for idx, seg in enumerate(raw_segments):
        txt = str(seg.get("text") or "").strip()
        words = txt.split()
        c_idx = min(len(chunks_input) - 1, word_cursor // max(1, chunk_words))
        word_cursor += len(words)
        flag, detail, needs_check = screen_asr_segment_risks(txt)
        seg_obj = ASRSegmentResult(
            chunk_index=c_idx,
            segment_index=int(seg.get("id", idx)),
            start_sec=float(seg.get("start", 0.0)),
            end_sec=float(seg.get("end", 0.0)),
            text=txt,
            asr_uncertainty_flag=flag,
            uncertainty_detail=detail,
            needs_audio_check=needs_check,
        )
        segments.append(seg_obj)
        chunk_seg_map.setdefault(c_idx, []).append(seg_obj)

    if not segments:
        full_text = str(asr_payload.get("text") or "").strip()
        dur = float(asr_payload.get("duration") or 0.0)
        flag, detail, needs_check = screen_asr_segment_risks(full_text)
        seg_obj = ASRSegmentResult(
            chunk_index=0,
            segment_index=0,
            start_sec=0.0,
            end_sec=dur,
            text=full_text,
            asr_uncertainty_flag=flag,
            uncertainty_detail=detail,
            needs_audio_check=needs_check,
        )
        segments.append(seg_obj)
        chunk_seg_map[0] = [seg_obj]

    if summarisation_skipped:
        return segments, [], {}, {}

    en_model_tag = f"{model_prefix} ({SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION[:8]})"
    tr_model_tag = f"{model_prefix} ({TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION[:8]})"

    summaries: list[SummaryChunkResult] = []
    lang_maps: dict[int, dict[str, TranslationResult]] = {}
    chunk_token_metrics: dict[int, dict] = {}

    for idx in range(len(chunks_input)):
        src_text = str(chunks_input[idx].get("source_text") or "")
        en_c = sum_chunks[idx]
        mapped_segs = chunk_seg_map.get(idx) or []
        seg_ids = [s.segment_index for s in mapped_segs]
        start_sec = mapped_segs[0].start_sec if mapped_segs else 0.0
        end_sec = mapped_segs[-1].end_sec if mapped_segs else float(asr_payload.get("duration") or 0.0)

        summaries.append(
            SummaryChunkResult(
                chunk_index=idx,
                source_segment_ids=seg_ids,
                start_sec=start_sec,
                end_sec=end_sec,
                source_asr_excerpt=src_text,
                english_note=str(en_c.get("notes") or "").strip(),
                hit_max_new_tokens=bool(en_c.get("hit_max_new_tokens", False)),
                natural_eos=bool(en_c.get("natural_eos", True)),
                model_info=en_model_tag,
            )
        )
        per_lang: dict[str, TranslationResult] = {}
        metrics_row: dict[str, object] = {
            "en_input_tokens": en_c.get("input_tokens"),
            "en_output_tokens": en_c.get("output_tokens"),
            "en_hit_max_new_tokens": bool(en_c.get("hit_max_new_tokens", False)),
            "en_natural_eos": bool(en_c.get("natural_eos", True)),
        }
        for lk, tpayload in translations_dict.items():
            tc = (tpayload or {}).get("chunks", [])[idx]
            meta = SUPPORTED_LANGUAGES.get(lk, {"nllb_code": lk})
            per_lang[lk] = TranslationResult(
                target_language=meta["nllb_code"],
                translated_text=str(tc.get("translation") or "").strip(),
                hit_max_new_tokens=bool(tc.get("hit_max_new_tokens", False)),
                natural_eos=bool(tc.get("natural_eos", True)),
                model_info=tr_model_tag,
                is_real_inference=True,
            )
            metrics_row[f"{lk}_input_tokens"] = tc.get("input_tokens")
            metrics_row[f"{lk}_output_tokens"] = tc.get("output_tokens")
            metrics_row[f"{lk}_input_truncated"] = bool(tc.get("input_truncated", False))
        lang_maps[idx] = per_lang
        chunk_token_metrics[idx] = metrics_row

    return segments, summaries, lang_maps, chunk_token_metrics

def execute_10_stage_pipeline(
    config: AppConfig,
    job_id: str,
    lecture_id: int,
    update_fn,
    pause_fn,
    allow_loopback_urls: bool = False,
    worker_url: str = "",
    worker_token: str = "",
    llm_config: LLMGenerationConfig | None = None,
) -> None:
    """Execute Stages 1-9 clearly while preparing Stage 10 export state."""
    from contextlib import closing

    stage_log: list[dict] = []

    def record_stage(num: int, key: str, pct: int, msg: str, status: str = "running") -> None:
        stage_log.append({
            "stage_num": num,
            "stage_key": key,
            "status": status,
            "message": msg,
            "timestamp": utc_now_iso(),
        })
        update_fn(
            job_id,
            key,
            pct,
            f"Stage {num}/10: {msg}",
            stage_num=num,
            stage_log=stage_log,
            started=(num == 1),
        )

    with closing(connect_sqlite(config.db_path)) as conn:
        lec = conn.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
        if lec is None:
            update_fn(job_id, "failed", 0, "Lecture record missing.", finished=True, error="Lecture not found")
            return
        lec_d = dict(lec)
        intake_mode = lec_d["intake_mode"]
        source_url = lec_d["source_url"]
        raw_stored_ref = str(lec_d["stored_media_path"] or "")
        stored_path = Path(raw_stored_ref) if (raw_stored_ref and not is_cloud_uri(raw_stored_ref)) else None
        title = lec_d["title"]
        has_video = bool(lec_d["has_video_track"])
        backend_mode = lec_d["backend_mode"]
        primary_lang = str(lec_d.get("primary_language") or "en")
        note_template = str(lec_d.get("note_template") or "auto")
        target_note_count_raw = lec_d.get("target_note_count")
        try:
            proc_opts = json.loads(lec_d.get("processing_options_json") or "{}")
        except json.JSONDecodeError:
            proc_opts = {}
        explicit_count = proc_opts.get("explicit_target_note_count")
        target_note_count = int(explicit_count) if explicit_count else None
        try:
            selected_langs = json.loads(lec_d.get("selected_languages_json") or '["en"]')
        except json.JSONDecodeError:
            selected_langs = [primary_lang]
        selected_langs = [l for l in selected_langs if l in SUPPORTED_LANGUAGES]
        if primary_lang in SUPPORTED_LANGUAGES and primary_lang not in selected_langs:
            selected_langs.append(primary_lang)
        if "en" not in selected_langs:
            selected_langs = ["en", *selected_langs]
        target_langs = tuple(l for l in selected_langs if l != "en")

    storage = build_media_storage(config)
    temp_cleanup_paths: list[Path] = []
    try:
        record_stage(1, "media_retrieval", 10, "Validating lecture intake & permitted source access...")
        if intake_mode == "url_submission":
            registry = SourceAdapterRegistry(allow_loopback=allow_loopback_urls)
            retrieval = registry.retrieve(source_url, config.uploads_dir, lecture_id)
            now = utc_now_iso()
            with closing(connect_sqlite(config.db_path)) as conn:
                if not retrieval.succeeded:
                    conn.execute(
                        "UPDATE lectures SET retrieval_status = ?, retrieval_error = ?, updated_at = ? WHERE id = ?",
                        (retrieval.retrieval_status, retrieval.error_message, now, lecture_id),
                    )
                    conn.commit()
                    stage_log[-1]["status"] = "failed"
                    update_fn(
                        job_id,
                        "failed",
                        10,
                        f"Stage 1/10 failed ({retrieval.retrieval_status}): {retrieval.error_message}",
                        stage_num=1,
                        stage_log=stage_log,
                        finished=True,
                        error=retrieval.error_message,
                    )
                    return
                stored_path = retrieval.local_media_path
                persisted_media_ref = str(stored_path)
                if storage.is_cloud and stored_path and stored_path.is_file():
                    persisted_media_ref = storage.save_file(f"uploads/lec_{lecture_id}_{stored_path.name}", stored_path)
                    temp_cleanup_paths.append(stored_path)
                if conn.execute("SELECT 1 FROM lectures WHERE id = ?", (lecture_id,)).fetchone() is None:
                    return
                generic_title = (
                    not title.strip()
                    or title == source_url
                    or title == lec_d.get("source_filename")
                    or title == "watch"
                    or title.startswith(("http://", "https://", f"{retrieval.descriptor.platform}_"))
                )
                if retrieval.media_title and generic_title:
                    title = retrieval.media_title
                    conn.execute(
                        """
                        UPDATE lectures
                        SET title = ?, document_title = ?, stored_media_path = ?, file_size_bytes = ?, retrieval_status = ?, retrieval_error = '', updated_at = ?
                        WHERE id = ?
                        """,
                        (title, title, persisted_media_ref, retrieval.file_size_bytes, retrieval.retrieval_status, now, lecture_id),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE lectures
                        SET stored_media_path = ?, file_size_bytes = ?, retrieval_status = ?, retrieval_error = '', updated_at = ?
                        WHERE id = ?
                        """,
                        (persisted_media_ref, retrieval.file_size_bytes, retrieval.retrieval_status, now, lecture_id),
                    )
                conn.commit()
        elif storage.is_cloud and raw_stored_ref:
            dl_path = storage.download_to_temp(raw_stored_ref)
            if dl_path is not None:
                stored_path = dl_path
                temp_cleanup_paths.append(dl_path)
        pause_fn()

        active_llm_cfg = _default_llm_config(config, llm_config)
        has_active_external_llm = active_llm_cfg.provider != "none" and bool(active_llm_cfg.api_key)
        plan = resolve_execution_plan(
            backend_mode,
            worker_url=worker_url,
            worker_token=worker_token,
            llm_provider=active_llm_cfg.provider,
            llm_has_key=has_active_external_llm,
        )
        resolved_backend = plan["resolved_backend"]
        needs_strict_wav = resolved_backend not in {"sample_stub", "cloud_api"}

        record_stage(2, "audio_extraction", 20, "Extracting and normalizing 16 kHz mono audio stream...")
        norm_target = config.uploads_dir / f"norm_{lecture_id}_16k.wav"
        audio_path, norm_msg = normalize_audio_to_16k_mono(
            stored_path,
            norm_target,
            strict_wav=needs_strict_wav,
        )
        if storage.is_cloud and norm_target.is_file() and audio_path == norm_target:
            temp_cleanup_paths.append(norm_target)
        if needs_strict_wav and (audio_path is None or not audio_path.is_file()):
            raise RuntimeError(f"No valid 16 kHz mono audio file available for {resolved_backend} inference.")
        dur_sec = probe_media_duration(audio_path) or probe_media_duration(stored_path)
        pause_fn()

        bundle = build_pipeline_bundle(
            backend_mode,
            worker_url=worker_url,
            worker_token=worker_token,
            llm_provider=active_llm_cfg.provider,
            llm_model=active_llm_cfg.model,
            llm_api_key=active_llm_cfg.api_key,
            allow_llm_env_fallback=active_llm_cfg.allow_env_fallback,
        )

        remote_job_id = ""
        worker_result: dict | None = None
        summaries: list[SummaryChunkResult] = []
        lang_maps: dict[int, dict[str, TranslationResult]] = {}
        chunk_token_metrics: dict[int, dict] = {}
        asr_cloud_usage: dict | None = None

        if resolved_backend == "remote_worker":
            client = ColabRemoteClient(worker_url, worker_token)
            last_stage_num = 3
            last_stage_key = "asr_transcription"
            last_pct = 35
            try:
                record_stage(3, "asr_transcription", 30, f"Submitting 16 kHz audio to remote GPU worker ({ASR_MODEL_ID}@{ASR_REVISION[:8]})...")
                submit_resp = client.submit_job(audio_path, lecture_title=title, target_languages=target_langs)
                remote_job_id = str(submit_resp["worker_job_id"])
                update_fn(
                    job_id,
                    "asr_transcription",
                    32,
                    f"Stage 3/10: Remote job {remote_job_id[:8]} queued on worker.",
                    stage_num=3,
                    stage_log=stage_log,
                    remote_job_id=remote_job_id,
                )

                seen_remote_stages: set[str] = set()

                def _on_remote_progress(st_payload: dict) -> None:
                    nonlocal last_stage_num, last_stage_key, last_pct
                    r_key = str(st_payload.get("stage_key") or "")
                    r_msg = str(st_payload.get("stage_message") or r_key)
                    if r_key == "asr_transcription" and r_key not in seen_remote_stages:
                        seen_remote_stages.add(r_key)
                        last_stage_num, last_stage_key, last_pct = 3, "asr_transcription", 38
                        record_stage(3, "asr_transcription", 38, r_msg)
                    elif r_key == "english_summarisation" and r_key not in seen_remote_stages:
                        seen_remote_stages.add(r_key)
                        last_stage_num, last_stage_key, last_pct = 5, "english_summarisation", 60
                        record_stage(5, "english_summarisation", 60, r_msg)
                    elif r_key == "translating_hi_ur" and r_key not in seen_remote_stages:
                        seen_remote_stages.add(r_key)
                        last_stage_num, last_stage_key, last_pct = 7, "translation_hi_ur", 84
                        record_stage(7, "translation_hi_ur", 84, r_msg)

                worker_result = client.poll_until_complete(remote_job_id, on_progress=_on_remote_progress)
            except ColabWorkerDisconnectedError as exc:
                stage_log.append({
                    "stage_num": last_stage_num,
                    "stage_key": last_stage_key,
                    "status": "interrupted",
                    "message": f"Remote inference worker disconnected cleanly without stub fallback: {exc}",
                    "timestamp": utc_now_iso(),
                })
                update_fn(
                    job_id,
                    "interrupted",
                    last_pct,
                    f"Interrupted at Stage {last_stage_num}/10: Remote worker disconnected ({exc}).",
                    stage_num=last_stage_num,
                    stage_log=stage_log,
                    finished=True,
                    error=str(exc),
                    remote_job_id=remote_job_id,
                )
                return

            segments, summaries, lang_maps, chunk_token_metrics = _align_worker_asr_and_chunks(
                worker_result, model_prefix="COLAB_T4_REAL"
            )
            dur_sec = dur_sec or worker_result.get("asr", {}).get("duration")
        elif resolved_backend in {"local_cpu", "local_gpu"}:
            record_stage(3, "asr_transcription", 35, f"Running local {resolved_backend} ASR ({plan['asr_device']}/{plan['asr_compute_type']})...")
            eng = LocalModelInferenceEngine(plan)
            if has_active_external_llm and "run_summarisation_chunks" in inspect.signature(eng.run_full_lecture).parameters:
                worker_result = eng.run_full_lecture(
                    audio_path,
                    target_languages=target_langs,
                    run_summarisation_chunks=False,
                )
            else:
                worker_result = eng.run_full_lecture(audio_path, target_languages=target_langs)
            if has_active_external_llm:
                record_stage(
                    5,
                    "english_summarisation",
                    60,
                    f"Skipped local Qwen2.5 chunk inference ({SUMMARISER_MODEL_ID}); delegating study-note synthesis to {active_llm_cfg.provider}:{active_llm_cfg.model}.",
                )
            else:
                record_stage(5, "english_summarisation", 60, f"Completed local {resolved_backend} English summarisation ({SUMMARISER_MODEL_ID}).")
                record_stage(7, "translation_hi_ur", 84, f"Completed local {resolved_backend} translation ({', '.join(target_langs) if target_langs else 'English only'}).")
            segments, summaries, lang_maps, chunk_token_metrics = _align_worker_asr_and_chunks(
                worker_result, model_prefix=f"LOCAL_{resolved_backend.upper()}"
            )
            dur_sec = dur_sec or worker_result.get("asr", {}).get("duration")
        elif resolved_backend == "cloud_api":
            if active_llm_cfg.provider != "gemini":
                raise RuntimeError(
                    f"Cloud API audio transcription requires Gemini API when no GPU/Whisper worker is connected "
                    f"(active provider: {active_llm_cfg.provider})."
                )
            src_audio = audio_path if (audio_path and audio_path.is_file()) else stored_path
            if src_audio is None or not src_audio.is_file():
                raise RuntimeError("No audio or video media file available for Cloud API transcription.")
            record_stage(3, "asr_transcription", 35, f"Transcribing lecture audio via {active_llm_cfg.provider}:{active_llm_cfg.model}...")
            raw_segs, asr_call_res = transcribe_audio_with_gemini(
                src_audio,
                active_llm_cfg,
                duration_sec=dur_sec,
                lecture_title=title,
            )
            asr_cloud_usage = {
                "provider": asr_call_res.provider,
                "model": asr_call_res.model,
                "total_tokens": asr_call_res.total_tokens,
                "estimated_cost_usd": asr_call_res.estimated_cost_usd,
            }
            segments = []
            for idx, rseg in enumerate(raw_segs):
                txt = str(rseg.get("text") or "").strip()
                flag, detail, needs_check = screen_asr_segment_risks(txt)
                segments.append(
                    ASRSegmentResult(
                        chunk_index=idx // 4,
                        segment_index=idx,
                        start_sec=float(rseg.get("start", 0.0)),
                        end_sec=float(rseg.get("end", 0.0)),
                        text=txt,
                        asr_uncertainty_flag=flag,
                        uncertainty_detail=detail,
                        needs_audio_check=needs_check,
                    )
                )
            pause_fn()
        else:
            record_stage(3, "asr_transcription", 35, f"Transcribing speech ({bundle.asr.provider_id})...")
            segments = bundle.asr.transcribe(audio_path, duration_sec=dur_sec, lecture_title=title)
            pause_fn()

        record_stage(4, "transcript_reliability", 48, "Running transcript reliability, polarity & speech-gap checks...")
        seg_dicts = [
            {
                "chunk_index": s.chunk_index,
                "segment_index": s.segment_index,
                "start_sec": s.start_sec,
                "end_sec": s.end_sec,
                "text": s.text,
            }
            for s in segments
        ]
        speech_gap_report = scan_wav_speech_gaps(audio_path, seg_dicts)
        now = utc_now_iso()
        with closing(connect_sqlite(config.db_path)) as conn:
            if conn.execute("SELECT 1 FROM lectures WHERE id = ?", (lecture_id,)).fetchone() is None:
                return
            if dur_sec is not None:
                norm_db_ref = "" if storage.is_cloud else (str(audio_path) if audio_path else "")
                conn.execute(
                    "UPDATE lectures SET duration_sec = ?, normalized_audio_path = ?, updated_at = ? WHERE id = ?",
                    (dur_sec, norm_db_ref, now, lecture_id),
                )
            conn.execute("DELETE FROM transcript_segments WHERE lecture_id = ?", (lecture_id,))
            for seg in segments:
                conn.execute(
                    """
                    INSERT INTO transcript_segments (
                        lecture_id, chunk_index, segment_index, start_sec, end_sec,
                        orig_start_sec, orig_end_sec, timestamp_label,
                        asr_text, edited_text, user_edited, asr_uncertainty_flag, uncertainty_detail, needs_audio_check, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                    """,
                    (
                        lecture_id,
                        seg.chunk_index,
                        seg.segment_index,
                        seg.start_sec,
                        seg.end_sec,
                        seg.start_sec,
                        seg.end_sec,
                        f"{fmt_timestamp(seg.start_sec)}-{fmt_timestamp(seg.end_sec)}",
                        seg.text,
                        seg.text,
                        seg.asr_uncertainty_flag,
                        seg.uncertainty_detail,
                        1 if seg.needs_audio_check else 0,
                        now,
                    ),
                )
            conn.commit()
        pause_fn()

        if resolved_backend == "sample_stub":
            record_stage(5, "english_summarisation", 60, "Understanding lecture content & organising study sections...")
            summaries = bundle.summariser.summarise_chunks(segments)
            pause_fn()

        stage6_msg = (
            f"Synthesising structured study notes via {active_llm_cfg.provider}:{active_llm_cfg.model}..."
            if has_active_external_llm
            else "Synthesising topic-structured study notes, equations & safeguards..."
        )
        record_stage(6, "concept_integrity", 72, stage6_msg)
        sections, structure_analysis = synthesize_study_sections(
            segments,
            summaries,
            template_key=note_template,
            target_note_count=target_note_count,
            is_real_inference=(resolved_backend != "sample_stub" and (worker_result is not None or resolved_backend == "cloud_api")),
            lecture_title=title,
            llm_config=active_llm_cfg,
        )
        if has_active_external_llm and structure_analysis.get("llm_fallback_error"):
            record_stage(
                6,
                "concept_integrity",
                76,
                f"External LLM failed ({str(structure_analysis['llm_fallback_error'])[:140]}); fell back to local academic synthesizer.",
            )
        pause_fn()

        if resolved_backend == "sample_stub" or has_active_external_llm:
            lang_msg = (
                f"Translating study notes into {', '.join(target_langs)}..."
                if target_langs
                else "Preparing study document in primary language (English only; translation skipped)."
            )
            record_stage(7, "translation_hi_ur", 84, lang_msg)
            pause_fn()

        record_stage(8, "translation_quality", 93, "Verifying technical terms, equations & document formatting...")
        seg_flag_by_chunk = {seg.chunk_index: seg.asr_uncertainty_flag for seg in segments}
        now = utc_now_iso()
        is_real = resolved_backend != "sample_stub" and (worker_result is not None or resolved_backend == "cloud_api")
        telemetry_summary = {
            "pipeline_stages_completed": 10,
            "normalization_note": norm_msg,
            "speech_gap_audit": speech_gap_report,
            "is_real_inference": is_real,
            "resolved_backend": resolved_backend,
            "selected_languages": selected_langs,
            "primary_language": primary_lang,
            "detected_profile": structure_analysis.get("detected_profile", "general"),
            "boilerplate_removed_words": structure_analysis.get("boilerplate_removed_words", 0),
            "study_quality_audit": structure_analysis.get("study_quality_audit") or {},
            "asr_cloud_usage": asr_cloud_usage,
            "llm_usage": structure_analysis.get("llm_usage"),
            "llm_fallback_error": structure_analysis.get("llm_fallback_error", ""),
            "flagged_notes_heuristic_count": 0,
        }
        if is_real and worker_result is not None:
            telemetry_summary.update({
                "remote_job_id": remote_job_id,
                "inputs_sha256": (worker_result.get("chunks_input") or {}).get("inputs_sha256", ""),
                "prompt_hash": QWEN_PROMPT_HASH,
                "pinned_revisions": worker_result.get("pinned_revisions") or {},
                "hardware": worker_result.get("hardware") or plan.get("hardware") or {},
                "execution_plan": plan,
                "stage_timings": {
                    "asr": (worker_result.get("asr") or {}).get("timings"),
                    "summary_en": (worker_result.get("summary_en") or {}).get("timings"),
                    **{
                        f"translation_{lk}": ((worker_result.get("translations") or {}).get(lk) or {}).get("timings")
                        for lk in target_langs
                    },
                },
            })
        grouped_same_len = len(sections) == len(summaries)
        inserted_note_ids: list[int] = []
        with closing(connect_sqlite(config.db_path)) as conn:
            if conn.execute("SELECT 1 FROM lectures WHERE id = ?", (lecture_id,)).fetchone() is None:
                return
            conn.execute("DELETE FROM lecture_notes WHERE lecture_id = ?", (lecture_id,))
            for sec in sections:
                sec_idx = sec["chunk_index"]
                per_lang_tr = dict(lang_maps.get(sec_idx) or {}) if grouped_same_len else {}
                if not per_lang_tr and target_langs:
                    for lk in target_langs:
                        nllb_code = SUPPORTED_LANGUAGES[lk]["nllb_code"]
                        per_lang_tr[lk] = bundle.translator.translate(sec["english_note"], target_lang=nllb_code)

                hi_res = per_lang_tr.get("hi")
                ur_res = per_lang_tr.get("ur")
                extra_tr_dict = {
                    lk: {
                        "text": tr.translated_text,
                        "hit_max_new_tokens": tr.hit_max_new_tokens,
                        "natural_eos": tr.natural_eos,
                    }
                    for lk, tr in per_lang_tr.items()
                    if lk not in {"hi", "ur"}
                }
                first_sid = sec["source_segment_ids"][0] if sec["source_segment_ids"] else sec_idx
                upstream_flag = seg_flag_by_chunk.get(first_sid, seg_flag_by_chunk.get(sec_idx, "Clean"))
                risks, provenance, tr_metrics = assess_note_risks(
                    sec["source_asr_excerpt"],
                    sec["english_note"],
                    hi_res.translated_text if hi_res else None,
                    ur_res.translated_text if ur_res else None,
                    asr_uncertainty_flag=upstream_flag,
                    has_video_track=has_video,
                    hi_hit_cap=hi_res.hit_max_new_tokens if hi_res else False,
                    hi_natural_eos=hi_res.natural_eos if hi_res else True,
                    ur_hit_cap=ur_res.hit_max_new_tokens if ur_res else False,
                    ur_natural_eos=ur_res.natural_eos if ur_res else True,
                    extra_translations=extra_tr_dict,
                )
                if is_real and grouped_same_len and sec_idx in chunk_token_metrics:
                    tr_metrics.update(chunk_token_metrics[sec_idx])
                if risks:
                    telemetry_summary["flagged_notes_heuristic_count"] += 1
                math_terms = extract_math_terms(sec["source_asr_excerpt"])
                preserved_terms = sec["preserved_terms"]
                translations_json_obj = {
                    lk: {
                        "text": tr.translated_text,
                        "nllb_code": SUPPORTED_LANGUAGES[lk]["nllb_code"],
                        "stale": False,
                        "user_edited": False,
                        "hit_max_new_tokens": tr.hit_max_new_tokens,
                        "natural_eos": tr.natural_eos,
                        "model_info": tr.model_info,
                        "updated_at": now,
                    }
                    for lk, tr in per_lang_tr.items()
                }
                cur_note = conn.execute(
                    """
                    INSERT INTO lecture_notes (
                        lecture_id, chunk_index, sort_order, note_title, section_type, content_html,
                        is_ai_suggested, needs_review, source_segment_ids,
                        start_sec, end_sec, timestamp_range,
                        source_asr_excerpt, english_note, hindi_translation, urdu_translation,
                        translations_json, terminology_terms_json, preserved_terms_json,
                        translation_metrics_json, verification_state,
                        is_selected, note_status, risk_flags_json, error_provenance, pipeline_model_info, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unreviewed_heuristic', 1, 'active', ?, ?, ?, ?)
                    """,
                    (
                        lecture_id,
                        sec["chunk_index"],
                        sec["sort_order"],
                        sec["note_title"],
                        sec["section_type"],
                        sec["content_html"],
                        ",".join(str(x) for x in sec["source_segment_ids"]),
                        sec["start_sec"],
                        sec["end_sec"],
                        f"{fmt_timestamp(sec['start_sec'])}-{fmt_timestamp(sec['end_sec'])}",
                        sec["source_asr_excerpt"],
                        sec["english_note"],
                        hi_res.translated_text if hi_res else "",
                        ur_res.translated_text if ur_res else "",
                        json.dumps(translations_json_obj, ensure_ascii=False),
                        json.dumps(math_terms, ensure_ascii=False),
                        json.dumps(preserved_terms, ensure_ascii=False),
                        json.dumps(tr_metrics, ensure_ascii=False),
                        json.dumps(risks, ensure_ascii=False),
                        provenance,
                        sec["model_info"],
                        now,
                    ),
                )
                inserted_note_ids.append(int(cur_note.lastrowid))

            if proc_opts.get("suggest_diagrams", True):
                existing_diag_count = conn.execute("SELECT COUNT(*) FROM lecture_diagrams WHERE lecture_id = ?", (lecture_id,)).fetchone()[0]
                if existing_diag_count == 0:
                    suggested_diags = suggest_diagrams_for_lecture(sections, structure_analysis, lecture_title=title)
                    for d_idx, sd in enumerate(suggested_diags):
                        att_sec_idx = sd.get("attached_section_index")
                        att_note_id = (
                            inserted_note_ids[int(att_sec_idx)]
                            if isinstance(att_sec_idx, int) and 0 <= int(att_sec_idx) < len(inserted_note_ids)
                            else None
                        )
                        conn.execute(
                            """
                            INSERT INTO lecture_diagrams (
                                lecture_id, attached_note_id, title, diagram_type, placement_mode, suggestion_status,
                                sort_order, is_selected, width, height, objects_json, svg_snapshot, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 920, 420, ?, ?, ?, ?)
                            """,
                            (
                                lecture_id,
                                att_note_id,
                                sd["title"],
                                sd["diagram_type"],
                                "attached" if att_note_id else sd.get("placement_mode", "standalone"),
                                sd.get("suggestion_status", "suggested"),
                                d_idx,
                                json.dumps(sd["objects"], ensure_ascii=False),
                                sd["svg_snapshot"],
                                now,
                                now,
                            ),
                        )
            conn.execute(
                "UPDATE lectures SET transcript_dirty = 0, notes_disclaimer = ?, stage_telemetry_json = ?, hardware_profile_json = ?, updated_at = ? WHERE id = ?",
                (
                    bundle.hardware_notice,
                    json.dumps(telemetry_summary, ensure_ascii=False),
                    json.dumps(plan, ensure_ascii=False),
                    now,
                    lecture_id,
                ),
            )
            try:
                conn.commit()
            except Exception as exc:
                if not is_integrity_error(exc):
                    raise
                conn.rollback()
                return
        pause_fn()

        stage_log.append({
            "stage_num": 9,
            "stage_key": "user_review",
            "status": "ready",
            "message": "Workspace ready for transcript/note editing, visual diagrams, and error verification.",
            "timestamp": utc_now_iso(),
        })
        stage_log.append({
            "stage_num": 10,
            "stage_key": "export",
            "status": "ready",
            "message": "PDF, Markdown, JSON, and TXT export endpoints active.",
            "timestamp": utc_now_iso(),
        })
        used_external_llm = bool(structure_analysis.get("llm_usage")) and not bool(structure_analysis.get("llm_fallback_error"))
        if used_external_llm:
            notes_engine_label = f"{active_llm_cfg.provider}:{active_llm_cfg.model}"
        elif is_real:
            notes_engine_label = SUMMARISER_MODEL_ID if summaries else "Local Academic Note Synthesizer"
        else:
            notes_engine_label = "Sample/Stub Synthesizer"
        asr_engine_label = (
            f"{active_llm_cfg.provider}:{active_llm_cfg.model}"
            if resolved_backend == "cloud_api"
            else ASR_MODEL_ID
        )
        tr_label = (
            (f"{active_llm_cfg.provider}:{active_llm_cfg.model}" if resolved_backend == "cloud_api" else TRANSLATION_MODEL_ID)
            + f" ({', '.join(target_langs)})"
            if (is_real and target_langs)
            else (", ".join(target_langs) if target_langs else "English-only")
        )
        done_msg = (
            f"Completed 10-stage {resolved_backend} pipeline (ASR: {asr_engine_label}; Study Notes: {notes_engine_label}; Languages: {tr_label}); ready for review."
            if is_real
            else (
                f"Completed 10-stage Sample/Stub pipeline (Study Notes: {notes_engine_label}); ready for review, diagrams, and PDF export."
                if used_external_llm
                else "Completed 10-stage Sample/Stub pipeline; ready for review, diagrams, and PDF export."
            )
        )
        update_fn(
            job_id,
            "completed",
            100,
            done_msg,
            stage_num=10,
            stage_log=stage_log,
            finished=True,
        )
    finally:
        for tp in temp_cleanup_paths:
            try:
                if tp and tp.is_file():
                    tp.unlink()
            except OSError:
                pass

def regenerate_notes_from_transcript(
    config: AppConfig,
    lecture_id: int,
    *,
    worker_url: str = "",
    worker_token: str = "",
    llm_config: LLMGenerationConfig | None = None,
) -> int:
    """Regenerate lecture notes and active translations from user-corrected transcript_segments."""
    from contextlib import closing
    from .frozen_spec import CHUNK_WORDS, chunk_asr_words, compute_chunks_sha256

    with closing(connect_sqlite(config.db_path)) as conn:
        lec = conn.execute("SELECT * FROM lectures WHERE id = ?", (lecture_id,)).fetchone()
        if lec is None:
            raise ValueError("Lecture not found.")
        seg_rows = conn.execute(
            "SELECT * FROM transcript_segments WHERE lecture_id = ? ORDER BY chunk_index, segment_index, id",
            (lecture_id,),
        ).fetchall()
        if not seg_rows:
            raise ValueError("No transcript segments available to regenerate notes.")

        title = str(lec["title"] or "")
        has_video = bool(lec["has_video_track"])
        backend_mode = lec["backend_mode"]
        note_template = str(lec["note_template"] or "auto")
        target_note_count = None
        try:
            proc_opts = json.loads(lec["processing_options_json"] or "{}")
        except json.JSONDecodeError:
            proc_opts = {}
        if proc_opts.get("explicit_target_note_count"):
            target_note_count = int(proc_opts["explicit_target_note_count"])
        try:
            selected_langs = json.loads(lec["selected_languages_json"] or '["en"]')
        except json.JSONDecodeError:
            selected_langs = ["en"]
        selected_langs = [l for l in selected_langs if l in SUPPORTED_LANGUAGES]
        target_langs = tuple(l for l in selected_langs if l != "en")

        segments = [
            ASRSegmentResult(
                chunk_index=int(r["chunk_index"]),
                segment_index=int(r["segment_index"]),
                start_sec=float(r["start_sec"]),
                end_sec=float(r["end_sec"]),
                text=str(r["edited_text"] or r["asr_text"]),
                asr_uncertainty_flag=str(r["asr_uncertainty_flag"] or "Clean"),
                uncertainty_detail=str(r["uncertainty_detail"] or ""),
                needs_audio_check=bool(r["needs_audio_check"]),
            )
            for r in seg_rows
        ]

    plan = resolve_execution_plan(backend_mode, worker_url=worker_url, worker_token=worker_token)
    resolved_backend = plan["resolved_backend"]
    bundle = build_pipeline_bundle(backend_mode, worker_url=worker_url, worker_token=worker_token)

    active_llm_cfg = _default_llm_config(config, llm_config)
    has_active_external_llm = active_llm_cfg.provider != "none" and bool(active_llm_cfg.api_key)

    summaries: list[SummaryChunkResult] = []
    lang_maps: dict[int, dict[str, TranslationResult]] = {}

    if not has_active_external_llm:
        if resolved_backend in {"local_cpu", "local_gpu"}:
            full_text = " ".join(s.text for s in segments).strip()
            chunks = chunk_asr_words(full_text, chunk_words=CHUNK_WORDS)
            inputs_sha = compute_chunks_sha256(chunks)
            eng = LocalModelInferenceEngine(plan)
            sum_res = eng.run_summarisation(chunks, inputs_sha)
            en_notes = [c["notes"] for c in sum_res["chunks"]]
            tr_payloads = {lk: eng.run_translation(en_notes, lk, inputs_sha256=inputs_sha) for lk in target_langs}
            synthetic_worker_res = {
                "asr": {"text": full_text, "duration": segments[-1].end_sec, "segments": [{"id": s.segment_index, "start": s.start_sec, "end": s.end_sec, "text": s.text} for s in segments]},
                "chunks_input": {"chunk_words": CHUNK_WORDS, "inputs_sha256": inputs_sha, "chunks": [{"index": i, "source_text": c} for i, c in enumerate(chunks)]},
                "summary_en": sum_res,
                "translations": tr_payloads,
            }
            _, summaries, lang_maps, _ = _align_worker_asr_and_chunks(synthetic_worker_res, model_prefix=f"LOCAL_{resolved_backend.upper()}")
        else:
            summaries = bundle.summariser.summarise_chunks(segments)
            for sc in summaries:
                lang_maps[sc.chunk_index] = {
                    lk: bundle.translator.translate(sc.english_note, target_lang=SUPPORTED_LANGUAGES[lk]["nllb_code"])
                    for lk in target_langs
                }

    sections, _ = synthesize_study_sections(
        segments,
        summaries,
        template_key=note_template,
        target_note_count=target_note_count,
        is_real_inference=(resolved_backend != "sample_stub"),
        lecture_title=title,
        llm_config=active_llm_cfg,
    )
    seg_flag_by_chunk = {s.chunk_index: s.asr_uncertainty_flag for s in segments}
    now = utc_now_iso()
    with closing(connect_sqlite(config.db_path)) as conn:
        if conn.execute("SELECT 1 FROM lectures WHERE id = ?", (lecture_id,)).fetchone() is None:
            return 0
        existing_rows = conn.execute(
            "SELECT * FROM lecture_notes WHERE lecture_id = ?", (lecture_id,)
        ).fetchall()
        delete_ids: list[int] = []
        preserved_count = 0
        max_sort = -1
        for er in existing_rows:
            try:
                tr_obj = json.loads(er["translations_json"] or "{}")
            except json.JSONDecodeError:
                tr_obj = {}
            any_tr_edited = isinstance(tr_obj, dict) and any(
                bool(isinstance(v, dict) and v.get("user_edited")) for v in tr_obj.values()
            )
            is_user_protected = (
                bool(er["user_edited_en"])
                or bool(er["user_edited_hi"])
                or bool(er["user_edited_ur"])
                or any_tr_edited
                or str(er["pipeline_model_info"] or "").lower().startswith("user")
                or str(er["note_status"] or "") == "deleted"
            )
            if is_user_protected:
                preserved_count += 1
                max_sort = max(max_sort, int(er["sort_order"] or 0))
            else:
                delete_ids.append(int(er["id"]))
        if delete_ids:
            ph = ",".join("?" for _ in delete_ids)
            conn.execute(
                f"UPDATE lecture_diagrams SET attached_note_id = NULL, placement_mode = 'standalone' WHERE attached_note_id IN ({ph})",
                delete_ids,
            )
            conn.execute(f"DELETE FROM note_revisions WHERE note_id IN ({ph})", delete_ids)
            conn.execute(f"DELETE FROM lecture_notes WHERE id IN ({ph})", delete_ids)
        base_sort = max_sort + 1
        grouped_same_len = len(sections) == len(summaries)
        for idx, sec in enumerate(sections):
            sec_idx = sec["chunk_index"]
            per_lang_tr = dict(lang_maps.get(sec_idx) or {}) if grouped_same_len else {}
            if not per_lang_tr and target_langs:
                for lk in target_langs:
                    per_lang_tr[lk] = bundle.translator.translate(sec["english_note"], target_lang=SUPPORTED_LANGUAGES[lk]["nllb_code"])
            hi_res = per_lang_tr.get("hi")
            ur_res = per_lang_tr.get("ur")
            extra_tr = {
                lk: {"text": tr.translated_text, "hit_max_new_tokens": tr.hit_max_new_tokens, "natural_eos": tr.natural_eos}
                for lk, tr in per_lang_tr.items()
                if lk not in {"hi", "ur"}
            }
            first_sid = sec["source_segment_ids"][0] if sec["source_segment_ids"] else sec_idx
            risks, provenance, tr_metrics = assess_note_risks(
                sec["source_asr_excerpt"],
                sec["english_note"],
                hi_res.translated_text if hi_res else None,
                ur_res.translated_text if ur_res else None,
                asr_uncertainty_flag=seg_flag_by_chunk.get(first_sid, seg_flag_by_chunk.get(sec_idx, "Clean")),
                has_video_track=has_video,
                extra_translations=extra_tr,
            )
            translations_json_obj = {
                lk: {
                    "text": tr.translated_text,
                    "nllb_code": SUPPORTED_LANGUAGES[lk]["nllb_code"],
                    "stale": False,
                    "user_edited": False,
                    "hit_max_new_tokens": tr.hit_max_new_tokens,
                    "natural_eos": tr.natural_eos,
                    "model_info": tr.model_info,
                    "updated_at": now,
                }
                for lk, tr in per_lang_tr.items()
            }
            conn.execute(
                """
                INSERT INTO lecture_notes (
                    lecture_id, chunk_index, sort_order, note_title, section_type, content_html,
                    is_ai_suggested, needs_review, source_segment_ids,
                    start_sec, end_sec, timestamp_range,
                    source_asr_excerpt, english_note, hindi_translation, urdu_translation,
                    translations_json, terminology_terms_json, preserved_terms_json,
                    translation_metrics_json, verification_state,
                    is_selected, note_status, risk_flags_json, error_provenance, pipeline_model_info, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unreviewed_heuristic', 1, 'active', ?, ?, ?, ?)
                """,
                (
                    lecture_id,
                    sec_idx,
                    base_sort + idx,
                    sec["note_title"],
                    sec["section_type"],
                    sec["content_html"],
                    ",".join(str(x) for x in sec["source_segment_ids"]),
                    sec["start_sec"],
                    sec["end_sec"],
                    f"{fmt_timestamp(sec['start_sec'])}-{fmt_timestamp(sec['end_sec'])}",
                    sec["source_asr_excerpt"],
                    sec["english_note"],
                    hi_res.translated_text if hi_res else "",
                    ur_res.translated_text if ur_res else "",
                    json.dumps(translations_json_obj, ensure_ascii=False),
                    json.dumps(extract_math_terms(sec["source_asr_excerpt"]), ensure_ascii=False),
                    json.dumps(sec["preserved_terms"], ensure_ascii=False),
                    json.dumps(tr_metrics, ensure_ascii=False),
                    json.dumps(risks, ensure_ascii=False),
                    provenance,
                    sec["model_info"],
                    now,
                ),
            )
        conn.execute("UPDATE lectures SET transcript_dirty = 0, updated_at = ? WHERE id = ?", (now, lecture_id))
        try:
            conn.commit()
        except Exception as exc:
            if not is_integrity_error(exc):
                raise
            conn.rollback()
            return 0
    return len(sections)


def regenerate_single_note_from_transcript(
    config: AppConfig,
    note_id: int,
    *,
    force: bool = False,
    worker_url: str = "",
    worker_token: str = "",
    llm_config: LLMGenerationConfig | None = None,
) -> dict:
    """Regenerate one selected note from its linked transcript segments while protecting manual edits unless forced."""
    from contextlib import closing

    with closing(connect_sqlite(config.db_path)) as conn:
        note_row = conn.execute("SELECT * FROM lecture_notes WHERE id = ?", (note_id,)).fetchone()
        if note_row is None:
            raise ValueError("Note not found.")
        if bool(note_row["user_edited_en"]) and not force:
            raise ValueError("Note has manual edits protected from overwrite. Pass force=true to regenerate.")
        lec = conn.execute("SELECT * FROM lectures WHERE id = ?", (note_row["lecture_id"],)).fetchone()
        if lec is None:
            raise ValueError("Parent lecture not found.")
        seg_rows = conn.execute(
            "SELECT * FROM transcript_segments WHERE lecture_id = ? ORDER BY chunk_index, segment_index, id",
            (note_row["lecture_id"],),
        ).fetchall()
        if not seg_rows:
            raise ValueError("No transcript segments available for this lecture.")

        linked_ids = {int(x) for x in str(note_row["source_segment_ids"] or "").split(",") if x.strip().isdigit()}
        matched = [r for r in seg_rows if int(r["segment_index"]) in linked_ids]
        if not matched:
            n0, n1 = float(note_row["start_sec"] or 0.0), float(note_row["end_sec"] or 0.0)
            matched = [r for r in seg_rows if float(r["end_sec"]) >= n0 and float(r["start_sec"]) <= n1] or list(seg_rows)

        note_segs = [
            ASRSegmentResult(
                chunk_index=int(r["chunk_index"]),
                segment_index=int(r["segment_index"]),
                start_sec=float(r["start_sec"]),
                end_sec=float(r["end_sec"]),
                text=str(r["edited_text"] or r["asr_text"]),
                asr_uncertainty_flag=str(r["asr_uncertainty_flag"] or "Clean"),
                uncertainty_detail=str(r["uncertainty_detail"] or ""),
                needs_audio_check=bool(r["needs_audio_check"]),
            )
            for r in matched
        ]
        backend_mode = str(lec["backend_mode"] or "auto")
        title = str(lec["title"] or "")
        note_template = str(lec["note_template"] or "auto")
        has_video = bool(lec["has_video_track"])
        old_en = str(note_row["english_note"] or "")
        try:
            tr_map = json.loads(note_row["translations_json"] or "{}")
        except json.JSONDecodeError:
            tr_map = {}
        if not isinstance(tr_map, dict):
            tr_map = {}

    active_llm_cfg = _default_llm_config(config, llm_config)
    sec, _ = regenerate_single_study_note(
        note_segs,
        lecture_title=title,
        template_key=note_template,
        is_real_inference=(backend_mode != "sample_stub"),
        llm_config=active_llm_cfg,
    )

    for entry in tr_map.values():
        if isinstance(entry, dict) and entry.get("text"):
            entry["stale"] = True

    first_flag = note_segs[0].asr_uncertainty_flag if note_segs else "Clean"
    risks, provenance, tr_metrics = assess_note_risks(
        sec["source_asr_excerpt"],
        sec["english_note"],
        tr_map.get("hi", {}).get("text") if isinstance(tr_map.get("hi"), dict) else None,
        tr_map.get("ur", {}).get("text") if isinstance(tr_map.get("ur"), dict) else None,
        asr_uncertainty_flag=first_flag,
        has_video_track=has_video,
    )
    now = utc_now_iso()
    with closing(connect_sqlite(config.db_path)) as conn:
        if old_en != sec["english_note"]:
            conn.execute(
                "INSERT INTO note_revisions (note_id, stage, previous_value, new_value, created_at) VALUES (?, 'regenerate_en', ?, ?, ?)",
                (note_id, old_en, sec["english_note"], now),
            )
        conn.execute(
            """
            UPDATE lecture_notes
            SET note_title = ?, section_type = ?, content_html = ?, english_note = ?,
                source_asr_excerpt = ?, preserved_terms_json = ?, terminology_terms_json = ?,
                translations_json = ?, translation_stale_hi = ?, translation_stale_ur = ?,
                risk_flags_json = ?, error_provenance = ?, translation_metrics_json = ?,
                pipeline_model_info = ?, user_edited_en = 0, needs_review = 0, updated_at = ?
            WHERE id = ?
            """,
            (
                sec["note_title"],
                sec["section_type"],
                sec["content_html"],
                sec["english_note"],
                sec["source_asr_excerpt"],
                json.dumps(sec["preserved_terms"], ensure_ascii=False),
                json.dumps(extract_math_terms(sec["source_asr_excerpt"]), ensure_ascii=False),
                json.dumps(tr_map, ensure_ascii=False),
                1 if isinstance(tr_map.get("hi"), dict) and tr_map["hi"].get("text") else 0,
                1 if isinstance(tr_map.get("ur"), dict) and tr_map["ur"].get("text") else 0,
                json.dumps(risks, ensure_ascii=False),
                provenance,
                json.dumps(tr_metrics, ensure_ascii=False),
                sec["model_info"],
                now,
                note_id,
            ),
        )
        conn.commit()
    return sec
