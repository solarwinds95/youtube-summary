"""測試 render_pdf（ticket 09）。

Seam 3/4/5：純字串測試，不需要真的產 PDF。
Seam 2：純字串測試 + 檢查關鍵 CSS。
Seam 1：真的要產 PDF，用 tmp_path，驗檔案大小與 pdftotext。
"""

import subprocess

import pytest

from youtube_summary.render_pdf import (
    PDFError,
    _build_html,
    _render_chapter_pair,
    _render_cover,
    _render_toc,
    render_pdf,
)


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


# ── Seam 3：_render_cover ───────────────────────────────

def test_cover_contains_title_and_metadata():
    html = _render_cover(_meta(), None)
    assert "你好，YouTube" in html
    assert "測試頻道" in html
    assert "01:01:40" in html or "章節數：3" in html
    assert "逐字稿來源" in html


def test_cover_title_is_html_escaped():
    html = _render_cover(_meta(title="A & B <script>"), None)
    assert "&amp;" in html
    assert "&lt;script&gt;" in html


def test_cover_no_thumbnail_no_img_tag():
    html = _render_cover(_meta(), None)
    assert "<img" not in html


def test_cover_thumbnail_uses_file_url(tmp_path):
    thumb = tmp_path / "thumb.jpg"
    thumb.write_bytes(b"fake-image")
    html = _render_cover(_meta(), str(thumb))
    assert '<img' in html
    assert "file://" in html


def test_cover_overall_dict_reads_main_lang():
    """overall 為 dict 時，取主語言 zh-TW。"""
    html = _render_cover(_meta(), None,
                         overall={"zh-TW": "封面總結。", "en": "Cover summary."})
    assert "封面總結" in html
    assert "Cover summary" not in html


def test_build_html_passes_main_lang_overall_to_cover():
    """_build_html 必須把 overall 的「主語言字串」傳給封面，不是 str(dict)。

    守的突變：把 `overall=_overall_main` 改回
    `overall=str(summary.get("overall", "") or "")` → 本測試必紅。

    實際 bug（2026-12-08 抓到）：T5 改了 _render_cover 支援 dict，
    但呼叫端仍 str(dict)，PDF 封面輸出 "{'zh-TW': '總結'}" 殘骸，
    pdftotext 讀得到、人看不下去。
    """
    from youtube_summary.render_pdf import _build_html

    summary = {
        "provenance": "manual",
        "overall": {"zh-TW": "封面總結。", "en": "Cover summary."},
        "chapters": [_chapter(1)],
    }
    html = _build_html(summary, _meta())
    # 注意：_escape 會把 ' 轉成 &#x27;，所以要檢查「有沒有 zh-TW 這個鍵名」，
    # 不是檢查原始字串。用 escape 後的實際輸出比對。
    assert "zh-TW" not in html.split("cover-overall")[1][:200], \
        "封面收到 str(dict) 殘骸（dict 的鍵名跑進輸出）"
    assert '<p class="cover-overall">封面總結。</p>' in html, \
        f"封面應只輸出主語言文字，實際：{html.split('cover-overall')[1][:200]!r}"


# ── Seam 4：_render_toc ─────────────────────────────────

def test_toc_item_count_matches_chapters():
    chapters = [_chapter(1), _chapter(2), _chapter(3)]
    html = _render_toc(chapters, main_lang="zh-TW")
    assert html.count('href="#ch-') == 3


def test_toc_links_point_to_ch_ids():
    chapters = [_chapter(1), _chapter(2)]
    toc_html = _render_toc(chapters, main_lang="zh-TW")
    chapter_html = "".join(
        _render_chapter_pair(dict(c), langs=["zh-TW"]) for c in chapters
    )
    full = toc_html + chapter_html
    assert 'href="#ch-01"' in full and 'id="ch-01"' in full
    assert 'href="#ch-02"' in full and 'id="ch-02"' in full


def test_toc_lists_all_chapters_when_over_ten():
    chapters = [_chapter(i) for i in range(1, 13)]
    html = _render_toc(chapters, main_lang="zh-TW")
    assert html.count('href="#ch-') == 12
    assert 'href="#ch-12"' in html


# ── Seam 5：_render_chapter_pair ────────────────────────

def test_chapter_single_column_when_en_is_none():
    """沒有譯文時，只有 zh 段，無 translation div。"""
    html = _render_chapter_pair(_chapter(1), langs=["zh-TW"])
    assert 'class="zh"' in html
    assert 'class="translation"' not in html
    assert "第 1 章的中文摘要" in html


def test_chapter_two_columns_when_en_present():
    """有譯文時，輸出 translation div（堆疊佈局，無 .row）。"""
    ch = _chapter(1,
                  title={"zh-TW": "第 1 章", "en": "Chapter One"},
                  body={"zh-TW": "第 1 章的中文摘要。", "en": "English chapter summary."})
    html = _render_chapter_pair(ch, langs=["zh-TW", "en"])
    assert 'class="zh"' in html
    assert 'class="translation" lang="en"' in html
    assert "第 1 章的中文摘要" in html
    assert "English chapter summary." in html
    assert 'class="row"' not in html


def test_chapter_without_frame_no_img():
    html = _render_chapter_pair(_chapter(1), langs=["zh-TW"])
    assert "<img" not in html


# ── Seam 2：_build_html ─────────────────────────────────

def test_build_html_has_doctype_and_css():
    html = _build_html(_summary([_chapter(1)]), _meta())
    assert "<!DOCTYPE html>" in html
    assert "<style>" in html


def test_build_html_no_flex():
    html = _build_html(_summary([_chapter(1)]), _meta())
    assert "display: flex" not in html


def test_build_html_chapter_section_count():
    chapters = [_chapter(1), _chapter(2), _chapter(3)]
    html = _build_html(_summary(chapters), _meta())
    assert html.count('<section class="chapter"') == 3


# ── Seam 1：render_pdf（真的產 PDF）────────────────────

def test_render_pdf_produces_file(tmp_path):
    chapters = [_chapter(1), _chapter(2)]
    out = render_pdf(
        _summary(chapters),
        _meta(), outdir=tmp_path,
    )
    assert out.exists()
    assert out.is_absolute()
    assert out.stat().st_size > 0


def test_render_pdf_extractable_text(tmp_path):
    chapters = [_chapter(1), _chapter(2)]
    out = render_pdf(
        _summary(chapters),
        _meta(), outdir=tmp_path,
    )
    try:
        result = subprocess.run(
            ["pdftotext", str(out), "-"],
            capture_output=True, text=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("pdftotext 超過 120 秒未回應，可能已掛住")
    assert result.returncode == 0
    assert "你好，YouTube" in result.stdout


def test_render_pdf_meta_missing_id_raises():
    with pytest.raises(PDFError):
        render_pdf(
            _summary([_chapter(1)]),
            {"title": "x"}, outdir="/tmp",
        )


def test_render_pdf_empty_chapters_raises(tmp_path):
    with pytest.raises(PDFError):
        render_pdf(
            _summary([]),
            _meta(), outdir=tmp_path,
        )
