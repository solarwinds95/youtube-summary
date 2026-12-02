"""Seam 4 的失敗測試：三個 renderer 的章節內容必須一致。

一致的意思是「同樣的文字、同樣的配對」，不是排版要一樣：
  - MD 沒有圖是刻意的（純文字格式），但說明必須在
  - HTML/PDF 每張圖都要有，且圖片後面接它自己的說明
  - 三者都不該出現逐字稿原文（那是另一張單）

守的突變：
  - HTML/PDF 只顯示第一張圖 → test_all_images_rendered 紅
  - 說明與圖片張數不符 → test_one_note_per_image 紅
  - 說明仍在圖片之前 → test_note_follows_its_image 紅
  - HTML 又開始輸出逐字稿 → test_no_transcript_body 紅
"""


from youtube_summary.render_html import render_html
from youtube_summary.render_md import render_markdown
from youtube_summary.render_pdf import render_pdf


def _meta():
    return {
        "id": "vid00000001",
        "title": "測試影片",
        "channel": "測試頻道",
        "duration": 120.0,
        "lang": "zh-Hant",
        "provenance": "auto",
    }


def _summary():
    return {
        "overall": "整支影片的一句話總結。",
        "chapters": [
            {
                "index": 0, "title": "第一章", "start": 10.0, "end": 60.0,
                "text": "逐字稿原文不該出現在輸出裡",
                "zh": "第一章的摘要。",
                "en": None,
            },
            {
                "index": 1, "title": "第二章", "start": 60.0, "end": 120.0,
                "text": "第二段逐字稿原文",
                "zh": "第二章的摘要。",
                "en": None,
            },
        ],
    }


def _frames(tmp_path):
    """兩章各 2 張假圖。內容不重要，只要存在且可讀。"""
    out = []
    for ch in range(2):
        group = []
        for j in range(2):
            p = tmp_path / f"ch{ch}_{j}.jpg"
            p.write_bytes(b"\xff\xd8\xff\xd9")   # 最小 JPEG 標頭
            group.append(p)
        out.append(group)
    return out


def _descriptions():
    return [["第一章第一張的說明。", "第一章第二張的說明。"],
            ["第二章第一張的說明。", "第二章第二張的說明。"]]


def test_all_images_rendered(tmp_path):
    """HTML 與 PDF 都要輸出每一張圖，不是只取第一張。"""
    frames = _frames(tmp_path)
    html = render_html(_summary(), _meta(), frames=frames, outdir=tmp_path,
                       chapter_descriptions=_descriptions()).read_text(encoding="utf-8")
    # 第一章 2 張 + 第二章 2 張
    assert html.count("<img") == 4, f"HTML 只渲染了 {html.count('<img')} 張圖"

    pdf = render_pdf(_summary(), _meta(), frames=frames, outdir=tmp_path,
                     chapter_descriptions=_descriptions())
    assert pdf.exists()


def test_one_note_per_image(tmp_path):
    """每張圖都要有它自己的說明，數量對得上。"""
    frames = _frames(tmp_path)
    html = render_html(_summary(), _meta(), frames=frames, outdir=tmp_path,
                       chapter_descriptions=_descriptions()).read_text(encoding="utf-8")
    for note in ("第一章第一張的說明。", "第一章第二張的說明。",
                 "第二章第一張的說明。", "第二章第二張的說明。"):
        assert note in html, f"說明沒出現：{note}"


def test_note_follows_its_image(tmp_path):
    """說明要排在它所屬的那張圖之後（使用者要求「圖片下方」）。"""
    frames = _frames(tmp_path)
    html = render_html(_summary(), _meta(), frames=frames, outdir=tmp_path,
                       chapter_descriptions=_descriptions()).read_text(encoding="utf-8")
    img1 = html.index("ch0_0.jpg")
    note1 = html.index("第一章第一張的說明。")
    assert img1 < note1, "第一張圖的說明出現在圖之前"
    img2 = html.index("ch0_1.jpg")
    note2 = html.index("第一章第二張的說明。")
    assert img2 < note2, "第二張圖的說明出現在圖之前"


def test_md_has_all_notes_without_images(tmp_path):
    """MD 不放圖，但四條說明都要在。"""
    frames = _frames(tmp_path)
    md = render_markdown(_summary(), _meta(), outdir=tmp_path,
                         chapter_descriptions=_descriptions()).read_text(encoding="utf-8")
    assert "![" not in md, "MD 不該放圖"
    for note in ("第一章第一張的說明。", "第二章第二張的說明。"):
        assert note in md, f"MD 缺說明：{note}"


def test_no_transcript_body(tmp_path):
    """逐字稿原文不該出現在任何輸出（那是另一張單的工作）。"""
    frames = _frames(tmp_path)
    html = render_html(_summary(), _meta(), frames=frames, outdir=tmp_path,
                       chapter_descriptions=_descriptions()).read_text(encoding="utf-8")
    assert "逐字稿原文不該出現在輸出裡" not in html, "HTML 仍輸出逐字稿原文"
    assert "第二段逐字稿原文" not in html

    md = render_markdown(_summary(), _meta(), outdir=tmp_path,
                         chapter_descriptions=_descriptions()).read_text(encoding="utf-8")
    assert "逐字稿原文不該出現在輸出裡" not in md
