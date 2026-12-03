"""逐字稿原文只在附錄，不在正文。

2026-12-02：原本在 tests/test_three_renderers_align.py，該檔因「移除抽幀」
整檔被刪，但這一條與抽幀無關，補回來。

PDF 現在輸出逐字稿附錄（見 tests/test_transcript_pdf.py），所以這裡不再
斷言「逐字稿完全不出現」；改為守「正文不含逐字稿，只在附錄出現」。

守的突變：render_pdf 把 transcript 原文塞進章節正文，或附錄缺失。
"""


from youtube_summary.render_pdf import render_pdf


def _meta():
    return {"id": "vid1", "title": "測試標題", "channel": "ch",
            "duration": 100.0, "lang": "zh-Hant"}


def _summary():
    return {
        "overall": "總結",
        "provenance": "manual",
        "chapters": [{
            "index": 0, "title": "第一章", "start": 0.0, "end": 100.0,
            "text": "第一章摘要。",
            "text_timed": "[00:00:00] 逐字稿原文不該出現在輸出裡\n"
                          "[00:00:10] 第二段逐字稿原文",
            "zh": "第一章摘要。", "en": None,
        }],
    }


def _pdf_text(tmp_path):
    pdf = render_pdf(_summary(), _meta(), outdir=tmp_path)
    import subprocess
    out = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0
    return out.stdout


def test_no_transcript_in_body(tmp_path):
    """逐字稿原文不得出現在正文章節，只能出現在附錄。

    正文頁（逐字稿附錄標題之前）不得含「第二段逐字稿原文」。
    """
    txt = _pdf_text(tmp_path)
    pages = txt.split("\f")
    # 找到附錄開始的頁面（含「逐字稿」標題的那一頁）
    appendix_idx = None
    for i, page in enumerate(pages):
        if "逐字稿" in page:
            appendix_idx = i
            break
    assert appendix_idx is not None, "PDF 應含逐字稿附錄標題"
    body = "\f".join(pages[:appendix_idx])
    assert "第二段逐字稿原文" not in body, "正文不得含逐字稿原文"
    appendix = "\f".join(pages[appendix_idx:])
    assert "第二段逐字稿原文" in appendix, "逐字稿原文應出現在附錄"
