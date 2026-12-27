"""Object storage abstraction supporting local disk (default) and Google Cloud Storage (Cloud Run)."""

from __future__ import annotations

from datetime import timedelta
import logging
import os
from pathlib import Path
import tempfile
from typing import Any, Iterable
import uuid

_LOG = logging.getLogger(__name__)


def _normalize_object_key(key: str) -> str:
    clean = str(key or "").replace("\\", "/").strip("/")
    parts = [p for p in clean.split("/") if p and p not in {".", ".."}]
    return "/".join(parts)


class MediaStorage:
    """Unified file/media persistence API for uploads, normalized audio, and note images."""

    is_cloud: bool = False

    def save_bytes(self, object_key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        raise NotImplementedError

    def save_file(self, object_key: str, local_path: Path, content_type: str = "application/octet-stream") -> str:
        raise NotImplementedError

    def read_bytes(self, ref_or_key: str) -> bytes | None:
        raise NotImplementedError

    def download_to_temp(self, ref_or_key: str, suffix: str = "") -> Path | None:
        raise NotImplementedError

    def exists(self, ref_or_key: str) -> bool:
        raise NotImplementedError

    def delete(self, ref_or_key: str) -> None:
        raise NotImplementedError

    def delete_prefix(self, prefix: str) -> None:
        raise NotImplementedError

    def create_signed_upload_url(self, object_key: str, content_type: str, expires_minutes: int = 20) -> str | None:
        return None

    def create_signed_read_url(self, ref_or_key: str, expires_minutes: int = 30) -> str | None:
        return None


class LocalMediaStorage(MediaStorage):
    """Local filesystem storage under AppConfig.appdata_root."""

    is_cloud = False

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir)

    def resolve_path(self, ref_or_key: str) -> Path:
        raw = str(ref_or_key or "").strip()
        if not raw:
            return self.root_dir / "__missing__"
        p = Path(raw)
        if p.is_absolute():
            return p
        return self.root_dir / _normalize_object_key(raw)

    def save_bytes(self, object_key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        dest = self.root_dir / _normalize_object_key(object_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return str(dest)

    def save_file(self, object_key: str, local_path: Path, content_type: str = "application/octet-stream") -> str:
        dest = self.root_dir / _normalize_object_key(object_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if Path(local_path).resolve() != dest.resolve():
            dest.write_bytes(Path(local_path).read_bytes())
        return str(dest)

    def read_bytes(self, ref_or_key: str) -> bytes | None:
        p = self.resolve_path(ref_or_key)
        return p.read_bytes() if p.is_file() else None

    def download_to_temp(self, ref_or_key: str, suffix: str = "") -> Path | None:
        p = self.resolve_path(ref_or_key)
        return p if p.is_file() else None

    def exists(self, ref_or_key: str) -> bool:
        return self.resolve_path(ref_or_key).is_file()

    def delete(self, ref_or_key: str) -> None:
        p = self.resolve_path(ref_or_key)
        if p.is_file():
            try:
                p.unlink()
            except OSError:
                pass

    def delete_prefix(self, prefix: str) -> None:
        norm = _normalize_object_key(prefix)
        if not norm:
            return
        parent = (self.root_dir / norm).parent
        name_prefix = (self.root_dir / norm).name
        if parent.is_dir():
            for p in parent.glob(f"{name_prefix}*"):
                if p.is_file():
                    try:
                        p.unlink()
                    except OSError:
                        pass


class GCSMediaStorage(MediaStorage):
    """Google Cloud Storage media persistence for stateless Cloud Run containers."""

    is_cloud = True

    def __init__(self, bucket_name: str, *, prefix: str = "", client: Any = None) -> None:
        self.bucket_name = bucket_name.strip()
        self.prefix = _normalize_object_key(prefix)
        if client is None:
            from google.cloud import storage

            client = storage.Client()
        self.client = client
        self.bucket = self.client.bucket(self.bucket_name)

    def _full_key(self, ref_or_key: str) -> str:
        raw = str(ref_or_key or "").strip()
        gs_prefix = f"gs://{self.bucket_name}/"
        if raw.startswith(gs_prefix):
            return _normalize_object_key(raw[len(gs_prefix):])
        if raw.startswith("gs://"):
            parts = raw[5:].split("/", 1)
            return _normalize_object_key(parts[1] if len(parts) > 1 else "")
        norm = _normalize_object_key(raw)
        if self.prefix and not norm.startswith(f"{self.prefix}/"):
            return f"{self.prefix}/{norm}" if norm else self.prefix
        return norm

    def to_uri(self, object_key: str) -> str:
        return f"gs://{self.bucket_name}/{self._full_key(object_key)}"

    def save_bytes(self, object_key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        key = self._full_key(object_key)
        blob = self.bucket.blob(key)
        blob.upload_from_string(data, content_type=content_type)
        return f"gs://{self.bucket_name}/{key}"

    def save_file(self, object_key: str, local_path: Path, content_type: str = "application/octet-stream") -> str:
        key = self._full_key(object_key)
        blob = self.bucket.blob(key)
        blob.upload_from_filename(str(local_path), content_type=content_type)
        return f"gs://{self.bucket_name}/{key}"

    def read_bytes(self, ref_or_key: str) -> bytes | None:
        key = self._full_key(ref_or_key)
        if not key:
            return None
        blob = self.bucket.blob(key)
        if not blob.exists():
            return None
        return blob.download_as_bytes()

    def download_to_temp(self, ref_or_key: str, suffix: str = "") -> Path | None:
        key = self._full_key(ref_or_key)
        if not key:
            return None
        blob = self.bucket.blob(key)
        if not blob.exists():
            return None
        ext = suffix or Path(key).suffix or ".bin"
        fd, tmp_name = tempfile.mkstemp(prefix="lexitrace_gcs_", suffix=ext)
        os.close(fd)
        tmp_path = Path(tmp_name)
        blob.download_to_filename(str(tmp_path))
        return tmp_path

    def exists(self, ref_or_key: str) -> bool:
        key = self._full_key(ref_or_key)
        return bool(key and self.bucket.blob(key).exists())

    def get_size(self, ref_or_key: str) -> int | None:
        key = self._full_key(ref_or_key)
        if not key:
            return None
        try:
            blob = self.bucket.blob(key)
            if hasattr(blob, "reload"):
                blob.reload()
            sz = getattr(blob, "size", None)
            return int(sz) if sz is not None else None
        except Exception:
            return None

    def delete(self, ref_or_key: str) -> None:
        key = self._full_key(ref_or_key)
        if not key:
            return
        try:
            blob = self.bucket.blob(key)
            if blob.exists():
                blob.delete()
        except Exception:
            pass

    def delete_prefix(self, prefix: str) -> None:
        full_prefix = self._full_key(prefix)
        if not full_prefix:
            return
        try:
            blobs: Iterable[Any] = self.client.list_blobs(self.bucket_name, prefix=full_prefix)
            for b in blobs:
                try:
                    b.delete()
                except Exception:
                    pass
        except Exception:
            pass

    def _signing_kwargs(self) -> dict[str, Any]:
        """Use IAM signBlob credentials automatically on Cloud Run when ADC lacks a private key."""
        try:
            import google.auth
            import google.auth.transport.requests

            creds, _ = google.auth.default()
            if hasattr(creds, "signer") or hasattr(creds, "sign_bytes"):
                return {}
            req = google.auth.transport.requests.Request()
            creds.refresh(req)
            sa_email = getattr(creds, "service_account_email", "") or os.environ.get("LEXITRACE_SIGNER_SERVICE_ACCOUNT", "")
            if sa_email and sa_email != "default":
                return {
                    "service_account_email": sa_email,
                    "access_token": creds.token,
                }
        except Exception:
            pass
        return {}

    def _generate_signed_url(self, key: str, kwargs: dict[str, Any]) -> str | None:
        try:
            blob = self.bucket.blob(key)
            req_kwargs = dict(kwargs)
            req_kwargs.update(self._signing_kwargs())
            return blob.generate_signed_url(**req_kwargs)
        except Exception as exc:
            _LOG.warning("Failed to generate GCS signed %s URL for %s: %s", kwargs.get("method", "URL"), key, exc)
            return None

    def create_signed_upload_url(self, object_key: str, content_type: str, expires_minutes: int = 20) -> str | None:
        key = self._full_key(object_key)
        return self._generate_signed_url(
            key,
            {
                "version": "v4",
                "expiration": timedelta(minutes=expires_minutes),
                "method": "PUT",
                "content_type": content_type,
            },
        )

    def create_signed_read_url(self, ref_or_key: str, expires_minutes: int = 30) -> str | None:
        key = self._full_key(ref_or_key)
        if not key:
            return None
        return self._generate_signed_url(
            key,
            {
                "version": "v4",
                "expiration": timedelta(minutes=expires_minutes),
                "method": "GET",
            },
        )


def build_media_storage(cfg: Any) -> MediaStorage:
    bucket = str(getattr(cfg, "gcs_bucket", "") or os.environ.get("LEXITRACE_GCS_BUCKET", "")).strip()
    if bucket:
        prefix = str(getattr(cfg, "gcs_prefix", "") or os.environ.get("LEXITRACE_GCS_PREFIX", "")).strip()
        return GCSMediaStorage(bucket, prefix=prefix)
    return LocalMediaStorage(Path(cfg.appdata_root))
