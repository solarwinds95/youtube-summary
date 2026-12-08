"""測試多語 renderer（MD / HTML / PDF），spec §10.1.3。"""

import subprocess


from youtube_summary.render_md import _render_header, _render_chapter
from youtube_summary.render_html import (
    _build_chapter_section,
    _build_toc,
    _build_css,
)
from youtube_summary.render_pdf import (
    _render_cover,
    _render_toc,
    _render_chapter_pair,
    render_pdf,
)
from youtube_summary.render_common import _pick, _clip3
from youtube_summary.langs import LANG_DISPLAY


# ── 夾具 ──────────────────────────────────────────────

def _meta(**overrides):
    base = {
        "id": "vid123",
        "title": "你好，YouTube：測試 / 標題",
        "url": "https://youtube.com/watch?v=vid123",
        "channel": "測試頻道",
        "duration": 3700.0,
        "lang": "zh-Hant",
    }
    base.update(overrides)
    return base


def _chapter(idx, langs=None, **overrides):
    """建立含多語 title/body dict 的章節。"""
    if langs is None:
        langs = ["zh-TW"]
    title_dict = {"zh-TW": f"第 {idx} 章"}
    body_dict = {"zh-TW": f"第 {idx} 章的中文摘要。"}
    for i, lang in enumerate(langs[1:], 1):
        title_dict[lang] = f"第 {idx} 章（{LANG_DISPLAY.get(lang, lang)}）"
        body_dict[lang] = f"第 {idx} 章的{LANG_DISPLAY.get(lang, lang)}摘要。"
    ch = {
        "index": idx - 1,
        "title": title_dict,
        "body": body_dict,
        "start": float((idx - 1) * 60),
        "end": float(idx * 60),
        "text": "逐字稿內容",
        "lang": "zh",
    }
    ch.update(overrides)
    return ch


def _summary(chapters, overall=None):
    if overall is None:
        overall = {"zh-TW": "這是整體一句話總結。"}
    return {"chapters": chapters, "provenance": "manual", "overall": overall}


# ── render_common._pick / _clip3 ──────────────────────

def test_pick_returns_first_non_empty():
    d = {"zh-TW": "中文", "en": "", "de": None}
    assert _pick(d, ["zh-TW", "en", "de"]) == "中文"
    assert _pick(d, ["en", "de"]) == ""
    assert _pick(None, ["zh-TW"]) == ""


def test_clip3_limits_to_three_lines():
    text = "\n".join([f"第 {i} 行" for i in range(1, 6)])
    assert _clip3(text) == "第 1 行\n第 2 行\n第 3 行"
    assert _clip3("單行") == "單行"


# ── MD 測試 ───────────────────────────────────────────

def test_md_single_lang_no_labels():
    """只有一種語言時，不輸出任何譯文標籤。"""
    md = _render_chapter(_chapter(1, langs=["zh-TW"]), 1)
    assert "**English**" not in md
    assert "第 1 章" in md


def test_md_three_langs_order_follows_out_langs():
    """三種語言時，順序跟隨 langs。"""
    md = _render_chapter(_chapter(1, langs=["zh-TW", "en", "de"]), 1,
                         langs=["zh-TW", "en", "de"])
    # zh-TW 段在最前（無標籤）
    assert md.index("第 1 章") < md.index("**English**")
    # English 在 de 之前
    assert md.index("**English**") < md.index("**Deutsch**")


def test_md_missing_translation_section_omitted():
    """缺譯文的語言整段跳過。"""
    ch = _chapter(1, langs=["zh-TW", "en"])
    # 移除 en 的譯文
    ch["body"]["en"] = ""
    md = _render_chapter(ch, 1, langs=["zh-TW", "en"])
    assert "**English**" not in md


def test_md_overall_clipped_to_three_lines():
    """overall 被截斷為 3 行。"""
    long_overall = {"zh-TW": "\n".join([f"第 {i} 行" for i in range(1, 6)])}
    summary = _summary([_chapter(1)], overall=long_overall)
    md = _render_header(_meta(), summary, langs=["zh-TW"])
    assert "第 4 行" not in md
    assert "第 5 行" not in md


# ── HTML 測試 ────────────────────────────────────────

def test_html_translation_div_has_lang_attr():
    """譯文 div 有 lang 屬性。"""
    section = _build_chapter_section(
        _chapter(1, langs=["zh-TW", "en"]), 1,
        langs=["zh-TW", "en"],
    )
    assert '<div class="translation" lang="en">' in section


def test_html_primary_lang_has_no_translation_div():
    """主語言段沒有 translation div。"""
    section = _build_chapter_section(
        _chapter(1, langs=["zh-TW", "en"]), 1,
        langs=["zh-TW", "en"],
    )
    # 主語言段不該有 lang="zh-TW" 的 translation div
    assert '<div class="translation" lang="zh-TW">' not in section


def test_html_toc_uses_main_lang_title_only():
    """目錄只列主語言標題。"""
    toc = _build_toc(
        [_chapter(1, langs=["zh-TW", "en"]), _chapter(2, langs=["zh-TW", "de"])],
        main_lang="zh-TW",
    )
    assert toc.count("第 1 章") == 1
    assert "（English）" not in toc


def test_html_css_translation_class_uses_css_vars():
    """.translation CSS 規則使用 CSS 變數，不硬編碼顏色。"""
    css = _build_css()
    assert ".translation" in css
    assert "var(--line)" in css
    assert "var(--fg-muted)" in css
    assert "#ddd" not in css
    assert "#666" not in css


# ── PDF 測試 ────────────────────────────────────────

def test_pdf_contains_translated_text_via_pdftotext(tmp_path):
    """真的產 PDF 再用 pdftotext 讀出譯文。"""
    chapters = [
        _chapter(1, langs=["zh-TW", "en"]),
        _chapter(2, langs=["zh-TW", "de"]),
    ]
    summary = _summary(chapters)
    pdf_path = render_pdf(summary, _meta(), outdir=tmp_path,
                          langs=["zh-TW", "en", "de"])
    assert pdf_path.exists()

    result = subprocess.run(
        ["pdftotext", str(pdf_path), "-"],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0
    text = result.stdout
    # 譯文應出現在 PDF 文字中
    assert "Chapter" in text or "english" in text.lower() or "Deutsch" in text


def test_pdf_stacked_no_row_table():
    """PDF 章節是堆疊佈局，沒有 .row 雙欄表格。"""
    html = _render_chapter_pair(
        {"index": 0, "title": {"zh-TW": "第一章"}, "body": {"zh-TW": "摘要。"},
         "start": 0.0, "end": 60.0},
        langs=["zh-TW"],
    )
    assert 'class="row"' not in html
    assert '<div class="zh">' in html


def test_pdf_keeps_toc_page():
    """PDF 保留目錄頁（_render_toc 呼叫未被刪）。"""
    chapters = [_chapter(1), _chapter(2)]
    html = _render_toc(chapters, main_lang="zh-TW")
    assert "目錄" in html
    assert 'href="#ch-01"' in html


def test_pdf_overall_reads_main_lang_dict():
    """PDF 封面的 overall 從 dict 取主語言。"""
    html = _render_cover(
        {"id": "v1", "title": "T"},
        None,
        overall={"zh-TW": "封面總結。", "en": "Cover summary."},
    )
    assert "封面總結" in html
    assert "Cover summary" not in html


def test_pdf_overall_accepts_string():
    """overall 為字串時也能正常處理（向後相容）。"""
    html = _render_cover(
        {"id": "v1", "title": "T"},
        None,
        overall="字串總結。",
    )
    assert "字串總結" in html
