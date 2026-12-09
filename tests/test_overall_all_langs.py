"""HTML 與 PDF 的摘要段必須列出 --out-lang 的全部語言（使用者裁定 B，2026-12-09）。

守的突變：
1. `render_html` 只輸出 `overall_main`、不迴圈 → HTML 只有主語言
2. `render_pdf` 的 `_want` 只取 `langs[0]` → PDF 封面只有主語言
3. MD 標題退回「一句話總結」
4. 標籤改成語言碼（`_disp = _lang`）→ 使用者看到 "en" 而不是 "English"
5. 移除 `if _t:` 守衛 → 缺譯文時輸出空的 `.overall-alt` 段落
6. 主語言回退到 zh-TW 時，zh-TW 又被 alt 迴圈列一次 → 同句出現兩次

每一條的斷言都必須**精確比對**，不能用 `in html`——
`<meta name="description">` 也含摘要原文，`or "English" in …` 會被正文命中。
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from youtube_summary.render_html import render_html
from youtube_summary.render_md import render_markdown
from youtube_summary.render_pdf import render_pdf

LANGS = ["zh-TW", "en", "de"]
OVERALL = {
    "zh-TW": "這是主語言摘要內容。",
    "en": "English overall summary here.",
    "de": "Deutsche Zusammenfassung hier.",
}


def _summary(overall: dict | None = None, with_de: bool = True) -> dict:
    body = {"zh-TW": "章節一正文內容。", "en": "Chapter one body text."}
    title = {"zh-TW": "第一章", "en": "Chapter 1"}
    if with_de:
        body["de"] = "Kapitel eins Text."
        title["de"] = "Kapitel 1"
    return {
        "overall": dict(OVERALL if overall is None else overall),
        "chapters": [
            {
                "title": title,
                "body": body,
                "start": 0.0,
                "end": 600.0,
                "transcript": [],
            }
        ],
        "transcript_blocks": [],
        "provenance": "manual",
    }


def _meta() -> dict:
    return {
        "id": "vid-multi",
        "title": "多語摘要測試",
        "url": "https://www.youtube.com/watch?v=vid-multi",
        "channel": "測試頻道",
        "duration": 600.0,
        "chapter_count": 1,
        "provenance_label": "人工字幕（作者提供）",
    }


def _pdf_text(path: Path) -> str:
    out = subprocess.run(
        ["pdftotext", str(path), "-"], capture_output=True, text=True, check=True
    )
    return out.stdout


def _overall_paras(html: str) -> list[str]:
    """取出所有 <p class="overall ..."> 段落（含巢狀 span 標籤）。"""
    # class 不假設是第一屬性（H10 指出：寫成 <p id="x" class="overall"> 會漏段）。
    # 先抓所有 <p ...>，再篩 class 含 overall 的。
    out: list[str] = []
    for m in re.finditer(r"<p\b[^>]*>.*?</p>", html, re.S):
        tag = m.group(0)
        if re.search(r'class="[^"]*\boverall\b', tag[:200]):
            out.append(tag)
    return out


# 章節標題語法：`### 01. 標題　`00:00–01:00``（全形空格 + 反引號時間範圍）
_CHAPTER_HEADING_RE = re.compile(
    r"^### \d{2}\. .*\u3000`\d{2}:\d{2}–\d{2}:\d{2}`", re.M
)


def _summary_section(md: str) -> str:
    """取 MD 檔「摘要」段的最後一段文字（不含章節段落）。

    用章節標題的**結構語法**當邊界，不用 `split("## 章節")`：
    前者在標題改字/加 emoji 時仍正確，後者會靜默退化成整份文件。

    找不到章節標題時**大聲拋錯**，不靜默回傳全文——那會讓斷言變成假綠。
    """
    m = _CHAPTER_HEADING_RE.search(md)
    assert m, (
        "找不到章節標題（`### NN. 標題　`hh:mm–hh:mm``）。"
        "MD 格式可能改了，這條測試需要同步更新。"
    )
    head = md[:m.start()]
    # 摘要標題必須確實出現在邊界之前，否則就是切錯了
    assert "## 摘要" in head, f"摘要標題不在章節之前，切點錯誤：\n{head[:200]}"
    return head


# ── HTML ────────────────────────────────────────────────


def test_html_overall_lists_all_langs(tmp_path):
    """HTML 摘要必須有 3 段，且每段的語言標籤是顯示名不是語言碼。"""
    path = render_html(_summary(), _meta(), outdir=tmp_path, langs=LANGS)
    html = path.read_text(encoding="utf-8")
    paras = _overall_paras(html)

    assert len(paras) == 3, f"應有 3 段摘要，實際 {len(paras)}：{paras}"

    # 主段：不含 tr-label
    assert "tr-label" not in paras[0], f"主段不該有語言標籤：{paras[0]!r}"
    assert OVERALL["zh-TW"] in paras[0]

    # 次語言：標籤必須是顯示名（精確比對 span，不能寬鬆比對全文）
    assert '<span class="tr-label">English</span>' in paras[1], (
        f"en 段標籤應為 English：{paras[1]!r}"
    )
    assert OVERALL["en"] in paras[1]
    assert '<span class="tr-label">Deutsch</span>' in paras[2], (
        f"de 段標籤應為 Deutsch：{paras[2]!r}"
    )
    assert OVERALL["de"] in paras[2]


def test_html_missing_translation_has_no_empty_alt(tmp_path):
    """缺 de 譯文時，不該出現空的 de 段落（空第二段）。"""
    overall = {k: v for k, v in OVERALL.items() if k != "de"}
    path = render_html(_summary(overall), _meta(), outdir=tmp_path, langs=LANGS)
    html = path.read_text(encoding="utf-8")

    # 不能斷言全檔沒有 lang="de"：章節的 .translation 段落合法地帶這個屬性。
    # 要看的是「摘要段」裡有沒有 de。
    paras = _overall_paras(html)
    de_paras = [p for p in paras if 'lang="de"' in p]
    assert not de_paras, f"缺 de 譯文卻產生了 de 摘要段：{de_paras}"
    assert len(paras) == 2, f"應只有主段 + en，實際 {len(paras)}：{paras}"
    assert OVERALL["en"] in html


def test_html_single_lang_has_no_alt_block(tmp_path):
    """單一語言時不該產生 overall-alt。"""
    path = render_html(_summary(), _meta(), outdir=tmp_path, langs=["zh-TW"])
    html = path.read_text(encoding="utf-8")
    assert "overall-alt" not in html
    assert len(_overall_paras(html)) == 1


def test_html_main_lang_fallback_not_duplicated(tmp_path):
    """主語言是 en 但只有 zh-TW 摘要時，zh-TW 只能出現一次。

    langs=["en","zh-TW"]、overall 只有 zh-TW：
    主段回退到 zh-TW；若 alt 迴圈不排除它，同一句會列兩次。
    """
    overall = {"zh-TW": "只有中文摘要"}
    path = render_html(_summary(overall), _meta(), outdir=tmp_path, langs=["en", "zh-TW"])
    html = path.read_text(encoding="utf-8")

    paras = _overall_paras(html)
    assert len(paras) == 1, f"zh-TW 被列了 {len(paras)} 次：{paras}"
    assert "只有中文摘要" in paras[0]


# ── PDF ─────────────────────────────────────────────────


def test_pdf_overall_lists_all_langs(tmp_path):
    """PDF 封面必須有 3 個語言，且標籤與正文之間有空白。"""
    path = render_pdf(_summary(), _meta(), outdir=tmp_path, langs=LANGS)
    cover = _pdf_text(path).split("\x0c")[0]

    assert OVERALL["zh-TW"] in cover, f"PDF 封面缺主語言：{cover!r}"
    for lang, disp in (("en", "English"), ("de", "Deutsch")):
        assert OVERALL[lang] in cover, f"PDF 封面缺 {lang}：{cover!r}"
        # 只驗「內容在不在」會放過 "EnglishThis video…" 這種黏字
        assert f"{disp} {OVERALL[lang]}" in cover, (
            f"PDF 封面的 {disp} 標籤與正文黏在一起：{cover!r}"
        )


def test_pdf_missing_translation_has_no_empty_alt(tmp_path):
    """缺 de 譯文時，PDF 封面不該出現 Deutsch。"""
    overall = {k: v for k, v in OVERALL.items() if k != "de"}
    path = render_pdf(_summary(overall), _meta(), outdir=tmp_path, langs=LANGS)
    cover = _pdf_text(path).split("\x0c")[0]

    assert "Deutsch" not in cover, f"缺 de 譯文卻有 Deutsch：{cover!r}"
    assert OVERALL["en"] in cover


def test_pdf_main_lang_fallback_not_duplicated(tmp_path):
    """主語言回退時，PDF 封面同一句只能出現一次。"""
    overall = {"zh-TW": "只有中文摘要"}
    path = render_pdf(_summary(overall), _meta(), outdir=tmp_path, langs=["en", "zh-TW"])
    cover = _pdf_text(path).split("\x0c")[0]
    assert cover.count("只有中文摘要") == 1, f"重複了：{cover!r}"


# ── MD ──────────────────────────────────────────────────


def test_md_heading_is_summary_not_oneliner(tmp_path):
    """使用者可見標題是「摘要」，不是「一句話總結」。"""
    path = render_markdown(_summary(), _meta(), outdir=tmp_path, langs=LANGS)
    md = path.read_text(encoding="utf-8")
    assert "## 摘要" in md
    assert "## 一句話總結" not in md


def test_md_overall_lists_all_langs(tmp_path):
    """MD 摘要段也要列出全部語言。"""
    path = render_markdown(_summary(), _meta(), outdir=tmp_path, langs=LANGS)
    md = path.read_text(encoding="utf-8")
    for lang in ("en", "de"):
        assert OVERALL[lang] in md, f"MD 缺 {lang} 摘要"


def test_md_main_lang_fallback_not_duplicated(tmp_path):
    """主語言回退時，MD 摘要同一句只能出現一次。

    H10 實測（2026-12-09）：langs=["en","zh-TW"]、overall 只有 zh-TW 時，
    舊版輸出
        ## 摘要
        整體摘要…
        **繁體中文** — 整體摘要…
    同一段文字出現 2 次。主段回退到 zh-TW，alt 迴圈又把它列一次。

    守的突變：`render_md` 的 `if lang == _main_key: continue` 被拿掉 → 紅。
    """
    overall = {"zh-TW": "只有中文摘要"}
    path = render_markdown(_summary(overall), _meta(), outdir=tmp_path, langs=["en", "zh-TW"])
    md = path.read_text(encoding="utf-8")

    assert md.count("只有中文摘要") == 1, (
        f"MD 重複輸出 {md.count('只有中文摘要')} 次：\n{md[:300]}"
    )
    # 只看「摘要」段：章節的譯文段合法出現「**繁體中文** —」（那是另一段內容）。
    #
    # 切法用**結構標記**，不用 `md.split("## 章節")`。實測（H11，2026-12-09）：
    # 標題加上 emoji（`## 📑 章節`）或任何前綴時，`split` 切不開、head 變成
    # 整份文件，章節段合法的「**繁體中文** —」被算進摘要段 → **假紅**。
    #
    # 章節標題的語法是 `### NN. <title>　`<hh:mm–hh:mm>`` —— 後面的反引號
    # 時間範圍是摘要段不會有的結構，用它當邊界最穩。
    head = _summary_section(md)

    assert "**繁體中文**" not in head, (
        f"摘要段不該有繁體中文譯文：\n{head}"
    )
