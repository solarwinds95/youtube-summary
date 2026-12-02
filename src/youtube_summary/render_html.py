"""HTML 輸出（ticket 12）：響應式、無 JS、語意標籤。"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path


from .errors import RenderError
from .render_common import frame_src, fmt_time, is_chinese_chapter, slugify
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


def _build_chapter_section(chapter: dict, idx: int,
                           frames: Sequence[Path | str] | None = None,
                           root: Path | str | None = None,
                           descriptions: list[str] | None = None) -> str:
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
    # 每張圖後面接它自己的說明。說明是「這張圖為什麼值得看」，出自摘要
    # 那一次的判斷；把它全部堆在圖之前，讀者得自己數第幾條對第幾張。
    # 逐字稿原文不在這裡輸出：三種格式都要有相同的內容，而 MD 放不下
    # 逐字稿（見 render_md 的說明）。
    for i, fr in enumerate(frames or []):
        src = _escape_html(frame_src(fr, root))
        parts.append(
            f'<figure class="chapter-frame">'
            f'<img src="{src}" alt="章節畫面"></figure>'
        )
        if descriptions and i < len(descriptions):
            parts.append(
                f'<p class="frame-note">{_escape_html(str(descriptions[i]))}</p>'
            )
    # 沒有圖但有說明（--no-frames 或抽幀失敗）：至少把說明留下來。
    if not (frames or []) and descriptions:
        parts.append('<div class="visual-notes"><ul>')
        for d in descriptions:
            parts.append(f"<li>{_escape_html(str(d))}</li>")
        parts.append("</ul></div>")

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

.chapter-frame { margin: 1rem 0; }
.frame-note { font-size: 0.9rem; color: #555;
             margin-top: 0.35rem; margin-bottom: 1.25rem; line-height: 1.5; }
.chapter-frame img { max-width: 100%; height: auto; border-radius: 6px; }

/* 深色模式 */
@media (prefers-color-scheme: dark) {
    body { background: #1a1a1a; color: #eee; }
    h2 { color: #fff; }
    time { color: #aaa; }
}
"""


def render_html(summary: dict, meta: dict,
                frames: list[list[Path]] | None = None,
                outdir: Path | str | None = None,
                chapter_descriptions: list[list[str]] | None = None) -> Path:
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
        group = list(frames[i]) if frames and i < len(frames) else []
        descs = (chapter_descriptions[i]
                 if chapter_descriptions and i < len(chapter_descriptions)
                 else None)
        html_parts.append(
            _build_chapter_section(dict(chapter), i + 1, frames=group, root=out_dir,
                                   descriptions=descs)
        )
    html_parts.append("</article>")
    html_parts.append("</main>")
    # 目錄放在 <main> 之後，成為 body 的第二個直接子元素：
    # 桌面斷點的 body{display:flex} 才會把它排成左欄（order:1），
    # 內文（order:2）在右。包在 main 裡的話 nav 不是 flex 項目，
    # sticky 與欄寬都不作用，Chrome 上就是目錄擠在內文上方。
    html_parts.append(toc)
    html_parts.append("</body>")
    html_parts.append("</html>")

    html = "\n".join(html_parts)

    out_dir.mkdir(parents=True, exist_ok=True)
    # 寫入前拒絕 symlink，並確認解析後仍在 out_dir 內（工單安全-1）。
    out_path = _safe_write_path(out_dir / f"{slug}.html", root=out_dir)
    # O_NOFOLLOW：若檢查後路徑被換成 symlink，open 直接 ELOOP。
    _write_no_follow(out_path, html)
    return out_path
