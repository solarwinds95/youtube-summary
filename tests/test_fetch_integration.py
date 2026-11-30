"""Real yt-dlp integration tests — skipped by default, run with YT_INTEGRATION=1."""

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("YT_INTEGRATION") != "1",
    reason="需要網路與真實 YouTube；設 YT_INTEGRATION=1 啟用",
)

ZOO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
TED = "https://www.youtube.com/watch?v=8S0FDjFBj8o"


def _run(cmd, timeout=120):
    """Run a shell command and return CompletedProcess."""
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _ffprobe(stream_path, stream_index="v:0"):
    """Run ffprobe to get stream info."""
    result = _run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", stream_index,
            "-show_entries", "stream=height" if stream_index.startswith("v") else "stream=sample_rate,channels",
            "-of", "csv=p=0", str(stream_path),
        ],
    )
    return result.stdout.strip()


# ── 1. fetch_meta with real YouTube material ──────────────────

def test_fetch_meta_zoo():
    """fetch_meta('jNQXAC9IVRw') → duration==19、'"zoo" in title、video_id=='jNQXAC9IVRw'."""
    from youtube_summary.fetch import fetch_meta
    meta = fetch_meta(ZOO)
    assert meta["duration"] == 19, f"expected duration 19, got {meta['duration']}"
    assert "zoo" in meta["title"].lower(), f'expected "zoo" in title, got: {meta["title"]}'
    assert meta["video_id"] == "jNQXAC9IVRw", f'expected video_id jNQXAC9IVRw, got {meta["video_id"]!r}'


def test_fetch_meta_ted():
    """fetch_meta('8S0FDjFBj8o') → works without error."""
    from youtube_summary.fetch import fetch_meta
    meta = fetch_meta(TED)
    # Basic sanity: should have video_id and title
    assert "video_id" in meta
    assert "title" in meta


# ── 2. Chapters on TED ────────────────────────────────────────

def test_ted_has_chapters():
    """TED video has chapters: len(chapters) == 4."""
    from youtube_summary.fetch import fetch_meta
    meta = fetch_meta(TED)
    chapters = meta.get("chapters") or []
    assert len(chapters) == 4, f"expected 4 chapters, got {len(chapters)}"


# ── 3. Subtitles ──────────────────────────────────────────────

def test_fetch_subs_ted_zh_TW():
    """fetch_subs(TED, "zh-TW", auto=False) → 回傳存在的路徑，內容含中文."""
    from youtube_summary.fetch import fetch_subs
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = fetch_subs(TED, "zh-TW", False, Path(tmp))
        assert path is not None, "zh-TW subtitles should exist for TED video"
        text = path.read_text(encoding="utf-8")
        # Should contain Chinese characters
        has_chinese = any("\u4e00" <= c <= "\u9fff" for c in text)
        assert has_chinese, f"expected Chinese characters in subtitles, got: {text[:50]!r}"


def test_fetch_subs_zoo_none():
    """fetch_subs(ZOO, "zz", auto=False) → 回 None（不拋錯）。"""
    from youtube_summary.fetch import fetch_subs
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        result = fetch_subs(ZOO, "zz", False, Path(tmp))
        assert result is None, f"expected None for unavailable lang 'zz', got {result!r}"


# ── 4. Audio ──────────────────────────────────────────────────

def test_fetch_audio_zoo_wav():
    """fetch_audio(ZOO, tmp) → 產出 WAV，用 ffprobe 驗 16kHz mono."""
    from youtube_summary.fetch import fetch_audio
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        audio_path = fetch_audio(ZOO, tmp_path)
        assert audio_path.exists(), f"audio file should exist: {audio_path}"

        # Verify format with ffprobe
        try:
            probe = subprocess.run(
                [
                    "ffprobe", "-v", "error",
                    "-select_streams", "a:0",
                    "-show_entries", "stream=sample_rate,channels",
                    "-of", "csv=p=0", str(audio_path),
                ],
                capture_output=True, text=True,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            pytest.fail("ffprobe 超過 120 秒未回應，可能已掛住")
        rate, channels = probe.stdout.strip().split(",")
        assert rate == "16000", f"expected 16000 Hz, got {rate}"
        assert channels == "1", f"expected 1 channel, got {channels}"


# ── 5. Video ──────────────────────────────────────────────────

def test_fetch_video_zoo_480():
    """fetch_video(ZOO, tmp, max_height=480) → 產出 mp4，高度 ≤ 480."""
    from youtube_summary.fetch import fetch_video
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        video_path = fetch_video(ZOO, tmp_path, max_height=480)
        assert video_path.exists(), f"video file should exist: {video_path}"

        # Verify height with ffprobe
        try:
            probe = subprocess.run(
                [
                    "ffprobe", "-v", "error",
                    "-select_streams", "v:0",
                    "-show_entries", "stream=height",
                    "-of", "csv=p=0", str(video_path),
                ],
                capture_output=True, text=True,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            pytest.fail("ffprobe 超過 120 秒未回應，可能已掛住")
        height = int(probe.stdout.strip())
        assert height <= 480, f"expected height ≤ 480, got {height}"


# ── 6. Subtitle returns None for missing track (no error) ─────

def test_fetch_subs_zoo_missing_no_error():
    """fetch_subs(ZOO, "nonexistent_lang", auto=False) → None，不拋 FetchError."""
    from youtube_summary.fetch import fetch_subs
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        result = fetch_subs(ZOO, "nonexistent_lang_xyz", False, Path(tmp))
        assert result is None, f"expected None for missing language, got {result!r}"