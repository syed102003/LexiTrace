"""Replaceable source adapters for URL intake and permitted media retrieval."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import importlib.util
import ipaddress
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
import urllib.error
import urllib.request

from ..config import ALLOWED_AUDIO_EXTENSIONS, ALLOWED_MEDIA_EXTENSIONS, ALLOWED_URL_SCHEMES, ALLOWED_VIDEO_EXTENSIONS

def _find_yt_dlp_command() -> list[str] | None:
    """Return executable command prefix for yt-dlp if available in PATH or active Python."""
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    return None

YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
GDRIVE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,64}$")
DRM_MANIFEST_EXTS = {".m3u8", ".mpd", ".ism", ".ismc"}

@dataclass(frozen=True)
class SourceDescriptor:
    original_url: str
    normalized_url: str
    platform: str
    adapter_id: str
    is_supported: bool
    is_permitted_attempt: bool
    media_type: str = "unknown"
    external_id: str = ""
    has_video_track: bool = True
    accessibility_note: str = ""
    error_code: str = ""
    metadata: dict = field(default_factory=dict)

@dataclass(frozen=True)
class SourceRetrievalResult:
    descriptor: SourceDescriptor
    succeeded: bool
    retrieval_status: str
    local_media_path: Path | None = None
    file_size_bytes: int = 0
    content_type: str = ""
    error_message: str = ""
    media_title: str = ""

def _is_unsafe_host(hostname: str, allow_loopback: bool = False) -> tuple[bool, str]:
    host = (hostname or "").strip().lower()
    if not host:
        return True, "Missing hostname in URL."
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        if allow_loopback:
            return False, ""
        return True, "Local/loopback hosts are restricted for URL intake."
    try:
        ip = ipaddress.ip_address(host)
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved) and not (
            allow_loopback and ip.is_loopback
        ):
            return True, f"Private or reserved IP address ({host}) is not permitted."
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                addr = info[4][0].split("%")[0]
                ip = ipaddress.ip_address(addr)
                if (ip.is_private or ip.is_loopback or ip.is_link_local) and not (allow_loopback and ip.is_loopback):
                    return True, f"Resolved private IP ({addr}) for host {host} is not permitted."
        except OSError:
            return False, ""
    return False, ""

class SourceAdapter(ABC):
    """Abstract interface separating platform-specific URL parsing/retrieval from processing."""

    adapter_id: str = "abstract_source"
    platform: str = "unsupported"

    @abstractmethod
    def can_handle(self, parsed_url) -> bool:
        """Return True if this adapter owns the URL domain/pattern."""

    @abstractmethod
    def inspect_and_normalize(self, raw_url: str, parsed_url) -> SourceDescriptor:
        """Validate URL syntax, platform restrictions, and normalize canonical URL."""

    @abstractmethod
    def retrieve_media(self, descriptor: SourceDescriptor, dest_dir: Path, lecture_id: int) -> SourceRetrievalResult:
        """Attempt permitted media download or return an explicit, honest restriction/error."""

class YouTubeSourceAdapter(SourceAdapter):
    adapter_id = "youtube_adapter_v1"
    platform = "youtube"

    def can_handle(self, parsed_url) -> bool:
        host = (parsed_url.hostname or "").lower()
        return host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com"}

    def inspect_and_normalize(self, raw_url: str, parsed_url) -> SourceDescriptor:
        host = (parsed_url.hostname or "").lower()
        vid = ""
        if host == "youtu.be":
            vid = parsed_url.path.strip("/").split("/")[0]
        else:
            qs = parse_qs(parsed_url.query)
            if "v" in qs and qs["v"]:
                vid = qs["v"][0]
            else:
                parts = [p for p in parsed_url.path.split("/") if p]
                if len(parts) >= 2 and parts[0] in {"live", "embed", "shorts"}:
                    vid = parts[1]
        if not YOUTUBE_ID_RE.match(vid):
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url=raw_url,
                platform=self.platform,
                adapter_id=self.adapter_id,
                is_supported=False,
                is_permitted_attempt=False,
                error_code="invalid_youtube_url",
                accessibility_note="Could not identify a valid YouTube video ID from URL.",
            )
        norm = f"https://www.youtube.com/watch?v={vid}"
        has_downloader = _find_yt_dlp_command() is not None
        return SourceDescriptor(
            original_url=raw_url,
            normalized_url=norm,
            platform=self.platform,
            adapter_id=self.adapter_id,
            is_supported=True,
            is_permitted_attempt=has_downloader,
            media_type="video",
            external_id=vid,
            has_video_track=True,
            error_code="" if has_downloader else "youtube_tool_unavailable",
            accessibility_note=(
                "Permitted public YouTube adapter detected (only non-DRM, public streams allowed via yt-dlp)."
                if has_downloader
                else "YouTube URL recognized and normalized, but local media retrieval tool (yt-dlp) is not installed "
                "and LexiTrace will never bypass bot/DRM/login protections. Upload downloaded public media directly or configure a worker."
            ),
        )

    def retrieve_media(self, descriptor: SourceDescriptor, dest_dir: Path, lecture_id: int) -> SourceRetrievalResult:
        if not descriptor.is_supported or not descriptor.is_permitted_attempt:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="blocked_or_unavailable",
                error_message=descriptor.accessibility_note,
            )
        cmd_prefix = _find_yt_dlp_command()
        if cmd_prefix is None:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="tool_unavailable",
                error_message="yt-dlp is not available in the active Python environment; upload local media directly.",
            )

        dest_dir.mkdir(parents=True, exist_ok=True)
        for stale in dest_dir.glob(f"yt_{lecture_id}_*"):
            try:
                stale.unlink()
            except OSError:
                pass

        out_tmpl = str(dest_dir / f"yt_{lecture_id}_%(id)s.%(ext)s")
        cmd = [
            *cmd_prefix,
            "--no-playlist",
            "--no-progress",
            "--newline",
            "--restrict-filenames",
            "--write-info-json",
            "--format",
            "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best[ext=mp4]/best",
            "--output",
            out_tmpl,
            descriptor.normalized_url,
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="download_timeout",
                error_message="YouTube media retrieval timed out after 300 seconds.",
            )
        except Exception as exc:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="download_failed",
                error_message=f"Failed to launch yt-dlp for public YouTube retrieval: {exc}",
            )

        combined_out = f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
        lower_out = combined_out.lower()
        if proc.returncode != 0:
            if any(k in lower_out for k in ("drm", "widevine", "this video is protected")):
                status = "drm_protected"
                msg = "YouTube stream appears DRM-protected; LexiTrace will not bypass DRM protections."
            elif any(
                k in lower_out
                for k in (
                    "private video",
                    "sign in",
                    "login required",
                    "members-only",
                    "members only",
                    "age-restricted",
                    "confirm you're not a bot",
                    "use --cookies",
                )
            ):
                status = "access_restricted"
                msg = (
                    "YouTube requires authentication, private access, age/membership verification, or bot challenge; "
                    "LexiTrace will not bypass platform protections."
                )
            elif any(k in lower_out for k in ("video unavailable", "unavailable", "removed", "does not exist", "terminated")):
                status = "video_unavailable"
                msg = "YouTube reported that this video is unavailable or has been removed."
            elif any(k in lower_out for k in ("requested format is not available", "no video formats", "unsupported url")):
                status = "unsupported_format"
                msg = "No compatible public YouTube audio/video stream format was available."
            else:
                status = "download_failed"
                tail = combined_out.splitlines()[-1][:240] if combined_out else f"exit code {proc.returncode}"
                msg = f"yt-dlp failed to retrieve public YouTube media ({tail})."
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status=status,
                error_message=msg,
            )

        media_title = ""
        for info_file in sorted(dest_dir.glob(f"yt_{lecture_id}_*.info.json")):
            try:
                info_obj = json.loads(info_file.read_text(encoding="utf-8"))
                raw_t = str(info_obj.get("fulltitle") or info_obj.get("title") or "").strip()
                if raw_t:
                    media_title = re.sub(r"\s+", " ", raw_t)[:160]
            except Exception:
                pass
            try:
                info_file.unlink()
            except OSError:
                pass

        candidates = [
            p
            for p in sorted(dest_dir.glob(f"yt_{lecture_id}_*"))
            if p.is_file() and not p.name.endswith((".part", ".ytdl", ".info.json")) and p.suffix.lower() != ".json"
        ]
        if not candidates:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="empty_response",
                error_message="yt-dlp exited successfully but no downloaded media file was produced.",
            )

        downloaded = candidates[0]
        ext = downloaded.suffix.lower()
        size = downloaded.stat().st_size
        if size <= 0:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="empty_response",
                error_message="Downloaded YouTube media file was empty (0 bytes).",
            )
        if ext not in ALLOWED_MEDIA_EXTENSIONS:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="unsupported_format",
                error_message=f"Downloaded YouTube format {ext!r} is not in supported media formats ({sorted(ALLOWED_MEDIA_EXTENSIONS)}).",
            )

        ctype = f"video/{ext.lstrip('.')}" if ext in ALLOWED_VIDEO_EXTENSIONS else f"audio/{ext.lstrip('.')}"
        return SourceRetrievalResult(
            descriptor=descriptor,
            succeeded=True,
            retrieval_status="downloaded_yt_dlp",
            local_media_path=downloaded,
            file_size_bytes=size,
            content_type=ctype,
            media_title=media_title,
        )

class GoogleDriveSourceAdapter(SourceAdapter):
    adapter_id = "google_drive_adapter_v1"
    platform = "google_drive"

    def can_handle(self, parsed_url) -> bool:
        host = (parsed_url.hostname or "").lower()
        return host in {"drive.google.com", "docs.google.com"}

    def inspect_and_normalize(self, raw_url: str, parsed_url) -> SourceDescriptor:
        path = parsed_url.path or ""
        qs = parse_qs(parsed_url.query)
        file_id = ""
        m = re.search(r"/file/d/([A-Za-z0-9_-]+)", path)
        if m:
            file_id = m.group(1)
        elif "id" in qs and qs["id"]:
            file_id = qs["id"][0]

        if "/folders/" in path:
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url=raw_url,
                platform=self.platform,
                adapter_id=self.adapter_id,
                is_supported=False,
                is_permitted_attempt=False,
                error_code="gdrive_folder_unsupported",
                accessibility_note="Google Drive folder URLs are not single media files; paste an individual public file link or upload locally.",
            )
        if not GDRIVE_ID_RE.match(file_id):
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url=raw_url,
                platform=self.platform,
                adapter_id=self.adapter_id,
                is_supported=False,
                is_permitted_attempt=False,
                error_code="invalid_gdrive_url",
                accessibility_note="Could not extract a valid Google Drive file ID. Share links must look like drive.google.com/file/d/<ID>/view.",
            )
        norm = f"https://drive.google.com/uc?export=download&id={file_id}"
        return SourceDescriptor(
            original_url=raw_url,
            normalized_url=norm,
            platform=self.platform,
            adapter_id=self.adapter_id,
            is_supported=True,
            is_permitted_attempt=True,
            media_type="video",
            external_id=file_id,
            has_video_track=True,
            accessibility_note="Google Drive file link recognized. Only publicly shared files without sign-in/virus-warning gates can be retrieved.",
        )

    def retrieve_media(self, descriptor: SourceDescriptor, dest_dir: Path, lecture_id: int) -> SourceRetrievalResult:
        if not descriptor.is_supported:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="unsupported_url",
                error_message=descriptor.accessibility_note,
            )
        try:
            req = urllib.request.Request(descriptor.normalized_url, method="HEAD", headers={"User-Agent": "LexiTrace/2.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "text/html" in ctype:
                    return SourceRetrievalResult(
                        descriptor=descriptor,
                        succeeded=False,
                        retrieval_status="access_restricted_or_confirmation_required",
                        content_type=ctype,
                        error_message=(
                            "Google Drive returned an HTML page (private/sign-in required or large-file scan gate) rather than raw media. "
                            "LexiTrace will not bypass Google authentication; please verify public 'Anyone with the link' sharing or upload locally."
                        ),
                    )
        except urllib.error.HTTPError as exc:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status=f"http_{exc.code}",
                error_message=f"Google Drive returned HTTP {exc.code} (private, expired, or access restricted).",
            )
        except Exception as exc:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="network_unavailable",
                error_message=f"Could not contact Google Drive cleanly ({exc}).",
            )
        return SourceRetrievalResult(
            descriptor=descriptor,
            succeeded=False,
            retrieval_status="requires_manual_or_permitted_media_stream",
            error_message="Google Drive file requires explicit direct media verification before download.",
        )

class UniversityLectureAdapter(SourceAdapter):
    adapter_id = "university_lecture_adapter_v1"
    platform = "university_site"

    OPEN_HOSTS = {"ocw.mit.edu", "archive.org", "www.archive.org"}
    RESTRICTED_LMS_PATTERNS = (
        "coursera.org", "edx.org", "panopto", "echo360", "kaltura",
        "instructure.com", "canvas.", "blackboard", "udemy.com",
    )

    def can_handle(self, parsed_url) -> bool:
        host = (parsed_url.hostname or "").lower()
        return (
            host in self.OPEN_HOSTS
            or host.endswith(".edu")
            or any(p in host for p in self.RESTRICTED_LMS_PATTERNS)
        )

    def inspect_and_normalize(self, raw_url: str, parsed_url) -> SourceDescriptor:
        host = (parsed_url.hostname or "").lower()
        clean_url = urlunparse((parsed_url.scheme.lower(), host + (f":{parsed_url.port}" if parsed_url.port else ""), parsed_url.path, "", parsed_url.query, ""))

        if any(p in host for p in self.RESTRICTED_LMS_PATTERNS):
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url=clean_url,
                platform=self.platform,
                adapter_id=self.adapter_id,
                is_supported=False,
                is_permitted_attempt=False,
                error_code="lms_auth_or_drm_restricted",
                accessibility_note=(
                    f"University/LMS portal '{host}' typically enforces institutional authentication, session cookies, or DRM. "
                    "LexiTrace refuses to bypass access controls; please upload an authorized local recording instead."
                ),
            )

        ext = Path(parsed_url.path).suffix.lower()
        if ext in DRM_MANIFEST_EXTS:
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url=clean_url,
                platform=self.platform,
                adapter_id=self.adapter_id,
                is_supported=False,
                is_permitted_attempt=False,
                error_code="drm_or_segmented_manifest_unsupported",
                accessibility_note=f"Streaming manifest '{ext}' is not supported for direct URL download.",
            )

        if ext in ALLOWED_MEDIA_EXTENSIONS:
            mtype = "video" if ext in ALLOWED_VIDEO_EXTENSIONS else "audio"
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url=clean_url,
                platform=self.platform,
                adapter_id=self.adapter_id,
                is_supported=True,
                is_permitted_attempt=True,
                media_type=mtype,
                has_video_track=(mtype == "video"),
                accessibility_note=f"Open university media URL on '{host}' ({ext}) ready for permitted download.",
            )

        if host in self.OPEN_HOSTS or host.endswith(".edu"):
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url=clean_url,
                platform=self.platform,
                adapter_id=self.adapter_id,
                is_supported=True,
                is_permitted_attempt=False,
                media_type="webpage",
                error_code="course_page_needs_direct_media_link",
                accessibility_note=(
                    f"University lecture page on '{host}' detected. Paste the direct MP4/WAV/MP3 media link "
                    "from the resource page (or upload the downloaded CC-licensed file) rather than a course HTML index page."
                ),
            )

        return SourceDescriptor(
            original_url=raw_url,
            normalized_url=clean_url,
            platform=self.platform,
            adapter_id=self.adapter_id,
            is_supported=False,
            is_permitted_attempt=False,
            error_code="university_page_unsupported",
            accessibility_note="University portal link cannot be ingested automatically without a permitted direct media URL.",
        )

    def retrieve_media(self, descriptor: SourceDescriptor, dest_dir: Path, lecture_id: int) -> SourceRetrievalResult:
        if not descriptor.is_supported or not descriptor.is_permitted_attempt:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status=descriptor.error_code or "unsupported_university_source",
                error_message=descriptor.accessibility_note,
            )
        return DirectMediaURLAdapter(allow_loopback=False).retrieve_media(descriptor, dest_dir, lecture_id)

class DirectMediaURLAdapter(SourceAdapter):
    adapter_id = "direct_media_adapter_v1"
    platform = "direct_media"

    def __init__(self, allow_loopback: bool = False) -> None:
        self.allow_loopback = allow_loopback

    def can_handle(self, parsed_url) -> bool:
        ext = Path(parsed_url.path or "").suffix.lower()
        return ext in ALLOWED_MEDIA_EXTENSIONS or ext in DRM_MANIFEST_EXTS

    def inspect_and_normalize(self, raw_url: str, parsed_url) -> SourceDescriptor:
        ext = Path(parsed_url.path or "").suffix.lower()
        host = (parsed_url.hostname or "").lower()
        clean_url = urlunparse((parsed_url.scheme.lower(), host + (f":{parsed_url.port}" if parsed_url.port else ""), parsed_url.path, "", parsed_url.query, ""))

        if ext in DRM_MANIFEST_EXTS:
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url=clean_url,
                platform=self.platform,
                adapter_id=self.adapter_id,
                is_supported=False,
                is_permitted_attempt=False,
                error_code="drm_or_streaming_manifest",
                accessibility_note=f"Manifest format {ext!r} may involve segmented/DRM streams and cannot be downloaded via direct media URL.",
            )

        unsafe, reason = _is_unsafe_host(host, allow_loopback=self.allow_loopback)
        if unsafe:
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url=clean_url,
                platform=self.platform,
                adapter_id=self.adapter_id,
                is_supported=False,
                is_permitted_attempt=False,
                error_code="restricted_host",
                accessibility_note=reason,
            )

        mtype = "video" if ext in ALLOWED_VIDEO_EXTENSIONS else "audio"
        return SourceDescriptor(
            original_url=raw_url,
            normalized_url=clean_url,
            platform=self.platform,
            adapter_id=self.adapter_id,
            is_supported=True,
            is_permitted_attempt=True,
            media_type=mtype,
            has_video_track=(mtype == "video"),
            accessibility_note=f"Permitted direct {mtype} URL ({ext}) validated for download.",
        )

    def retrieve_media(self, descriptor: SourceDescriptor, dest_dir: Path, lecture_id: int) -> SourceRetrievalResult:
        if not descriptor.is_supported or not descriptor.is_permitted_attempt:
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status=descriptor.error_code or "blocked",
                error_message=descriptor.accessibility_note,
            )
        ext = Path(urlparse(descriptor.normalized_url).path).suffix.lower() or ".bin"
        dest_dir.mkdir(parents=True, exist_ok=True)
        out_path = dest_dir / f"url_{lecture_id}_{ext.lstrip('.')}{ext}"
        try:
            req = urllib.request.Request(descriptor.normalized_url, headers={"User-Agent": "LexiTrace/2.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "text/html" in ctype:
                    return SourceRetrievalResult(
                        descriptor=descriptor,
                        succeeded=False,
                        retrieval_status="html_redirect_or_paywall",
                        content_type=ctype,
                        error_message="URL returned HTML instead of audio/video media (possible login gate, expired link, or paywall).",
                    )
                total = 0
                with out_path.open("wb") as f:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > 512 * 1024 * 1024:
                            raise ValueError("Remote media exceeded 512 MiB Milestone 2 safety limit.")
                        f.write(chunk)
                if total == 0:
                    return SourceRetrievalResult(
                        descriptor=descriptor,
                        succeeded=False,
                        retrieval_status="empty_response",
                        error_message="Remote server returned 0 bytes.",
                    )
                return SourceRetrievalResult(
                    descriptor=descriptor,
                    succeeded=True,
                    retrieval_status="downloaded_permitted",
                    local_media_path=out_path,
                    file_size_bytes=total,
                    content_type=ctype,
                )
        except urllib.error.HTTPError as exc:
            status_map = {
                401: "private_or_auth_required",
                403: "forbidden_or_access_denied",
                404: "not_found_or_expired",
                410: "expired_gone",
            }
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status=status_map.get(exc.code, f"http_{exc.code}"),
                error_message=f"Remote URL returned HTTP {exc.code}: accessible only through permitted public URLs without login bypass.",
            )
        except Exception as exc:
            if out_path.exists():
                try:
                    out_path.unlink()
                except OSError:
                    pass
            return SourceRetrievalResult(
                descriptor=descriptor,
                succeeded=False,
                retrieval_status="retrieval_failed",
                error_message=f"Failed to retrieve media URL: {exc}",
            )

class UnsupportedSourceAdapter(SourceAdapter):
    adapter_id = "unsupported_source_fallback"
    platform = "unsupported"

    def can_handle(self, parsed_url) -> bool:
        return True

    def inspect_and_normalize(self, raw_url: str, parsed_url) -> SourceDescriptor:
        scheme = (parsed_url.scheme or "").lower()
        if scheme not in ALLOWED_URL_SCHEMES:
            msg = f"Unsupported URL scheme {scheme!r}. Only public http:// or https:// URLs are permitted."
            code = "unsupported_scheme"
        elif not parsed_url.hostname:
            msg = "Malformed URL: missing hostname."
            code = "malformed_url"
        else:
            msg = (
                f"Source on '{parsed_url.hostname}' does not point to a supported direct media file "
                f"({sorted(ALLOWED_MEDIA_EXTENSIONS)}) or recognized open lecture adapter (YouTube, Google Drive, open university media)."
            )
            code = "unsupported_platform_or_format"
        return SourceDescriptor(
            original_url=raw_url,
            normalized_url=raw_url.strip(),
            platform=self.platform,
            adapter_id=self.adapter_id,
            is_supported=False,
            is_permitted_attempt=False,
            error_code=code,
            accessibility_note=msg,
        )

    def retrieve_media(self, descriptor: SourceDescriptor, dest_dir: Path, lecture_id: int) -> SourceRetrievalResult:
        return SourceRetrievalResult(
            descriptor=descriptor,
            succeeded=False,
            retrieval_status=descriptor.error_code or "unsupported",
            error_message=descriptor.accessibility_note,
        )

class SourceAdapterRegistry:
    """Routes validated URLs through modular platform adapters without touching model inference."""

    def __init__(self, allow_loopback: bool = False) -> None:
        self.adapters: list[SourceAdapter] = [
            YouTubeSourceAdapter(),
            GoogleDriveSourceAdapter(),
            UniversityLectureAdapter(),
            DirectMediaURLAdapter(allow_loopback=allow_loopback),
            UnsupportedSourceAdapter(),
        ]

    def inspect_url(self, raw_url: str) -> SourceDescriptor:
        cleaned = (raw_url or "").strip()
        if not cleaned:
            return SourceDescriptor(
                original_url=raw_url,
                normalized_url="",
                platform="unsupported",
                adapter_id="validation_error",
                is_supported=False,
                is_permitted_attempt=False,
                error_code="empty_url",
                accessibility_note="Please enter a non-empty lecture URL.",
            )
        parsed = urlparse(cleaned)
        if (parsed.scheme or "").lower() not in ALLOWED_URL_SCHEMES or not parsed.hostname:
            return self.adapters[-1].inspect_and_normalize(cleaned, parsed)

        for adapter in self.adapters:
            if adapter.can_handle(parsed):
                return adapter.inspect_and_normalize(cleaned, parsed)
        return self.adapters[-1].inspect_and_normalize(cleaned, parsed)

    def retrieve(self, raw_url: str, dest_dir: Path, lecture_id: int) -> SourceRetrievalResult:
        desc = self.inspect_url(raw_url)
        for adapter in self.adapters:
            if adapter.adapter_id == desc.adapter_id:
                return adapter.retrieve_media(desc, dest_dir, lecture_id)
        return self.adapters[-1].retrieve_media(desc, dest_dir, lecture_id)
