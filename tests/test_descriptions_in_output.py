"""畫面描述真的寫進三種輸出（md、html、pdf 的中間 HTML）。

不 stub renderer：這裡跑的是真的 render_markdown / render_html / _build_html。
守 M1：拿掉 render_md 的 chapter_descriptions 區塊，test_descriptions_in_md 必須紅。
"""

from youtube_summary.render_html import render_html
from youtube_summary.render_md import render_markdown
from youtube_summary.render_pdf import _build_html

SUMMARY = {
    "chapters": [
        {"index": 0, "title": "第一章", "start": 0, "end": 10, "zh": "摘要甲"},
        {"index": 1, "title": "第二章", "start": 10, "end": 20, "zh": "摘要乙"},
    ],
    "overall": "整體",
    "provenance": "manual",
}
META = {"id": "x", "title": "t", "duration": 20.0,
        "webpage_url": "u", "uploader": "u"}
# 第一章兩則描述；第二章沒有。第二章不能抄到第一章的描述。
DESCS = [["畫面甲一", "畫面甲二"], []]


def test_descriptions_in_md(tmp_path):
    out = render_markdown(SUMMARY, META, outdir=tmp_path, chapter_descriptions=DESCS)
    text = out.read_text(encoding="utf-8")
    assert text.count("畫面甲一") == 1, "第一則描述應出現且只出現一次"
    assert text.count("畫面甲二") == 1, "第二則描述應出現且只出現一次"
    ch1 = text.index("### 01.")
    ch2 = text.index("### 02.")
    assert ch1 < text.index("畫面甲一") < ch2, "第一則描述應落在第一章段落內"
    assert ch1 < text.index("畫面甲二") < ch2, "第二則描述應落在第一章段落內"
    assert text.count("**畫面**") == 1, "只有第一章該有畫面段落"
    assert "**畫面**" not in text[ch2:], "第二章不該有畫面段落"


def test_descriptions_in_html(tmp_path):
    out = render_html(SUMMARY, META, frames=None, outdir=tmp_path,
                      chapter_descriptions=DESCS)
    text = out.read_text(encoding="utf-8")
    assert text.count("畫面甲一") == 1, "描述應出現且只出現一次"
    s1 = text.index('<section id="ch-01">')
    s2 = text.index('<section id="ch-02">')
    assert s1 < text.index("畫面甲一") < s2, "描述應落在第一章 section 內"
    assert "visual-notes" not in text[s2:], "第二章不該有描述區塊"


def test_descriptions_in_build_html():
    html = _build_html(SUMMARY, META, None, chapter_descriptions=DESCS)
    assert html.count("畫面甲一") == 1, "描述應出現且只出現一次"
    s1 = html.index('<section class="chapter" id="ch-01">')
    s2 = html.index('<section class="chapter" id="ch-02">')
    assert s1 < html.index("畫面甲一") < s2, "描述應落在第一章 section 內"
    assert "visual-notes" not in html[s2:], "第二章不該有描述區塊"


def test_description_lands_in_same_chapter_across_renderers(tmp_path):
    """同一個 chapter_descriptions，三個 renderer 必須把描述放到同一章。

    守：索引慣例不一致（i vs i-1）。
    突變：任一個 renderer 把 [i] 改成 [i-1] 或反之，此測試必須紅。
    """
    from youtube_summary.render_md import render_markdown
    from youtube_summary.render_html import render_html
    from youtube_summary.render_pdf import _build_html

    # 章節標題用不會出現在其他地方的字串
    chapters = [
        {"index": i, "title": f"CHAP{i}XYZ", "start": i * 10,
         "end": i * 10 + 10, "zh": f"z{i}"}
        for i in range(3)
    ]
    summary = {"chapters": chapters, "overall": "s"}
    meta = {"id": "abc", "title": "t", "duration": 30.0}
    # marker 只用英文字母：_escape_md 會把 _ 轉成 \_，md 裡找不到底線字串
    descs = [["DESCZERO"], ["DESCONE"], ["DESCTWO"]]

    def where(text, marker):
        """回傳描述出現在哪一章的標題之後。"""
        pos = text.find(marker)
        assert pos >= 0, f"{marker} 不在輸出裡"
        best = None
        for i in range(3):
            h = text.rfind(f"CHAP{i}XYZ", 0, pos)
            if h >= 0 and (best is None or h > best[0]):
                best = (h, i)
        return best[1] if best else None

    md = render_markdown(summary, meta, chapter_descriptions=descs,
                         outdir=tmp_path).read_text(encoding="utf-8")
    html = render_html(summary, meta, frames=None,
                       chapter_descriptions=descs,
                       outdir=tmp_path).read_text(encoding="utf-8")
    pdf_html = _build_html(summary, meta, None, chapter_descriptions=descs)

    # 章節編號必須是 1-based（01/02/03），不是 0-based。
    # 沒有這兩行，把迴圈的 `i + 1` 改成 `i` 只會讓下面 where() 的
    # 「CHAP0XYZ 之後」比對因偏移而崩成難以理解的錯誤，而不是
    # 直接說「編號錯了」。守：顯示編號的 1-based 契約。
    assert "### 01. CHAP0XYZ" in md, (
        "md 第一章標題應為 '### 01. CHAP0XYZ'（章節編號 1-based）"
    )
    # TOC 也有 id="ch-01" 的連結，所以不能只比對字串——
    # 章節 section 的 id 若變成 ch-00，TOC 仍有 #ch-01 而讓斷言誤過。
    # 必須指名 <section ... id="ch-NN">
    import re as _re
    section_ids = _re.findall(r'<section[^>]*\bid="ch-(\d+)"', html)
    assert section_ids[:3] == ["01", "02", "03"], (
        f"html section id 應為 01/02/03（1-based），實際 {section_ids}"
    )

    for name, text in (("md", md), ("html", html), ("pdf", pdf_html)):
        for want, marker in enumerate(["DESCZERO", "DESCONE", "DESCTWO"]):
            assert where(text, marker) == want, (
                f"{name}: {marker} 應在 CHAP{want}XYZ 之後，"
                f"實際在 CHAP{where(text, marker)}XYZ"
            )
