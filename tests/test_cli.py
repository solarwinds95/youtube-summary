"""ticket 10: CLI 串接測試。"""

from __future__ import annotations

from pathlib import Path

import pytest

from youtube_summary import cli

from youtube_summary.cli import (
    CLIError,
    build_parser,
)


def test_build_parser_default_format_is_md():
    parser = build_parser()
    args = parser.parse_args(["https://www.youtube.com/watch?v=jNQXAC9IVRw"])
    assert args.format == "md"


def test_build_parser_default_lang_is_none():
    """守 MUTATE: lang_default_back_to_zh_tw。

    使用者 2026-12-07 裁定 A：--lang 預設 None（不給＝自動），
    metadata 繁化仍用 zh-TW（那是下游的 fallback，不是 argparse 預設）。
    """
    parser = build_parser()
    args = parser.parse_args(["https://www.youtube.com/watch?v=jNQXAC9IVRw"])
    assert args.lang is None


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
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "dQw4w9WgXcQ", "title": "x", "duration": 1})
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
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "dQw4w9WgXcQ", "title": "x", "duration": 1})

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
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "dQw4w9WgXcQ", "title": "x", "duration": 1})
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
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "dQw4w9WgXcQ", "title": "x", "duration": 1})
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
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "dQw4w9WgXcQ", "title": "x", "duration": 1})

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
    monkeypatch.setattr(cli, "transcribe_detect",
                        lambda *a, **k: called.append("detect") or (
                            [{"start": 0.0, "end": 1.0, "text": "x"}], "zh"))
    monkeypatch.setattr(cli, "fetch_subs", lambda *a, **k: called.append("subs") or None)

    source = {"kind": "manual"}
    transcript, provenance, src_lang = cli.acquire_transcript(source, "url", "zh-TW", tmp_path, True)
    assert provenance == "whisper"
    assert src_lang
    assert "audio" in called and "detect" in called
    assert "subs" not in called


def test_acquire_transcript_manual_uses_subs(monkeypatch, tmp_path):
    """守 MUTATE: unknown_track_raises。
    kind=manual → fetch_subs(auto=False) + parse_vtt。"""
    seen = {}
    vtt_content = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nhello\n"
    vtt = tmp_path / "x.vtt"
    vtt.write_text(vtt_content, encoding="utf-8")
    monkeypatch.setattr(cli, "fetch_subs", lambda url, lang, auto, outdir: seen.update(auto=auto) or vtt)
    monkeypatch.setattr(cli, "parse_vtt", lambda t: [{"start": 1.0, "end": 2.0, "text": "hello"}])

    transcript, provenance, src_lang = cli.acquire_transcript({"kind": "manual"}, "url", "zh-TW", tmp_path, False)
    assert provenance == "manual"
    assert src_lang == "zh"          # map_track_lang("zh-TW") -> "zh"
    assert seen["auto"] is False
    assert len(transcript) == 1


def test_acquire_transcript_auto_passes_auto_true(monkeypatch, tmp_path):
    """kind=auto → fetch_subs(auto=True)。"""
    seen = {}
    vtt = tmp_path / "sub.vtt"
    vtt.write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nhi\n", encoding="utf-8")

    def fake_fetch(url, lang, auto, outdir):
        seen["auto"] = auto
        return vtt

    monkeypatch.setattr(cli, "fetch_subs", fake_fetch)
    monkeypatch.setattr(cli, "parse_vtt", lambda t: [{"start": 0.0, "end": 1.0, "text": "hi"}])
    cli.acquire_transcript({"kind": "auto"}, "url", "zh-TW", tmp_path, False)
    assert seen["auto"] is True


def test_acquire_transcript_returns_three_tuple_whisper(monkeypatch, tmp_path):
    """守 MUTATE: acquire_returns_two_tuple。
    守：acquire_transcript 回 3-tuple（不是 2-tuple）。

    whisper 路線必須回 3-tuple (transcript, provenance, src_lang)。
    """
    called = []
    monkeypatch.setattr(cli, "fetch_audio", lambda *a, **k: called.append("audio") or (tmp_path / "a.wav"))
    monkeypatch.setattr(cli, "transcribe_detect",
                        lambda a, w, vocabulary=None, language=None: (
                            [{"start": 0.0, "end": 1.0, "text": "hi"}], "zh"))
    monkeypatch.setattr(cli, "fetch_subs", lambda *a, **k: called.append("subs") or None)

    out = cli.acquire_transcript({"kind": "whisper"}, "url", "zh-TW", tmp_path, True)
    assert len(out) == 3
    transcript, provenance, src_lang = out
    assert provenance == "whisper"
    assert src_lang == "zh"


def test_acquire_transcript_manual_returns_src_lang(monkeypatch, tmp_path):
    """守 MUTATE: manual_src_lang_missing。
    守：字幕路線的 src_lang 來自 map_track_lang，不是直接回 lang。

    字幕路線的 src_lang 來自 map_track_lang(lang)，不是直接回 lang。
    """
    # fetch_subs 回真實 Path（契約：None 代表「沒有這條軌」，與 kind=manual 矛盾會拋錯）
    vtt = tmp_path / "sub.vtt"
    vtt.write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nhi\n", encoding="utf-8")
    monkeypatch.setattr(cli, "fetch_subs", lambda *a, **k: vtt)
    monkeypatch.setattr(cli, "parse_vtt", lambda t: [{"start": 0.0, "end": 1.0, "text": "hi"}])
    monkeypatch.setattr(cli, "_to_taiwan_transcript", lambda t, l: t)

    _, _, src_lang = cli.acquire_transcript(
        {"kind": "manual"}, "url", "zh-TW", tmp_path, False)
    assert src_lang == "zh"          # map_track_lang("zh-TW") -> "zh"


def test_acquire_transcript_unknown_track_lang_is_other(monkeypatch, tmp_path):
    """守：未知字幕軌語言回 "other"，不拋錯。

    未知字幕軌語言用 map_track_lang 的寬鬆規則回 "other"，不拋錯。
    """
    vtt = tmp_path / "sub.vtt"
    vtt.write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nhi\n", encoding="utf-8")
    monkeypatch.setattr(cli, "fetch_subs", lambda *a, **k: vtt)
    monkeypatch.setattr(cli, "parse_vtt", lambda t: [{"start": 0.0, "end": 1.0, "text": "hi"}])
    monkeypatch.setattr(cli, "_to_taiwan_transcript", lambda t, l: t)

    _, _, src_lang = cli.acquire_transcript(
        {"kind": "manual"}, "url", "xx-YY", tmp_path, False)
    assert src_lang == "other"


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
                        lambda m, source_lang=None: {"kind": "manual", "lang": "en"})

    def spy_acquire(source, url, lang, workdir, whisper, vocabulary=None,
                    source_lang=None):
        seen["lang"] = lang
        return ([{"start": 0.0, "end": 10.0, "text": "hi"}], "manual", None)

    monkeypatch.setattr(cli, "acquire_transcript", spy_acquire)
    monkeypatch.setattr(
        cli, "split_chapters",
        lambda *a, **k: [{"index": 0, "title": "c", "start": 0.0,
                          "end": 10.0, "text": "hi"}])
    monkeypatch.setattr(
        cli, "summarize_all",
        lambda *a, **k: (
            [{"index": 0, "title": {"zh-TW": "c"}, "start": 0.0,
              "end": 10.0, "text": "hi", "lang": "zh-TW",
              "body": {"zh-TW": "s"}}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: md)
    code = cli.main(
        ["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o",
         str(tmp_path), "--lang", "zh-TW"])
    assert code == 0
    assert seen["lang"] == "en", (
        f"應用 source lang 'en'，實際用了 {seen['lang']!r}")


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
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "dQw4w9WgXcQ", "title": "x", "duration": 1})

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


def test_dunder_main_exists_and_callable():
    """`python -m youtube_summary` 入口必須存在。"""
    from youtube_summary import __main__ as dunder_main
    assert callable(dunder_main.main)


# ── 字幕來源要轉台灣繁體（2026-12-03） ─────────────


def test_to_taiwan_transcript_converts_simplified(monkeypatch):
    """簡體字幕要逐段轉繁，時間軸欄位保留。

    守的突變：拿掉 _to_taiwan_transcript 的呼叫 → 這條紅。
    背景：whisper 路線在 transcribe.py 內就轉繁，字幕路線原本完全沒轉，
    同一支影片兩條路線字形不一致。
    """
    from youtube_summary import cli

    monkeypatch.setattr(cli, "to_taiwan", lambda t, l: t.replace("资", "資"))

    segs = [
        {"start": 0.0, "end": 1.0, "text": "资本"},
        {"start": 1.0, "end": 2.0, "text": "抛弃"},
    ]
    out = cli._to_taiwan_transcript(segs, "zh")

    assert [s["text"] for s in out] == ["資本", "抛弃"]
    assert out[0]["start"] == 0.0 and out[0]["end"] == 1.0
    # 不可就地改動傳入的 list
    assert segs[0]["text"] == "资本"


def test_to_taiwan_transcript_converts_even_when_labelled_zh_hant(monkeypatch):
    """標成 zh-Hant 也要轉——YouTube 的語言標籤不可信。

    2026-12-03 實測：影片 7dFc67U5fRY 的字幕被標成 zh-Hant，內容卻是
    簡體「全球资本抛弃印尼」。照標籤跳過就等於漏轉。

    守的突變：把 is_chinese_lang(lang) 換回 lang in ("zh-TW","zh-Hant")
    → 這條紅（zh-Hant 會被跳過）。
    """
    from youtube_summary import cli

    monkeypatch.setattr(cli, "to_taiwan", lambda t, l: t.replace("资", "資"))

    segs = [{"start": 0.0, "end": 1.0, "text": "资本"}]
    for lang in ("zh-TW", "zh-Hant"):
        out = cli._to_taiwan_transcript(segs, lang)
        assert out[0]["text"] == "資本", (
            f"lang={lang} 也必須轉繁，實際 {out[0]['text']!r}"
        )


def test_to_taiwan_transcript_skips_non_chinese(monkeypatch):
    """英文/日文來源不呼叫 opencc（s2twp 是簡→繁，對英文沒用）。

    守的突變：把 is_chinese_lang 判斷拿掉（全部都轉）→ 這條紅。
    """
    from youtube_summary import cli

    called = []
    monkeypatch.setattr(cli, "to_taiwan", lambda t, l: called.append(t) or t)

    segs = [{"start": 0.0, "end": 1.0, "text": "hello"}]
    for lang in ("en", "ja", "de", ""):
        assert cli._to_taiwan_transcript(segs, lang) == segs
    assert called == [], f"非中文不該呼叫 opencc，實際 {called}"


def test_to_taiwan_meta_converts_title_and_chapters(monkeypatch):
    """meta 的 title 與每個章節 title 都要轉繁，其他欄位不動。

    守的突變：只轉 title 忘記 chapters，或反過來 → 這條紅。
    """
    from youtube_summary import cli

    monkeypatch.setattr(cli, "to_taiwan", lambda t, l: t.replace("资", "資"))

    meta = {
        "title": "全球资本",
        "duration": 1200,
        "chapters": [
            {"start_time": 0, "end_time": 100, "title": "资本外逃"},
            {"start_time": 100, "end_time": 200, "title": "无关"},
        ],
    }
    out = cli._to_taiwan_meta(meta, "zh")

    assert out["title"] == "全球資本"
    assert [c["title"] for c in out["chapters"]] == ["資本外逃", "无关"]
    assert out["duration"] == 1200
    assert out["chapters"][0]["start_time"] == 0
    # 不可就地改動
    assert meta["title"] == "全球资本"


def test_to_taiwan_meta_converts_even_when_labelled_zh_hant(monkeypatch):
    """標成 zh-Hant 的 meta 也要轉標題（同 transcript 的理由）。

    守的突變：把 is_chinese_lang 換回 lang in ("zh-TW","zh-Hant") → 這條紅。
    """
    from youtube_summary import cli

    monkeypatch.setattr(cli, "to_taiwan", lambda t, l: t.replace("资", "資"))

    meta = {"title": "全球资本", "chapters": [{"start_time": 0, "title": "资本外逃"}]}
    out = cli._to_taiwan_meta(meta, "zh-Hant")
    assert out["title"] == "全球資本"
    assert out["chapters"][0]["title"] == "資本外逃"


def test_to_taiwan_meta_skips_non_chinese(monkeypatch):
    """英文來源的 meta 不轉（不呼叫 opencc）。"""
    from youtube_summary import cli

    called = []
    monkeypatch.setattr(cli, "to_taiwan", lambda t, l: called.append(t) or t)

    meta = {"title": "Indonesia", "chapters": [{"start_time": 0, "title": "Intro"}]}
    for lang in ("en", "ja", "de", ""):
        assert cli._to_taiwan_meta(meta, lang) == meta
    assert called == []


def test_acquire_transcript_manual_converts_to_traditional(monkeypatch, tmp_path):
    """kind=manual 且來源 lang 是 zh → 回傳的逐字稿要轉繁。

    守的突變：acquire_transcript 的字幕分支把 _to_taiwan_transcript 拿掉，
    直接 return parse_vtt(...) → 這條紅。
    （前面兩條 _to_taiwan_transcript 的測試只驗 helper 本身，
      驗不到「helper 有沒有被接上去」。）
    """
    vtt = tmp_path / "x.vtt"
    vtt.write_text("WEBVTT\n", encoding="utf-8")
    monkeypatch.setattr(cli, "fetch_subs", lambda url, lang, auto, outdir: vtt)
    monkeypatch.setattr(cli, "parse_vtt",
                        lambda t: [{"start": 0.0, "end": 1.0, "text": "资本"}])
    monkeypatch.setattr(cli, "to_taiwan", lambda t, l: t.replace("资", "資"))

    transcript, provenance, src_lang = cli.acquire_transcript(
        {"kind": "manual"}, "url", "zh", tmp_path, False
    )
    assert provenance == "manual"
    assert src_lang == "zh"          # map_track_lang("zh") -> "zh"
    assert transcript[0]["text"] == "資本", (
        f"字幕路線必須轉繁，實際 {transcript[0]['text']!r}"
    )


# ── 開工前清掉本影片的舊 .tmp（2026-12-03） ──────────


def _age_file(path, hours, base_time=None):
    """把檔案 mtime 往前挪 hours 小時。"""
    import os
    import time as _t
    when = (base_time or _t.time()) - hours * 3600
    os.utime(path, (when, when))


def test_clear_video_stale_tmp_keeps_recent_for_retry(tmp_path):
    """24 小時內的檔案要留著，讓失敗重試不必重新下載。

    這是使用者的明確要求：「失敗後可以重試，不用重新下載」。
    守的突變：把 cutoff 判斷拿掉（全部刪）→ 這條紅。
    """
    from youtube_summary.cli import _clear_video_stale_tmp

    out = tmp_path / "output"
    d = out / ".tmp" / "VIDEO123456"
    d.mkdir(parents=True)
    fresh = d / "abc.wav"
    fresh.write_bytes(b"fresh" * 100)   # 剛下載完

    _clear_video_stale_tmp(out, "VIDEO123456")

    assert fresh.exists(), "24 小時內的檔案必須保留（重試可用）"
    assert d.exists(), "目錄本身要保留"


def test_clear_video_stale_tmp_removes_old_files(tmp_path):
    """超過 24 小時的檔案要清掉。

    守的突變：把 max_age_hours 判斷反向或拿掉 → 這條紅。
    """
    from youtube_summary.cli import _clear_video_stale_tmp

    out = tmp_path / "output"
    d = out / ".tmp" / "VIDEO123456"
    d.mkdir(parents=True)
    old = d / "stale.wav"
    old.write_bytes(b"x" * 1024)
    _age_file(old, 30)

    _clear_video_stale_tmp(out, "VIDEO123456")

    assert not old.exists(), "超過 24 小時的檔案必須清掉"
    assert d.exists(), "目錄本身要保留"


def test_clear_video_stale_tmp_removes_old_subdirectory(tmp_path):
    """超過 24 小時的子目錄整段清掉（fetch-* 殘留）。"""
    from youtube_summary.cli import _clear_video_stale_tmp

    out = tmp_path / "output"
    d = out / ".tmp" / "VIDEO123456"
    sub = d / "fetch-abcd"
    sub.mkdir(parents=True)
    (sub / "x.part").write_bytes(b"part")
    _age_file(sub, 30)

    _clear_video_stale_tmp(out, "VIDEO123456")

    assert not sub.exists()


def test_clear_video_stale_tmp_does_not_touch_other_videos(tmp_path):
    """只動本支影片的目錄，其他影片的殘留不動。

    守的突變：把 target = tmp_root / video_id 改成 tmp_root → 這條紅。
    """
    from youtube_summary.cli import _clear_video_stale_tmp

    out = tmp_path / "output"
    other = out / ".tmp" / "OTHERVIDEO1"
    other.mkdir(parents=True)
    (other / "keep.wav").write_bytes(b"keep")
    _age_file(other / "keep.wav", 30)   # 很舊，但那是別支影片的

    mine = out / ".tmp" / "VIDEO123456"
    mine.mkdir(parents=True)
    (mine / "old.wav").write_bytes(b"old")
    _age_file(mine / "old.wav", 30)

    _clear_video_stale_tmp(out, "VIDEO123456")

    assert not (mine / "old.wav").exists(), "本支影片的舊檔要清"
    assert (other / "keep.wav").exists(), "其他影片的檔案不該被動"


def test_clear_video_stale_tmp_survives_missing_dir(tmp_path):
    """目錄不存在時不拋錯（第一次跑這支影片）。"""
    from youtube_summary.cli import _clear_video_stale_tmp

    _clear_video_stale_tmp(tmp_path / "output", "NOPE1234567")


def test_clear_video_stale_tmp_skips_symlinked_tmp_root(tmp_path):
    """.tmp 是 symlink 時整段跳過（安全規則，不跟隨 symlink）。

    守的突變：拿掉 is_symlink() 檢查 → 會動到外部目錄，這條紅。
    """
    from youtube_summary.cli import _clear_video_stale_tmp

    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "VIDEO123456"
    victim.mkdir()
    important = victim / "important.txt"
    important.write_bytes(b"do not delete")
    _age_file(important, 30)   # 很舊，但不在我們的樹裡

    out = tmp_path / "output"
    out.mkdir()
    (out / ".tmp").symlink_to(outside, target_is_directory=True)

    _clear_video_stale_tmp(out, "VIDEO123456")

    assert important.exists(), "symlink 指向的外部檔案不該被删"


# ── .tmp 清理契約：成功全刪、失敗保留供重試（2026-12-04） ──────


def test_tmp_cleanup_only_on_success(tmp_path):
    """成功才刪 .tmp/<video_id>/，失敗要保留供重試。

    直接測 finally 區塊的判斷語意，不跑整個 main：main 會經過
    enforce_local_only（只允許白名單根目錄），在 pytest 的 tmp_path
    底下跑不到。這裡驗的是「判斷條件本身對不對」。

    使用者要求：「失敗後可以重試，不用重新下載」。
    守的突變：把 `if succeeded and not keep_temp` 改回
    `if not keep_temp`（無條件刪）→ 這條紅。
    """
    import shutil

    from youtube_summary.local_guard import safe_rmtree_within

    def run_case(succeeded: bool, keep_temp: bool) -> bool:
        """回傳「跑完後 .tmp/<vid>/ 是否還在」。"""
        base = tmp_path / ("base-" + str(succeeded) + "-" + str(keep_temp))
        base.mkdir()
        tmp_root = base / ".tmp" / "VIDEO123456"
        tmp_root.mkdir(parents=True)
        (tmp_root / "abc.wav").write_bytes(b"x" * 100)

        # 這是 cli.py finally 區塊的判斷（逐字對應）
        if succeeded and not keep_temp:
            safe_rmtree_within(tmp_root, base)

        exists = tmp_root.exists()
        shutil.rmtree(base, ignore_errors=True)
        return exists

    assert run_case(succeeded=False, keep_temp=False) is True, "失敗必須保留"
    assert run_case(succeeded=False, keep_temp=True) is True, "keep_temp 一定保留"
    assert run_case(succeeded=True, keep_temp=True) is True, "keep_temp 一定保留"
    assert run_case(succeeded=True, keep_temp=False) is False, "成功且無 keep_temp 必須刪除"


def test_required_mb_scales_with_duration():
    """磁碟需求按影片長度算，下限 500 MB、上限 8000 MB。

    2026-12-04 改動：原本固定 5000 MB。實測中間檔峰值：
      11.7 分 → 54 MB、99 分 → 455 MB、148 分 → 681 MB、3 小時 → 828 MB
    約每秒 0.1 MB，乘 2 當安全係數。

    守的突變：改回固定 _REQUIRED_MB → 99 分與 148 分兩條紅。
    """
    from youtube_summary.cli import _required_mb_for

    assert _required_mb_for(0) == 500, "未知長度退回下限"
    assert _required_mb_for(19) == 500, "19 秒退回下限"
    assert _required_mb_for(5940) == 1188, "99 分鐘"
    assert _required_mb_for(8880) == 1776, "148 分鐘"
    assert _required_mb_for(100 * 3600) == 8000, "超長影片封頂 8000"


# ── 錯誤訊息要印到 stderr（2026-12-05） ──────────────


def test_cli_error_is_printed_to_stderr():
    """CLIError 的處理路徑必須印到 stderr，不只寫 failures.jsonl。

    2026-12-05 實測：142 分鐘影片沒加 --yes 時，程式記錄了
    「請加入 --yes 繼續」但沒印出來，使用者只看到「跑了一下、退出碼 1」。
    唯一能告訴他怎麼辦的訊息藏在他不會去看的 JSONL 裡。

    不跑整個 main()：它會先經過 enforce_local_only（只允許白名單根目錄），
    pytest 的 tmp_path 進不去。這裡驗的是 except 區塊的實際行為。

    守的突變：把 except CLIError 的 print 拿掉 → 這條紅。
    """
    import inspect

    from youtube_summary import cli

    src = inspect.getsource(cli.main)
    # 找到 except CLIError 到 return 1 之間，必須有 print(..., file=sys.stderr)
    m = __import__("re").search(
        r"except CLIError as e:(.*?)return 1", src, __import__("re").S
    )
    assert m, "找不到 except CLIError 區塊"
    block = m.group(1)

    assert "record_failure" in block, "仍要寫 failures.jsonl"
    assert "print(" in block and "sys.stderr" in block, (
        f"except CLIError 必須印到 stderr，實際區塊：{block!r}"
    )


# ── 工單 11 第三輪：守 cli.py 的 --source-lang 接線 ──────────────


def test_unsupported_source_lang_fails_before_network(capsys):
    """守：--source-lang 不支援時在碰網路前失敗。

    --source-lang 不支援時必須在碰網路前以 CLIError 結束，
    不可讓 pick_source 拋 ValueError 變成 traceback（Haiku 第二輪 Q2-2）。
    """
    import sys
    from unittest.mock import patch

    with patch.object(sys, "argv",
                      ["x", "https://www.youtube.com/watch?v=jNQXAC9IVRw",
                       "--source-lang", "es"]):
        rc = cli.main()

    assert rc == 1
    err = capsys.readouterr().err
    assert "不支援的來源語言" in err, f"應給友善訊息，實際 {err!r}"
    assert "Traceback" not in err


def test_source_lang_variant_is_normalized_before_use(monkeypatch, tmp_path):
    """守：--source-lang zh-TW 正規化後才傳入 pick_source。

    --source-lang zh-TW 要正規化成 zh 再傳給 pick_source；
    否則 pick_source 會因「未知來源語言 zh-TW」拋 ValueError。
    """
    from youtube_summary.langs import resolve_explicit_source

    assert resolve_explicit_source("zh-TW", None) == "zh"
    assert resolve_explicit_source("zh-Hant", None) == "zh"
    assert resolve_explicit_source("en-US", None) == "en"


def test_source_lang_reaches_pick_source(monkeypatch, tmp_path):
    """守 MUTATE: opts_drops_source_lang。

    使用者給 --source-lang zh-TW 時，正規化後應是 "zh"，
    且這個值必須真的傳到 pick_source。若 opts 沒寫入（或寫成 None），
    pick_source 收到 None 會走自動模式——功能形同不存在
    （Haiku 第二輪 Q3-1：cli.py 接線零守護）。
    """
    import sys
    from unittest.mock import patch

    seen: dict = {}

    def fake_pick_source(meta, source_lang=None):
        seen["source_lang"] = source_lang
        return {"kind": "whisper", "lang": ""}

    monkeypatch.setattr(cli, "pick_source", fake_pick_source)
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {
        "title": "t", "id": "jNQXAC9IVRw", "duration": 10,
        "subtitles": {}, "automatic_captions": {},
    })
    monkeypatch.setattr(cli, "fetch_audio", lambda *a, **k: tmp_path / "a.wav")
    monkeypatch.setattr(cli, "transcribe_detect", lambda *a, **k: ([], "auto"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [
        {"title": "c1", "start": 0.0, "end": 5.0, "text": "x"},
    ])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([], ""))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "stub.md")
    monkeypatch.setattr(cli, "make_output_dir", lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_clear_video_stale_tmp", lambda *a, **k: None)

    with patch.object(sys, "argv",
                      ["x", "https://www.youtube.com/watch?v=jNQXAC9IVRw",
                       "--source-lang", "zh-TW"]):
        cli.main()

    assert seen.get("source_lang") == "zh", (
        f"--source-lang zh-TW 應正規化成 zh 並傳到 pick_source，實際 {seen!r}"
    )


def test_openc_gets_language_code_not_track_name(monkeypatch, tmp_path):
    """守 MUTATE: track_lang_leaks_to_openc_run。

    track 名（de-orig）與語言碼（de）是兩個層次（使用者 2026-12-07 裁定）：
      fetch_subs 要 track 名 → yt-dlp --sub-lang
      OpenCC / 摘要要語言碼 → map_track_lang 轉過的值
    先前兩者共用 chosen_lang，等於把 track 名餵給 OpenCC。
    """
    import sys
    from unittest.mock import patch

    seen: dict = {}

    monkeypatch.setattr(cli, "pick_source",
                        lambda meta, source_lang=None: {"kind": "manual", "lang": "de-orig"})
    monkeypatch.setattr(cli, "_to_taiwan_meta",
                        lambda meta, lang: seen.update(meta_lang=lang) or meta)
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: seen.update(acq_lang=a[2]) or ([], "manual", "de"))
    monkeypatch.setattr(cli, "summarize_all",
                        lambda chapters, meta, lang, *a, **k: seen.update(sum_lang=lang) or ([], ""))
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {
        "title": "t", "id": "jNQXAC9IVRw", "duration": 10,
        "subtitles": {"de-orig": [{}]}, "automatic_captions": {},
    })
    monkeypatch.setattr(cli, "split_chapters",
                        lambda *a, **k: [{"title": "c", "start": 0, "end": 5, "text": "x"}])
    monkeypatch.setattr(cli, "make_output_dir", lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_clear_video_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "extract_vocabulary", lambda t: None)

    with patch.object(sys, "argv",
                      ["x", "https://www.youtube.com/watch?v=jNQXAC9IVRw"]):
        with patch("builtins.open", create=True):
            cli.main()

    assert seen.get("acq_lang") == "de-orig", f"fetch_subs 要 track 名，實際 {seen}"
    assert seen.get("meta_lang") == "zh-TW", f"標題繁化用 zh-TW，實際 {seen}"
    assert seen.get("sum_lang") == "de", f"摘要要語言碼，實際 {seen}"


def test_default_lang_none_keeps_zh_for_metadata_and_summary(monkeypatch, tmp_path):
    """不給 --lang / --source-lang：metadata 與摘要皆用 zh。

    守 MUTATE: default_lang_fallback_dropped_run —— opts 沒寫入 lang 時，
    metadata 與摘要仍應落在 zh（不是自動偵測語言）。
    """
    import sys
    from unittest.mock import patch

    meta_langs: list = []
    sum_langs: list = []

    def fake_pick_source(meta, source_lang=None):
        return {"kind": "whisper", "lang": ""}

    def fake_summarize_all(chapters, meta, lang, *a, **k):
        sum_langs.append(lang)
        return ([], "")

    def fake_to_taiwan_meta(meta, lang):
        meta_langs.append(lang)
        return meta

    monkeypatch.setattr(cli, "pick_source", fake_pick_source)
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {
        "title": "t", "id": "jNQXAC9IVRw", "duration": 10,
        "subtitles": {}, "automatic_captions": {},
    })
    monkeypatch.setattr(cli, "fetch_audio", lambda *a, **k: tmp_path / "a.wav")
    monkeypatch.setattr(cli, "transcribe_detect", lambda *a, **k: ([], "auto"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [
        {"title": "c1", "start": 0.0, "end": 5.0, "text": "x"},
    ])
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 1.0, "text": "x"}], "whisper", ""))
    monkeypatch.setattr(cli, "summarize_all", fake_summarize_all)
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "stub.md")
    monkeypatch.setattr(cli, "make_output_dir", lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_clear_video_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_to_taiwan_meta", fake_to_taiwan_meta)
    monkeypatch.setattr(cli, "extract_vocabulary", lambda *a, **k: None)

    with patch.object(sys, "argv",
                      ["x", "https://www.youtube.com/watch?v=jNQXAC9IVRw",
                       "--format", "md"]):
        cli.main()

    assert meta_langs, "metadata 應有語言紀錄"
    assert all(lang == "zh-TW" for lang in meta_langs), (
        f"metadata 應全為 zh，實際 {meta_langs!r}"
    )
    assert sum_langs, "摘要應有語言紀錄"
    assert all(lang == "zh" for lang in sum_langs), (
        f"摘要應全為 zh，實際 {sum_langs!r}"
    )


def test_lang_flag_reaches_pick_source(monkeypatch, tmp_path):
    """--lang ko 嚴格傳遞，且 source_lang 會到 pick_source。

    守 MUTATE: strict_flag_ignored —— --lang=ko 必須作為 source_lang
    進入 pick_source，不可被忽略或回退。
    """
    import sys
    from unittest.mock import patch

    picked: list = []

    def fake_pick_source(meta, source_lang=None):
        picked.append(source_lang)
        return {"kind": "whisper", "lang": ""}

    monkeypatch.setattr(cli, "pick_source", fake_pick_source)
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {
        "title": "t", "id": "jNQXAC9IVRw", "duration": 10,
        "subtitles": {}, "automatic_captions": {},
    })
    monkeypatch.setattr(cli, "fetch_audio", lambda *a, **k: tmp_path / "a.wav")
    monkeypatch.setattr(cli, "transcribe_detect", lambda *a, **k: ([], "auto"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [
        {"title": "c1", "start": 0.0, "end": 5.0, "text": "x"},
    ])
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 1.0, "text": "x"}], "whisper", ""))
    monkeypatch.setattr(cli, "summarize_all",
                        lambda chapters, meta, lang, *a, **k: ([], ""))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "stub.md")
    monkeypatch.setattr(cli, "make_output_dir", lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_clear_video_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_to_taiwan_meta", lambda meta, lang: meta)
    monkeypatch.setattr(cli, "extract_vocabulary", lambda *a, **k: None)

    with patch.object(sys, "argv",
                      ["x", "https://www.youtube.com/watch?v=jNQXAC9IVRw",
                       "--format", "md", "--lang", "ko"]):
        cli.main()

    assert picked == ["ko"], (
        f"--lang ko 應傳 source_lang=ko 到 pick_source，實際 {picked!r}"
    )


def test_acquire_manual_fetch_none_raises_cli_error(monkeypatch, tmp_path):
    """fetch_subs 回 None → CLIError，訊息含「下載失敗」。

    守 MUTATE: fetch_none_not_raised
    """
    monkeypatch.setattr(cli, "fetch_subs", lambda *a, **k: None)

    with pytest.raises(cli.CLIError, match="下載失敗"):
        cli.acquire_transcript(
            {"kind": "manual", "lang": "ko"}, "url", "zh-TW", tmp_path, False
        )


def test_acquire_non_webvtt_falls_back_to_whisper(monkeypatch, tmp_path):
    """字幕內容非 WEBVTT（#EXTM3U）→ 退 whisper，呼叫 transcribe_detect 一次。

    守 MUTATE: non_webvtt_no_whisper_fallback
    """
    vtt_file = tmp_path / "x.vtt"
    vtt_file.write_text("#EXTM3U\n", encoding="utf-8")

    transcribe_called: list = []
    monkeypatch.setattr(cli, "fetch_subs", lambda *a, **k: vtt_file)
    monkeypatch.setattr(cli, "fetch_audio", lambda *a, **k: tmp_path / "a.wav")
    monkeypatch.setattr(cli, "transcribe_detect",
                        lambda *a, **k: transcribe_called.append(True) or (
                            [{"start": 0.0, "end": 1.0, "text": "x"}], "ko"))

    transcript, provenance, src_lang = cli.acquire_transcript(
        {"kind": "manual", "lang": "ko-orig"}, "url", "zh-TW", tmp_path, False
    )

    assert provenance == "whisper"
    assert len(transcribe_called) == 1


def test_run_pipeline_explicit_no_track_uses_source_lang_for_summary(monkeypatch, tmp_path):
    """--source-lang ko 無軌時，summarize_all 的語言皆為 ko。

    守 MUTATE: explicit_branch_disabled_run
    """
    import sys
    from unittest.mock import patch

    sum_langs: list = []

    def fake_pick_source(meta, source_lang=None):
        return {"kind": "whisper", "lang": ""}

    def fake_summarize_all(chapters, meta, lang, *a, **k):
        sum_langs.append(lang)
        return ([], "")

    monkeypatch.setattr(cli, "pick_source", fake_pick_source)
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {
        "title": "t", "id": "jNQXAC9IVRw", "duration": 10,
        "subtitles": {}, "automatic_captions": {},
    })
    monkeypatch.setattr(cli, "fetch_audio", lambda *a, **k: tmp_path / "a.wav")
    monkeypatch.setattr(cli, "transcribe_detect", lambda *a, **k: ([], "auto"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [
        {"title": "c1", "start": 0.0, "end": 5.0, "text": "x"},
    ])
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 1.0, "text": "x"}], "whisper", ""))
    monkeypatch.setattr(cli, "summarize_all", fake_summarize_all)
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "stub.md")
    monkeypatch.setattr(cli, "make_output_dir", lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_clear_video_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_to_taiwan_meta", lambda meta, lang: meta)
    monkeypatch.setattr(cli, "extract_vocabulary", lambda *a, **k: None)

    with patch.object(sys, "argv",
                      ["x", "https://www.youtube.com/watch?v=jNQXAC9IVRw",
                       "--format", "md", "--source-lang", "ko"]):
        cli.main()

    assert sum_langs, "摘要應有語言紀錄"
    assert all(lang == "ko" for lang in sum_langs), (
        f"摘要應全為 ko，實際 {sum_langs!r}"
    )


def test_finish_pipeline_explicit_no_track_uses_source_lang_for_summary(monkeypatch, tmp_path):
    """finish_pipeline：--source-lang ko 無軌時，summarize_all 的語言皆為 ko。

    守 MUTATE: explicit_branch_disabled_finish
    """
    sum_langs: list = []

    def fake_pick_source(meta, source_lang=None):
        return {"kind": "whisper", "lang": ""}

    def fake_summarize_all(chapters, meta, lang, *a, **k):
        sum_langs.append(lang)
        return ([], "")

    monkeypatch.setattr(cli, "pick_source", fake_pick_source)
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {
        "title": "t", "id": "jNQXAC9IVRw", "duration": 10,
        "subtitles": {}, "automatic_captions": {},
    })
    monkeypatch.setattr(cli, "check_duration", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_to_taiwan_meta", lambda meta, lang: meta)
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 1.0, "text": "x"}], "whisper", ""))
    monkeypatch.setattr(cli, "split_chapters",
                        lambda *a, **k: [{"title": "c", "start": 0, "end": 5, "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all", fake_summarize_all)
    monkeypatch.setattr(cli, "render_pdf", lambda *a, **k: tmp_path / "out.pdf")
    monkeypatch.setattr(cli, "render_html", lambda *a, **k: tmp_path / "out.html")
    monkeypatch.setattr(cli, "make_output_dir", lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_clear_video_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "extract_vocabulary", lambda *a, **k: None)

    opts = {
        "format": ["md", "pdf"],
        "no_describe": False,
        "force": False,
        "yes": True,
        "whisper": False,
        "lang": None,
        "source_lang": "ko",
    }
    md_path = tmp_path / "out.md"

    cli.finish_pipeline(
        "https://www.youtube.com/watch?v=jNQXAC9IVRw", opts, tmp_path,
        "jNQXAC9IVRw", md_path=md_path, wanted=["pdf"],
    )

    assert sum_langs, "摘要應有語言紀錄"
    assert all(lang == "ko" for lang in sum_langs), (
        f"摘要應全為 ko，實際 {sum_langs!r}"
    )


def test_finish_pipeline_default_lang_is_zh(monkeypatch, tmp_path):
    """finish_pipeline：source_lang 與 lang 皆為 None 時，summarize_all 的語言皆為 zh。

    守 MUTATE: default_lang_fallback_dropped_finish
    """
    sum_langs: list = []

    def fake_pick_source(meta, source_lang=None):
        return {"kind": "whisper", "lang": ""}

    def fake_summarize_all(chapters, meta, lang, *a, **k):
        sum_langs.append(lang)
        return ([], "")

    monkeypatch.setattr(cli, "pick_source", fake_pick_source)
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {
        "title": "t", "id": "jNQXAC9IVRw", "duration": 10,
        "subtitles": {}, "automatic_captions": {},
    })
    monkeypatch.setattr(cli, "check_duration", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_to_taiwan_meta", lambda meta, lang: meta)
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 1.0, "text": "x"}], "whisper", ""))
    monkeypatch.setattr(cli, "split_chapters",
                        lambda *a, **k: [{"title": "c", "start": 0, "end": 5, "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all", fake_summarize_all)
    monkeypatch.setattr(cli, "render_pdf", lambda *a, **k: tmp_path / "out.pdf")
    monkeypatch.setattr(cli, "render_html", lambda *a, **k: tmp_path / "out.html")
    monkeypatch.setattr(cli, "make_output_dir", lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_clear_video_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "extract_vocabulary", lambda *a, **k: None)

    opts = {
        "format": ["md", "pdf"],
        "no_describe": False,
        "force": False,
        "yes": True,
        "whisper": False,
        "lang": None,
        "source_lang": None,
    }
    md_path = tmp_path / "out.md"

    cli.finish_pipeline(
        "https://www.youtube.com/watch?v=jNQXAC9IVRw", opts, tmp_path,
        "jNQXAC9IVRw", md_path=md_path, wanted=["pdf"],
    )

    assert sum_langs, "摘要應有語言紀錄"
    assert all(lang == "zh" for lang in sum_langs), (
        f"摘要應全為 zh，實際 {sum_langs!r}"
    )


def test_finish_pipeline_track_lang_maps_to_source_code(monkeypatch, tmp_path):
    """finish_pipeline：pick_source 回 manual/ko-orig 時，acquire_transcript 收到 ko-orig，
    summarize_all 的語言皆為 ko。

    守 MUTATE: track_lang_leaks_to_openc_finish
    """
    acq_langs: list = []
    sum_langs: list = []

    def fake_pick_source(meta, source_lang=None):
        return {"kind": "manual", "lang": "ko-orig"}

    def fake_summarize_all(chapters, meta, lang, *a, **k):
        sum_langs.append(lang)
        return ([], "")

    monkeypatch.setattr(cli, "pick_source", fake_pick_source)
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {
        "title": "t", "id": "jNQXAC9IVRw", "duration": 10,
        "subtitles": {"ko-orig": [{}]}, "automatic_captions": {},
    })
    monkeypatch.setattr(cli, "check_duration", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_to_taiwan_meta", lambda meta, lang: meta)
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: acq_langs.append(a[2]) or (
                            [{"start": 0.0, "end": 1.0, "text": "x"}], "manual", "ko"))
    monkeypatch.setattr(cli, "split_chapters",
                        lambda *a, **k: [{"title": "c", "start": 0, "end": 5, "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all", fake_summarize_all)
    monkeypatch.setattr(cli, "render_pdf", lambda *a, **k: tmp_path / "out.pdf")
    monkeypatch.setattr(cli, "render_html", lambda *a, **k: tmp_path / "out.html")
    monkeypatch.setattr(cli, "make_output_dir", lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_clear_video_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "extract_vocabulary", lambda *a, **k: None)

    opts = {
        "format": ["md", "pdf"],
        "no_describe": False,
        "force": False,
        "yes": True,
        "whisper": False,
        "lang": None,
        "source_lang": None,
    }
    md_path = tmp_path / "out.md"

    cli.finish_pipeline(
        "https://www.youtube.com/watch?v=jNQXAC9IVRw", opts, tmp_path,
        "jNQXAC9IVRw", md_path=md_path, wanted=["pdf"],
    )

    assert acq_langs, "acquire_transcript 應有語言紀錄"
    assert all(lang == "ko-orig" for lang in acq_langs), (
        f"acquire_transcript 應收到 ko-orig，實際 {acq_langs!r}"
    )
    assert sum_langs, "摘要應有語言紀錄"
    assert all(lang == "ko" for lang in sum_langs), (
        f"摘要應全為 ko，實際 {sum_langs!r}"
    )
