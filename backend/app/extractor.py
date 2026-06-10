from pathlib import Path
import re
from typing import Callable
from urllib.parse import unquote, urlparse

from yt_dlp import YoutubeDL
from yt_dlp.utils import download_range_func

from .config import Settings


class ExtractorError(RuntimeError):
    pass


ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def clean_ydl_text(value: str) -> str:
    return ANSI_RE.sub("", value).strip()


def download_media(url: str, output_dir: Path, settings: Settings, log: Callable[[str], None] | None = None) -> Path:
    return _download_media(url, output_dir, settings, log)


def download_media_preview(url: str, output_dir: Path, settings: Settings, log: Callable[[str], None] | None = None) -> Path:
    if url.startswith("file:///"):
        return _download_media(url, output_dir, settings, log)
    end_time = max(5, int(settings.preview_seconds))
    opts = {
        "download_ranges": download_range_func(None, [(0, end_time)]),
        "force_keyframes_at_cuts": True,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "m4a",
            "preferredquality": "48",
        }],
    }
    return _download_media(url, output_dir, settings, log, extra_opts=opts, label_suffix=f" preview 0-{end_time}s")


def _download_media(
    url: str,
    output_dir: Path,
    settings: Settings,
    log: Callable[[str], None] | None = None,
    extra_opts: dict | None = None,
    label_suffix: str = "",
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)

    if url.startswith("file:///"):
        parsed = urlparse(url)
        local_path = Path(unquote(parsed.path).lstrip("/"))
        if parsed.netloc:
            local_path = Path(f"//{parsed.netloc}{unquote(parsed.path)}")
        if not local_path.exists():
            raise ExtractorError(f"Local test file does not exist: {local_path}")
        if log:
            log(f"Using local media file: {local_path}")
        return local_path

    before = set(output_dir.glob("*"))

    def progress_hook(status):
        if not log:
            return
        if status.get("status") == "downloading":
            percent = clean_ydl_text(status.get("_percent_str", ""))
            speed = clean_ydl_text(status.get("_speed_str", ""))
            eta = clean_ydl_text(status.get("_eta_str", ""))
            parts = [part for part in [percent, speed, f"eta {eta}" if eta else ""] if part]
            if parts:
                log("Downloading media: " + ", ".join(parts))
        elif status.get("status") == "finished":
            filename = Path(status.get("filename", "")).name
            log(f"Media download finished: {filename}")

    base_opts = {
        "format": settings.ytdlp_format,
        "outtmpl": str(output_dir / "source.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 3,
        "fragment_retries": 3,
        "concurrent_fragment_downloads": 4,
        "socket_timeout": 30,
        "progress_hooks": [progress_hook],
    }
    if extra_opts:
        base_opts.update(extra_opts)

    attempts = []
    if not settings.ytdlp_prefer_browser_cookies:
        attempts.append(("no browser cookies", dict(base_opts)))
    if settings.ytdlp_cookies_file:
        opts = dict(base_opts)
        opts["cookiefile"] = settings.ytdlp_cookies_file
        attempts.append(("cookies file", opts))
    if settings.ytdlp_cookies_from_browser:
        opts = dict(base_opts)
        opts["cookiesfrombrowser"] = (settings.ytdlp_cookies_from_browser,)
        attempts.append((f"{settings.ytdlp_cookies_from_browser} browser cookies", opts))
    if settings.ytdlp_prefer_browser_cookies:
        attempts.append(("no browser cookies", dict(base_opts)))

    errors: list[str] = []
    for label, ydl_opts in attempts:
        try:
            with YoutubeDL(ydl_opts) as ydl:
                if log:
                    log(f"Starting yt-dlp extraction for {url} ({label}{label_suffix})")
                ydl.extract_info(url, download=True)
            break
        except Exception as exc:
            message = str(exc)
            errors.append(f"{label}: {message}")
            if log:
                log(f"yt-dlp attempt failed ({label}): {message[:240]}")
    else:
        raise ExtractorError("Could not extract media from URL. " + " | ".join(errors))

    after = set(output_dir.glob("*"))
    new_files = [path for path in after - before if path.is_file()]
    candidates = new_files or [path for path in output_dir.glob("source.*") if path.is_file()]
    if not candidates:
        raise ExtractorError("yt-dlp did not produce a media file.")

    media_path = max(candidates, key=lambda path: path.stat().st_size)
    if log:
        log(f"Selected media file: {media_path.name} ({media_path.stat().st_size} bytes)")
    return media_path
