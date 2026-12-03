"""PDF 輸出（ticket 09）。

以 weasyprint 將 YouTube 摘要渲染為含封面、目錄與中英兩欄對照的 PDF。
"""

from __future__ import annotations

import html
import os
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Mapping, Sequence

from weasyprint import HTML


from .errors import PDFError
from .render_common import fmt_range, fmt_time, slugify
from .local_guard import _safe_write_path




_PROVENANCE_LABELS: dict[str, str] = {
    "manual": "人工字幕（作者提供）",
    "auto": "YouTube 自動字幕（機器產生）",
    "whisper": "本地語音轉錄",
    "description": "影片說明欄（無字幕）",
}




def _escape(text) -> str:
    """HTML 轉義（使用 html.escape，非 Markdown 的 _escape_md）。"""
    return html.escape(str(text or ""), quote=True)


def _chapter_number(chapter: Mapping) -> int:
    """章節編號（1-based），依 chapter 內的 index 欄位。"""
    return int(chapter.get("index", 0) or 0) + 1


def _image_src(path_or_url: str) -> str:
    """回傳可供 weasyprint 使用的絕對 file:// 路徑。"""
    s = path_or_url.strip()
    if s.startswith("file://"):
        return s
    return "file://" + str(Path(s).resolve())


# ── Seam 3：封面 ──────────────────────────────────────────

def _render_cover(meta: Mapping, thumbnail, overall: str = "") -> str:
    title = _escape(str(meta.get("title", "untitled") or "untitled"))
    channel = _escape(str(meta.get("channel", "") or ""))
    duration = meta.get("duration")
    duration_str = fmt_time(float(duration)) if duration is not None else "未知"
    chapter_count = int(meta.get("chapter_count", 0) or 0)
    provenance_label = _escape(str(meta.get("provenance_label", "") or ""))
    today = datetime.now().strftime("%Y-%m-%d")

    parts: list[str] = ['<section class="cover">']
    if thumbnail:
        src = _image_src(str(thumbnail))
        parts.append(f'<img class="cover-thumb" src="{src}" alt="縮圖">')
    parts.extend(
        [
            f"<h1>{title}</h1>",
            f'<p class="cover-meta">{channel} · {duration_str} · 章節數：{chapter_count}</p>',
            f'<p class="cover-source">逐字稿來源：{provenance_label}</p>',
            f'<p class="cover-date">處理於 {today}</p>',
        ]
    )
    # 一句話總結放在封面。MD 與 HTML 都有這段，PDF 缺了就不是同一份內容；
    # 讀者拿到 PDF 時看不到「這支影片講什麼」的結論。
    if overall.strip():
        parts.append(f'<p class="cover-overall">{_escape(overall.strip())}</p>')
    parts.extend(
        [
            "</section>",
        ]
    )
    return "\n".join(parts)


# ── Seam 4：目錄 ──────────────────────────────────────────

def _render_toc(chapters: Sequence[Mapping]) -> str:
    items = []
    for ch in chapters:
        num = _chapter_number(ch)
        title = _escape(str(ch.get("title", "") or ""))
        items.append(
            f'  <a href="#ch-{num:02d}">{title}</a>'
        )
    return (
        '<section class="toc">\n'
        '  <h2>目錄</h2>\n'
        + "\n".join(items)
        + "\n</section>"
    )


# ── Seam 5：章節中英兩欄（或單欄）─────────────────────────

def _render_chapter_pair(chapter: Mapping) -> str:
    num = _chapter_number(chapter)
    title = _escape(str(chapter.get("title", "") or ""))
    start = float(chapter.get("start", 0) or 0)
    end = float(chapter.get("end", 0) or 0)
    timerange = fmt_range(start, end)
    zh = str(chapter.get("zh", "") or "")
    en = chapter.get("en")


    if en is not None and str(en).strip():
        cols = (
            '<div class="row">'
            f'<div class="zh">{_escape(zh)}</div>'
            f'<div class="en">{_escape(str(en))}</div>'
            "</div>"
        )
    else:
        cols = f'<div class="zh">{_escape(zh)}</div>'

    body: list[str] = [
        f'<section class="chapter" id="ch-{num:02d}">',
        f'  <h2>{title}</h2>',
        f'  <p class="timerange">{timerange}</p>',
        f"  {cols}",
    ]
    # 每張圖後面接它自己的說明，與 HTML 一致。全部堆在圖之前時，
    # 讀者得自己數第幾條對第幾張（第三章有 3 條說明卻只有 1 張圖時尤其明顯）。
    body.append("</section>")
    return "\n".join(body)


# ── Seam 5b：逐字稿附錄（獨立分頁，放正文之後）─────────────────

def _render_transcript_appendix(summary: Mapping) -> str:
    """逐字稿附錄。獨立分頁，放正文之後。

    沒有 text_timed 的章節優雅跳過。
    """
    chapters = list(summary.get("chapters", []) or [])
    if not chapters:
        return ""

    parts: list[str] = ['<section class="transcript-appendix">',
                        "  <h1>逐字稿</h1>"]
    written = 0
    for i, ch in enumerate(chapters, 1):
        body = str(ch.get("text_timed") or ch.get("text") or "").strip()
        if not body:
            continue
        # 時間戳拆行（與 MD/HTML 一致）
        body = re.sub(r"(?<!^)(\[\d{2}:\d{2}:\d{2}\])", r"\n\1", body, flags=re.M)
        title = _escape(str(ch.get("title", "") or ""))
        timerange = fmt_range(
            float(ch.get("start", 0) or 0),
            float(ch.get("end", 0) or 0),
        )
        parts.append('  <article class="transcript-chapter">')
        parts.append(f'    <h3>{i:02d}. {title}</h3>')
        parts.append(f'    <p class="transcript-time">{timerange}</p>')
        parts.append(f"    <pre>{_escape(body)}</pre>")
        parts.append("  </article>")
        written += 1

    if not written:
        return ""
    parts.append("</section>")
    return "\n".join(parts)


# ── Seam 2：組裝完整 HTML ────────────────────────────────

_CSS = """
@page {
  size: A4;
  margin: 18mm 16mm;
  @bottom-center { content: counter(page); font-size: 9pt; color: #888; }
}
@page :first { margin: 0; }

* { box-sizing: border-box; }
body {
  /* 必須是 TrueType 輪廓的字型。PingFang / Hiragino 是 OpenType/CFF，
     WeasyPrint 會嵌成 CID Type 0C，而 macOS 的 Preview 與 Quick Look
     用 CoreGraphics 解析，遇到這個組合會把每個字畫成空白（實測：整頁
     只剩版面，中文全消失，英文只剩零星字母）。Songti 與 Arial Unicode
     是 TrueType（glyf 表），兩邊都正常。實測見 pdf 字型測試。 */
  font-family: "Songti TC", "Arial Unicode MS", serif;
  font-size: 10pt;
  line-height: 1.5;
  color: #1a1a1a;
  margin: 0;
}
.cover { height: 100vh; padding: 40mm 20mm; text-align: center;
         display: block; }
.cover-thumb { max-width: 90%; max-height: 45vh; object-fit: contain;
               display: block; margin: 0 auto 8mm auto; }
.cover h1 { font-size: 24pt; margin: 8mm 0 6mm 0; }
.cover-meta, .cover-source, .cover-date { font-size: 10pt; color: #444;
                                          margin: 3mm 0; }
.cover-overall { font-size: 11pt; color: #1a1a1a; margin: 8mm auto 0 auto;
                 max-width: 150mm; text-align: left; line-height: 1.6; }
.toc, .chapter { break-before: page; }
h1, h2 { margin: 0 0 6mm 0; font-weight: bold; }
.toc h2 { margin-top: 0; }
.toc a { text-decoration: none; color: #1a1a1a; display: block;
         padding: 3mm 0; border-bottom: 1px solid #eee; }
.toc a::after { content: leader(".") target-counter(attr(href), page); }
.timerange { font-size: 8.5pt; color: #666; margin: 2mm 0 4mm 0; }
.zh, .en { font-size: 10pt; text-align: justify; }
.row { display: table; width: 100%; margin-bottom: 7px; }
.row .zh, .row .en { display: table-cell; width: 50%; vertical-align: top; }
.en { border-left: 1px solid #ccc; padding-left: 8px; color: #333; }

.transcript-appendix { page-break-before: always; }
.transcript-appendix h1 { font-size: 20pt; margin-bottom: 12mm; }
.transcript-chapter { margin-bottom: 8mm; page-break-inside: avoid; }
.transcript-chapter h3 { font-size: 12pt; margin: 0 0 2mm 0; }
.transcript-time { font-size: 9pt; color: #666; margin: 0 0 3mm 0; }
.transcript-chapter pre { font-family: inherit; font-size: 9.5pt;
                          line-height: 1.5; white-space: pre-wrap;
                          margin: 0; padding: 0; }
"""


def _build_html(summary: Mapping, meta: Mapping) -> str:
    chapters = list(summary.get("chapters", []) or [])
    chapter_count = len(chapters)

    prov = str(summary.get("provenance", "") or "")
    cover_meta = dict(meta)
    cover_meta["chapter_count"] = chapter_count
    cover_meta["provenance_label"] = _PROVENANCE_LABELS.get(prov, prov)

    # 外層是章節，內層是該章的圖。

    parts: list[str] = [
        "<!DOCTYPE html>",
        "<html><head><meta charset=\"utf-8\">",
        f"<style>{_CSS}</style>",
        "</head><body>",
    ]
    parts.append(_render_cover(cover_meta, None,
                               overall=str(summary.get("overall", "") or "")))
    # 目錄頁。移除抽幀時這一行被誤刪，test_toc_has_page_numbers 抓到
    # （PDF 只剩封面→章節，pdftotext 第 2 頁找不到任何「章節N + 頁碼」）。
    parts.append(_render_toc(chapters))
    for i, ch in enumerate(chapters):
        ch2 = dict(ch)
        parts.append(_render_chapter_pair(ch2))
    transcript_html = _render_transcript_appendix(summary)
    if transcript_html:
        parts.append(transcript_html)
    parts.append("</body></html>")
    return "\n".join(parts)


# ── Seam 1：render_pdf ────────────────────────────────────

def render_pdf(summary: Mapping, meta: Mapping,
               outdir: str | Path | None = None) -> Path:
    """產出 PDF 並回傳絕對路徑。"""
    if not meta.get("id"):
        raise PDFError("meta 缺少必要欄位：id")
    chapters = list(summary.get("chapters", []) or [])
    if not chapters:
        raise PDFError("chapters 不可為空，拒絕產出空白 PDF")

    out_dir = Path(outdir) if outdir is not None else Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)

    video_id = str(meta["id"])
    title = meta.get("title", "untitled") or "untitled"
    slug = slugify(title)
    # 寫入位置就是 out_dir 下的候選路徑，不用 .resolve() 決定：resolve() 會跟隨 symlink，
    # 可能把 PDF 導到 out_dir 之外（工單安全-1 規則 3）。拒絕 symlink 與越界由
    # _safe_write_path 負責，它回傳未解析的候選路徑。
    out_path = _safe_write_path(out_dir / f"{slug}.pdf", root=out_dir).absolute()

    html_str = _build_html(summary, meta)
    # WeasyPrint 自己開檔，拿不到 fd；先寫 mkdtemp 暫存檔，再 os.replace。
    # os.replace 對 symlink 的語意是「替換連結本身」，不是寫穿。
    tmp_dir = Path(tempfile.mkdtemp(prefix="pdf-", dir=out_dir))
    tmp_pdf = tmp_dir / "out.pdf"
    HTML(string=html_str).write_pdf(str(tmp_pdf))
    os.replace(tmp_pdf, out_path)
    shutil.rmtree(tmp_dir, ignore_errors=True)

    return out_path
