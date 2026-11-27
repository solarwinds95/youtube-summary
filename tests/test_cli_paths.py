"""cli.py 的路徑處理。"""

from pathlib import Path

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
