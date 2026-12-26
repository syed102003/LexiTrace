"""Authenticated HTTP client for the temporary LexiTrace Colab T4 worker."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request
import uuid

from ..config import ALL_TRANSLATION_LANGUAGES


class ColabWorkerError(RuntimeError):
    """Base exception for remote Colab worker failures."""


class ColabWorkerAuthError(ColabWorkerError):
    """Raised when the worker rejects the configured Bearer token."""


class ColabWorkerDisconnectedError(ColabWorkerError):
    """Raised when the temporary worker cannot be reached or drops mid-job."""


@dataclass(frozen=True)
class WorkerConnectionConfig:
    """Validated runtime configuration for communicating with the Colab worker."""

    worker_url: str
    worker_token: str
    request_timeout_sec: float = 30.0
    poll_interval_sec: float = 2.0
    max_poll_failures: int = 3
    max_wait_sec: float = 3600.0

    @property
    def normalized_url(self) -> str:
        """Return the base URL without a trailing slash."""
        return self.worker_url.strip().rstrip("/")


def validate_worker_url(worker_url: str) -> str:
    """Validate that the Colab worker URL uses HTTP/HTTPS and includes a host."""
    cleaned = worker_url.strip().rstrip("/")
    parsed = urllib.parse.urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(
            "Colab worker URL must be a valid http:// or https:// endpoint."
        )
    return cleaned


class ColabRemoteClient:
    """HTTP client talking to ``app.colab_worker.worker_server`` with Bearer auth."""

    def __init__(
        self,
        worker_url: str,
        worker_token: str,
        *,
        request_timeout_sec: float = 30.0,
        poll_interval_sec: float = 2.0,
        max_poll_failures: int = 3,
        max_wait_sec: float = 3600.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        normalized = validate_worker_url(worker_url)
        token = worker_token.strip()
        if not token:
            raise ColabWorkerAuthError("Colab worker Bearer token is required.")
        self.cfg = WorkerConnectionConfig(
            worker_url=normalized,
            worker_token=token,
            request_timeout_sec=request_timeout_sec,
            poll_interval_sec=poll_interval_sec,
            max_poll_failures=max_poll_failures,
            max_wait_sec=max_wait_sec,
        )
        self._sleep = sleep_fn

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.cfg.worker_token}",
            "Accept": "application/json",
            "User-Agent": "LexiTrace-LocalApp/3.0",
        }
        if extra:
            headers.update(extra)
        return headers

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        extra_headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> tuple[int, dict[str, Any]]:
        url = f"{self.cfg.normalized_url}{path}"
        req = urllib.request.Request(
            url,
            data=body,
            headers=self._headers(extra_headers),
            method=method,
        )
        try:
            with urllib.request.urlopen(
                req, timeout=timeout or self.cfg.request_timeout_sec
            ) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                payload = json.loads(raw) if raw.strip() else {}
                return int(resp.status), payload
        except urllib.error.HTTPError as exc:
            raw_err = exc.read().decode("utf-8", errors="replace")
            try:
                err_payload = json.loads(raw_err) if raw_err.strip() else {}
            except json.JSONDecodeError:
                err_payload = {"error": raw_err or exc.reason}
            message = str(err_payload.get("error") or exc.reason or f"HTTP {exc.code}")
            if exc.code in {401, 403}:
                raise ColabWorkerAuthError(
                    f"Colab worker rejected credentials (HTTP {exc.code}): {message}"
                ) from exc
            if exc.code >= 500 or exc.code in {408, 429}:
                raise ColabWorkerDisconnectedError(
                    f"Colab worker temporary HTTP {exc.code}: {message}"
                ) from exc
            raise ColabWorkerError(
                f"Colab worker returned HTTP {exc.code}: {message}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ColabWorkerDisconnectedError(
                f"Colab worker unreachable at {self.cfg.normalized_url}: {exc}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise ColabWorkerDisconnectedError(
                f"Colab worker returned invalid JSON from {path}: {exc}"
            ) from exc

    def check_health(self) -> dict[str, Any]:
        """Verify worker reachability, authentication, and frozen revisions."""
        _, payload = self._request_json("GET", "/health", timeout=10.0)
        return payload

    def submit_job(
        self,
        audio_path: Path,
        *,
        lecture_title: str,
        target_languages: tuple[str, ...] = ("hi", "ur"),
    ) -> dict[str, Any]:
        """Upload a 16 kHz mono WAV file and start frozen pipeline execution."""
        if not audio_path.is_file():
            raise FileNotFoundError(f"Audio file not found for worker upload: {audio_path}")
        for lang in target_languages:
            if lang not in ALL_TRANSLATION_LANGUAGES:
                raise ValueError(f"Unsupported target language: {lang}")

        boundary = f"----LexiTraceBoundary{uuid.uuid4().hex}"
        audio_bytes = audio_path.read_bytes()
        chunks: list[bytes] = []

        def _add_field(name: str, value: str) -> None:
            chunks.append(f"--{boundary}\r\n".encode("ascii"))
            chunks.append(
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8")
            )
            chunks.append(value.encode("utf-8"))
            chunks.append(b"\r\n")

        _add_field("lecture_title", lecture_title)
        _add_field("target_languages", ",".join(target_languages))
        chunks.append(f"--{boundary}\r\n".encode("ascii"))
        chunks.append(
            (
                f'Content-Disposition: form-data; name="audio"; '
                f'filename="{audio_path.name}"\r\n'
            ).encode("utf-8")
        )
        chunks.append(b"Content-Type: audio/wav\r\n\r\n")
        chunks.append(audio_bytes)
        chunks.append(b"\r\n")
        chunks.append(f"--{boundary}--\r\n".encode("ascii"))
        body = b"".join(chunks)

        _, payload = self._request_json(
            "POST",
            "/jobs/process",
            body=body,
            extra_headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            timeout=max(60.0, self.cfg.request_timeout_sec),
        )
        if not payload.get("worker_job_id"):
            raise ColabWorkerError("Worker /jobs/process response missing worker_job_id.")
        return payload

    def get_job_status(self, worker_job_id: str) -> dict[str, Any]:
        """Fetch current remote status for an active worker job."""
        _, payload = self._request_json("GET", f"/jobs/{worker_job_id}")
        return payload

    def fetch_result(self, worker_job_id: str) -> dict[str, Any]:
        """Download completed ASR, chunk, English summary, and HI/UR result bundle."""
        _, payload = self._request_json(
            "GET",
            f"/jobs/{worker_job_id}/result",
            timeout=max(60.0, self.cfg.request_timeout_sec),
        )
        return payload

    def poll_until_complete(
        self,
        worker_job_id: str,
        *,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Poll until remote completion, raising explicitly on disconnect or failure."""
        deadline = time.monotonic() + self.cfg.max_wait_sec
        consecutive_disconnects = 0

        while True:
            try:
                status_payload = self.get_job_status(worker_job_id)
                consecutive_disconnects = 0
            except ColabWorkerDisconnectedError as exc:
                consecutive_disconnects += 1
                if consecutive_disconnects >= self.cfg.max_poll_failures:
                    raise ColabWorkerDisconnectedError(
                        f"Lost connection to Colab worker while polling job {worker_job_id} "
                        f"after {consecutive_disconnects} attempts: {exc}"
                    ) from exc
                self._sleep(self.cfg.poll_interval_sec)
                continue

            if on_progress is not None:
                on_progress(status_payload)

            state = str(status_payload.get("status") or "").lower()
            if state == "completed":
                return self.fetch_result(worker_job_id)
            if state == "failed":
                raise ColabWorkerError(
                    str(status_payload.get("error") or "Colab worker job failed.")
                )
            if time.monotonic() >= deadline:
                raise ColabWorkerDisconnectedError(
                    f"Colab worker job {worker_job_id} exceeded {self.cfg.max_wait_sec}s wait budget."
                )
            self._sleep(self.cfg.poll_interval_sec)

    def translate_note(
        self,
        english_note: str,
        *,
        targets: tuple[str, ...] = ("hi", "ur"),
    ) -> dict[str, Any]:
        """Retranslate one edited English note on the worker using pinned NLLB-200."""
        if not english_note.strip():
            raise ValueError("english_note cannot be empty.")
        body = json.dumps(
            {"english_note": english_note, "targets": list(targets)},
            ensure_ascii=False,
        ).encode("utf-8")
        _, payload = self._request_json(
            "POST",
            "/translate-note",
            body=body,
            extra_headers={"Content-Type": "application/json; charset=utf-8"},
            timeout=max(60.0, self.cfg.request_timeout_sec),
        )
        return payload


class ColabRemoteTranslationProvider:
    """Single-note translator backed by the remote Colab NLLB-200 worker."""

    def __init__(self, client: ColabRemoteClient) -> None:
        self.client = client

    def translate_note(self, english_text: str, lang_code: str) -> str:
        """Return real NLLB translation for ``hi`` or ``ur`` from the active worker."""
        target = lang_code.strip().lower()
        if target not in ALL_TRANSLATION_LANGUAGES:
            raise ValueError(f"Unsupported translation language: {lang_code}")
        payload = self.client.translate_note(english_text, targets=(target,))
        translations = payload.get("translations") or {}
        entry = translations.get(target) or {}
        text = str(entry.get("translated_text") or entry.get("text") or "").strip()
        if not text:
            raise ColabWorkerError(
                f"Colab worker returned empty {target} translation for note."
            )
        return text
