"""10-stage LexiTrace processing orchestrator decoupling source adapters from model backends."""

import json
import subprocess
from pathlib import Path
import wave

from ..config import ALL_TRANSLATION_LANGUAGES, AppConfig, SUPPORTED_LANGUAGES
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
    extract_preserved_terms,
    scan_wav_speech_gaps,
    screen_asr_segment_risks,
)
from .hardware import resolve_execution_plan
from .interfaces import ASRSegmentResult, SummaryChunkResult, TranslationResult
from .local_pipeline import LocalModelInferenceEngine
from .remote_worker import ColabRemoteClient, ColabWorkerDisconnectedError
from .sources import SourceAdapterRegistry
from .stub_providers import build_pipeline_bundle, fmt_timestamp, probe_media_duration
from .study_notes import suggest_diagrams_for_lecture, synthesize_study_sections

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
    sum_chunks = (worker_result.get("summary_en") or {}).get("chunks") or []
    translations_dict = worker_result.get("translations") or {}

    if not chunks_input or len(chunks_input) != len(sum_chunks):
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
        stored_path = Path(lec_d["stored_media_path"]) if lec_d["stored_media_path"] else None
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

    plan = resolve_execution_plan(backend_mode, worker_url=worker_url, worker_token=worker_token)
    resolved_backend = plan["resolved_backend"]
    needs_strict_wav = resolved_backend != "sample_stub"

    record_stage(2, "audio_extraction", 20, "Extracting and normalizing 16 kHz mono audio stream...")
    norm_target = config.uploads_dir / f"norm_{lecture_id}_16k.wav"
    audio_path, norm_msg = normalize_audio_to_16k_mono(
        stored_path,
        norm_target,
        strict_wav=needs_strict_wav,
    )
    if needs_strict_wav and (audio_path is None or not audio_path.is_file()):
        raise RuntimeError(f"No valid 16 kHz mono audio file available for {resolved_backend} inference.")
    dur_sec = probe_media_duration(audio_path) or probe_media_duration(stored_path)
    pause_fn()

    bundle = build_pipeline_bundle(
        backend_mode,
        worker_url=worker_url,
        worker_token=worker_token,
    )

    remote_job_id = ""
    worker_result: dict | None = None
    lang_maps: dict[int, dict[str, TranslationResult]] = {}
    chunk_token_metrics: dict[int, dict] = {}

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
        worker_result = eng.run_full_lecture(audio_path, target_languages=target_langs)
        record_stage(5, "english_summarisation", 60, f"Completed local {resolved_backend} English summarisation.")
        record_stage(7, "translation_hi_ur", 84, f"Completed local {resolved_backend} translation ({', '.join(target_langs)}).")
        segments, summaries, lang_maps, chunk_token_metrics = _align_worker_asr_and_chunks(
            worker_result, model_prefix=f"LOCAL_{resolved_backend.upper()}"
        )
        dur_sec = dur_sec or worker_result.get("asr", {}).get("duration")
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

    record_stage(6, "concept_integrity", 72, "Structuring definitions, equations, worked steps & safeguards...")
    sections, structure_analysis = synthesize_study_sections(
        segments,
        summaries,
        template_key=note_template,
        target_note_count=target_note_count,
        is_real_inference=(resolved_backend != "sample_stub" and worker_result is not None),
    )
    pause_fn()

    if resolved_backend == "sample_stub":
        lang_msg = (
            f"Translating study notes into {', '.join(target_langs)}..."
            if target_langs
            else "Preparing study document in primary language..."
        )
        record_stage(7, "translation_hi_ur", 84, lang_msg)
        pause_fn()

    record_stage(8, "translation_quality", 93, "Verifying technical terms, equations & document formatting...")
    seg_flag_by_chunk = {seg.chunk_index: seg.asr_uncertainty_flag for seg in segments}
    now = utc_now_iso()
    is_real = resolved_backend != "sample_stub" and worker_result is not None
    telemetry_summary = {
        "pipeline_stages_completed": 10,
        "normalization_note": norm_msg,
        "speech_gap_audit": speech_gap_report,
        "is_real_inference": is_real,
        "resolved_backend": resolved_backend,
        "selected_languages": selected_langs,
        "primary_language": primary_lang,
        "detected_profile": structure_analysis.get("detected_profile", "general"),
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
        conn.commit()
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
    done_msg = (
        f"Completed 10-stage {resolved_backend} pipeline ({ASR_MODEL_ID}, {SUMMARISER_MODEL_ID}, {TRANSLATION_MODEL_ID}); ready for review."
        if is_real
        else "Completed 10-stage Sample/Stub pipeline; ready for review, diagrams, and PDF export."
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

def regenerate_notes_from_transcript(
    config: AppConfig,
    lecture_id: int,
    *,
    worker_url: str = "",
    worker_token: str = "",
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

        has_video = bool(lec["has_video_track"])
        backend_mode = lec["backend_mode"]
        note_template = str(lec["note_template"] or "auto")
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

    summaries: list[SummaryChunkResult] = []
    lang_maps: dict[int, dict[str, TranslationResult]] = {}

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
        is_real_inference=(resolved_backend != "sample_stub"),
    )
    seg_flag_by_chunk = {s.chunk_index: s.asr_uncertainty_flag for s in segments}
    now = utc_now_iso()
    with closing(connect_sqlite(config.db_path)) as conn:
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
        conn.commit()
    return len(sections)
