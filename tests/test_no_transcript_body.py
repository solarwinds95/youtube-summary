"""逐字稿原文不該出現在任何輸出（那是另一張單的工作）。

2026-12-02：原本在 tests/test_three_renderers_align.py，該檔因「移除抽幀」
整檔被刪，但這一條與抽幀無關，補回來。

守的突變：render_html / render_markdown 開始把 transcript 原文塞進輸出。
"""


from youtube_summary.render_html import render_html
from youtube_summary.render_md import render_markdown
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
            "text": "逐字稿原文不該出現在輸出裡",
            "text_timed": "[00:00:00] 逐字稿原文不該出現在輸出裡\n"
                          "[00:00:10] 第二段逐字稿原文",
            "zh": "第一章摘要。", "en": "Chapter one summary.",
        }],
    }


def test_no_transcript_body(tmp_path):
    """逐字稿原文不該出現在任何輸出。"""
    html = render_html(_summary(), _meta(), outdir=tmp_path).read_text(encoding="utf-8")
    assert "逐字稿原文不該出現在輸出裡" not in html, "HTML 仍輸出逐字稿原文"
    assert "第二段逐字稿原文" not in html

    md = render_markdown(_summary(), _meta(), outdir=tmp_path).read_text(encoding="utf-8")
    assert "逐字稿原文不該出現在輸出裡" not in md
    assert "第二段逐字稿原文" not in md

    pdf = render_pdf(_summary(), _meta(), outdir=tmp_path)
    import subprocess
    txt = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True,
                         text=True, timeout=120).stdout
    assert "第二段逐字稿原文" not in txt, "PDF 仍輸出逐字稿原文"
