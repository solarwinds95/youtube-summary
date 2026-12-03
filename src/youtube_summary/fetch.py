"""Fetch layer: yt-dlp driven download of metadata, subtitles, audio, and video."""

from __future__ import annotations

import json
import shutil
import tempfile
import subprocess
import sys
from urllib.parse import urlparse
from pathlib import Path
ALLOWED_URL_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
})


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

from .errors import FetchError
from .local_guard import _safe_mkdir

# ── stderr → kind ────────────────────────────────────────────



def _check_url_hostname(url: str) -> bool:
    """URL hostname must be in ALLOWED_URL_HOSTS (exact match)."""
    try:
        parsed = urlparse(str(url))
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = parsed.hostname
    if hostname is None:
        return False
    return hostname in ALLOWED_URL_HOSTS


# ── URL allow-list enforcement ────────────────────────────────

MAX_AUDIO_BYTES = 500 * 1024 * 1024   # 500MB，對齊 --max-filesize
MAX_VIDEO_BYTES = 200 * 1024 * 1024   # 200MB，低清視頻


def _require_allowed_url(url: str) -> None:
    """Raise FetchError(kind="invalid_url") when the host is not whitelisted."""
    if not _check_url_hostname(url):
        raise FetchError(
            "invalid_url",
            f"只接受 YouTube 網址，收到：{url}",
        )


def _check_size(path: Path, limit: int, kind_label: str) -> None:
    """Raise FetchError(kind="too_large") when the file exceeds limit."""
    size = path.stat().st_size
    if size > limit:
        raise FetchError(
            "too_large",
            f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB",
        )


def _classify_error(stdout: str, stderr: str = "") -> str:
    """Map yt-dlp output keywords to FetchError kind."""
    combined = (stdout + "\n" + stderr).lower()
    # must check max-filesize BEFORE "no audio" (stdout contains "audio")
    if "file is larger than max-filesize" in combined:
        return "too_large"
    if "sign in to confirm your age" in combined:
        return "age_restricted"
    if any(m in combined for m in ("not available in your country", "unavailable in your country", "geo_blocked")):
        return "geo_blocked"
    if any(m in combined for m in ("requested format is not available", "no audio")):
        return "no_audio"
    if any(m in combined for m in ("429", "too many requests")):
        return "rate_limited"
    if any(m in combined for m in ("not a bot", "confirm you")):
        return "bot_check"
    if any(m in combined for m in ("longer than", "maximum duration", "video is too long")):
        return "too_long"
    if any(m in combined for m in ("private video", "video is private", "is private")):
        return "private"
    # A removed or terminated video is "unavailable", but so is a geo-blocked
    # or private one. Those two are matched above, so by here the word means
    # the video itself is gone. Keep this after private/geo/age deliberately.
    if any(m in combined for m in (
        "video unavailable",
        "video is unavailable",
        "is no longer available",
        "video does not exist",
        "has been removed",
        "account has been terminated",
        "this video is not available",
    )):
        return "unavailable"
    if "unable to download" in combined or ("timeout" in combined and "connection" in combined):
        return "network"
    return "unknown"


# ── public API ───────────────────────────────────────────────

def fetch_meta(url: str) -> dict:
    """Fetch video metadata as dict via yt-dlp --dump-single-json."""
    _check_tools()
    _require_allowed_url(url)
    result = _run_ytdlp(
        ["yt-dlp", "--dump-single-json", "--no-warnings", url],
        err_kind="metadata",
    )
    if result.returncode != 0:
        kind = _classify_error(result.stdout, result.stderr)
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


def _reported_path(stdout: str, job_dir: str | Path) -> Path | None:
    """Return the file path yt-dlp printed via --print after_move:filepath.

    The path must resolve inside job_dir; anything else is rejected.
    job_dir is mandatory because a missing boundary is a path-escape hole.
    """
    real_job = Path(job_dir).resolve()
    for line in reversed(stdout.splitlines()):
        candidate = line.strip()
        if not candidate:
            continue
        path = Path(candidate)
        # Both sides resolved: on macOS /tmp is a symlink to /private/tmp.
        try:
            resolved = path.resolve()
            resolved.relative_to(real_job)
        except ValueError:
            continue
        if not resolved.exists():
            continue
        return resolved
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
    # 安全-4：outdir 若經由 symlink 抵達，下載檔會落在外部位址。
    outdir = _safe_mkdir(outdir, root=outdir)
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
    _require_allowed_url(url)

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
            kind = _classify_error("", result.stderr)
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
    _require_allowed_url(url)
    outdir.mkdir(parents=True, exist_ok=True)
    before = set(outdir.iterdir())
    downloaded: Path | None = None
    try:
        args = [
            "yt-dlp",
            "-x",
            "--audio-format", "wav",
            "-f", "bestaudio",
            "--max-filesize", "500M",
            "--no-warnings",
            "-o", str(outdir / "%(id)s.%(ext)s"),
            "--print", "after_move:filepath",
            url,
        ]
        result = _run_ytdlp(args, err_kind="audio")
        # max-filesize can return rc=0 but fail in stdout
        if result.returncode != 0 or "file is larger than max-filesize" in result.stdout.lower():
            kind = _classify_error(result.stdout, result.stderr)
            raise FetchError(kind, result.stderr.strip() or result.stdout.strip() or "yt-dlp audio fetch failed")

        downloaded = _reported_path(result.stdout, outdir)
        if downloaded is None:
            raise FetchError("no_audio", "yt-dlp did not report an audio file")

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
            raise FetchError("unknown", f"ffmpeg re-encode failed: {ff.stderr.strip()}")

        if not target.exists() or target.stat().st_size == 0:
            raise FetchError("unknown", f"ffmpeg output empty: {target}")

        _check_size(target, MAX_AUDIO_BYTES, "audio")

        downloaded.unlink(missing_ok=True)
        return target
    except Exception:
        # 失敗時把所有本次新增的檔案清乾淨，包含 downloaded。
        # 原本保留 downloaded 當「證據」，但那是 500MB 的音檔，反覆失敗
        # 會把硬碟塞爆（2026-12-03 使用者要求）。證據價值改由呼叫端的
        # record_failure() 承擔：它記 url / kind / 錯誤訊息，不需要檔案本體。
        # 也順手清 .part / .ytdl，那些是 yt-dlp 中斷時留下的半成品，
        # 不在 before 快照裡就代表是這次產生的。
        for f in set(outdir.iterdir()) - before:
            try:
                f.unlink()
            except OSError:
                pass
        raise

def fetch_video(url: str, outdir: Path, max_height: int = 480) -> Path:
    """Low-resolution mp4, used only for frame extraction."""
    _check_tools()
    _require_allowed_url(url)
    outdir.mkdir(parents=True, exist_ok=True)
    before = set(outdir.iterdir())
    try:
        # Low-res format chain for frame extraction only. Needs video, not audio,
        # so bestvideo rather than best: many videos expose only DASH-separated
        # streams (video only / audio only), and bare "best" requires a muxed
        # file that does not exist for them. Each fallback drops one constraint
        # so an old 240p upload and a modern 4K upload both resolve.
        format_chain = [
            f"bestvideo[height<={max_height}][ext=mp4]",
            f"bestvideo[height<={max_height}]",
            "bestvideo[ext=mp4]",
            "bestvideo[height<=1080]",
            "bestvideo",
        ]
        args = [
            "yt-dlp",
            "-f", "/".join(format_chain),
            "--max-filesize", "200M",
            "--no-warnings",
            "-o", str(outdir / "%(id)s.%(ext)s"),
            "--print", "after_move:filepath",
            url,
        ]
        result = _run_ytdlp(args, err_kind="video")
        if result.returncode != 0 or "file is larger than max-filesize" in result.stdout.lower():
            kind = _classify_error(result.stdout, result.stderr)
            raise FetchError(kind, result.stderr.strip() or result.stdout.strip() or "yt-dlp video fetch failed")

        downloaded = _reported_path(result.stdout, outdir)
        if downloaded is None:
            raise FetchError("unknown", "yt-dlp did not report a video file")

        _check_size(downloaded, MAX_VIDEO_BYTES, "video")
        return downloaded
    except Exception:
        for f in set(outdir.iterdir()) - before:
            try:
                f.unlink()
            except OSError:
                pass
        raise

