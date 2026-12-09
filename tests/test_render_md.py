"""測試 render_md（ticket 08）。純字串處理，不碰 LLM 與實際圖片。"""


import pytest

from youtube_summary.render_md import (
    RenderError,
    _escape_md,
    _render_chapter,
    _render_header,
    render_markdown,
)
from youtube_summary.render_common import fmt_range as _fmt_range, fmt_time as _fmt_time, slugify
from youtube_summary.summarize import _provenance_warning


def _meta(**overrides):
    base = {
        "id": "vid123",
        "title": "你好，YouTube：測試 / 標題",
        "url": "https://youtube.com/watch?v=vid123",
        "channel": "測試頻道",
        "duration": 3700.0,
        "lang": "zh",
    }
    base.update(overrides)
    return base


def _chapter(idx, lang="zh", **overrides):
    ch = {
        "index": idx - 1,
        "title": {"zh-TW": f"第 {idx} 章"},
        "body": {"zh-TW": f"第 {idx} 章的中文摘要。"},
        "start": float((idx - 1) * 60),
        "end": float(idx * 60),
        "text": "逐字稿內容",
        "lang": lang,
    }
    ch.update(overrides)
    return ch


def _summary(chapters, provenance="manual", overall=None):
    if overall is None:
        overall = {"zh-TW": "這是整體一句話總結。"}
    return {"chapters": chapters, "provenance": provenance, "overall": overall}


# ── _slugify ──────────────────────────────────────────────

def test_slug_strips_slash_and_colon():
    assert slugify('A/B:C"D') == "A-B-C-D"
    for ch in "/:\"":
        assert ch not in slugify(f"x{ch}y")


def test_slug_max_length():
    long_title = "a" * 120
    slug = slugify(long_title)
    assert len(slug) <= 50


# ── _escape_md ────────────────────────────────────────────

def test_escape_asterisk():
    assert _escape_md("a *b* c") == "a \\*b\\* c"
    assert "\\*" in _escape_md("*x*")


def test_escape_leading_hash():
    escaped = _escape_md("# 警告：標題", at_line_start=True)
    assert escaped.startswith("\\#")


def test_escape_hash_not_at_line_start():
    assert _escape_md("開場 #1") == "開場 #1"


def test_escape_hash_at_line_start():
    assert _escape_md("#標題", at_line_start=True) == "\\#標題"


def test_chapter_title_hash_unescaped():
    ch = _chapter(1, title={"zh-TW": "開場 #1"})
    md = _render_chapter(ch, 1)
    assert "\\#" not in md
    assert "### 01. 開場 #1　`00:00–01:00`" in md


# ── _fmt_range ────────────────────────────────────────────

def test_time_range_same_format_when_crossing_hour(tmp_path):
    # start=150, end=3725 → 兩端都是 hh:mm:ss
    ch = _chapter(1, title={"zh-TW": "測試"}, body={"zh-TW": "摘要。"},
                  start=150.0, end=3725.0)
    md = _render_chapter(ch, 1)
    assert "00:02:30–01:02:05" in md


def test_time_range_same_format_when_short(tmp_path):
    # start=30, end=150 → 兩端都是 mm:ss
    ch = _chapter(1, title={"zh-TW": "測試"}, body={"zh-TW": "摘要。"},
                  start=30.0, end=150.0)
    md = _render_chapter(ch, 1)
    assert "00:30–02:30" in md


def test_fmt_range_crossing_hour():
    assert _fmt_range(150, 3725) == "00:02:30–01:02:05"


def test_fmt_range_short():
    assert _fmt_range(30, 150) == "00:30–02:30"


# ── _fmt_time ─────────────────────────────────────────────

def test_fmt_time_over_hour():
    assert _fmt_time(3661) == "01:01:01"
    assert _fmt_time(3600) == "01:00:00"


def test_fmt_time_under_hour():
    assert _fmt_time(90) == "01:30"
    assert _fmt_time(45) == "00:45"


# ── chapters / header ─────────────────────────────────────

def test_chinese_no_english_line():
    """閘門已移除：中文章節若攜帶 en 譯文，會輸出英文段。"""
    md = _render_chapter(_chapter(1, lang="zh"), 1)
    # 沒有 en 譯文時不輸出英文段
    assert "**English**" not in md

    ch_zh_en = _chapter(2, lang="zh",
                        title={"zh-TW": "第 2 章", "en": "Chapter 2"},
                        body={"zh-TW": "第 2 章的中文摘要。", "en": "English summary."})
    md2 = _render_chapter(ch_zh_en, 2, langs=["zh-TW", "en"])
    assert "**English** — Chapter 2" in md2
    assert "00:00–01:00" in md


def test_english_piece_has_english_line():
    """非中文章節輸出譯文段（新格式：標題一行 + 摘要另段）。"""
    ch = _chapter(1, lang="en",
                  title={"zh-TW": "第 1 章", "en": "Chapter One"},
                  body={"zh-TW": "第 1 章的中文摘要。", "en": "English chapter summary."})
    md = _render_chapter(ch, 1, langs=["zh-TW", "en"])
    assert "**English** — Chapter One" in md
    assert "English chapter summary." in md


def test_header_contains_metadata_and_overall():
    md = _render_header(_meta(), _summary([_chapter(1)]))
    assert "# 你好，YouTube" in md
    assert "> **來源**：https://youtube.com/watch?v=vid123" in md
    assert "> **頻道**：測試頻道" in md
    assert "01:01:40" in md or "章節數**：1" in md
    assert "## 摘要" in md
    # 只驗「標題那行」，不能驗全文——摘要內容本身就寫著「這是整體一句話總結。」
    assert "## 一句話總結" not in md, "標題應為「摘要」（裁定 2026-12-09）"
    assert "這是整體一句話總結。" in md


def test_header_escapes_leading_hash_in_title():
    md = _render_header(_meta(title="# 警告"), _summary([_chapter(1)]))
    assert "# \\#" in md


def test_meta_missing_id_raises():
    with pytest.raises(RenderError):
        render_markdown(_summary([_chapter(1)]), {"title": "x"})


# ── render_markdown ───────────────────────────────────────

def test_auto_provenance_has_warning(tmp_path):
    expected = _provenance_warning("auto")
    assert expected is not None
    out = render_markdown(
        _summary([_chapter(1)], provenance="auto"),
        _meta(),
        outdir=tmp_path,
    )
    content = out.read_text(encoding="utf-8")
    assert expected in content


def test_manual_provenance_no_warning(tmp_path):
    out = render_markdown(
        _summary([_chapter(1)], provenance="manual"),
        _meta(),
        outdir=tmp_path,
    )
    content = out.read_text(encoding="utf-8")
    assert "⚠️" not in content
    assert out.name == f"{slugify('你好，YouTube：測試 / 標題')}.md"


def test_no_image_links_in_md(tmp_path):
    out = render_markdown(
        _summary([_chapter(1), _chapter(2)]),
        _meta(),
        outdir=tmp_path,
    )
    content = out.read_text(encoding="utf-8")
    assert "![" not in content
    assert out.exists()


def test_markdown_signature():
    """md 的簽章包含 langs 參數。"""
    import inspect

    from youtube_summary.render_md import render_markdown

    params = list(inspect.signature(render_markdown).parameters)
    assert "langs" in params, f"render_markdown 缺 langs 參數：{params}"
