"""PDF 的封面必須包含「一句話總結」，與 MD / HTML 一致。

實測發現：`render_pdf.py` 完全沒有引用 `summary["overall"]`，
PDF 缺了 MD 與 HTML 都有的那句總結。使用者要求「三檔內容必須一致」。

守的突變：
  - 拿掉 overall 的渲染 → test_cover_includes_overall 紅
  - overall 為空時硬塞空 <p> → test_empty_overall_omits_paragraph 紅
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from youtube_summary.render_pdf import render_pdf  # noqa: E402


def _meta():
    return {"id": "v1", "title": "測試影片", "channel": "頻道",
            "duration": 600.0, "lang": "zh-Hant"}


def _summary(overall: str):
    return {
        "overall": {"zh-TW": overall},
        "chapters": [{"index": 0, "title": {"zh-TW": "第一章"}, "body": {"zh-TW": "章節摘要內容。"},
                      "start": 0.0, "end": 600.0,
                      "zh": "章節摘要內容。", "en": None}],
    }


def _pdf_text(pdf: Path) -> str:
    r = subprocess.run(["pdftotext", str(pdf), "-"],
                       capture_output=True, text=True)
    return r.stdout


def test_cover_includes_overall(tmp_path):
    marker = "這是全片的一句話總結，必須出現在封面。"
    pdf = render_pdf(_summary(marker), _meta(), outdir=tmp_path)
    text = _pdf_text(pdf)
    assert marker in text, f"PDF 缺 overall：{text[:300]}"


def test_empty_overall_omits_paragraph(tmp_path):
    """overall 是空字串時不要留下空段落。"""
    pdf = render_pdf(_summary(""), _meta(), outdir=tmp_path)
    text = _pdf_text(pdf)
    assert "一句話總結" not in text, "空 overall 不該出現標籤"
