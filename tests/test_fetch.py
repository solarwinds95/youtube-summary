"""Unit tests for fetch layer — mock subprocess, no network."""

import shutil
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


def test_fetch_subs_returns_newly_written_file(monkeypatch, tmp_path):
    """成功下載回傳本次新產生的 .vtt（yt-dlp 對字幕不印路徑）。"""
    monkeypatch.setattr(
        subprocess, "run", _fake_ytdlp_writing({"name": "abc123.en.vtt"})
    )
    got = fetch_subs("https://example.com/v", "en", False, tmp_path)
    assert got is not None
    assert got.name == "abc123.en.vtt"
    assert got.parent == tmp_path


def test_fetch_subs_prefers_requested_language(monkeypatch, tmp_path):
    """同時產生多個字幕檔時，選出符合請求語言的那個。"""
    def fake(args, **kw):
        for i, a in enumerate(args):
            if a == "-o":
                job_dir = Path(args[i + 1]).parent
                (job_dir / "abc123.de.vtt").write_text("WEBVTT\n")
                (job_dir / "abc123.en.vtt").write_text("WEBVTT\n")
                break
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake)
    got = fetch_subs("https://example.com/v", "en", False, tmp_path)
    assert got is not None and got.name == "abc123.en.vtt"


def test_fetch_subs_ignores_stale_files_in_outdir(monkeypatch, tmp_path):
    """outdir 裡的舊 .vtt 不得被當成本次下載的結果。"""
    (tmp_path / "old_stale.vtt").write_text("上一部影片的字幕")

    def fake_run(args, **kw):
        # yt-dlp 什麼都沒寫出來
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert fetch_subs("https://example.com/v", "zz", False, tmp_path) is None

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

    produced = tmp_path / "video.mp4"
    produced.write_bytes(b"")

    def fake_run(args, **kw):
        captured["args"] = args
        return subprocess.CompletedProcess(args, 0, stdout=str(produced), stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    path = fetch_video("https://example.com/v", tmp_path, max_height=480)
    assert path.exists()
    flat = " ".join(str(a) for a in captured["args"])
    assert "height<=" in flat, f"沒有解析度限制: {flat}"


# ── Haiku 首輪盲審指出的缺漏（main 補）─────────────────────

def test_missing_tool_exits_with_message(monkeypatch, capsys):
    """缺 yt-dlp 或 ffmpeg 時要明確報錯並 SystemExit。"""
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(SystemExit):
        fetch_meta("https://example.com/v")
    err = capsys.readouterr().err
    assert "yt-dlp" in err or "ffmpeg" in err


def test_fetch_subs_timeout_raises_network_error(monkeypatch, tmp_path):
    """逾時是網路故障，不能偽裝成「沒有字幕」。"""
    def fake_run(args, **kw):
        raise subprocess.TimeoutExpired(cmd=args, timeout=120)

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FetchError) as exc:
        fetch_subs("https://example.com/v", "en", False, tmp_path)
    assert exc.value.kind == "network"


def test_fetch_audio_reexecodes_to_separate_file(monkeypatch, tmp_path):
    """音訊要轉成 16kHz mono，且輸出檔與輸入檔不同（不能原地覆寫）。"""
    downloaded = tmp_path / "abc123.wav"
    downloaded.write_bytes(b"RIFF....")
    calls = []

    def fake_run(args, **kw):
        calls.append([str(a) for a in args])
        if "yt-dlp" in str(args[0]):
            return subprocess.CompletedProcess(args, 0, stdout=str(downloaded), stderr="")
        # ffmpeg
        out = Path(args[-1])
        out.write_bytes(b"RIFF....16k")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = fetch_audio("https://example.com/v", tmp_path)

    assert result.exists()
    assert result != downloaded, "ffmpeg 不可原地覆寫輸入檔"
    ff = [c for c in calls if c[0].endswith("ffmpeg")][0]
    assert "-ar" in ff and "16000" in ff
    assert "-ac" in ff and "1" in ff


def test_classify_country_unavailable_is_geo() -> None:
    """『unavailable in your country』也是地理限制，不能落到 unknown。"""
    from youtube_summary.fetch import _classify_error

    assert _classify_error("This video is unavailable in your country") == "geo_blocked"


def test_classify_does_not_overmatch_geo_word() -> None:
    """『geo』單字不該亂命中（例如 geolocation 不一定是地理封鎖）。"""
    from youtube_summary.fetch import _classify_error

    assert _classify_error("ERROR: geolocation field missing") != "geo_blocked"


def test_subprocess_timeout_constant_is_positive() -> None:
    """subprocess 逾時必須是正數；0 或負數等於沒有逾時。"""
    import youtube_summary.fetch as f

    assert f._SUBPROCESS_TIMEOUT > 0, f"_SUBPROCESS_TIMEOUT 必須 > 0，得到 {f._SUBPROCESS_TIMEOUT}"


def test_fetch_audio_ffmpeg_timeout_raises(monkeypatch, tmp_path):
    """ffmpeg 逾時要拋 FetchError，不能讓原始 TimeoutExpired 冒出。"""
    downloaded = tmp_path / "abc123.wav"
    downloaded.write_bytes(b"RIFF....")

    def fake_run(args, **kw):
        if "yt-dlp" in str(args[0]):
            return subprocess.CompletedProcess(args, 0, stdout=str(downloaded), stderr="")
        raise subprocess.TimeoutExpired(cmd=args, timeout=120)

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FetchError):
        fetch_audio("https://example.com/v", tmp_path)


def test_reported_path_ignores_non_path_lines(monkeypatch, tmp_path):
    """`--print` 輸出可能夾雜警告文字，只接受真實存在的檔案路徑。"""
    from youtube_summary.fetch import _reported_path

    real = tmp_path / "real.mp4"
    real.write_bytes(b"")
    stdout = f"[youtube] extracting URL\nsome warning text\n{real}\n"
    assert _reported_path(stdout) == real


def test_fetch_meta_maps_ytdlp_id_to_video_id(monkeypatch):
    """yt-dlp 回報的欄位是 `id`，fetch_meta 要把它映射成 `video_id`。

    真實的 --dump-single-json 輸出用 `id`；若只 setdefault("video_id", "")
    會留下空字串，呼叫端拿不到影片識別碼。
    """
    payload = '{"id": "abc123", "title": "T", "duration": 5}'

    def fake_run(args, **kw):
        return subprocess.CompletedProcess(args, 0, stdout=payload, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    meta = fetch_meta("https://example.com/v")
    assert meta["video_id"] == "abc123", f"video_id 應為 abc123，得到 {meta['video_id']!r}"


def test_fetch_meta_invalid_json_raises_fetch_error(monkeypatch):
    """yt-dlp 輸出非 JSON 時要拋 FetchError，不是讓 JSONDecodeError 冒出。"""
    def fake_run(args, **kw):
        return subprocess.CompletedProcess(args, 0, stdout="not json{{", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FetchError):
        fetch_meta("https://example.com/v")


def test_fetch_meta_provides_all_advertised_keys(monkeypatch):
    """回傳的 dict 一定包含工單列出的所有欄位。"""
    payload = '{"id": "x", "title": "T"}'

    def fake_run(args, **kw):
        return subprocess.CompletedProcess(args, 0, stdout=payload, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    meta = fetch_meta("https://example.com/v")
    for key in (
        "title", "duration", "channel", "video_id", "chapters",
        "subtitles", "automatic_captions", "description",
        "thumbnail", "upload_date",
    ):
        assert key in meta, f"缺少欄位 {key}"


# ── Haiku 第三輪：並發與同名重寫（main 補）───────────────────

def _fake_ytdlp_writing(filename_holder, content="WEBVTT\n"):
    """回傳一個 fake subprocess.run，會在 -o 指定目錄下寫檔。"""
    def fake(args, **kw):
        for i, a in enumerate(args):
            if a == "-o":
                job_dir = Path(args[i + 1]).parent
                (job_dir / filename_holder["name"]).write_text(content)
                break
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
    return fake


def test_fetch_subs_handles_in_place_rewrite(monkeypatch, tmp_path):
    """同名檔被覆寫時仍要回傳它，不能誤判成「沒有字幕」。"""
    (tmp_path / "vid.en.vtt").write_text("舊內容")
    monkeypatch.setattr(
        subprocess, "run", _fake_ytdlp_writing({"name": "vid.en.vtt"}, "新內容")
    )
    got = fetch_subs("https://example.com/v", "en", False, tmp_path)
    assert got is not None, "同名重寫被誤判成沒有字幕"
    assert got.read_text() == "新內容"


def test_fetch_subs_concurrent_calls_do_not_cross_files(monkeypatch, tmp_path):
    """兩個並發呼叫不得拿到對方的檔案。"""
    import threading

    lock = threading.Lock()
    counter = {"n": 0}

    def fake(args, **kw):
        with lock:
            counter["n"] += 1
            n = counter["n"]
        for i, a in enumerate(args):
            if a == "-o":
                (Path(args[i + 1]).parent / f"vid{n}.en.vtt").write_text(f"c{n}")
                break
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake)
    results = {}

    def worker(name):
        results[name] = fetch_subs("https://example.com/v", "en", False, tmp_path)

    threads = [threading.Thread(target=worker, args=(n,)) for n in ("A", "B")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    names = [p.name for p in results.values() if p is not None]
    assert len(names) == 2, f"有呼叫沒拿到檔案: {results}"
    assert len(set(names)) == 2, f"兩個呼叫拿到同一個檔案: {names}"


def test_fetch_subs_failure_leaves_no_job_dir(monkeypatch, tmp_path):
    """下載失敗時不留暫存子目錄。"""
    def fake(args, **kw):
        return subprocess.CompletedProcess(
            args, 1, stdout="", stderr="ERROR: This video is unavailable"
        )

    monkeypatch.setattr(subprocess, "run", fake)
    with pytest.raises(FetchError):
        fetch_subs("https://example.com/v", "en", False, tmp_path)
    leftovers = [p for p in tmp_path.iterdir() if p.is_dir()]
    assert leftovers == [], f"留下暫存目錄: {leftovers}"


# ── Haiku 第四輪：洩漏與分類（main 補）─────────────────────

def test_isolated_dir_cleaned_up_when_build_args_raises(tmp_path):
    """build_args 拋錯時不得留下 fetch-* 暫存目錄。"""
    from youtube_summary.fetch import _run_in_isolated_dir

    def boom(job_dir):
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _run_in_isolated_dir("https://example.com/v", tmp_path, boom, "test")
    leftovers = [p.name for p in tmp_path.iterdir() if p.is_dir()]
    assert leftovers == [], f"洩漏暫存目錄: {leftovers}"


@pytest.mark.parametrize(
    "stderr,kind",
    [
        ("HTTP Error 429: Too Many Requests", "rate_limited"),
        ("Sign in to confirm you're not a bot", "bot_check"),
    ],
)
def test_classify_transient_external_conditions(stderr, kind) -> None:
    """429 與 bot 檢查是暫時性外部狀況，不能歸成 unknown。"""
    from youtube_summary.fetch import _classify_error

    assert _classify_error(stderr) == kind


# ── 三票整體審查發現的缺口（main 補）─────────────────────

def test_classify_too_long() -> None:
    """工單列出 too_long，必須真的有路徑產生它。"""
    from youtube_summary.fetch import _classify_error

    assert _classify_error("Video is longer than 3 hours") == "too_long"
    assert _classify_error("maximum duration exceeded") == "too_long"


def test_requested_format_is_not_treated_as_missing_subtitles() -> None:
    """格式錯誤不等於「沒有字幕」，不能靜默回 None。"""
    from youtube_summary.fetch import _means_no_subtitles

    assert not _means_no_subtitles("requested format is not available")


def test_ffmpeg_failure_is_not_classified_as_no_audio(monkeypatch, tmp_path):
    """ffmpeg 轉碼失敗 ≠ 沒有音訊串流。"""
    downloaded = tmp_path / "abc123.wav"
    downloaded.write_bytes(b"RIFF....")

    def fake_run(args, **kw):
        if "yt-dlp" in str(args[0]):
            return subprocess.CompletedProcess(args, 0, stdout=str(downloaded), stderr="")
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="conversion failed")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FetchError) as exc:
        fetch_audio("https://example.com/v", tmp_path)
    assert exc.value.kind != "no_audio", "轉碼失敗不該歸為沒有音訊串流"


def test_no_shell_true_anywhere() -> None:
    """工單要求所有 subprocess 呼叫都不用 shell=True。"""
    import inspect

    import youtube_summary.fetch as f

    src = inspect.getsource(f)
    assert "shell=True" not in src, "發現 shell=True"


def test_run_ytdlp_timeout_names_the_operation(monkeypatch):
    """逾時訊息要說出是哪個操作逾時，err_kind 不能是死參數。"""
    def fake_run(args, **kw):
        raise subprocess.TimeoutExpired(cmd=args, timeout=120)

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FetchError) as exc:
        fetch_meta("https://example.com/v")
    assert "metadata" in str(exc.value), f"訊息未指出操作: {exc.value}"


def test_fetch_meta_age_restricted(monkeypatch):
    """年齡限制要在 fetch_meta 路徑上真的拋 age_restricted。"""
    def fake_run(args, **kw):
        return subprocess.CompletedProcess(
            args, 1, stdout="", stderr="ERROR: Sign in to confirm your age"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FetchError) as exc:
        fetch_meta("https://example.com/v")
    assert exc.value.kind == "age_restricted"
