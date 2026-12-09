"""HTML 輸出（ticket 12）：響應式、無 JS、語意標籤。"""

from __future__ import annotations

import re
from pathlib import Path


from .errors import RenderError
from .langs import LANG_DISPLAY
from .render_common import fmt_time, fmt_range, _pick, slugify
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






def _build_head(meta: dict, summary: dict,
                langs: list[str] | None = None) -> str:
    """組裝 <head> 內容（charset、viewport、title、description、OG）。"""
    title = _escape_html(str(meta.get("title", "") or ""))
    overall_raw = summary.get("overall") or {}
    if isinstance(overall_raw, str):
        overall_raw = {"zh-TW": overall_raw}
    if langs is None:
        langs = ["zh-TW"]
    overall = _pick(overall_raw, [langs[0], "zh-TW"])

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
                           langs: list[str] | None = None) -> str:
    """單章的 <section> 區塊。"""
    if langs is None:
        langs = ["zh-TW"]
    title_dict = chapter.get("title") or {}
    if isinstance(title_dict, str):
        title_dict = {"zh-TW": title_dict}
    body_dict = chapter.get("body") or {}
    if isinstance(body_dict, str):
        body_dict = {"zh-TW": body_dict}

    title_main = _pick(title_dict, [langs[0], "zh-TW"])
    body_main = _pick(body_dict, [langs[0], "zh-TW"])
    start = float(chapter.get("start", 0) or 0)

    parts: list[str] = [
        f'<section id="ch-{idx:02d}">',
        f"<h2>{_escape_html(title_main)}</h2>",
        f'<time datetime="{_fmt_iso_duration(start)}">{fmt_time(start)}</time>',
        f"<p>{_escape_html(body_main)}</p>",
    ]

    for lang in langs[1:]:
        title_t = _pick(title_dict, [lang])
        body_t = _pick(body_dict, [lang])
        if title_t and body_t:
            parts.append(f'<div class="translation" lang="{lang}">')
            parts.append(f'<h3 class="translation-title">{_escape_html(title_t)}</h3>')
            parts.append(f"<p>{_escape_html(body_t)}</p>")
            parts.append("</div>")

    parts.append("</section>")
    return "\n".join(parts)


def _build_toc(chapters: list[dict],
               main_lang: str | None = None) -> str:
    """目錄區塊，每章一個指向對應 section 的連結。只列主語言標題。"""
    if main_lang is None:
        main_lang = "zh-TW"
    items: list[str] = []
    for i, chapter in enumerate(chapters, 1):
        title_dict = chapter.get("title") or {}
        if isinstance(title_dict, str):
            title_dict = {"zh-TW": title_dict}
        title = _pick(title_dict, [main_lang, "zh-TW"])
        title = _escape_html(str(title or ""))
        items.append(f'<li><a href="#ch-{i:02d}">{title}</a></li>')

    return f'<nav><ul>{"".join(items)}</ul></nav>'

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
        title = _escape_html(_pick(ch.get("title"), ["zh-TW"]))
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
/* 設計變數：淺色模式。深色模式只改這一組，其餘規則全部沿用。 */
:root {
    --bg: #ffffff;
    --fg: #1a1a1a;
    --fg-muted: #5a5a5a;
    --fg-subtle: #767676;
    --line: #e2e2e2;
    --line-strong: #cfcfcf;
    --surface: #f7f7f8;
    --surface-border: #e6e6e8;
    --accent: #2c5aa0;
}

@media (prefers-color-scheme: dark) {
    :root {
        --bg: #16181c;
        --fg: #e8e8ea;
        --fg-muted: #a8a8ad;
        --fg-subtle: #8b8b90;
        --line: #2a2d33;
        --line-strong: #3a3d44;
        --surface: #1e2126;
        --surface-border: #2f333a;
        --accent: #7aa7e8;
    }
}

/* 基礎樣式 */
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC",
       "PingFang TC", sans-serif;
       line-height: 1.7; margin: 0; padding: 1.5rem;
       background: var(--bg); color: var(--fg);
       -webkit-font-smoothing: antialiased; }
main { max-width: 760px; margin: 0 auto; }
article { margin: 0; }
section { margin-bottom: 2.5rem; }
h2 { font-size: 1.35rem; margin-top: 2rem; margin-bottom: 0.75rem;
     color: var(--fg); letter-spacing: -0.01em; }
h2:first-child { margin-top: 0; }
p { margin: 0.75rem 0; }
time { font-size: 0.875rem; color: var(--fg-subtle); font-variant-numeric: tabular-nums; }
figure { margin: 1rem 0; text-align: center; }
figcaption { font-size: 0.875rem; color: var(--fg-subtle); }
.channel { font-size: 0.875rem; color: var(--fg-muted); margin-bottom: 1.25rem; }
.overall { font-size: 1.15rem; margin-bottom: 2rem; line-height: 1.75;
           padding-left: 1rem; border-left: 3px solid var(--line-strong); }

/* 響應式：手機 < 768px */
@media (max-width: 768px) {
    body { font-size: 16px; padding: 1rem; }
    article { padding: 0.5rem; }
}

/* 響應式：平板 768–1199px */
@media (min-width: 768px) and (max-width: 1199px) {
    /* nav 也要跟 main 一樣置中對齊（2026-12-05 實測）。
       原本只有 main 有 max-width，nav 是全寬 1136px 靠左，
       視覺上目錄與內文錯位。 */
    main { max-width: 760px; margin: 0 auto; }
    nav { max-width: 760px; margin: 0 auto; }
}

/* 響應式：桌面 ≥ 1200px，兩欄佈局。
   body 只有 <main> 與 <nav> 兩個子元素，所以 flex 只會作用在這兩者上。 */
@media (min-width: 1200px) {
    body { display: flex; align-items: flex-start; gap: 2.5rem; }
    main { max-width: none; flex: 2; order: 2; min-width: 0; }
    nav { position: sticky; top: 1.5rem; flex: 0 0 240px; max-width: 240px; order: 1; }
}

/* 連結與列表樣式 */
a { color: var(--accent); text-decoration: none; }
a:hover, a:focus-visible { text-decoration: underline; }
nav ul { list-style: none; padding: 0; margin: 0; }
nav li { margin: 0.6rem 0; font-size: 0.9375rem; line-height: 1.5; }
nav a { color: var(--fg-muted); }
nav a:hover { color: var(--accent); }

/* 章節 */
section[id^="ch-"] { padding-bottom: 1.5rem; border-bottom: 1px solid var(--line); }
section[id^="ch-"]:last-of-type { border-bottom: none; }
section[id^="ch-"] h2 { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0.5rem; }
section[id^="ch-"] h2 time { font-weight: 400; }
.translation { margin-top: 1.5em; padding-left: 1em; border-left: 3px solid var(--line); }
.translation h3.translation-title {
    font-size: 0.95em; font-weight: normal; color: var(--fg-muted);
    margin: 0 0 0.5em 0; font-style: italic;
}

/* 逐字稿區段 */
#transcript { margin-top: 3rem; padding-top: 2.5rem; border-top: 1px solid var(--line-strong); }
#transcript h2 { font-size: 1.4rem; margin-bottom: 2rem; }
.transcript-chapter { margin-bottom: 2.5rem; }
.transcript-chapter:last-child { margin-bottom: 0; }
.transcript-chapter h3 { font-size: 1rem; font-weight: 600; margin: 0 0 0.5rem 0;
                         color: var(--fg); display: flex; flex-wrap: wrap;
                         align-items: baseline; gap: 0.5rem; }
.transcript-chapter time { margin-left: 0; font-weight: 400; }
.transcript-chapter pre {
    background: var(--surface);
    color: var(--fg);
    border: 1px solid var(--surface-border);
    padding: 1rem 1.25rem;
    border-radius: 6px;
    white-space: pre-wrap;
    word-break: break-word;
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, monospace;
    font-size: 0.875rem;
    line-height: 1.75;
    margin: 0;
    overflow-x: auto;
}

/* 深色模式下 pre 的對比度：底色已由 --surface 控制，這裡不再覆寫 */
@media (prefers-color-scheme: dark) {
    .transcript-chapter pre { box-shadow: inset 0 0 0 1px rgba(255,255,255,0.02); }
}

"""


def render_html(summary: dict, meta: dict,
                outdir: Path | str | None = None,
                langs: list[str] | None = None) -> Path:
    """組裝完整 HTML 並寫檔，回傳寫入路徑。"""
    if not meta.get("id"):
        raise RenderError("meta 缺少必要欄位：id")

    if langs is None:
        langs = ["zh-TW"]

    chapters = list(summary.get("chapters", []) or [])
    if not chapters:
        raise RenderError("章節列表為空")

    lang = str(meta.get("lang", "zh-Hant") or "zh-Hant")
    # 檔名用標題 slug，與 md/pdf 一致；三種格式同一個資料夾、同一個檔名主體。
    title = meta.get("title", "untitled") or "untitled"
    slug = slugify(title) or "untitled"
    out_dir = Path(outdir) if outdir is not None else Path.cwd()

    head = _build_head(meta, summary, langs)
    css = _build_css()
    toc = _build_toc(chapters, langs[0])

    overall_raw = summary.get("overall") or {}
    if isinstance(overall_raw, str):
        overall_raw = {"zh-TW": overall_raw}
    overall_main = _pick(overall_raw, [langs[0], "zh-TW"])
    # 使用者裁定 B（2026-12-09）：摘要要列出 --out-lang 的全部語言，
    # 不是只給主語言。主語言用 .overall，其餘用 .overall-alt。
    #
    # 主段會回退到 zh-TW（langs[0] 沒有 overall 時）。若 zh-TW 也在
    # langs 內，alt 迴圈會把它再列一次 —— 同一句話出現兩次。
    # 所以先算出「主段實際用的是哪個語言」，其餘迴圈跳過它。
    _main_cands = [c for c in [langs[0], "zh-TW"] if _pick(overall_raw, [c])]
    _main_key = _main_cands[0] if _main_cands else None
    overall_alts: list[tuple[str, str]] = []
    for _lang in langs[1:]:
        if _lang == _main_key:
            continue
        _t = _pick(overall_raw, [_lang])
        if _t:
            overall_alts.append((_lang, _t))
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
        # 目錄放在 <main> 之前（2026-12-05 修正）。桌面上靠 order 排列
        # （nav order:1、main order:2），順序不影響兩欄版面；窄螢幕沒有
        # flex，DOM 順序就是視覺順序 —— nav 在後的話，手機要捲過整份
        # 逐字稿（實測 25,000px）才看得到目錄。
        toc,
        "<main>",
    ]

    if channel:
        html_parts.append(f'<p class="channel">{_escape_html(channel)}</p>')

    if overall_main:
        html_parts.append(f'<p class="overall">{_escape_html(overall_main)}</p>')
    for _lang, _t in overall_alts:
        _disp = LANG_DISPLAY.get(_lang, _lang)
        html_parts.append(
            f'<p class="overall overall-alt" lang="{_lang}">'
            f'<span class="tr-label">{_escape_html(_disp)}</span> '
            f'{_escape_html(_t)}</p>'
        )

    html_parts.append("<article>")
    for i, chapter in enumerate(chapters):
        html_parts.append(_build_chapter_section(dict(chapter), i + 1, langs))
    html_parts.append("</article>")

    # 逐字稿附錄必須在 </main> 之前（2026-12-05 修正）。
    # body{display:flex} 的 flex item 是 body 的「直接子元素」；放在 </main>
    # 之後就成了第三個 flex item，實測在 1440px 下 <main> 被壓成 width=0、
    # 逐字稿區反而佔滿左側 1057px，摘要欄位只剩一個字的寬度。
    transcript = _render_transcript(summary)
    if transcript:
        html_parts.append(transcript)

    html_parts.append("</main>")
    html_parts.append("</body>")
    html_parts.append("</html>")

    html = "\n".join(html_parts)

    out_dir.mkdir(parents=True, exist_ok=True)
    # 寫入前拒絕 symlink，並確認解析後仍在 out_dir 內（工單安全-1）。
    out_path = _safe_write_path(out_dir / f"{slug}.html", root=out_dir)
    # O_NOFOLLOW：若檢查後路徑被換成 symlink，open 直接 ELOOP。
    _write_no_follow(out_path, html)
    return out_path
