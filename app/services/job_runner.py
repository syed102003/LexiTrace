"""Asynchronous lecture processing job runner backed by SQLite state updates."""

from contextlib import closing
import json
import os
import threading
import time

from ..config import AppConfig
from ..db import connect_sqlite, utc_now_iso
from .llm_providers import LLMGenerationConfig
from .pipeline import execute_10_stage_pipeline


class JobRunner:
    """Runs 10-stage lecture processing asynchronously while tracking progress in SQLite."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._threads: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()

    def start_job(
        self,
        job_id: str,
        lecture_id: int,
        *,
        worker_url: str = "",
        worker_token: str = "",
        llm_config: LLMGenerationConfig | None = None,
    ) -> None:
        t = threading.Thread(
            target=self._run_job,
            args=(job_id, lecture_id, worker_url, worker_token, llm_config),
            name=f"lexitrace-job-{job_id[:8]}",
            daemon=True,
        )
        with self._lock:
            self._threads[job_id] = t
        t.start()

    def wait_for_job(self, job_id: str, timeout: float = 15.0) -> bool:
        with self._lock:
            t = self._threads.get(job_id)
        if t is not None:
            t.join(timeout=timeout)
            return not t.is_alive()
        return True

    def _update_job(
        self,
        job_id: str,
        status: str,
        progress_pct: int,
        message: str,
        *,
        stage_num: int = 1,
        stage_log: list[dict] | None = None,
        started: bool = False,
        finished: bool = False,
        error: str = "",
        remote_job_id: str | None = None,
    ) -> None:
        now = utc_now_iso()
        with closing(connect_sqlite(self.config.db_path)) as conn:
            sets = [
                "status = ?",
                "current_stage_num = ?",
                "progress_pct = ?",
                "stage_message = ?",
                "error_message = ?",
            ]
            params: list = [status, stage_num, progress_pct, message, error]
            if remote_job_id is not None:
                sets.append("remote_job_id = ?")
                params.append(remote_job_id)
            if stage_log is not None:
                sets.append("stage_log_json = ?")
                params.append(json.dumps(stage_log, ensure_ascii=False))
            if started:
                sets.append("started_at = COALESCE(started_at, ?)")
                params.append(now)
            if finished:
                sets.append("finished_at = ?")
                params.append(now)
            params.append(job_id)
            conn.execute(f"UPDATE processing_jobs SET {', '.join(sets)} WHERE id = ?", params)
            conn.commit()

    def _pause(self) -> None:
        if self.config.job_step_delay_sec > 0:
            time.sleep(self.config.job_step_delay_sec)

    def _run_job(
        self,
        job_id: str,
        lecture_id: int,
        worker_url: str = "",
        worker_token: str = "",
        llm_config: LLMGenerationConfig | None = None,
    ) -> None:
        allow_loopback = os.environ.get("LEXITRACE_ALLOW_LOOPBACK_URLS", "0") == "1"
        try:
            execute_10_stage_pipeline(
                self.config,
                job_id,
                lecture_id,
                self._update_job,
                self._pause,
                allow_loopback_urls=allow_loopback,
                worker_url=worker_url or self.config.worker_url,
                worker_token=worker_token or self.config.worker_token,
                llm_config=llm_config,
            )
        except Exception as exc:
            self._update_job(job_id, "failed", 100, f"Job failed: {exc}", finished=True, error=str(exc))
