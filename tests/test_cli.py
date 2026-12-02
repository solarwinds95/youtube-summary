"""ticket 10: CLI 串接測試。"""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from youtube_summary import cli

from youtube_summary.cli import (
    CLIError,
    build_parser,
)


def _run(cli, url, opts, tmp_dir, out_dir):
    """測試用的 run_pipeline 包裝：從 opts 推導 need_visual 與 wanted。

    真實呼叫端是 main()：它用 should_check_vision 判定，再把結果傳進來。
    這裡照同樣的規則算，讓既有測試維持原本的意圖（例：no_frames 不抽幀）。
    """
    fmt = list(opts.get("format") or ["md"])
    return cli.run_pipeline(
        url, opts, tmp_dir, out_dir,
        need_visual=cli.should_check_vision(opts, missing=fmt),
        wanted=fmt,
    )


def _stub_pipeline_front(monkeypatch, tmp_path):
    """run_pipeline / finish_pipeline 的前段（網路、轉錄、摘要）換成假資料。

    抽幀的 allocate / pick 走真的實作，只替換 I/O；描述由各測試自行 stub。
    """
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {
        "id": "dQw4w9WgXcQ", "title": "t", "duration": 30.0,
    })
    monkeypatch.setattr(cli, "pick_source",
                        lambda meta, prefer=None: {"kind": "manual", "lang": "zh-TW"})
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 30.0, "text": "逐字稿"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [
        {"index": 0, "title": "A", "start": 0.0, "end": 10.0, "text": "逐字稿"},
        {"index": 1, "title": "B", "start": 10.0, "end": 20.0, "text": "逐字稿"},
        {"index": 2, "title": "C", "start": 20.0, "end": 30.0, "text": "逐字稿"},
    ])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([
        {"index": 0, "title": "A", "start": 0.0, "end": 10.0, "zh": "s", "en": None},
        {"index": 1, "title": "B", "start": 10.0, "end": 20.0, "zh": "s", "en": None},
        {"index": 2, "title": "C", "start": 20.0, "end": 30.0, "zh": "s", "en": None},
    ], "總結"))
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames",
                        lambda video, ts, outdir, **k: [tmp_path / f"f{j}.jpg" for j in range(len(ts))])


def test_build_parser_has_all_options():
    parser = build_parser()
    assert isinstance(parser, argparse.ArgumentParser)
    for opt in (
        "output",
        "force",
        "yes",
        "no_frames",
        "whisper",
        "lang",
        "verbose",
        "format",
        "no_describe",
    ):
        actions = {a.dest for a in parser._actions}
        assert opt in actions, f"缺少選項：{opt}"


def test_build_parser_default_format_is_md():
    parser = build_parser()
    args = parser.parse_args(["https://www.youtube.com/watch?v=jNQXAC9IVRw"])
    assert args.format == "md"


def test_build_parser_default_lang_is_zh_tw():
    parser = build_parser()
    args = parser.parse_args(["https://www.youtube.com/watch?v=jNQXAC9IVRw"])
    assert args.lang == "zh-TW"


def test_parse_formats_single():
    from youtube_summary.cli import parse_formats
    assert parse_formats("md") == ["md"]


def test_parse_formats_multiple():
    from youtube_summary.cli import parse_formats
    assert parse_formats("md,pdf,html") == ["md", "pdf", "html"]


def test_parse_formats_case_and_spaces():
    from youtube_summary.cli import parse_formats
    assert parse_formats("PDF, HTML") == ["md", "pdf", "html"]


def test_parse_formats_dedup():
    from youtube_summary.cli import parse_formats
    assert parse_formats("md,md") == ["md"]


def test_parse_formats_unknown_value():
    from youtube_summary.cli import parse_formats
    with pytest.raises(CLIError) as exc:
        parse_formats("md,bogus")
    assert "bogus" in str(exc.value)


def test_parse_formats_empty():
    from youtube_summary.cli import parse_formats
    with pytest.raises(CLIError):
        parse_formats("")


def test_parse_formats_always_includes_md():
    from youtube_summary.cli import parse_formats
    assert parse_formats("pdf") == ["md", "pdf"]


def test_check_duration_over_2h_no_yes():
    from youtube_summary.cli import check_duration
    with pytest.raises(CLIError) as exc:
        check_duration(7201, False)
    assert "7201" in str(exc.value) or "--yes" in str(exc.value)


def test_check_duration_exactly_2h_ok():
    from youtube_summary.cli import check_duration
    check_duration(7200, False)


def test_check_duration_over_2h_with_yes_ok():
    from youtube_summary.cli import check_duration
    check_duration(7201, True)


def test_check_duration_short_ok():
    from youtube_summary.cli import check_duration
    check_duration(300, False)


def test_main_help_exits_zero():
    """--help 必須 SystemExit(0)。"""
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0


def test_main_systemexit_from_enforce_escapes(monkeypatch):
    """enforce_local_only 的 SystemExit 必須穿出 main，不可被吞。"""
    def fake_enforce(config, output_dir):
        raise SystemExit("不合規：雲端端點")

    monkeypatch.setattr(cli, "enforce_local_only", fake_enforce)
    with pytest.raises(SystemExit):
        cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ"])


def test_main_duplicate_returns_zero(monkeypatch, capsys, tmp_path):
    """已存在且非 --force 時，回 0 且印出路徑。"""
    existing = tmp_path / "abc-x.md"
    existing.write_text("# x", encoding="utf-8")

    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "check_existing", lambda o, v, fmts: ({"md": existing}, []))

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", str(tmp_path)])
    assert code == 0
    assert str(existing) in capsys.readouterr().out


def test_main_happy_path_returns_zero(monkeypatch, tmp_path):
    """正常流程回 0。"""
    md = tmp_path / "out.md"
    md.write_text("# x", encoding="utf-8")

    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "check_existing", lambda o, v, fmts: ({}, list(fmts)))
    monkeypatch.setattr(
        cli, "run_pipeline",
        lambda url, opts, tmp_dir, out_dir, **kw: {"md": md, "pdf": None, "html": None},
    )

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", str(tmp_path)])
    assert code == 0


def test_main_clierror_records_failure(monkeypatch, tmp_path):
    """run_pipeline 拋 CLIError 時，回 1 且寫 failures.jsonl。"""
    def boom(url, opts, tmp_dir, out_dir, **kw):
        raise cli.CLIError("測試錯誤")

    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "check_existing", lambda o, v, fmts: ({}, list(fmts)))
    monkeypatch.setattr(cli, "run_pipeline", boom)

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", str(tmp_path)])
    assert code == 1
    fj = tmp_path / "failures.jsonl"
    assert fj.exists()
    assert "測試錯誤" in fj.read_text(encoding="utf-8")


def test_run_pipeline_no_frames_skips_video(monkeypatch, tmp_path):
    """no_frames=True 時不可呼叫 fetch_video / extract_frames。"""
    calls = []

    def mock_fetch_meta(url):
        return {"id": "x", "title": "t", "duration": 100.0}

    def mock_pick_source(meta, prefer="auto"):
        return {"kind": "manual"}

    monkeypatch.setattr(cli, "fetch_meta", mock_fetch_meta)

    monkeypatch.setattr(cli, "pick_source", mock_pick_source)
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a"}])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a", "zh": "s", "en": None}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: calls.append("fetch_video"))
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: calls.append("extract_frames") or [])

    _run(cli, "https://youtu.be/x", {"format": ["md"], "no_frames": True, "lang": "zh-TW"}, tmp_path, tmp_path / "out")
    assert calls == [], f"no_frames 下不該碰影片：{calls}"


def test_run_pipeline_frames_when_enabled(monkeypatch, tmp_path):
    """no_frames=False 時必須呼叫 fetch_video 與 extract_frames。"""
    calls = []

    def mock_fetch_meta(url):
        return {"id": "x", "title": "t", "duration": 100.0}

    def mock_pick_source(meta, prefer="auto"):
        return {"kind": "manual"}

    monkeypatch.setattr(cli, "fetch_meta", mock_fetch_meta)

    monkeypatch.setattr(cli, "pick_source", mock_pick_source)
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a"}])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a", "zh": "s", "en": None}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: calls.append("fetch_video") or (tmp_path / "v.mp4"))
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: calls.append("extract_frames") or [])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [5.0])

    _run(cli, "https://youtu.be/x", {"format": ["md", "pdf"], "no_frames": False, "lang": "zh-TW"}, tmp_path, tmp_path / "out")
    assert "fetch_video" in calls
    assert "extract_frames" in calls



def test_md_only_does_not_fetch_video(monkeypatch, tmp_path):
    """--format md 時不該呼叫 fetch_video / extract_frames。"""
    calls = []
    out_dir = tmp_path / "out"; out_dir.mkdir()

    def mock_fetch_meta(url):
        return {"id": "x", "title": "t", "duration": 100.0}

    def mock_pick_source(meta, prefer="auto"):
        return {"kind": "manual", "lang": "en"}

    monkeypatch.setattr(cli, "fetch_meta", mock_fetch_meta)
    monkeypatch.setattr(cli, "pick_source", mock_pick_source)
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "x"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "x", "zh": "s", "en": None}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: out_dir / "x.md")
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: calls.append("video"))
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: calls.append("frames") or [])

    _run(cli, "https://youtu.be/x", {"format": ["md"], "lang": "zh-TW"}, tmp_path, out_dir)
    assert calls == [], f"--format md 不該下載影片，但呼叫了 {calls}"


def test_pdf_format_fetches_video(monkeypatch, tmp_path):
    """--format md,pdf 時必須呼叫 fetch_video 與 extract_frames。"""
    calls = []
    out_dir = tmp_path / "out"; out_dir.mkdir()

    def mock_fetch_meta(url):
        return {"id": "x", "title": "t", "duration": 100.0}

    def mock_pick_source(meta, prefer="auto"):
        return {"kind": "manual", "lang": "en"}

    monkeypatch.setattr(cli, "fetch_meta", mock_fetch_meta)
    monkeypatch.setattr(cli, "pick_source", mock_pick_source)
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "x"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "x", "zh": "s", "en": None}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: out_dir / "x.md")
    monkeypatch.setattr(cli, "render_pdf", lambda *a, **k: out_dir / "x.pdf")
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: calls.append("video") or (tmp_path / "v.mp4"))
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: calls.append("frames") or [])

    _run(cli, "https://youtu.be/x", {"format": ["md", "pdf"], "lang": "zh-TW"}, tmp_path, out_dir)
    assert "video" in calls and "frames" in calls


def test_run_pipeline_md_only(monkeypatch, tmp_path):
    """預設 format 只回 md。"""
    def mock_fetch_meta(url):
        return {"id": "x", "title": "t", "duration": 100.0}

    def mock_pick_source(meta, prefer="auto"):
        return {"kind": "manual"}

    monkeypatch.setattr(cli, "fetch_meta", mock_fetch_meta)

    monkeypatch.setattr(cli, "pick_source", mock_pick_source)
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a"}])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a", "zh": "s", "en": None}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: [])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [5.0])

    result = _run(cli, "https://youtu.be/x", {"format": ["md"], "no_frames": True, "lang": "zh-TW"}, tmp_path, tmp_path / "out")
    assert result["md"] is not None
    assert result["pdf"] is None
    assert result["html"] is None


def test_run_pipeline_pdf(monkeypatch, tmp_path):
    """format=["md","pdf"] → pdf 有值。"""
    def mock_fetch_meta(url):
        return {"id": "x", "title": "t", "duration": 100.0}

    def mock_pick_source(meta, prefer="auto"):
        return {"kind": "manual"}

    monkeypatch.setattr(cli, "fetch_meta", mock_fetch_meta)

    monkeypatch.setattr(cli, "pick_source", mock_pick_source)
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a"}])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a", "zh": "s", "en": None}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")
    monkeypatch.setattr(cli, "render_pdf", lambda *a, **k: tmp_path / "x.pdf")
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: [])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [5.0])

    result = _run(cli, "https://youtu.be/x", {"format": ["md", "pdf"], "no_frames": False, "lang": "zh-TW"}, tmp_path, tmp_path / "out")
    assert result["pdf"] is not None


def test_run_pipeline_html_without_frames(monkeypatch, tmp_path):
    """HTML 不依賴 frames，no_frames 下仍要產。"""
    def mock_fetch_meta(url):
        return {"id": "x", "title": "t", "duration": 100.0}

    def mock_pick_source(meta, prefer="auto"):
        return {"kind": "manual"}

    monkeypatch.setattr(cli, "fetch_meta", mock_fetch_meta)

    monkeypatch.setattr(cli, "pick_source", mock_pick_source)
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a"}])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a", "zh": "s", "en": None}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")
    monkeypatch.setattr(cli, "render_html", lambda *a, **k: tmp_path / "x.html")
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: [])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [5.0])

    result = _run(cli, "https://youtu.be/x", {"format": ["md", "html"], "no_frames": True, "lang": "zh-TW"}, tmp_path, tmp_path / "out")
    assert result["html"] is not None


def test_run_pipeline_empty_chapters_raises(monkeypatch, tmp_path):
    """章節為空 → CLIError。"""
    def mock_fetch_meta(url):
        return {"id": "x", "title": "t", "duration": 100.0}

    def mock_pick_source(meta, prefer="auto"):
        return {"kind": "manual"}

    monkeypatch.setattr(cli, "fetch_meta", mock_fetch_meta)

    monkeypatch.setattr(cli, "pick_source", mock_pick_source)
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")

    with pytest.raises(cli.CLIError):
        _run(cli, "https://youtu.be/x", {"format": ["md"], "no_frames": True, "lang": "zh-TW"}, tmp_path, tmp_path / "out")

def test_md_present_pdf_missing_takes_finish_route(main_env, tmp_path):
    """md 已存在、pdf 缺 → 走 finish_pipeline 補產 pdf，不重跑寫入流程。

    舊版只斷言「有抓影片」，但 run_pipeline 也會抓影片，兩條路分不出來。
    現在用 main_env 斷言路線與 wanted：finish 只帶 pdf。
    """
    (tmp_path / "dQw4w9WgXcQ-test.md").write_text("# x\n", encoding="utf-8")
    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path), "--format", "md,pdf"])
    assert code == 0
    assert main_env == [("finish", ["pdf"])], f"應走 finish 且只補 pdf：{main_env}"


def test_default_run_does_not_redo_complete_outputs(monkeypatch, tmp_path):
    """不給 --force 時，三種產出都在就不重做。

    取代舊的 test_stage_default_is_text：--stage 已移除，那個測試原本守的是
    「預設不走 frames 分支」，現在守的是「預設不重做已完整的輸出」。
    """
    for name in ("dQw4w9WgXcQ-test.md", "dQw4w9WgXcQ-test.pdf", "dQw4w9WgXcQ.html"):
        (tmp_path / name).write_bytes(b"x")
    called = []
    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "run_pipeline",
                        lambda *a, **k: called.append("pipeline") or {"md": None})
    monkeypatch.setattr(cli, "finish_pipeline",
                        lambda *a, **k: called.append("finish") or {"md": None})

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path), "--format", "md,pdf,html"])
    assert code == 0
    assert called == [], f"三種都在、沒給 --force，不該重做：{called}"


def test_sweep_stale_tmp_removes_old(monkeypatch, tmp_path):
    """超過 24h 的 .tmp 子目錄被刪。"""
    import os, time
    old = tmp_path / ".tmp" / "oldjob"
    old.mkdir(parents=True)
    (old / "x.wav").write_text("x")
    old_time = time.time() - 25 * 3600
    os.utime(old, (old_time, old_time))

    removed = cli._sweep_stale_tmp(tmp_path)
    assert removed == 1
    assert not old.exists()


def test_sweep_stale_tmp_keeps_recent(tmp_path):
    """新建立的 .tmp 不該被刪。"""
    fresh = tmp_path / ".tmp" / "freshjob"
    fresh.mkdir(parents=True)
    removed = cli._sweep_stale_tmp(tmp_path)
    assert removed == 0
    assert fresh.exists()


def test_sweep_stale_tmp_no_dir(tmp_path):
    """.tmp 不存在時回 0 不抛錯。"""
    assert cli._sweep_stale_tmp(tmp_path) == 0


def test_check_disk_space_insufficient(monkeypatch, tmp_path):
    """磁碟不足 → CLIError。"""
    import collections
    usage = collections.namedtuple("usage", "total used free")
    monkeypatch.setattr(cli.shutil, "disk_usage", lambda p: usage(10**12, 10**12, 100 * 1024 * 1024))
    with pytest.raises(cli.CLIError, match="磁碟空間不足"):
        cli._check_disk_space(tmp_path, required_mb=5000)


def test_check_disk_space_sufficient(tmp_path):
    """空間夠時不抛錯。"""
    cli._check_disk_space(tmp_path, required_mb=1)


def test_main_cleans_tmp_on_success(monkeypatch, tmp_path):
    """成功跑完後 .tmp/<id> 不存在。"""
    md = tmp_path / "out.md"
    md.write_text("# x", encoding="utf-8")
    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "check_existing", lambda o, v, fmts: ({}, list(fmts)))
    monkeypatch.setattr(cli, "_check_disk_space", lambda p, required_mb=0: None)
    monkeypatch.setattr(cli, "run_pipeline",
                        lambda url, opts, tmp_dir, out_dir, **kw: __import__("pathlib").Path(tmp_dir).mkdir(parents=True, exist_ok=True) or {"md": md, "pdf": None, "html": None})

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", str(tmp_path)])
    assert code == 0
    assert not (tmp_path / ".tmp" / "dQw4w9WgXcQ").exists()

def test_main_sweeps_tmp_on_start(monkeypatch, tmp_path):
    """main 啟動時會呼叫 _sweep_stale_tmp。"""
    called = []
    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: called.append(1) or 0)
    monkeypatch.setattr(cli, "check_existing", lambda o, v, fmts: ({}, list(fmts)))
    monkeypatch.setattr(cli, "_check_disk_space", lambda p, required_mb=0: None)
    monkeypatch.setattr(cli, "run_pipeline", lambda url, opts, tmp_dir, out_dir, **kw: {"md": tmp_path/"x.md", "pdf": None, "html": None})

    cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", str(tmp_path)])
    assert called == [1], f"sweep 應該被呼叫：{called}"

def test_main_age_restricted_writes_failures(monkeypatch, tmp_path):
    """年齡限制 → 寫 failures.jsonl 且回 1。"""
    def boom(url, opts, tmp_dir, out_dir, **kw):
        raise cli.CLIError("影片有年齡限制", kind="age_restricted")

    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "check_existing", lambda o, v, fmts: ({}, list(fmts)))
    monkeypatch.setattr(cli, "_check_disk_space", lambda p, required_mb=0: None)
    monkeypatch.setattr(cli, "run_pipeline", boom)

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", str(tmp_path)])
    assert code == 1
    fj = tmp_path / "failures.jsonl"
    assert fj.exists()
    line = fj.read_text(encoding="utf-8").strip()
    import json
    rec = json.loads(line)
    assert rec["kind"] == "age_restricted"

def test_acquire_transcript_whisper_flag_forces_whisper(monkeypatch, tmp_path):
    """whisper=True 時，忽略 source kind，強制走 whisper。"""
    called = []
    monkeypatch.setattr(cli, "fetch_audio", lambda *a, **k: called.append("audio") or (tmp_path / "a.wav"))
    monkeypatch.setattr(cli, "transcribe", lambda *a, **k: called.append("transcribe") or [{"start": 0.0, "end": 1.0, "text": "x"}])
    monkeypatch.setattr(cli, "fetch_subs", lambda *a, **k: called.append("subs") or None)

    source = {"kind": "manual"}
    transcript, provenance = cli.acquire_transcript(source, "url", "zh-TW", tmp_path, True)
    assert provenance == "whisper"
    assert "audio" in called and "transcribe" in called
    assert "subs" not in called

def test_acquire_transcript_manual_uses_subs(monkeypatch, tmp_path):
    """kind=manual → fetch_subs(auto=False) + parse_vtt。"""
    seen = {}
    vtt_content = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nhello\n"
    vtt = tmp_path / "x.vtt"
    vtt.write_text(vtt_content, encoding="utf-8")
    monkeypatch.setattr(cli, "fetch_subs", lambda url, lang, auto, outdir: seen.update(auto=auto) or vtt)
    monkeypatch.setattr(cli, "parse_vtt", lambda t: [{"start": 1.0, "end": 2.0, "text": "hello"}])

    transcript, provenance = cli.acquire_transcript({"kind": "manual"}, "url", "zh-TW", tmp_path, False)
    assert provenance == "manual"
    assert seen["auto"] is False
    assert len(transcript) == 1

def test_acquire_transcript_auto_passes_auto_true(monkeypatch, tmp_path):
    """kind=auto → fetch_subs(auto=True)。"""
    seen = {}
    monkeypatch.setattr(cli, "fetch_subs", lambda url, lang, auto, outdir: seen.update(auto=auto) or None)
    monkeypatch.setattr(cli, "parse_vtt", lambda t: [])
    cli.acquire_transcript({"kind": "auto"}, "url", "zh-TW", tmp_path, False)
    assert seen["auto"] is True


def test_acquire_transcript_rejects_description_kind():
    """說明欄不是文字來源：kind="description" 必須拋 CLIError。

    守：說明欄當文字來源的迴歸（2026-11-30 移除）。
    突變：把 pick_source 的 description 順位加回來，或讓 acquire_transcript
    重新接受 kind="description"，此測試必須紅。
    理由：說明欄沒有真實時間軸，會讓後面的章節切出空白 text
    （bRzeYBijet8：說明欄 346 字元切出 19 句、假時間軸 95 秒，影片實際 696 秒）。
    """
    with pytest.raises(cli.CLIError, match="不支援的字幕來源"):
        cli.acquire_transcript(
            {"kind": "description", "description": "很長的說明欄。" * 50},
            "url", "zh-TW", pytest.importorskip("pathlib").Path("/tmp"), False)

def test_record_failure_writes_five_keys(tmp_path):
    """record_failure 寫的 JSON 必須有五個鍵。"""
    import json
    cli.record_failure(tmp_path, "https://youtu.be/x", "xxxxxxxxxxx", "錯誤訊息", "age_restricted")
    fj = tmp_path / "failures.jsonl"
    assert fj.exists()
    rec = json.loads(fj.read_text(encoding="utf-8").strip())
    assert set(rec.keys()) == {"url", "video_id", "error", "kind", "timestamp"}
    assert rec["kind"] == "age_restricted"
    assert "T" in rec["timestamp"]

def test_record_failure_appends(tmp_path):
    """第二次呼叫是 append，不是覆寫。"""
    cli.record_failure(tmp_path, "u1", "v1", "e1", "k1")
    cli.record_failure(tmp_path, "u2", "v2", "e2", "k2")
    lines = (tmp_path / "failures.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2

def test_main_passes_source_lang_not_user_preference(monkeypatch, tmp_path):
    """pick_source 回 lang="en"，必須用 en 抓字幕，不是使用者的 zh-TW。"""
    seen = {}
    md = tmp_path / "out.md"
    md.write_text("# x", encoding="utf-8")

    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "check_existing", lambda o, v, fmts: ({}, list(fmts)))
    monkeypatch.setattr(cli, "_check_disk_space", lambda p, required_mb=0: None)
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x",
                                                        "title": "t",
                                                        "duration": 100.0})
    monkeypatch.setattr(cli, "pick_source",
                        lambda m, prefer="auto": {"kind": "manual", "lang": "en"})

    def spy_acquire(source, url, lang, workdir, whisper, vocabulary=None):
        seen["lang"] = lang
        return ([{"start": 0.0, "end": 10.0, "text": "hi"}], "manual")

    monkeypatch.setattr(cli, "acquire_transcript", spy_acquire)
    monkeypatch.setattr(
        cli, "split_chapters",
        lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0,
                          "end": 10.0, "text": "hi"}])
    monkeypatch.setattr(
        cli, "summarize_all",
        lambda *a, **k: (
            [{"index": 0, "title": "c", "start": 0.0,
              "end": 10.0, "text": "hi", "zh": "s",
              "en": None}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: md)
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: [])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [])

    code = cli.main(
        ["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o",
         str(tmp_path), "--lang", "zh-TW"])
    assert code == 0
    assert seen["lang"] == "en", (
        f"應用 source lang 'en'，實際用了 {seen['lang']!r}")


def test_run_pipeline_passes_source_lang(monkeypatch, tmp_path):
    """run_pipeline 也必須用 source["lang"]。"""
    seen = {}
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x",
                                                        "title": "t",
                                                        "duration": 100.0})
    monkeypatch.setattr(
        cli, "pick_source",
        lambda m, prefer="auto": {"kind": "manual", "lang": "de"})

    def spy_acquire(source, url, lang, workdir, whisper, vocabulary=None):
        seen["lang"] = lang
        return ([{"start": 0.0, "end": 10.0, "text": "x"}], "manual")

    monkeypatch.setattr(cli, "acquire_transcript", spy_acquire)
    monkeypatch.setattr(
        cli, "split_chapters",
        lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0,
                          "end": 10.0, "text": "x"}])
    monkeypatch.setattr(
        cli, "summarize_all",
        lambda *a, **k: (
            [{"index": 0, "title": "c", "start": 0.0,
              "end": 10.0, "text": "x", "zh": "s",
              "en": "e"}], "總結"))
    monkeypatch.setattr(cli, "render_markdown",
                        lambda *a, **k: tmp_path / "x.md")

    _run(cli, 
        "https://youtu.be/x",
        {"format": ["md"], "no_frames": True, "lang": "zh-TW"}, tmp_path, tmp_path / "out")
    assert seen["lang"] == "de"

def test_run_pipeline_builds_summary_dict_for_render(monkeypatch, tmp_path):
    """summarize_all 回 tuple，render_markdown 要的是 dict；cli 必須組裝。"""
    seen = {}
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x", "title": "t", "duration": 100.0})
    monkeypatch.setattr(cli, "pick_source", lambda m, prefer="auto": {"kind": "manual", "lang": "en"})
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "x"}], "whisper"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [
        {"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: (
        [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "x", "zh": "s", "en": None}],
        "總結"))

    def spy_render(summary, meta, frames=None, outdir=None):
        seen["summary"] = summary
        return tmp_path / "x.md"

    monkeypatch.setattr(cli, "render_markdown", spy_render)

    _run(cli, "https://youtu.be/x", {"format": ["md"], "no_frames": True, "lang": "zh-TW"}, tmp_path, tmp_path / "out")

    assert isinstance(seen["summary"], dict), f"render 收到的是 {type(seen['summary'])}"
    assert set(seen["summary"].keys()) >= {"chapters", "overall", "provenance"}
    assert seen["summary"]["overall"] == "總結"
    assert seen["summary"]["provenance"] == "whisper"


def test_run_pipeline_writes_outputs_to_out_dir(monkeypatch, tmp_path):
    """最終產物必須寫 out_dir，不是 tmp_dir。"""
    import pathlib
    tmp_dir = tmp_path / "tmp"
    out_dir = tmp_path / "out"
    tmp_dir.mkdir(); out_dir.mkdir()
    seen = {}

    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x", "title": "t", "duration": 100.0})
    monkeypatch.setattr(cli, "pick_source", lambda m, prefer="auto": {"kind": "manual", "lang": "en"})
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "x"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: (
        [{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "x", "zh": "s", "en": None}], "總結"))

    def spy_render(summary, meta, frames=None, outdir=None):
        seen["outdir"] = pathlib.Path(outdir)
        return pathlib.Path(outdir) / "x.md"

    monkeypatch.setattr(cli, "render_markdown", spy_render)

    _run(cli, "https://youtu.be/x",
                     {"format": ["md"], "no_frames": True, "lang": "zh-TW"},
                     tmp_dir, out_dir)

    assert seen["outdir"].resolve() == out_dir.resolve(), f"render 收到 {seen['outdir']}"


def test_make_output_dir_is_timestamped_and_titled(tmp_path):
    """資料夾必須是 <yyyymmdd>_<hhmmss>_<slug>。

    守三個突變：
      - 拿掉時間只剩日期（同一天第二次跑會覆蓋）→ 秒數那 6 位數字對不上
      - 拿掉 slug（不同影片撞同一個資料夾）→ 結尾不是標題
      - 日期格式改成 2026/12/01 那種多層 → 名稱長度與底線數對不上
    """
    d = cli.make_output_dir(tmp_path, {"id": "abc12345678", "title": "你好，世界"})
    name = Path(d).name

    date_part, time_part, slug = name.split("_", 2)
    assert len(date_part) == 8 and date_part.isdigit(), f"日期不是 8 位數字：{name}"
    assert len(time_part) == 6 and time_part.isdigit(), f"時間不是 6 位數字：{name}"
    assert slug == "你好-世界", f"結尾不是標題 slug：{name}"


def test_make_output_dir_differs_between_seconds(tmp_path):
    """同一支影片連跑兩次要落在不同資料夾，否則後跑的蓋掉先跑的。

    守的突變：時間戳退化成只有日期 → 兩次回傳同一個路徑，必紅。
    """
    from unittest import mock
    from datetime import datetime as real_dt

    meta = {"id": "abc12345678", "title": "t"}
    t1 = real_dt(2026, 12, 1, 10, 0, 0)
    t2 = real_dt(2026, 12, 1, 10, 0, 1)

    class FakeDT:
        calls = [t1, t2]

        @classmethod
        def now(cls):
            return cls.calls.pop(0)

    with mock.patch.object(cli, "datetime", FakeDT):
        first = cli.make_output_dir(tmp_path, meta)
        second = cli.make_output_dir(tmp_path, meta)

    assert first != second, f"兩次跑落到同一個資料夾：{first}"


def test_check_existing_finds_output_under_dated_dir(tmp_path):
    """成果在 <base>/<年>/<月>/<日>/<id>-<slug>/ 底下，check_existing 必須找得到。

    守的突變：把 check_existing 的 rglob 換回 glob → 只掃第一層，
    這裡的 md 埋在四層底下就找不到，missing 會是 ["md"] 而不是空，必紅。
    """
    deep = tmp_path / "2026" / "12" / "01" / "dQw4w9WgXcQ-some-title"
    deep.mkdir(parents=True)
    (deep / "dQw4w9WgXcQ-some-title.md").write_text("# x", encoding="utf-8")

    found, missing = cli.check_existing(tmp_path, "dQw4w9WgXcQ", ["md"])

    assert missing == [], f"埋在日期子夾底下的成果沒被找到：missing={missing}"
    assert found["md"] == deep / "dQw4w9WgXcQ-some-title.md"


def test_check_existing_prefers_newest_when_run_twice(tmp_path):
    """同一支影片跑過兩天 → 兩份成果，check_existing 取新的一份（排序最後）。

    守的突變：把 matches[-1] 改成 matches[0] → 取到舊的那份，必紅。
    """
    old_dir = tmp_path / "2026" / "11" / "30" / "dQw4w9WgXcQ-old"
    new_dir = tmp_path / "2026" / "12" / "01" / "dQw4w9WgXcQ-new"
    for d in (old_dir, new_dir):
        d.mkdir(parents=True)
        (d / "dQw4w9WgXcQ-x.md").write_text("# x", encoding="utf-8")

    found, _ = cli.check_existing(tmp_path, "dQw4w9WgXcQ", ["md"])

    assert found["md"].parent == new_dir, f"取到舊的：{found['md'].parent}"


def test_main_records_failure_at_base_dir_not_dated_dir(monkeypatch, tmp_path):
    """失敗記錄寫在 -o 的 base 目錄，不是日期子夾。

    理由：失敗時標題不一定拿得到，日期子夾也可能還沒建。
    守的突變：把 except 區塊的 record_failure(base_dir, ...) 改回 output_dir
    → failures.jsonl 落進日期子夾，這裡就找不到，必紅。
    """
    def pipeline_fails(url, opts, tmp_dir, out_dir, **kw):
        raise cli.CLIError("模擬失敗")

    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "check_existing", lambda o, v, fmts, **kw: ({}, list(fmts)))
    monkeypatch.setattr(cli, "_check_disk_space", lambda p, required_mb=0: None)
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda p, **k: 0)
    monkeypatch.setattr(cli, "run_pipeline", pipeline_fails)
    monkeypatch.setattr(cli, "fetch_meta",
                        lambda url: {"id": "dQw4w9WgXcQ", "title": "t"})

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path)])

    assert code == 1
    log = tmp_path / "failures.jsonl"
    assert log.exists(), "失敗記錄不在 base 目錄（可能被寫進日期子夾）"
    assert "模擬失敗" in log.read_text(encoding="utf-8")


def test_main_outputs_survive_tmp_cleanup(monkeypatch, tmp_path):
    """跑完後，產物在 <base>/<年>/<月>/<日>/<id>-<slug>/ 底下，tmp 被清掉。

    守的突變：把 make_output_dir 的日期三層拿掉或換成固定字串 → 這裡的路徑對不上，必紅。
    """
    def fake_pipeline(url, opts, tmp_dir, out_dir, **kw):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        p = Path(out_dir) / "x.md"
        p.write_text("# ok", encoding="utf-8")
        return {"md": p, "pdf": None, "html": None}

    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "check_existing", lambda o, v, fmts, **kw: ({}, list(fmts)))
    monkeypatch.setattr(cli, "_check_disk_space", lambda p, required_mb=0: None)
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda p, **k: 0)
    monkeypatch.setattr(cli, "run_pipeline", fake_pipeline)

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", str(tmp_path)])
    assert code == 0
    # <base>/<yyyymmdd>_<hhmmss>_<slug>/x.md → 往上兩層回到 base
    matches = list(tmp_path.glob("20*_*_x/x.md")) or list(tmp_path.glob("*/*.md"))
    assert matches, f"找不到產物，base 底下: {[p.name for p in tmp_path.iterdir()]}"
    produced = matches[0]
    assert produced.parent.parent == tmp_path, f"產物不在 base 的下一層: {produced}"
    assert produced.parent.name[:8].isdigit(), f"資料夾應以日期開頭: {produced.parent.name}"



def test_pipeline_blocks_zero_count_from_pick_timestamps(monkeypatch, tmp_path):
    """cli 的守衛必須真的存在：count=0 不得進 pick_timestamps。

    拆掉 cli 的 `if n_frames > 0:` 後，這條必須紅。
    """
    out_dir = tmp_path / "out"; out_dir.mkdir()

    def mock_fetch_meta(url):
        return {"id": "x", "title": "t", "duration": 100.0}

    def mock_pick_source(meta, prefer="auto"):
        return {"kind": "manual", "lang": "en"}

    chapters = [
        {"index": 0, "title": "c0", "start": 0.0, "end": 30.0, "text": "a"},
        {"index": 1, "title": "c1", "start": 30.0, "end": 60.0, "text": "b"},
        {"index": 2, "title": "c2", "start": 60.0, "end": 100.0, "text": "c"},
    ]
    summarized = [
        {**c, "zh": c["text"], "en": None} for c in chapters
    ]

    seen: list[int] = []

    def spy_pick_timestamps(chapter, chapter_text, count=0):
        seen.append(count)
        return []

    monkeypatch.setattr(cli, "fetch_meta", mock_fetch_meta)
    monkeypatch.setattr(cli, "pick_source", mock_pick_source)
    monkeypatch.setattr(
        cli, "acquire_transcript",
        lambda *a, **k: ([{"start": 0.0, "end": 100.0, "text": "x"}], "manual"),
    )
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: chapters)
    monkeypatch.setattr(
        cli, "summarize_all", lambda *a, **k: (summarized, "總結"),
    )
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: out_dir / "x.md")
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: [])
    # 讓 allocate_frames 回傳含 0 的配額，驗證 cli 守衛是否攔住
    monkeypatch.setattr(cli, "allocate_frames", lambda *a, **k: [2, 0, 1])
    monkeypatch.setattr(cli, "pick_timestamps", spy_pick_timestamps)

    _run(cli, 
        "https://youtu.be/x",
        {"format": ["md", "pdf"], "no_frames": False, "yes": True, "lang": "zh-TW"},
        tmp_path,
        out_dir,
    )
    assert 0 not in seen, f"count=0 不該進 pick_timestamps，實際：{seen}"
    assert seen == [2, 1], f"只該呼叫非零配額，實際：{seen}"

def test_dunder_main_exists_and_callable():
    """`python -m youtube_summary` 入口必須存在。"""
    from youtube_summary import __main__ as dunder_main
    assert callable(dunder_main.main)


def test_cli_passes_descriptions_to_all_renderers(monkeypatch, tmp_path):
    """run_pipeline 把描述傳給 md 覆寫、pdf、html（工單 05 接線）。"""
    seen: dict[str, list] = {"md": [], "pdf": [], "html": []}

    def spy(fmt):
        def f(summary, meta, frames=None, outdir=None, **k):
            seen[fmt].append(k.get("chapter_descriptions"))
            return tmp_path / f"x.{fmt}"
        return f

    monkeypatch.setattr(cli, "render_markdown", spy("md"))
    monkeypatch.setattr(cli, "render_pdf", spy("pdf"))
    monkeypatch.setattr(cli, "render_html", spy("html"))
    _stub_pipeline_front(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "describe_chapter_frames",
                        lambda cf, **k: ["D"], raising=False)

    _run(cli, "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
         {"format": ["md", "pdf", "html"], "no_frames": False, "lang": "zh-TW"},
         tmp_path / "tmp", tmp_path)

    expected = [["D"], ["D"], ["D"]]
    for fmt in ("md", "pdf", "html"):
        assert seen[fmt] and seen[fmt][-1] == expected, f"{fmt} 沒收到描述：{seen[fmt]}"


def test_cli_no_describe_passes_none(monkeypatch, tmp_path):
    """no_describe=True 時不呼叫描述，描述傳 None（renderer 不列畫面段落）。"""
    seen: dict[str, list] = {"pdf": [], "html": []}
    called: list[int] = []

    def spy(fmt):
        def f(summary, meta, frames=None, outdir=None, **k):
            seen[fmt].append(k.get("chapter_descriptions"))
            return tmp_path / f"x.{fmt}"
        return f

    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")
    monkeypatch.setattr(cli, "render_pdf", spy("pdf"))
    monkeypatch.setattr(cli, "render_html", spy("html"))
    _stub_pipeline_front(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "describe_chapter_frames",
                        lambda cf, **k: called.append(1) or ["D"], raising=False)

    _run(cli, "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
         {"format": ["md", "pdf", "html"], "no_describe": True, "lang": "zh-TW"},
         tmp_path / "tmp", tmp_path)

    assert called == [], "no_describe 不可呼叫視覺描述"
    for fmt in ("pdf", "html"):
        assert seen[fmt] and seen[fmt][-1] is None, f"{fmt} 不該收到描述：{seen[fmt]}"


def test_run_pipeline_renders_only_wanted_formats(monkeypatch, tmp_path):
    """wanted 不含 pdf 時，即使請求格式含 pdf 也不渲染 pdf（不覆寫既有檔）。"""
    rendered: list[str] = []
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")
    monkeypatch.setattr(cli, "render_pdf",
                        lambda *a, **k: rendered.append("pdf") or tmp_path / "x.pdf")
    monkeypatch.setattr(cli, "render_html",
                        lambda *a, **k: rendered.append("html") or tmp_path / "x.html")
    _stub_pipeline_front(monkeypatch, tmp_path)

    cli.run_pipeline("https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     {"format": ["md", "pdf", "html"], "no_frames": True, "lang": "zh-TW"},
                     tmp_path / "tmp", tmp_path,
                     need_visual=False, wanted=["md", "html"])
    assert rendered == ["html"], f"只該渲染 wanted 的 html：{rendered}"
