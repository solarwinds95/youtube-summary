"""Fetch layer: yt-dlp driven download of metadata, subtitles, audio, and video."""

from __future__ import annotations

import json
import shutil
import tempfile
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
    # Rate limiting and bot checks are transient external conditions, not
    # "this video is broken"; callers should back off rather than give up.
    if "429" in s or "too many requests" in s:
        return "rate_limited"
    if "not a bot" in s or "confirm you" in s:
        return "bot_check"
    # yt-dlp refuses over-long videos with the configured limit.
    if "longer than" in s or "maximum duration" in s or "video is too long" in s:
        return "too_long"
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
)


def _means_no_subtitles(stderr_lower: str) -> bool:
    """True when yt-dlp failed only because the requested track is absent."""
    return any(marker in stderr_lower for marker in _NO_SUBTITLE_MARKERS)


_SUBPROCESS_TIMEOUT = 120


def _run_ytdlp(args: list[str], *, err_kind: str = "unknown") -> subprocess.CompletedProcess:
    """Run yt-dlp, converting a timeout into a FetchError.

    The caller decides what a non-zero exit means, because "no subtitle track"
    and "video unavailable" both exit non-zero. ``err_kind`` names the operation
    in the timeout message so the log says which fetch timed out.
    """
    try:
        return subprocess.run(
            args, capture_output=True, text=True, timeout=_SUBPROCESS_TIMEOUT
        )
    except subprocess.TimeoutExpired as exc:
        raise FetchError(
            "network",
            f"yt-dlp {err_kind} timed out after {_SUBPROCESS_TIMEOUT}s",
        ) from exc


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


def _run_in_isolated_dir(url: str, outdir: Path, build_args, err_kind: str):
    """Run one yt-dlp invocation in a directory of its own.

    Sharing `outdir` between calls makes the before/after snapshot unreliable:
    a concurrent call's output looks like ours, and an in-place rewrite of a
    same-named file looks like nothing happened. Giving each invocation a
    private subdirectory removes both failure modes by construction.

    Returns (result, job_dir). The caller is responsible for moving whatever it
    needs and cleaning up.
    """
    outdir.mkdir(parents=True, exist_ok=True)
    job_dir = Path(tempfile.mkdtemp(prefix="fetch-", dir=outdir))
    try:
        args = build_args(job_dir)
        result = _run_ytdlp(args, err_kind=err_kind)
    except BaseException:
        # Anything raised between mkdtemp and a successful return would
        # otherwise leave an orphaned fetch-* directory behind.
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    return result, job_dir


def fetch_subs(url: str, lang: str, auto: bool, outdir: Path) -> Path | None:
    """Download subtitle VTT. auto=True -> automatic captions.

    Returns the Path on success, or None when the video simply has no track in
    that language. A genuine failure (network, age gate, geo block) raises
    FetchError instead, so callers can tell "no subtitles" from "could not ask".

    yt-dlp prints nothing for `--print after_move:filepath` in subtitle mode
    with `--skip-download`, even though the .vtt is written. Each call runs in
    its own subdirectory, so whatever .vtt is there is unambiguously ours.
    """
    _check_tools()

    def build(job_dir: Path) -> list[str]:
        return [
            "yt-dlp",
            "--write-auto-sub" if auto else "--write-sub",
            "--sub-lang", lang,
            "--sub-format", "vtt",
            "--skip-download",
            "--no-warnings",
            "-o", str(job_dir / "%(id)s.%(ext)s"),
            url,
        ]

    result, job_dir = _run_in_isolated_dir(url, outdir, build, "subtitle")
    try:
        if result.returncode != 0:
            if _means_no_subtitles(result.stderr.lower()):
                return None
            kind = _classify_error(result.stderr)
            raise FetchError(kind, result.stderr.strip() or "yt-dlp subtitle fetch failed")

        produced = sorted(job_dir.glob("*.vtt"))
        if not produced:
            return None
        # Prefer the file whose name carries the requested language.
        matching = [p for p in produced if f".{lang}." in p.name]
        chosen = (matching or produced)[0]
        target = outdir / chosen.name
        try:
            shutil.move(str(chosen), str(target))
        except OSError as exc:
            # A read-only or full output directory must surface as a fetch
            # failure, not as a bare PermissionError from deep inside shutil.
            raise FetchError(
                "unknown", f"could not move subtitle into {outdir}: {exc}"
            ) from exc
        return target
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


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
        # A conversion failure is not the same as "this video has no audio
        # stream", which is what no_audio means elsewhere.
        raise FetchError("unknown", f"ffmpeg re-encode failed: {ff.stderr.strip()}")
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
