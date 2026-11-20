"""Fetch layer: yt-dlp driven download of metadata, subtitles, audio, and video."""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

# ── tool check ──────────────────────────────────────────────

def _check_tools() -> None:
    """Require yt-dlp and ffmpeg at startup; exit with a clear message if missing."""
    missing = []
    for name in ("yt-dlp", "ffmpeg"):
        if shutil.which(name) is None:
            missing.append(name)
    if missing:
        print(
            f"Error: required tools not found: {', '.join(missing)}. "
            "Install them (e.g. `brew install yt-dlp ffmpeg`) and retry.",
            file=sys.stderr,
        )
        sys.exit(1)


# ── error classification ────────────────────────────────────

class FetchError(Exception):
    """Raised when a fetch operation fails, classified by kind."""

    def __init__(self, kind: str, message: str):
        self.kind = kind
        self.message = message
        super().__init__(f"[{kind}] {message}")


# ── stderr → kind ────────────────────────────────────────────

def _classify_error(stderr: str) -> str:
    """Map yt-dlp stderr keywords to FetchError kind."""
    s = stderr.lower()
    if "sign in to confirm your age" in s:
        return "age_restricted"
    if "not available in your country" in s or "geo" in s:
        return "geo_blocked"
    # no audio stream present
    if "unavailable" in s and ("audio" in s or "no audio" in s):
        return "no_audio"
    if "unable to download" in s or ("timeout" in s and "connection" in s):
        return "network"
    return "unknown"


# ── public API ───────────────────────────────────────────────

def fetch_meta(url: str) -> dict:
    """Fetch video metadata as dict via yt-dlp --dump-single-json."""
    _check_tools()
    result = subprocess.run(
        ["yt-dlp", "--dump-single-json", "--no-warnings", url],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        kind = _classify_error(result.stderr)
        raise FetchError(kind, result.stderr.strip() or "yt-dlp command failed")
    import json
    data = json.loads(result.stdout)
    # Normalise a few expected keys
    for key in ("title", "duration", "channel", "video_id", "chapters",
                "automatic_captions", "description", "thumbnail", "upload_date"):
        data.setdefault(key, "")
    return data


_NO_SUBTITLE_MARKERS = (
    "no subtitles",
    "there are no subtitles",
    "unavailable captions",
    "subtitles are not available",
    "unable to download video subtitles",
    "no subtitle",
    "requested format is not available",
)


def _means_no_subtitles(stderr_lower: str) -> bool:
    """True when yt-dlp failed only because the requested track is absent."""
    return any(marker in stderr_lower for marker in _NO_SUBTITLE_MARKERS)


def fetch_subs(url: str, lang: str, auto: bool, outdir: Path) -> Path | None:
    """Download subtitles VTT. auto=True → automatic captions.
    Returns the Path on success, or None if not found (no error raised)."""
    _check_tools()
    # yt-dlp subtitle format selection
    fmt = "vtt"
    outtmpl = str(outdir / "%(id)s.%s")
    args = ["yt-dlp", "-o", outtmpl, "--write-auto-sub" if auto else "--write-sub",
            f"--sub-lang={lang}", "--skip-download", "-f", fmt, url]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None
    if result.returncode != 0:
        # If yt-dlp says it couldn't find subtitles, return None silently
        stderr_lower = result.stderr.lower()
        # yt-dlp words "no such subtitle" several ways depending on version
        # and whether the track was auto-generated. Treat every variant as
        # "not found" instead of an error, per the ticket contract.
        if _means_no_subtitles(stderr_lower):
            return None
        # Otherwise raise a FetchError for other failures
        kind = _classify_error(result.stderr)
        raise FetchError(kind, result.stderr.strip() or "yt-dlp subtitle fetch failed")
    # Find the downloaded file
    vid = None
    # yt-dlp may not print id when --skip-download, use info JSON via quiet
    # Fallback: look for any .vtt in outdir
    downloaded = list(outdir.glob("*.vtt"))
    if downloaded:
        return downloaded[0]
    # If nothing found, try to parse the video ID from url for a second check
    import urllib.parse
    parsed = urllib.parse.urlparse(url)
    vid = parsed.path.lstrip("/").split("?")[0].split("&")[0]
    downloaded2 = list(outdir.glob(f"{vid}.vtt")) if vid else []
    if downloaded2:
        return downloaded2[0]
    return None


def fetch_audio(url: str, outdir: Path) -> Path:
    """Best quality audio → WAV 16kHz mono (whisper format)."""
    _check_tools()
    out_path = outdir / f"%(.id)s_%(format_id)s.wav"
    args = [
        "yt-dlp", "-x", "--audio-format", "wav",
        "-f", "bestaudio",
        "-o", str(out_path),
        url,
    ]
    result = subprocess.run(args, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        kind = _classify_error(result.stderr)
        raise FetchError(kind, result.stderr.strip() or "yt-dlp audio fetch failed")
    # After yt-dlp extracts, run ffmpeg to re-encode to 16kHz mono
    wav_candidates = list(outdir.glob("*.wav"))
    if not wav_candidates:
        raise FetchError("no_audio", "No audio file produced by yt-dlp")
    wav = wav_candidates[0]
    # ffmpeg -ar 16000 -ac 1
    ff_args = ["ffmpeg", "-i", str(wav), "-ar", "16000", "-ac", "1",
               str(out_path.with_name(wav.stem + "_16k.wav"))]
    # Actually, overwrite the same file via ffmpeg -y
    ff_result = subprocess.run(
        ["ffmpeg", "-i", str(wav), "-ar", "16000", "-ac", "1", "-y", str(wav)],
        capture_output=True, text=True, timeout=120,
    )
    if ff_result.returncode != 0:
        raise FetchError("no_audio", f"ffmpeg re-encode failed: {ff_result.stderr.strip()}")
    return wav


def fetch_video(url: str, outdir: Path, max_height: int = 480) -> Path:
    """Low-resolution mp4, just for thumbnail extraction."""
    _check_tools()
    args = [
        "yt-dlp", "-f", f"best[height<={max_height}]",
        "-o", str(outdir / "%(id)s.%(ext)s"),
        url,
    ]
    result = subprocess.run(args, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        kind = _classify_error(result.stderr)
        raise FetchError(kind, result.stderr.strip() or "yt-dlp video fetch failed")
    candidates = list(outdir.glob("*.mp4"))
    if not candidates:
        raise FetchError("unknown", "No mp4 file produced by yt-dlp")
    return candidates[0]