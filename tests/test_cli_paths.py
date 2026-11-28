"""cli.py 的路徑處理。"""


from youtube_summary.cli import _check_disk_space


def test_disk_space_check_tolerates_missing_dir(tmp_path):
    """路徑不存在時要往上找祖先，而不是抛 ENOENT。"""
    missing = tmp_path / "a" / "b" / "c"
    assert not missing.exists()

    _check_disk_space(missing, required_mb=1)  # 不該抛錯


def test_disk_space_check_rejects_when_required_exceeds_free(tmp_path):
    """空間不足仍要抛 CLIError。"""
    import pytest
    from youtube_summary.errors import CLIError

    with pytest.raises(CLIError, match="磁碟空間不足"):
        _check_disk_space(tmp_path, required_mb=10**9)


def test_non_youtube_url_fails_with_invalid_url(tmp_path, monkeypatch):
    """非 YouTube URL 不該退化成 video_id='unknown'。"""
    import json
    import youtube_summary.local_guard as lg
    from youtube_summary.cli import main

    monkeypatch.setattr(lg, "ALLOWED_OUTPUT_DIRS", (str(tmp_path),))

    code = main(["https://vimeo.com/123456789", "--output", str(tmp_path), "--yes"])
    assert code == 1

    failures = tmp_path / "failures.jsonl"
    assert failures.exists()
    rec = json.loads(failures.read_text().splitlines()[-1])
    assert rec["kind"] == "invalid_url"
    assert "video id" in rec["error"]


def test_missing_output_dir_is_created(tmp_path, monkeypatch):
    """工單 10：輸出目錄不存在時自動建立（不指定由哪一層負責）。"""
    import youtube_summary.local_guard as lg
    from youtube_summary.cli import main

    monkeypatch.setattr(lg, "ALLOWED_OUTPUT_DIRS", (str(tmp_path),))
    target = tmp_path / "nested" / "deeper"
    assert not target.exists()

    main(["https://vimeo.com/123456789", "--output", str(target), "--yes"])

    assert target.is_dir(), "輸出目錄最終沒有被建立"


def test_default_output_dir_passes_own_guard(monkeypatch, tmp_path):
    """不改輸出目錄時的預設值，必須通過 local_guard 的檢查。

    2026-11-28：把預設從 /Volumes/... 改成 ~/ai_workspace/... 時忘了同步
    白名單，結果 `youtube-summary <url>` 一執行就被自己的 guard 拒絕。

    這個測試必須呼叫 main 真正的推導邏輯，不能自己重算期望值——否則
    cli.py 怎麼改它都會過（第一版就是這樣，改壞了仍然綠）。
    """
    import youtube_summary.cli as cli

    monkeypatch.delenv("YT_OUTPUT_DIR", raising=False)

    # 攔住「真正開始做事」之前的最後一步，把推導出來的 output_dir 接走
    captured = {}

    def stop_here(*a, **k):
        raise RuntimeError("stop after output_dir is derived")

    monkeypatch.setattr(cli, "enforce_local_only", stop_here)

    # 再攔一層，取得 main 傳給 guard 的實際路徑
    def capture(config, output_dir):
        captured["output_dir"] = output_dir
        raise RuntimeError("stop")

    monkeypatch.setattr(cli, "enforce_local_only", capture)

    try:
        cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                  "-o", None] if False else
                 ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"])
    except (RuntimeError, SystemExit):
        pass

    assert "output_dir" in captured, "沒能攔到 output_dir"
    derived = captured["output_dir"]

    from youtube_summary.local_guard import ALLOWED_OUTPUT_DIRS, check_local_only

    config = {
        "providers": [{"baseUrl": "http://127.0.0.1:1234/v1"}],
        "model": {"fallbacks": []},
    }
    violations = check_local_only(config, derived)
    assert violations == [], (
        f"預設輸出路徑 {derived} 被自己的白名單拒絕：{violations}。"
        f"白名單是 {ALLOWED_OUTPUT_DIRS}。"
        f"修法：讓 cli.py 從 ALLOWED_OUTPUT_DIRS[0] 推導預設值。"
    )


def test_extra_allowed_dirs_from_env(monkeypatch, tmp_path):
    """YT_ALLOWED_OUTPUT_DIRS 可以為別台機器宣告自己的根目錄。"""
    import importlib

    import youtube_summary.local_guard as lg

    monkeypatch.setenv("YT_ALLOWED_OUTPUT_DIRS", str(tmp_path))
    reloaded = importlib.reload(lg)
    try:
        assert str(tmp_path) in reloaded.ALLOWED_OUTPUT_DIRS, (
            f"環境變數指定的路徑未進入白名單：{reloaded.ALLOWED_OUTPUT_DIRS}"
        )
        # 預設的本機路徑仍在（不能被環境變數取代）
        assert "/Volumes/Mini_4TB/ai_workspace" in reloaded.ALLOWED_OUTPUT_DIRS
    finally:
        monkeypatch.delenv("YT_ALLOWED_OUTPUT_DIRS", raising=False)
        importlib.reload(lg)
