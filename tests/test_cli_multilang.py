"""ticket 06: CLI 多語參數與接線測試。"""

from __future__ import annotations


from youtube_summary import cli


def _common_mocks(monkeypatch, tmp_path):
    """main() 通用 mock：避免碰網路、磁碟空間與真實 pipeline。"""
    monkeypatch.setattr(cli, "fetch_meta",
                        lambda url: {"id": "dQw4w9WgXcQ", "title": "x", "duration": 1})
    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: 0)
    monkeypatch.setattr(cli, "_clear_video_stale_tmp", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_check_disk_space", lambda *a, **k: None)
    monkeypatch.setattr(cli, "reject_symlinks_in_tree", lambda *a, **k: None)


def test_default_out_lang_makes_no_translation_call(monkeypatch, tmp_path):
    """預設 --out-lang=zh-TW 不應呼叫 translate_summary（D10 零次 LLM 呼叫）。"""
    called = []

    def fake_translate_summary(summary, src_lang, out_langs, llm_call=None):
        called.append((src_lang, list(out_langs)))
        return summary

    monkeypatch.setattr(cli, "translate_summary", fake_translate_summary)
    _common_mocks(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "check_existing",
                        lambda o, v, fmts: ({}, list(fmts)))

    # 讓 run_pipeline 能執完，但不碰真正的 LLM
    monkeypatch.setattr(cli, "pick_source",
                        lambda meta, source_lang=None: {"kind": "whisper", "lang": ""})
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 1.0, "text": "x"}],
                                         "whisper", ""))
    monkeypatch.setattr(cli, "split_chapters",
                        lambda *a, **k: [{"title": "c", "start": 0, "end": 5,
                                          "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all",
                        lambda chapters, meta, lang, *a, **k: (
                            [{"title": {"zh-TW": "c"}, "body": {"zh-TW": "x"},
                              "start": 0, "end": 5}], "overall"))
    monkeypatch.setattr(cli, "render_markdown",
                        lambda *a, **k: tmp_path / "stub.md")

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path)])
    assert code == 0
    assert called == [], f"預設 zh-TW 不應翻譯：{called}"


def test_run_pipeline_also_translates(monkeypatch, tmp_path):
    """run_pipeline 路徑也應執行 translate_summary（兩處接線的「另一處」）。

    守的突變：把 run_pipeline 裡的 `translate_summary(summary, source_code, out_langs)`
    改成 `pass`，只有本測試會紅——test_finish_pipeline_also_translates 守的是 finish。

    對照：test_default_out_lang_makes_no_translation_call 只驗「預設不呼叫」，
    它抓不到「非預設時沒呼叫」的接線缺失（2026-12-08 突變 run_not_wired 存活發現）。
    """
    called = []

    def fake_translate_summary(summary, src_lang, out_langs, llm_call=None):
        called.append((src_lang, list(out_langs)))
        return summary

    monkeypatch.setattr(cli, "translate_summary", fake_translate_summary)
    _common_mocks(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "check_existing",
                        lambda o, v, fmts: ({}, list(fmts)))
    monkeypatch.setattr(cli, "pick_source",
                        lambda meta, source_lang=None: {"kind": "whisper", "lang": ""})
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 1.0, "text": "x"}],
                                         "whisper", ""))
    monkeypatch.setattr(cli, "split_chapters",
                        lambda *a, **k: [{"title": "c", "start": 0, "end": 5,
                                          "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all",
                        lambda chapters, meta, lang, *a, **k: (
                            [{"title": {"zh-TW": "c"}, "body": {"zh-TW": "x"}}],
                            "總結"))

    # 非預設：out-lang 有 en → 必須觸發翻譯
    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path), "--out-lang", "zh-TW,en"])
    assert code == 0
    assert called, "run_pipeline 沒有呼叫 translate_summary（接線缺失）"
    assert called[0][1] == ["zh-TW", "en"]


def test_validate_happens_before_llm_call(monkeypatch, tmp_path):
    """非法 out-lang 必須在任何 LLM 呼叫之前就被拒。

    守的突變：把 `validate_out_langs(out_langs)` 改成 `pass` →
    本測試會看到 LLM 被呼叫（summary 或 translate），而不是 exit 2。
    """
    llm_calls = []
    # _common_mocks 會 mock 掉 fetch_meta，所以要在它之後重新設一個會記錄的版本。
    _common_mocks(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "fetch_meta",
                        lambda url: llm_calls.append("fetch_meta") or
                        {"id": "dQw4w9WgXcQ", "title": "x", "duration": 1})
    monkeypatch.setattr(cli, "summarize_all",
                        lambda *a, **k: (llm_calls.append("summarize") or [], ""))
    monkeypatch.setattr(cli, "translate_summary",
                        lambda *a, **k: llm_calls.append("translate"))
    monkeypatch.setattr(cli, "split_chapters",
                        lambda *a, **k: (llm_calls.append("split") or []))
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: (llm_calls.append("acquire") or ([], "", "")))
    monkeypatch.setattr(cli, "check_existing",
                        lambda o, v, fmts: ({}, list(fmts)))

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path), "--out-lang", "xx"])
    assert code != 0, "非法 out-lang 應該非零退出"
    assert not llm_calls, f"驗證應早於任何 pipeline 呼叫，但已呼叫：{llm_calls}"


def test_empty_out_lang_exits_nonzero(monkeypatch, tmp_path, capsys):
    """--out-lang 空字串應在**驗證階段**拒絕，回非零且帶明確訊息。

    守的突變：`validate_out_langs` 對空清單放行（拿掉 `if not langs: raise`）。

    **只斷言 `code != 0` 是假綠**（2026-12-09 實測）：驗證放行後，空的
    out_langs 一路傳到渲染階段照樣爆錯、rc 一樣是 1，測試仍綠。而且那條
    路徑會**真的去打 LLM**（實測 19.7 秒）。

    所以要同時驗三件事：
      1. rc 非零
      2. 訊息是「--out-lang 不能為空」（證明擋在驗證層）
      3. 完全沒進 pipeline（llm_calls 空）
    """
    llm_calls: list[str] = []
    _common_mocks(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "check_existing",
                        lambda o, v, fmts: ({}, list(fmts)))
    monkeypatch.setattr(cli, "split_chapters",
                        lambda *a, **k: (llm_calls.append("split") or []))
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: (llm_calls.append("acquire") or ([], "", "")))

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path), "--out-lang", ""])

    captured = capsys.readouterr()
    assert code != 0, "空 out-lang 應該非零退出"
    assert "--out-lang 不能為空" in captured.out + captured.err, (
        f"錯誤訊息應指出 --out-lang 為空，實際：{captured.out + captured.err!r}"
    )
    assert not llm_calls, f"驗證應早於 pipeline，但已呼叫：{llm_calls}"


def test_invalid_out_lang_rejected_before_llm_call(monkeypatch, tmp_path):
    """--out-lang 含不支援代碼應在 LLM 呼叫前被拒，回非零。"""
    _common_mocks(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "check_existing",
                        lambda o, v, fmts: ({}, list(fmts)))

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path), "--out-lang", "xx"])
    assert code != 0


def test_invalid_source_lang_exits_nonzero(monkeypatch, tmp_path):
    """--source-lang 不支援應在 resolve 階段拒絕，回非零。"""
    _common_mocks(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "check_existing",
                        lambda o, v, fmts: ({}, list(fmts)))

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path), "--source-lang", "xx"])
    assert code != 0


def test_finish_pipeline_also_translates(monkeypatch, tmp_path):
    """finish_pipeline 路徑也應執行 translate_summary（兩處接線）。"""
    called = []

    def fake_translate_summary(summary, src_lang, out_langs, llm_call=None):
        called.append((src_lang, list(out_langs)))
        return summary

    monkeypatch.setattr(cli, "translate_summary", fake_translate_summary)
    _common_mocks(monkeypatch, tmp_path)

    # md 已存在、pdf 缺 → 走 finish_pipeline
    existing_md = tmp_path / "dQw4w9WgXcQ-test.md"
    existing_md.write_text("# x\n", encoding="utf-8")
    monkeypatch.setattr(cli, "check_existing",
                        lambda o, v, fmts: ({"md": existing_md}, ["pdf"]))

    # 讓 finish_pipeline 能執完
    monkeypatch.setattr(cli, "pick_source",
                        lambda meta, source_lang=None: {"kind": "whisper", "lang": ""})
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([{"start": 0.0, "end": 1.0, "text": "x"}],
                                         "whisper", ""))
    monkeypatch.setattr(cli, "split_chapters",
                        lambda *a, **k: [{"title": "c", "start": 0, "end": 5,
                                          "text": "x"}])
    monkeypatch.setattr(cli, "summarize_all",
                        lambda chapters, meta, lang, *a, **k: (
                            [{"title": {"zh-TW": "c"}, "body": {"zh-TW": "x"},
                              "start": 0, "end": 5}], "overall"))
    monkeypatch.setattr(cli, "render_pdf",
                        lambda *a, **k: tmp_path / "stub.pdf")

    code = cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "-o", str(tmp_path), "--format", "md,pdf",
                     "--out-lang", "zh-TW,en"])
    assert code == 0
    # out_langs=["zh-TW","en"]，source_code="zh" → needs_translation("zh","en")=True
    assert any(t[1] == ["zh-TW", "en"] for t in called), f"finish_pipeline 應呼叫 translate_summary：{called}"


def test_title_converts_only_for_zh_tw(monkeypatch, tmp_path):
    """_title_to_taiwan：主語言 zh-TW 時繁化，否則原樣回傳（spec §3.8 裁定 A）。"""
    meta = {"title": "测试标题", "chapters": [{"title": "章節"}]}

    # monkeypatch _to_taiwan_meta 以觀察是否被呼叫
    converted = []

    def fake_to_taiwan_meta(m, lang):
        converted.append(lang)
        return m

    monkeypatch.setattr(cli, "_to_taiwan_meta", fake_to_taiwan_meta)

    # zh-TW 主語言 → 呼叫 _to_taiwan_meta(meta, "zh-TW")
    result = cli._title_to_taiwan(dict(meta), ["zh-TW", "en"])
    assert converted == ["zh-TW"], f"zh-TW 應觸發繁化：{converted}"

    # 非 zh-TW 主語言 → 不呼叫 _to_taiwan_meta，原樣回傳同一物件
    converted.clear()
    result = cli._title_to_taiwan(meta, ["zh-CN", "en"])
    assert converted == [], f"非 zh-TW 不應繁化：{converted}"
    assert result is meta, "非 zh-TW 應原樣回傳同一物件"

    converted.clear()
    result = cli._title_to_taiwan(meta, ["en"])
    assert converted == [], f"單一非 zh-TW 不應繁化：{converted}"
    assert result is meta
