"""10-stage LexiTrace processing orchestrator decoupling source adapters from model backends."""

import json
import subprocess
from pathlib import Path
import wave

from ..config import AppConfig
from ..db import connect_sqlite, utc_now_iso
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
    scan_wav_speech_gaps,
    screen_asr_segment_risks,
)
from .interfaces import ASRSegmentResult, SummaryChunkResult, TranslationResult
from .remote_worker import ColabRemoteClient, ColabWorkerDisconnectedError
from .sources import SourceAdapterRegistry
from .stub_providers import build_pipeline_bundle, fmt_timestamp, probe_media_duration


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
) -> tuple[list[ASRSegmentResult], list[SummaryChunkResult], dict[int, TranslationResult], dict[int, TranslationResult], dict]:
    """Convert Colab worker JSON outputs into aligned LexiTrace segment/note dataclasses."""
    asr_payload = worker_result.get("asr") or {}
    chunks_input = (worker_result.get("chunks_input") or {}).get("chunks") or []
    sum_chunks = (worker_result.get("summary_en") or {}).get("chunks") or []
    hi_chunks = ((worker_result.get("translations") or {}).get("hi") or {}).get("chunks") or []
    ur_chunks = ((worker_result.get("translations") or {}).get("ur") or {}).get("chunks") or []

    if not chunks_input or len(chunks_input) != len(sum_chunks):
        raise ValueError(
            f"Worker output chunk parity mismatch: inputs={len(chunks_input)}, summary_en={len(sum_chunks)}."
        )
    if len(hi_chunks) != len(sum_chunks) or len(ur_chunks) != len(sum_chunks):
        raise ValueError(
            f"Worker translation parity mismatch: summary={len(sum_chunks)}, hi={len(hi_chunks)}, ur={len(ur_chunks)}."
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

    en_model_tag = f"COLAB_T4_REAL ({SUMMARISER_MODEL_ID}@{SUMMARISER_REVISION[:8]})"
    tr_model_tag = f"COLAB_T4_REAL ({TRANSLATION_MODEL_ID}@{TRANSLATION_REVISION[:8]})"

    summaries: list[SummaryChunkResult] = []
    hi_map: dict[int, TranslationResult] = {}
    ur_map: dict[int, TranslationResult] = {}
    chunk_token_metrics: dict[int, dict] = {}

    for idx in range(len(chunks_input)):
        src_text = str(chunks_input[idx].get("source_text") or "")
        en_c = sum_chunks[idx]
        hi_c = hi_chunks[idx]
        ur_c = ur_chunks[idx]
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
        hi_map[idx] = TranslationResult(
            target_language="hin_Deva",
            translated_text=str(hi_c.get("translation") or "").strip(),
            hit_max_new_tokens=bool(hi_c.get("hit_max_new_tokens", False)),
            natural_eos=bool(hi_c.get("natural_eos", True)),
            model_info=tr_model_tag,
            is_real_inference=True,
        )
        ur_map[idx] = TranslationResult(
            target_language="urd_Arab",
            translated_text=str(ur_c.get("translation") or "").strip(),
            hit_max_new_tokens=bool(ur_c.get("hit_max_new_tokens", False)),
            natural_eos=bool(ur_c.get("natural_eos", True)),
            model_info=tr_model_tag,
            is_real_inference=True,
        )
        chunk_token_metrics[idx] = {
            "en_input_tokens": en_c.get("input_tokens"),
            "en_output_tokens": en_c.get("output_tokens"),
            "en_hit_max_new_tokens": bool(en_c.get("hit_max_new_tokens", False)),
            "en_natural_eos": bool(en_c.get("natural_eos", True)),
            "hi_input_tokens": hi_c.get("input_tokens"),
            "hi_output_tokens": hi_c.get("output_tokens"),
            "hi_input_truncated": bool(hi_c.get("input_truncated", False)),
            "ur_input_tokens": ur_c.get("input_tokens"),
            "ur_output_tokens": ur_c.get("output_tokens"),
            "ur_input_truncated": bool(ur_c.get("input_truncated", False)),
        }

    return segments, summaries, hi_map, ur_map, chunk_token_metrics


def execute_10_stage_pipeline(
    config: AppConfig,
    job_id: str,
    lecture_id: int,
    update_fn,
    pause_fn,
    allow_loopback_urls: bool = False,
    worker_url: str = "",
    worker_token: str = "",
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
        intake_mode = lec["intake_mode"]
        source_url = lec["source_url"]
        stored_path = Path(lec["stored_media_path"]) if lec["stored_media_path"] else None
        title = lec["title"]
        has_video = bool(lec["has_video_track"])
        backend_mode = lec["backend_mode"]

    # Stage 1: Media retrieval / upload verification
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
            conn.execute(
                """
                UPDATE lectures
                SET stored_media_path = ?, file_size_bytes = ?, retrieval_status = ?, retrieval_error = '', updated_at = ?
                WHERE id = ?
                """,
                (str(stored_path), retrieval.file_size_bytes, retrieval.retrieval_status, now, lecture_id),
            )
            conn.commit()
    pause_fn()

    # Stage 2: Audio extraction & normalization
    record_stage(2, "audio_extraction", 20, "Extracting and normalizing 16 kHz mono audio stream...")
    norm_target = config.uploads_dir / f"norm_{lecture_id}_16k.wav"
    audio_path, norm_msg = normalize_audio_to_16k_mono(
        stored_path,
        norm_target,
        strict_wav=(backend_mode == "colab_remote"),
    )
    if backend_mode == "colab_remote" and (audio_path is None or not audio_path.is_file()):
        raise RuntimeError("No valid 16 kHz mono audio file available for Colab T4 inference.")
    dur_sec = probe_media_duration(audio_path) or probe_media_duration(stored_path)
    pause_fn()

    bundle = build_pipeline_bundle(
        backend_mode,
        worker_url=worker_url,
        worker_token=worker_token,
    )

    remote_job_id = ""
    worker_result: dict | None = None
    hi_map: dict[int, TranslationResult] = {}
    ur_map: dict[int, TranslationResult] = {}
    chunk_token_metrics: dict[int, dict] = {}

    if backend_mode == "colab_remote":
        if not worker_url or not worker_token:
            raise RuntimeError(
                "Colab T4 worker mode selected, but LEXITRACE_WORKER_URL or LEXITRACE_WORKER_TOKEN is not configured. "
                "Start the Colab notebook worker and save the Worker URL and Bearer token first."
            )
        client = ColabRemoteClient(worker_url, worker_token)
        last_stage_num = 3
        last_stage_key = "asr_transcription"
        last_pct = 35
        try:
            record_stage(3, "asr_transcription", 30, f"Submitting 16 kHz audio to Colab T4 worker ({ASR_MODEL_ID}@{ASR_REVISION[:8]})...")
            submit_resp = client.submit_job(audio_path, lecture_title=title, target_languages=("hi", "ur"))
            remote_job_id = str(submit_resp["worker_job_id"])
            update_fn(
                job_id,
                "asr_transcription",
                32,
                f"Stage 3/10: Remote Colab job {remote_job_id[:8]} queued on T4 worker.",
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
                "message": f"Colab T4 worker disconnected cleanly without stub fallback: {exc}",
                "timestamp": utc_now_iso(),
            })
            update_fn(
                job_id,
                "interrupted",
                last_pct,
                f"Interrupted at Stage {last_stage_num}/10: Colab worker disconnected ({exc}).",
                stage_num=last_stage_num,
                stage_log=stage_log,
                finished=True,
                error=str(exc),
                remote_job_id=remote_job_id,
            )
            return

        segments, summaries, hi_map, ur_map, chunk_token_metrics = _align_worker_asr_and_chunks(worker_result)
        dur_sec = dur_sec or worker_result.get("asr", {}).get("duration")
    else:
        # Stage 3: ASR transcription (Sample/Stub)
        record_stage(3, "asr_transcription", 35, f"Transcribing speech ({bundle.asr.provider_id})...")
        segments = bundle.asr.transcribe(audio_path, duration_sec=dur_sec, lecture_title=title)
        pause_fn()

    # Stage 4: Transcript reliability & speech-gap checks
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
        if dur_sec is not None:
            conn.execute(
                "UPDATE lectures SET duration_sec = ?, normalized_audio_path = ?, updated_at = ? WHERE id = ?",
                (dur_sec, str(audio_path) if audio_path else "", now, lecture_id),
            )
        conn.execute("DELETE FROM transcript_segments WHERE lecture_id = ?", (lecture_id,))
        for seg in segments:
            conn.execute(
                """
                INSERT INTO transcript_segments (
                    lecture_id, chunk_index, segment_index, start_sec, end_sec, timestamp_label,
                    asr_text, edited_text, asr_uncertainty_flag, uncertainty_detail, needs_audio_check, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lecture_id,
                    seg.chunk_index,
                    seg.segment_index,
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

    # Stage 5: English summarisation
    if backend_mode != "colab_remote":
        record_stage(5, "english_summarisation", 60, f"Generating English notes ({bundle.summariser.provider_id})...")
        summaries = bundle.summariser.summarise_chunks(segments)
        pause_fn()

    # Stage 6: Concept & technical integrity checks + Stage 7/8 Translation & Quality
    record_stage(6, "concept_integrity", 72, "Checking numeric/unit retention, math symbols & polarity preservation...")
    pause_fn()

    if backend_mode != "colab_remote":
        record_stage(7, "translation_hi_ur", 84, f"Translating notes to Hindi & Urdu ({bundle.translator.provider_id})...")
        pause_fn()

    record_stage(8, "translation_quality", 93, "Running Hindi & Urdu quality, punctuation, repetition & cap checks...")
    seg_flag_by_chunk = {seg.chunk_index: seg.asr_uncertainty_flag for seg in segments}
    now = utc_now_iso()
    is_real = backend_mode == "colab_remote" and worker_result is not None
    telemetry_summary = {
        "pipeline_stages_completed": 10,
        "normalization_note": norm_msg,
        "speech_gap_audit": speech_gap_report,
        "is_real_inference": is_real,
        "flagged_notes_heuristic_count": 0,
    }
    if is_real and worker_result is not None:
        telemetry_summary.update({
            "remote_job_id": remote_job_id,
            "inputs_sha256": (worker_result.get("chunks_input") or {}).get("inputs_sha256", ""),
            "prompt_hash": QWEN_PROMPT_HASH,
            "pinned_revisions": worker_result.get("pinned_revisions") or {},
            "hardware": worker_result.get("hardware") or {},
            "stage_timings": {
                "asr": (worker_result.get("asr") or {}).get("timings"),
                "summary_en": (worker_result.get("summary_en") or {}).get("timings"),
                "translation_hi": ((worker_result.get("translations") or {}).get("hi") or {}).get("timings"),
                "translation_ur": ((worker_result.get("translations") or {}).get("ur") or {}).get("timings"),
            },
        })
    with closing(connect_sqlite(config.db_path)) as conn:
        conn.execute("DELETE FROM lecture_notes WHERE lecture_id = ?", (lecture_id,))
        for sc in summaries:
            if is_real:
                hi_res = hi_map[sc.chunk_index]
                ur_res = ur_map[sc.chunk_index]
            else:
                hi_res = bundle.translator.translate(sc.english_note, target_lang="hin_Deva")
                ur_res = bundle.translator.translate(sc.english_note, target_lang="urd_Arab")
            upstream_flag = seg_flag_by_chunk.get(sc.chunk_index, "Clean")
            risks, provenance, tr_metrics = assess_note_risks(
                sc.source_asr_excerpt,
                sc.english_note,
                hi_res.translated_text,
                ur_res.translated_text,
                asr_uncertainty_flag=upstream_flag,
                has_video_track=has_video,
                hi_hit_cap=hi_res.hit_max_new_tokens,
                hi_natural_eos=hi_res.natural_eos,
                ur_hit_cap=ur_res.hit_max_new_tokens,
                ur_natural_eos=ur_res.natural_eos,
            )
            if is_real and sc.chunk_index in chunk_token_metrics:
                tr_metrics.update(chunk_token_metrics[sc.chunk_index])
            if risks:
                telemetry_summary["flagged_notes_heuristic_count"] += 1
            math_terms = extract_math_terms(sc.source_asr_excerpt)
            conn.execute(
                """
                INSERT INTO lecture_notes (
                    lecture_id, chunk_index, source_segment_ids, start_sec, end_sec, timestamp_range,
                    source_asr_excerpt, english_note, hindi_translation, urdu_translation,
                    terminology_terms_json, translation_metrics_json, verification_state,
                    is_selected, note_status, risk_flags_json, error_provenance, pipeline_model_info, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unreviewed_heuristic', 1, 'active', ?, ?, ?, ?)
                """,
                (
                    lecture_id,
                    sc.chunk_index,
                    ",".join(str(x) for x in sc.source_segment_ids),
                    sc.start_sec,
                    sc.end_sec,
                    f"{fmt_timestamp(sc.start_sec)}-{fmt_timestamp(sc.end_sec)}",
                    sc.source_asr_excerpt,
                    sc.english_note,
                    hi_res.translated_text,
                    ur_res.translated_text,
                    json.dumps(math_terms, ensure_ascii=False),
                    json.dumps(tr_metrics, ensure_ascii=False),
                    json.dumps(risks, ensure_ascii=False),
                    provenance,
                    sc.model_info,
                    now,
                ),
            )
        conn.execute(
            "UPDATE lectures SET notes_disclaimer = ?, stage_telemetry_json = ?, updated_at = ? WHERE id = ?",
            (bundle.hardware_notice, json.dumps(telemetry_summary, ensure_ascii=False), now, lecture_id),
        )
        conn.commit()
    pause_fn()

    # Stages 9 & 10 ready
    stage_log.append({
        "stage_num": 9,
        "stage_key": "user_review",
        "status": "ready",
        "message": "Workspace ready for user review, editing, and error verification.",
        "timestamp": utc_now_iso(),
    })
    stage_log.append({
        "stage_num": 10,
        "stage_key": "export",
        "status": "ready",
        "message": "Markdown, JSON, and TXT export endpoints active.",
        "timestamp": utc_now_iso(),
    })
    done_msg = (
        f"Completed 10-stage Colab T4 pipeline ({ASR_MODEL_ID}, {SUMMARISER_MODEL_ID}, {TRANSLATION_MODEL_ID}); ready for review."
        if is_real
        else "Completed 10-stage Sample/Stub pipeline; ready for review and export."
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
