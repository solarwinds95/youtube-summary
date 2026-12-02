"""端到端接線：run_pipeline 必須把「已摘要的章節」傳給抽幀。

現有的單元測試直接呼叫 _extract_and_describe，繞過了 run_pipeline 這層
接線。實際上 bug 就在那一行：傳的是 split_chapters 的結果（沒有
visual_points），於是 plan_frames_from_points 看到空清單、靜默退回均勻
取點，100 張圖只有 15 條說明。

守的突變：把 run_pipeline 的 summarized_chapters 改回 chapters → 必紅。
"""

import youtube_summary.cli as cli


def test_run_pipeline_passes_summarised_chapters_to_frames(
        tmp_path, monkeypatch):
    """run_pipeline 呼叫 _extract_and_describe 時，章節要帶 visual_points。"""
    meta = {"id": "vid1", "title": "T", "duration": 20.0, "lang": "zh-Hant"}
    chapters_in = [
        {"index": 0, "title": "c0", "start": 0.0, "end": 20.0,
         "text": "a", "text_timed": "[00:00:00] a", "zh": "摘要"},
    ]

    seen: dict = {}

    def fake_extract(url, opts, chapters, meta_, out_dir, **kw):
        seen["chapters"] = chapters
        seen["has_points"] = [
            bool(c.get("visual_points")) for c in chapters
        ]
        return [[], []]

    monkeypatch.setattr(cli, "fetch_meta", lambda u: meta)
    monkeypatch.setattr(cli, "pick_source", lambda m, prefer="auto": {"lang": "zh-TW"})
    monkeypatch.setattr(cli, "acquire_transcript",
                        lambda *a, **k: ([], "auto"))
    monkeypatch.setattr(cli, "split_chapters", lambda m, t: chapters_in)
    monkeypatch.setattr(
        cli, "summarize_all",
        lambda chs, m, lang: (
            [{**chs[0], "visual_points": [(5.0, "重點")]}],
            "總結",
        ))
    monkeypatch.setattr(cli, "should_check_vision", lambda *a, **k: True)
    monkeypatch.setattr(cli, "_extract_and_describe", fake_extract)
    monkeypatch.setattr(cli, "verify_vision_env", lambda *a, **k: None)
    monkeypatch.setattr(cli, "render_markdown",
                        lambda *a, **k: tmp_path / "x.md")
    monkeypatch.setattr(cli, "_opt", lambda o, k, d=None: {
        "no_frames": False, "no_describe": False, "yes": True,
        "lang": "zh-TW", "whisper": False, "force": False,
    }.get(k, d))

    class _Opts(dict):
        pass

    opts = _Opts({"no_frames": False, "no_describe": False, "yes": True,
                  "lang": "zh-TW", "whisper": False})

    cli.run_pipeline("https://youtu.be/vid1", opts, tmp_path / "tmp",
                     tmp_path, need_visual=True, wanted=["md"])

    assert seen.get("has_points") == [True], (
        f"抽幀收到的章節沒有 visual_points：{seen}")
