"""HTML 輸出（ticket 12）：響應式、無 JS、語意標籤。"""

from __future__ import annotations

import re
from pathlib import Path


from .errors import RenderError
from .render_common import fmt_time, fmt_range, is_chinese_chapter, slugify
from .local_guard import _safe_write_path, _write_no_follow
_ESCAPE_MAP = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#x27;",
}
_ESCAPE_RE = re.compile("|".join(re.escape(k) for k in _ESCAPE_MAP))


def _escape_html(text: str) -> str:
    """轉義 `<` `>` `&` `"` `'` 五個字元；中文字元不變。"""

    def _replace(match: re.Match[str]) -> str:
        return _ESCAPE_MAP[match.group(0)]

    return _ESCAPE_RE.sub(_replace, str(text or ""))


def _fmt_iso_duration(seconds: float) -> str:
    """秒 → ISO 8601 duration（PT...H...M...S）。

    小數秒無條件捨去。例如 63 → PT1M3S，83 → PT1M23S。
    """
    total = int(float(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)

    parts: list[str] = ["PT"]
    if hours:
        parts.append(f"{hours}H")
    if minutes or hours:
        parts.append(f"{minutes}M")
    parts.append(f"{secs}S")

    return "".join(parts)






def _build_head(meta: dict, summary: dict) -> str:
    """組裝 <head> 內容（charset、viewport、title、description、OG）。"""
    title = _escape_html(str(meta.get("title", "") or ""))
    overall = str(summary.get("overall", "") or "")

    lines: list[str] = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{title}</title>",
        f'<meta name="description" content="{_escape_html(overall)}">',
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{_escape_html(overall)}">',
    ]

    return "\n".join(lines)


def _build_chapter_section(chapter: dict, idx: int) -> str:
    """單章的 <section> 區塊。"""
    title = _escape_html(str(chapter.get("title", "") or ""))
    start = float(chapter.get("start", 0) or 0)
    zh = str(chapter.get("zh", "") or "")

    parts: list[str] = [
        f'<section id="ch-{idx:02d}">',
        f"<h2>{title}</h2>",
        f'<time datetime="{_fmt_iso_duration(start)}">{fmt_time(start)}</time>',
        f"<p>{zh}</p>",
    ]

    if not is_chinese_chapter(chapter):
        en = chapter.get("en")
        if en:
            parts.append(f'<p class="en">{_escape_html(str(en))}</p>')

    parts.append("</section>")
    return "\n".join(parts)


def _build_toc(chapters: list[dict]) -> str:
    """目錄區塊，每章一個指向對應 section 的連結。"""
    items: list[str] = []
    for i, chapter in enumerate(chapters, 1):
        title = _escape_html(str(chapter.get("title", "") or ""))
        items.append(f'<li><a href="#ch-{i:02d}">{title}</a></li>')

    return f'<nav><ul>{"".join(items)}</ul></nav>'


def _render_transcript(summary: dict) -> str:
    """逐字稿區段。放所有章節之後。

    沒有 text_timed 的章節優雅跳過：某些來源（未來的新 kind）可能沒有
    帶時間戳的版本，那時整段逐字稿就只寫 text。
    """
    import re

    chapters = summary.get("chapters") or []
    if not chapters:
        return ""

    parts: list[str] = [
        '<section id="transcript">',
        "  <h2>逐字稿</h2>",
    ]
    written = 0
    for i, ch in enumerate(chapters, 1):
        body = str(ch.get("text_timed") or ch.get("text") or "").strip()
        if not body:
            continue
        # 時間戳拆行，與 MD 一致（不改 chapters.py:_timed_text）
        body = re.sub(r"(?<!^)(\[\d{2}:\d{2}:\d{2}\])", r"\n\1", body, flags=re.M)
        title = _escape_html(str(ch.get("title", "") or ""))
        timerange = fmt_range(
            float(ch.get("start", 0) or 0),
            float(ch.get("end", 0) or 0),
        )
        parts.append('  <article class="transcript-chapter">')
        parts.append(f'    <h3>{i:02d}. {title} <time>{timerange}</time></h3>')
        parts.append(f"    <pre>{_escape_html(body)}</pre>")
        parts.append("  </article>")
        written += 1

    if not written:
        return ""
    parts.append("</section>")
    return "\n".join(parts)


def _build_css() -> str:
    """內嵌 CSS：響應式斷點、深色模式、桌面版目錄 sticky。"""
    return """
/* 基礎樣式 */
body { font-family: sans-serif; line-height: 1.6; margin: 0; padding: 1rem;
       background: #fff; color: #1a1a1a; }
main { max-width: 720px; margin: 0 auto; }
article { margin: 0; }
section { margin-bottom: 2rem; }
h2 { font-size: 1.25rem; margin-top: 1.5rem; }
time { font-size: 0.875rem; color: #666; }
figure { margin: 1rem 0; text-align: center; }
figcaption { font-size: 0.875rem; color: #666; }
.channel { font-size: 0.875rem; color: #666; margin-bottom: 1rem; }
.overall { font-size: 1.1rem; margin-bottom: 1.5rem; }

/* 響應式：手機 < 768px */
@media (max-width: 768px) {
    body { font-size: 16px; }
    article { padding: 0.5rem; }
}

/* 響應式：平板 768–1199px */
@media (min-width: 768px) and (max-width: 1199px) {
    main { max-width: 720px; margin: 0 auto; }
}

/* 響應式：桌面 ≥ 1200px，兩欄佈局。
   body 只有 <main> 與 <nav> 兩個子元素，所以 flex 只會作用在這兩者上。 */
@media (min-width: 1200px) {
    body { display: flex; align-items: flex-start; }
    main { max-width: none; flex: 2; padding-right: 2rem; order: 2; min-width: 0; }
    nav { position: sticky; top: 1rem; flex: 0 0 250px; max-width: 250px; order: 1; }
}

/* 連結與列表樣式 */
a { color: #2c5aa0; text-decoration: none; }
a:hover { text-decoration: underline; }
nav ul { list-style: none; padding: 0; margin: 1rem 0; }
nav li { margin: 0.5rem 0; font-size: 1rem; }



/* 逐字稿區段 */
#transcript { margin-top: 3rem; border-top: 2px solid #ddd; padding-top: 2rem; }
#transcript h2 { font-size: 1.5rem; margin-bottom: 1.5rem; }
.transcript-chapter { margin-bottom: 2rem; }
.transcript-chapter pre { background: #f6f6f6; padding: 1rem; border-radius: 4px;
                          white-space: pre-wrap; font-size: 0.9rem; line-height: 1.6; }
.transcript-chapter time { font-size: 0.85rem; color: #666; margin-left: 0.5rem; }

/* 深色模式 */
@media (prefers-color-scheme: dark) {
    body { background: #1a1a1a; color: #eee; }
    h2 { color: #fff; }
    time { color: #aaa; }
}
"""


def render_html(summary: dict, meta: dict,
                outdir: Path | str | None = None) -> Path:
    """組裝完整 HTML 並寫檔，回傳寫入路徑。"""
    if not meta.get("id"):
        raise RenderError("meta 缺少必要欄位：id")

    chapters = list(summary.get("chapters", []) or [])
    if not chapters:
        raise RenderError("章節列表為空")

    video_id = str(meta["id"])
    lang = str(meta.get("lang", "zh-Hant") or "zh-Hant")
    # 檔名用標題 slug，與 md/pdf 一致；三種格式同一個資料夾、同一個檔名主體。
    title = meta.get("title", "untitled") or "untitled"
    slug = slugify(title) or "untitled"
    out_dir = Path(outdir) if outdir is not None else Path.cwd()

    head = _build_head(meta, summary)
    css = _build_css()
    toc = _build_toc(chapters)

    overall = str(summary.get("overall", "") or "")
    channel = str(meta.get("channel", "") or "")

    # <main> 不是裝飾：桌面版用 body{display:flex} 分成「目錄 | 內文」兩欄，
    # 而 flex 項目的範圍是 body 的「直接子元素」。少了這一層，channel 與
    # overall 這兩個 <p> 也會變成 flex 項目，被拉進兩欄版面 —— 在 Chrome
    # 上就是目錄與內文各自獨立漂浮、寬度分配錯亂。加上 <main> 之後 body
    # 只有兩個子元素，斷點行為才與設計一致。
    html_parts: list[str] = [
        "<!DOCTYPE html>",
        f'<html lang="{lang}">',
        "<head>" + head +
        f"<style>{css}</style>" +
        "</head>",
        "<body>",
        "<main>",
    ]

    if channel:
        html_parts.append(f'<p class="channel">{_escape_html(channel)}</p>')

    if overall:
        html_parts.append(f'<p class="overall">{_escape_html(overall)}</p>')

    html_parts.append("<article>")
    for i, chapter in enumerate(chapters):
        html_parts.append(_build_chapter_section(dict(chapter), i + 1))
    html_parts.append("</article>")
    html_parts.append("</main>")
    # 目錄放在 <main> 之後，成為 body 的第二個直接子元素：
    # 桌面斷點的 body{display:flex} 才會把它排成左欄（order:1），
    # 內文（order:2）在右。包在 main 裡的話 nav 不是 flex 項目，
    # sticky 與欄寬都不作用，Chrome 上就是目錄擠在內文上方。
    html_parts.append(toc)

    transcript = _render_transcript(summary)
    if transcript:
        html_parts.append(transcript)
    html_parts.append("</body>")
    html_parts.append("</html>")

    html = "\n".join(html_parts)

    out_dir.mkdir(parents=True, exist_ok=True)
    # 寫入前拒絕 symlink，並確認解析後仍在 out_dir 內（工單安全-1）。
    out_path = _safe_write_path(out_dir / f"{slug}.html", root=out_dir)
    # O_NOFOLLOW：若檢查後路徑被換成 symlink，open 直接 ELOOP。
    _write_no_follow(out_path, html)
    return out_path
