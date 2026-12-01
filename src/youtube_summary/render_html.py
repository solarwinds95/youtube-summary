"""HTML 輸出（ticket 12）：響應式、無 JS、語意標籤。"""

from __future__ import annotations

import re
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
                           frame: Path | str | None = None,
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
    # 描述放在圖之前：讀者先看到文字，再看到對應的圖。
    if descriptions:
        parts.append('<div class="visual-notes"><ul>')
        for d in descriptions:
            parts.append(f"<li>{_escape_html(str(d))}</li>")
        parts.append("</ul></div>")
    if frame is not None:
        src = _escape_html(frame_src(frame, root))
        parts.append(
            f'<figure class="chapter-frame">'
            f'<img src="{src}" alt="章節畫面"></figure>'
        )
    text = str(chapter.get("text", "") or "")
    if text:
        parts.append(f"<p>{_escape_html(text)}</p>")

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
article { max-width: 720px; margin: 0 auto; }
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
    article { max-width: 720px; margin: 0 auto; }
}

/* 響應式：桌面 ≥ 1200px，兩欄佈局 */
@media (min-width: 1200px) {
    body { display: flex; }
    article { max-width: none; flex: 2; padding-right: 2rem; order: 2; }
    nav { position: sticky; top: 1rem; flex: 1; max-width: 250px; order: 1; }
}

/* 連結與列表樣式 */
a { color: #2c5aa0; text-decoration: none; }
a:hover { text-decoration: underline; }
nav ul { list-style: none; padding: 0; margin: 1rem 0; }
nav li { margin: 0.5rem 0; font-size: 1rem; }

.chapter-frame { margin: 1rem 0; }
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

    html_parts: list[str] = [
        "<!DOCTYPE html>",
        f'<html lang="{lang}">',
        "<head>" + head +
        f"<style>{css}</style>" +
        "</head>",
        "<body>",
    ]

    if channel:
        html_parts.append(f'<p class="channel">{_escape_html(channel)}</p>')

    if overall:
        html_parts.append(f'<p class="overall">{_escape_html(overall)}</p>')

    html_parts.append(toc)
    html_parts.append("<article>")
    for i, chapter in enumerate(chapters):
        group = frames[i] if frames and i < len(frames) else []
        frame = group[0] if group else None
        descs = (chapter_descriptions[i]
                 if chapter_descriptions and i < len(chapter_descriptions)
                 else None)
        html_parts.append(
            _build_chapter_section(dict(chapter), i + 1, frame=frame, root=out_dir,
                                   descriptions=descs)
        )
    html_parts.append("</article>")
    html_parts.append("</body>")
    html_parts.append("</html>")

    html = "\n".join(html_parts)

    out_dir.mkdir(parents=True, exist_ok=True)
    # 寫入前拒絕 symlink，並確認解析後仍在 out_dir 內（工單安全-1）。
    out_path = _safe_write_path(out_dir / f"{slug}.html", root=out_dir)
    # O_NOFOLLOW：若檢查後路徑被換成 symlink，open 直接 ELOOP。
    _write_no_follow(out_path, html)
    return out_path
