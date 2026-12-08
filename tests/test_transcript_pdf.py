"""逐字稿附錄（PDF）。

守的突變：
  M1  沒有「逐字稿」標題 → test_pdf_has_transcript_appendix 紅
  M2  章節數不符 → test_transcript_has_all_chapters 紅
  M3  缺 text_timed 時拋錯 → test_handles_missing_text_timed 紅
  M4  時間戳沒拆行 → test_glued_timestamps_are_split 紅
  M5  附錄沒有分頁 → test_appendix_starts_new_page 紅
"""

import subprocess

import pytest

from youtube_summary.render_pdf import render_pdf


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


def _chapter(idx, **overrides):
    ch = {
        "index": idx - 1,
        "title": {"zh-TW": f"第 {idx} 章"},
        "start": float((idx - 1) * 60),
        "end": float(idx * 60),
        "text": "純文字逐字稿",
        "text_timed": f"[00:00:00] 第 {idx} 章第一句\n[00:01:00] 第 {idx} 章第二句",
        "body": {"zh-TW": f"第 {idx} 章的中文摘要。"},
        "zh": f"第 {idx} 章的中文摘要。",
        "en": None,
        "lang": "zh",
    }
    ch.update(overrides)
    return ch


def _summary(chapters, provenance="manual", overall="這是整體一句話總結。"):
    return {"chapters": chapters, "provenance": provenance, "overall": overall}


def _render_pdf_text(tmp_path, summary, meta):
    pdf = render_pdf(summary, meta, outdir=tmp_path)
    try:
        result = subprocess.run(
            ["pdftotext", str(pdf), "-"],
            capture_output=True, text=True, timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("pdftotext 超過 120 秒未回應，可能已掛住")
    assert result.returncode == 0
    return result.stdout


def test_pdf_has_transcript_appendix(tmp_path):
    """M1：沒有「逐字稿」標題，這裡必須紅。"""
    txt = _render_pdf_text(
        tmp_path,
        _summary([_chapter(1), _chapter(2)]),
        _meta(),
    )
    assert "逐字稿" in txt


def test_transcript_has_all_chapters(tmp_path):
    """M2：章節數不符（漏章、多章）必須紅。"""
    txt = _render_pdf_text(
        tmp_path,
        _summary([_chapter(1), _chapter(2), _chapter(3)]),
        _meta(),
    )
    for i in (1, 2, 3):
        assert f"{i:02d}. 第 {i} 章" in txt, f"章節 {i} 缺在逐字稿附錄"


def test_handles_missing_text_timed(tmp_path):
    """M3：缺 text_timed 時應優雅降級用 text，不得拋錯或漏章。"""
    txt = _render_pdf_text(
        tmp_path,
        _summary([_chapter(1, text_timed=None)]),
        _meta(),
    )
    assert "01. 第 1 章" in txt
    assert "純文字逐字稿" in txt


def test_glued_timestamps_are_split(tmp_path):
    """M4：時間戳沒拆行，這裡必須紅。"""
    txt = _render_pdf_text(
        tmp_path,
        _summary([_chapter(1)]),
        _meta(),
    )
    assert "\n[00:01:00]" in txt, "時間戳應各自獨立一行"


def test_appendix_starts_new_page(tmp_path):
    """M5：附錄沒有分頁，這裡必須紅。"""
    txt = _render_pdf_text(
        tmp_path,
        _summary([_chapter(1), _chapter(2)]),
        _meta(),
    )
    pages = txt.split("\f")
    appendix_pages = [p for p in pages if "逐字稿" in p]
    assert appendix_pages, "逐字稿附錄應獨立成頁"
    assert any(p.lstrip().startswith("逐字稿") for p in pages), \
        "逐字稿標題應在新頁開頭"
