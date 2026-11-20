"""Fetch layer: yt-dlp driven download of metadata, subtitles, audio, and video."""

from __future__ import annotations

import json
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
    if "not available in your country" in s or "unavailable in your country" in s or "geo_blocked" in s:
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
    result = _run_ytdlp(
        ["yt-dlp", "--dump-single-json", "--no-warnings", url],
        err_kind="metadata",
    )
    if result.returncode != 0:
        kind = _classify_error(result.stderr)
        raise FetchError(kind, result.stderr.strip() or "yt-dlp command failed")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise FetchError("unknown", f"yt-dlp produced invalid JSON: {exc}") from exc

    # yt-dlp names the identifier "id"; the rest of this package uses
    # "video_id", so map it and make sure every advertised key exists.
    if not data.get("video_id"):
        data["video_id"] = data.get("id", "")
    for key in ("title", "duration", "channel", "video_id", "chapters",
                "subtitles", "automatic_captions", "description",
                "thumbnail", "upload_date"):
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


_SUBPROCESS_TIMEOUT = 120


def _run_ytdlp(args: list[str], *, err_kind: str = "unknown") -> subprocess.CompletedProcess:
    """Run yt-dlp, converting a timeout into a FetchError.

    The caller decides what a non-zero exit means, because "no subtitle track"
    and "video unavailable" both exit non-zero.
    """
    try:
        return subprocess.run(
            args, capture_output=True, text=True, timeout=_SUBPROCESS_TIMEOUT
        )
    except subprocess.TimeoutExpired as exc:
        raise FetchError("network", f"yt-dlp timed out after {_SUBPROCESS_TIMEOUT}s") from exc


def _reported_path(stdout: str) -> Path | None:
    """Return the file path yt-dlp printed via --print after_move:filepath."""
    for line in reversed(stdout.splitlines()):
        candidate = line.strip()
        if not candidate:
            continue
        path = Path(candidate)
        if path.exists():
            return path
    return None


def fetch_subs(url: str, lang: str, auto: bool, outdir: Path) -> Path | None:
    """Download subtitle VTT. auto=True -> automatic captions.

    Returns the Path on success, or None when the video simply has no track in
    that language. A genuine failure (network, age gate, geo block) raises
    FetchError instead, so callers can tell "no subtitles" from "could not ask".

    yt-dlp does not report a path for subtitle downloads: ``--print
    after_move:filepath`` emits nothing when ``--skip-download`` is in play,
    even though the .vtt is written. The files present before the run are
    recorded and diffed afterwards to identify what this call produced, which
    also avoids mistaking a leftover file from an earlier run for this one.
    """
    _check_tools()
    outdir.mkdir(parents=True, exist_ok=True)

    before = {p.resolve() for p in outdir.glob("*.vtt")}

    args = [
        "yt-dlp",
        "--write-auto-sub" if auto else "--write-sub",
        "--sub-lang", lang,
        "--sub-format", "vtt",
        "--skip-download",
        "--no-warnings",
        "-o", str(outdir / "%(id)s.%(ext)s"),
        url,
    ]
    result = _run_ytdlp(args, err_kind="subtitle")
    if result.returncode != 0:
        if _means_no_subtitles(result.stderr.lower()):
            return None
        kind = _classify_error(result.stderr)
        raise FetchError(kind, result.stderr.strip() or "yt-dlp subtitle fetch failed")

    produced = [p for p in outdir.glob("*.vtt") if p.resolve() not in before]
    if not produced:
        return None
    # Prefer the file matching the requested language when several appeared.
    for candidate in produced:
        if f".{lang}." in candidate.name:
            return candidate
    return sorted(produced)[0]


def fetch_audio(url: str, outdir: Path) -> Path:
    """Best quality audio, re-encoded to 16 kHz mono WAV for whisper."""
    _check_tools()
    outdir.mkdir(parents=True, exist_ok=True)
    args = [
        "yt-dlp",
        "-x",
        "--audio-format", "wav",
        "-f", "bestaudio",
        "--no-warnings",
        "-o", str(outdir / "%(id)s.%(ext)s"),
        "--print", "after_move:filepath",
        url,
    ]
    result = _run_ytdlp(args, err_kind="audio")
    if result.returncode != 0:
        kind = _classify_error(result.stderr)
        raise FetchError(kind, result.stderr.strip() or "yt-dlp audio fetch failed")

    downloaded = _reported_path(result.stdout)
    if downloaded is None:
        raise FetchError("no_audio", "yt-dlp did not report an audio file")

    # Re-encode to a NEW file; using the input as the ffmpeg output would
    # either fail or corrupt it partway through.
    target = downloaded.with_name(downloaded.stem + "_16k.wav")
    try:
        ff = subprocess.run(
            [
                "ffmpeg", "-i", str(downloaded),
                "-ar", "16000", "-ac", "1",
                "-y", str(target),
            ],
            capture_output=True, text=True, timeout=_SUBPROCESS_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raise FetchError("unknown", "ffmpeg timed out during re-encode") from exc
    if ff.returncode != 0:
        raise FetchError("no_audio", f"ffmpeg re-encode failed: {ff.stderr.strip()}")
    return target


def fetch_video(url: str, outdir: Path, max_height: int = 480) -> Path:
    """Low-resolution mp4, used only for frame extraction."""
    _check_tools()
    outdir.mkdir(parents=True, exist_ok=True)
    args = [
        "yt-dlp",
        "-f", f"best[height<={max_height}]",
        "--no-warnings",
        "-o", str(outdir / "%(id)s.%(ext)s"),
        "--print", "after_move:filepath",
        url,
    ]
    result = _run_ytdlp(args, err_kind="video")
    if result.returncode != 0:
        kind = _classify_error(result.stderr)
        raise FetchError(kind, result.stderr.strip() or "yt-dlp video fetch failed")

    downloaded = _reported_path(result.stdout)
    if downloaded is None:
        raise FetchError("unknown", "yt-dlp did not report a video file")
    return downloaded
