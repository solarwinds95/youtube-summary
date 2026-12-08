"""測試 render_html（ticket 12）。純字串處理，不開瀏覽器。"""


import pytest

from youtube_summary.render_html import (
    RenderError,
    _escape_html,
    _fmt_iso_duration,
    _build_head,
    _build_chapter_section,
    _build_toc,
    _build_css,
    render_html,
)


# ── Seam 1: _escape_html ────────────────────

def test_escape_html_lt():
    assert _escape_html("<script>") == "&lt;script&gt;"


def test_escape_html_quote():
    assert _escape_html('x"y') == "x&quot;y"


def test_escape_html_amp():
    assert _escape_html("&") == "&amp;"


def test_escape_html_cjk_preserved():
    assert _escape_html("標題：測試") == "標題：測試"


def test_escape_html_all_five():
    assert _escape_html('<a href="x">&</a>') == (
        "&lt;a href=&quot;x&quot;&gt;&amp;&lt;/a&gt;"
    )


# ── Seam 2: _fmt_iso_duration ───────────────

def test_fmt_iso_duration_seconds_only():
    assert _fmt_iso_duration(63) == "PT1M3S"


def test_fmt_iso_duration_with_hours():
    assert _fmt_iso_duration(3723) == "PT1H2M3S"


def test_fmt_iso_duration_zero():
    assert _fmt_iso_duration(0) == "PT0S"


def test_fmt_iso_duration_exact_minute():
    assert _fmt_iso_duration(120) == "PT2M0S"


# ── Seam 3: _build_head ───────────────────

def test_build_head_has_charset():
    head = _build_head(
        {"id": "v1", "title": "標題"},
        {"overall": {"zh-TW": "總結。"}, "chapters": []},
    )
    assert 'charset="utf-8"' in head


def test_build_head_has_viewport():
    head = _build_head(
        {"id": "v1", "title": "標題"},
        {"overall": {"zh-TW": "總結。"}, "chapters": []},
    )
    assert 'name="viewport" content=' in head
    # viewport 內容不可為空（M1 檢查點）
    assert 'content="width=device-width, initial-scale=1"' in head


def test_build_head_title_escaped():
    meta = {"id": "v1", 'title': '<script>alert(1)</script>'}
    head = _build_head(meta, {"overall": "總結。", "chapters": []})
    assert "&lt;script&gt;" in head
    assert "<script" not in head


def test_build_head_description():
    meta = {"id": "v1", "title": "標題"}
    summary = {"overall": {"zh-TW": "這是總結。"}, "chapters": []}
    head = _build_head(meta, summary)
    assert 'name="description"' in head
    assert "content=\"這是總結。\"" in head


def test_build_head_og_tags():
    meta = {"id": "v1", "title": "標題"}
    summary = {"overall": {"zh-TW": "這是總結。"}, "chapters": []}
    head = _build_head(meta, summary)
    assert 'property="og:title"' in head
    assert 'property="og:description"' in head


def test_build_head_lang_not_included():
    # _build_head only builds <head> content, lang is on <html>
    head = _build_head(
        {"id": "v1", "title": "標題"},
        {"overall": {"zh-TW": "總結。"}, "chapters": []},
    )
    assert "<html" not in head


# ── Seam 4: _build_chapter_section ────────

def test_build_chapter_section_has_h2():
    chapter = {
        "index": 0, "title": {"zh-TW": "第一章"}, "body": {"zh-TW": "第一章摘要。"},
        "start": 0.0, "end": 83.0,
        "text": "...", "lang": "zh",
    }
    section = _build_chapter_section(chapter, 1)
    assert '<section id="ch-01">' in section
    assert "<h2>第一章</h2>" in section


def test_build_chapter_section_has_time_element():
    chapter = {
        "index": 0, "title": {"zh-TW": "第一章"}, "body": {"zh-TW": "第一章摘要。"},
        "start": 83.0, "end": 200.0,
        "text": "...", "lang": "zh",
    }
    section = _build_chapter_section(chapter, 1)
    assert '<time datetime="PT1M23S">' in section
    # 顯示文字是人類可讀格式，不是 ISO duration
    assert "1:23" in section or "01:23" in section


def test_build_chapter_section_no_en_for_chinese():
    """閘門已移除：中文章節若無譯文，不輸出 translation div。"""
    chapter = {
        "index": 0, "title": {"zh-TW": "第一章"}, "body": {"zh-TW": "第一章摘要。"},
        "start": 0.0, "end": 83.0,
        "text": "...", "lang": "zh",
    }
    section = _build_chapter_section(chapter, 1)
    assert '<div class="translation"' not in section


def test_build_chapter_section_has_en_for_non_chinese():
    chapter = {
        "index": 0, "title": {"zh-TW": "第一章", "en": "Chapter One"},
        "body": {"zh-TW": "第一章摘要。", "en": "Chapter one summary."},
        "start": 0.0, "end": 83.0,
        "text": "...", "lang": "en",
    }
    section = _build_chapter_section(chapter, 1, langs=["zh-TW", "en"])
    assert '<div class="translation" lang="en">' in section


# ── Seam 5: _build_toc ────────────────────

def test_build_toc_item_count_matches_chapters():
    chapters = [
        {"index": 0, "title": {"zh-TW": "第一章"}, "start": 0.0, "end": 60.0,
         "text": "...", "lang": "zh"},
        {"index": 1, "title": {"zh-TW": "第二章"}, "start": 60.0, "end": 120.0,
         "text": "...", "lang": "zh"},
    ]
    toc = _build_toc(chapters, main_lang="zh-TW")
    assert toc.count('href="#ch-') == 2


def test_build_toc_has_correct_hrefs():
    chapters = [
        {"index": 0, "title": {"zh-TW": "第一章"}, "start": 0.0, "end": 60.0,
         "text": "...", "lang": "zh"},
        {"index": 1, "title": {"zh-TW": "第二章"}, "start": 60.0, "end": 120.0,
         "text": "...", "lang": "zh"},
    ]
    toc = _build_toc(chapters, main_lang="zh-TW")
    assert 'href="#ch-01"' in toc
    assert 'href="#ch-02"' in toc


def test_build_toc_no_target_counter():
    chapters = [
        {"index": 0, "title": {"zh-TW": "第一章"}, "start": 0.0, "end": 60.0,
         "text": "...", "lang": "zh"},
    ]
    toc = _build_toc(chapters, main_lang="zh-TW")
    assert "target-counter" not in toc


# ── Seam 6: _build_css ────────────────────

def test_build_css_has_768_breakpoint():
    css = _build_css()
    assert "@media (max-width: 768px)" in css


def test_build_css_has_1200_breakpoint():
    css = _build_css()
    assert "@media (min-width: 1200px)" in css


def test_build_css_has_dark_mode():
    css = _build_css()
    assert "@media (prefers-color-scheme: dark)" in css


def test_build_css_has_sticky():
    css = _build_css()
    assert "position: sticky" in css


def test_build_css_no_display_table():
    css = _build_css()
    assert "display: table" not in css


def test_build_css_no_script():
    css = _build_css()
    assert "<script" not in css


# ── Seam 7: render_html ───────────────

def _meta_full(**overrides):
    base = {
        "id": "h1",
        "title": "測試標題",
        "channel": "測試頻道",
        "duration": 3723.0,
        "lang": "zh-Hant",
    }
    base.update(overrides)
    return base


def _summary_full(chapters=None, overall="這是一句話總結。"):
    if chapters is None:
        chapters = [
            {"index": 0, "title": {"zh-TW": "第一章"}, "body": {"zh-TW": "第一章摘要。"},
             "start": 0.0, "end": 83.0,
             "text": "x", "lang": "zh-Hant"},
            {"index": 1, "title": {"zh-TW": "第二章"}, "body": {"zh-TW": "第二章摘要。"},
             "start": 83.0, "end": 200.0,
             "text": "y", "lang": "zh-Hant"},
        ]
    if isinstance(overall, str):
        overall = {"zh-TW": overall}
    return {"chapters": chapters, "provenance": "auto", "overall": overall}


def test_render_html_creates_file(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    assert p.exists()
    assert p.stat().st_size > 2048


def test_render_html_has_doctype(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert txt.startswith("<!DOCTYPE html>")


def test_render_html_has_lang(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert 'lang="zh-Hant"' in txt


def test_render_html_has_article(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert "<article>" in txt


def test_render_html_section_count_matches_chapters(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert txt.count('<section id="ch-') == len(summary["chapters"])


def test_render_html_no_script(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert "<script" not in txt


def test_render_html_empty_chapters_raises(tmp_path):
    meta = _meta_full()
    summary = {"chapters": [], "provenance": "auto", "overall": {"zh-TW": "總結。"}}
    with pytest.raises(RenderError):
        render_html(summary, meta, outdir=tmp_path)


def test_render_html_missing_id_raises(tmp_path):
    meta = {"title": "無 ID"}
    summary = _summary_full()
    with pytest.raises(RenderError):
        render_html(summary, meta, outdir=tmp_path)


def test_render_html_title_escaped(tmp_path):
    meta = _meta_full(title='<script>alert(1)</script> 標題')
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert "&lt;script&gt;" in txt
    assert "<script" not in txt


def test_render_html_has_dark_mode_css(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert "@media (prefers-color-scheme: dark)" in txt


def test_render_html_has_breakpoints(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert "@media (max-width: 768px)" in txt
    assert "@media (min-width: 1200px)" in txt


def test_render_html_has_viewport(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert 'name="viewport"' in txt


def test_render_html_has_description(tmp_path):
    meta = _meta_full()
    summary = _summary_full(overall="這是總結內容。")
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert 'name="description"' in txt
    assert "這是總結內容。" in txt


def test_render_html_has_og_title(tmp_path):
    meta = _meta_full()
    summary = _summary_full()
    p = render_html(summary, meta, outdir=tmp_path)
    txt = p.read_text(encoding="utf-8")
    assert 'property="og:title"' in txt


def test_css_has_explicit_background():
    """基礎樣式必須明寫 background（不可依賴瀏覽器預設）。"""
    from youtube_summary.render_html import _build_css
    css = _build_css()
    # body 的基礎規則要含 background
    import re
    m = re.search(r"body\s*\{[^}]*\}", css)
    assert m, "找不到 body 基礎規則"
    assert "background" in m.group(0), f"body 基礎規則沒有 background：{m.group(0)}"


def test_desktop_two_column_order(tmp_path):
    """1200px 兩欄：nav 必須用 order 或 DOM 順序排在 article 之前。"""
    from youtube_summary.render_html import _build_css
    css = _build_css()
    # 1200px 媒體查詢區塊要含 order 或 flex-direction
    idx = css.find("min-width: 1200px")
    assert idx != -1, "缺少 min-width: 1200px 媒體查詢"
    block = css[idx:]
    end = block.find("}")
    desktop_block = block[:end + 1]
    assert ("order" in css or "flex-direction" in desktop_block), (
        f"兩欄順序沒有明確控制：{desktop_block!r}"
    )
