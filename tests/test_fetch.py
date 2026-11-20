"""Unit tests for fetch layer — mock subprocess, no network."""

import subprocess
from pathlib import Path

import pytest

from youtube_summary.fetch import fetch_audio, fetch_meta, fetch_subs, fetch_video, FetchError


def test_fetch_meta_parses_json(monkeypatch):
    """Verify JSON parsing from yt-dlp --dump-single-json output."""
    payload = '{"title": "Zoo", "duration": 19, "video_id": "jNQXAC9IVRw"}'
    def fake_run(args, **kw):
        return subprocess.CompletedProcess(args, 0, stdout=payload, stderr="")
    monkeypatch.setattr(subprocess, "run", fake_run)
    meta = fetch_meta("https://example.com/v")
    assert meta["title"] == "Zoo"
    assert meta["duration"] == 19


def test_fetch_meta_passes_expected_args(monkeypatch):
    """Verify subprocess args: --dump-single-json, timeout, no shell=True."""
    captured = {}

    def fake_run(args, **kw):
        captured["args"] = args
        captured["kw"] = kw
        return subprocess.CompletedProcess(args, 0, stdout='{"title":"x"}', stderr="")
    monkeypatch.setattr(subprocess, "run", fake_run)
    fetch_meta("https://example.com/v")

    # Must contain --dump-single-json
    combined_args = " ".join(captured["args"])
    assert "--dump-single-json" in combined_args, (
        f"--dump-single-json not in args: {combined_args}"
    )

    # Must have timeout (not shell=True which would bypass it)
    assert "timeout" in captured["kw"], (
        f"no 'timeout' kwarg; got {captured['kw']}"
    )
    assert captured["kw"].get("shell") is not True, (
        "shell=True should not be used"
    )


@pytest.mark.parametrize("stderr,kind", [
    ("Sign in to confirm your age", "age_restricted"),
    ("not available in your country", "geo_blocked"),
    ("Unable to download: Connection timeout", "network"),
])
def test_error_classification(stderr, kind):
    """Verify stderr → FetchError kind mapping."""
    from youtube_summary.fetch import _classify_error
    assert _classify_error(stderr) == kind


def test_fetch_subs_missing_returns_none(monkeypatch):
    """When subtitles unavailable, fetch_subs returns None (no error)."""
    def fake_run(args, **kw):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="unavailable captions")
    monkeypatch.setattr(subprocess, "run", fake_run)
    result = fetch_subs("https://example.com/v", "zz", False, Path("/tmp"))
    assert result is None


def test_fetch_subs_downloaded_returns_path(monkeypatch, tmp_path):
    """When subtitles available, fetch_subs returns the Path."""
    # Create a mock VTT file in tmp_path
    vtt_file = tmp_path / "test_id.vtt"
    vtt_file.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n")

    def fake_run(args, **kw):
        # Simulate downloading by creating the file
        import re
        m = re.search(r"--sub-lang=(\S+)", " ".join(args))
        lang = m.group(1) if m else "en"
        # Create the file to simulate download
        (tmp_path / "test_id.vtt").write_text(
            f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello in {lang}\n"
        )
        # Return success with empty stdout/stderr
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = fetch_subs("https://example.com/v", "zz", False, tmp_path)
    assert result is not None
    assert result.exists()

# ── 字幕找不到的各種 yt-dlp 措辭（main 補）───────────────────

@pytest.mark.parametrize(
    "stderr",
    [
        "ERROR: no subtitles for requested languages",
        "ERROR: There are no subtitles for the requested languages",
        "WARNING: Unable to download video subtitles for 'zz'",
        "ERROR: unavailable captions",
        "ERROR: subtitles are not available",
    ],
)
def test_fetch_subs_returns_none_for_every_missing_track_wording(monkeypatch, stderr, tmp_path):
    """工單要求「找不到回 None（不拋錯）」，不論 yt-dlp 用哪種措辭。

    yt-dlp 依版本與是否為自動字幕而有不同的訊息文字；只認其中一兩種會讓
    其他情況變成例外，違反 ticket 契約。
    """
    def fake_run(args, **kw):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr=stderr)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert fetch_subs("https://example.com/v", "zz", False, tmp_path) is None


def test_fetch_subs_still_raises_for_real_failures(monkeypatch, tmp_path):
    """真正的失敗（非「沒有字幕」）仍要拋 FetchError。"""
    def fake_run(args, **kw):
        return subprocess.CompletedProcess(
            args, 1, stdout="", stderr="ERROR: Sign in to confirm your age"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FetchError) as exc:
        fetch_subs("https://example.com/v", "en", False, tmp_path)
    assert exc.value.kind == "age_restricted"


# ── 呼叫參數必須被測試保護（main 補）─────────────────────────

def test_fetch_meta_sets_a_timeout(monkeypatch, tmp_path):
    """每個 subprocess 呼叫都要有 timeout，否則 yt-dlp 卡住會永久阻塞。"""
    captured = {}

    def fake_run(args, **kw):
        captured["kw"] = kw
        return subprocess.CompletedProcess(args, 0, stdout='{"title": "x"}', stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    fetch_meta("https://example.com/v")
    assert captured["kw"].get("timeout") is not None, "subprocess.run 缺 timeout"
    assert captured["kw"]["timeout"] > 0


def test_fetch_video_limits_resolution(monkeypatch, tmp_path):
    """抽幀用的影片要限制解析度，否則會抓原始高解析檔。"""
    captured = {}

    def fake_run(args, **kw):
        captured["args"] = args
        # 假裝下載成功
        (tmp_path / "video.mp4").write_bytes(b"")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    path = fetch_video("https://example.com/v", tmp_path, max_height=480)
    assert path.exists()
    flat = " ".join(str(a) for a in captured["args"])
    assert "height<=" in flat, f"沒有解析度限制: {flat}"
