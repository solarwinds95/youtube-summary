"""測試 render_pdf（ticket 09）。

Seam 3/4/5：純字串測試，不需要真的產 PDF。
Seam 2：純字串測試 + 檢查關鍵 CSS。
Seam 1：真的要產 PDF，用 tmp_path，驗檔案大小與 pdftotext。
"""

import re
import subprocess
from pathlib import Path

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
        "title": f"第 {idx} 章",
        "start": float((idx - 1) * 60),
        "end": float(idx * 60),
        "text": "逐字稿內容",
        "zh": f"第 {idx} 章的中文摘要。",
        "en": None,
        "lang": lang,
    }
    ch.update(overrides)
    return ch


def _summary(chapters, provenance="manual", overall="這是整體一句話總結。"):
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


# ── Seam 4：_render_toc ─────────────────────────────────

def test_toc_item_count_matches_chapters():
    chapters = [_chapter(1), _chapter(2), _chapter(3)]
    html = _render_toc(chapters)
    assert html.count('href="#ch-') == 3


def test_toc_links_point_to_ch_ids():
    chapters = [_chapter(1), _chapter(2)]
    toc_html = _render_toc(chapters)
    chapter_html = "".join(
        _render_chapter_pair(dict(c)) for c in chapters
    )
    full = toc_html + chapter_html
    assert 'href="#ch-01"' in full and 'id="ch-01"' in full
    assert 'href="#ch-02"' in full and 'id="ch-02"' in full


def test_toc_lists_all_chapters_when_over_ten():
    chapters = [_chapter(i) for i in range(1, 13)]
    html = _render_toc(chapters)
    assert html.count('href="#ch-') == 12
    assert 'href="#ch-12"' in html


# ── Seam 5：_render_chapter_pair ────────────────────────

def test_chapter_single_column_when_en_is_none():
    html = _render_chapter_pair(_chapter(1))
    assert 'class="zh"' in html
    assert 'class="en"' not in html
    assert "第 1 章的中文摘要" in html


def test_chapter_two_columns_when_en_present():
    ch = _chapter(1, en="English chapter summary.")
    html = _render_chapter_pair(ch)
    assert 'class="zh"' in html
    assert 'class="en"' in html
    assert "第 1 章的中文摘要" in html
    assert "English chapter summary." in html


def test_chapter_with_frame_contains_img():
    ch = dict(_chapter(1), frames=["/Volumes/x/frames/ch01.jpg"])
    html = _render_chapter_pair(ch)
    assert '<img' in html
    assert "file://" in html


def test_chapter_renders_every_frame_with_its_note():
    """一章多張圖：每張都要出現，且說明緊接在它所屬的圖之後。

    需求變更：舊契約每章只顯示第一張，導致說明條數（3）與圖（1）對不上。
    變異保護：若把 frames 迴圈改回只取第一張，第二張圖與第二條說明都不見。
    """
    ch = dict(_chapter(1),
              frames=["/Volumes/x/a.jpg", "/Volumes/x/b.jpg"])
    html = _render_chapter_pair(ch, descriptions=["說明一。", "說明二。"])

    assert html.count("<img") == 2, f"只渲染了 {html.count('<img')} 張"
    assert html.index("a.jpg") < html.index("說明一。"), "說明一不在圖一之後"
    assert html.index("b.jpg") < html.index("說明二。"), "說明二不在圖二之後"


def test_chapter_without_frames_keeps_notes():
    """沒有圖但有說明時，說明不能被丟掉（--no-frames 或抽幀全失敗）。"""
    html = _render_chapter_pair(_chapter(1), descriptions=["只有說明。"])
    assert "只有說明。" in html


def test_chapter_without_frame_no_img():
    html = _render_chapter_pair(_chapter(1))
    assert "<img" not in html


# ── Seam 2：_build_html ─────────────────────────────────

def test_build_html_has_doctype_and_css():
    html = _build_html(_summary([_chapter(1)]), _meta())
    assert "<!DOCTYPE html>" in html
    assert "<style>" in html
    assert "display: table" in html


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
        _meta(),
        frames=None,
        outdir=tmp_path,
    )
    assert out.exists()
    assert out.is_absolute()
    assert out.stat().st_size > 0


def test_render_pdf_extractable_text(tmp_path):
    chapters = [_chapter(1), _chapter(2)]
    out = render_pdf(
        _summary(chapters),
        _meta(),
        frames=None,
        outdir=tmp_path,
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
            {"title": "x"},
            frames=None,
            outdir="/tmp",
        )


def test_render_pdf_empty_chapters_raises(tmp_path):
    with pytest.raises(PDFError):
        render_pdf(
            _summary([]),
            _meta(),
            frames=None,
            outdir=tmp_path,
        )


def test_toc_has_page_numbers(tmp_path: Path) -> None:
    """目錄每一項後面都要有頁碼（殺手：空 span 會讓這條紅）。"""
    from youtube_summary.render_pdf import render_pdf

    meta = {"id": "toc1", "title": "目錄測試", "channel": "ch",
            "duration": 300.0, "lang": "zh-Hant"}
    summary = {"overall": "總結", "provenance": "manual", "chapters": [
        {"index": i, "title": f"章節{i+1}", "start": i*100.0, "end": (i+1)*100.0,
         "text": "x", "zh": f"第{i+1}章摘要。", "en": None} for i in range(3)]}
    pdf = render_pdf(summary, meta, None, tmp_path)
    try:
        out = subprocess.run(["pdftotext", "-layout", str(pdf), "-"],
                              capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        pytest.fail("pdftotext 超過 120 秒未回應，可能已掛住")
    page2 = out.stdout.split("\f")[1]
    for title in ("章節1", "章節2", "章節3"):
        idx = page2.find(title)
        assert idx >= 0, f"目錄找不到 {title}"
        eol = page2.find("\n", idx)
        if eol == -1:
            eol = len(page2)
        rest = page2[idx + len(title):eol]
        assert re.search(r"\d", rest), f"{title} 後面沒有頁碼：{rest!r}"
