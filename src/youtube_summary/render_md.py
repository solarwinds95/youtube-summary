"""Markdown 輸出（ticket 08）。"""

from __future__ import annotations

import re
from pathlib import Path

from .summarize import _provenance_warning


class RenderError(RuntimeError):
    """Markdown 產生失敗。"""


_PROVENANCE_LABELS: dict[str, str] = {
    "manual": "人工字幕（作者提供）",
    "auto": "YouTube 自動字幕（機器產生）",
    "whisper": "本地語音轉錄",
    "description": "影片說明欄（無字幕）",
}

_MD_SPECIAL = re.compile(r"([\`*_{}\[\]()#+\-.!])")
_MD_SPECIAL_NO_HASH = re.compile(r"([\`*_{}\[\]()+\-.!])")
_NON_SLUG = re.compile(r"[^\w\u4e00-\u9fff-]+")


def _slugify(title: str) -> str:
    """標題 → 檔名 slug，去標點、空白轉 `-`，最多 50 字元。"""
    slug = _NON_SLUG.sub("-", title or "").strip("-")
    return slug[:50]


def _escape_md(text: str, at_line_start: bool = False) -> str:
    """最小 Markdown 轉義。

    `\\` `` ` * _ { } [ ] ( ) # + - . ! 皆轉義；`#` 在標題開頭時
    轉義可避免改變 ATX 標題層級。
    不使用 html.escape，避免把中文與引號也轉掉。

    `at_line_start` 為 True 時，連 `#` 也轉義（用於 `# {title}` 的標題文字）。
    預設 False 表示行中，此時 `#` 不轉義。
    """
    if at_line_start:
        return _MD_SPECIAL.sub(r"\\\1", text)
    # 行中：# 不轉義（只有行首的 # 才會改變 ATX 標題層級）
    return _MD_SPECIAL_NO_HASH.sub(r"\\\1", text)


def _fmt_time(seconds: float) -> str:
    """秒 → hh:mm:ss（含小時）或 mm:ss。"""
    total = int(round(float(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _is_chinese(chapter: dict) -> bool:
    lang = str(chapter.get("lang", "") or "")
    return lang.lower().startswith("zh")


def _fmt_range(start: float, end: float) -> str:
    """回傳 'hh:mm:ss–hh:mm:ss' 或 'mm:ss–mm:ss'，兩端同格式。

    若 max(start, end) >= 3600，兩端都用 hh:mm:ss；否則兩端都用 mm:ss。
    """
    use_hours = max(start, end) >= 3600

    def _fmt(seconds: float) -> str:
        total = int(round(float(seconds)))
        hours, rem = divmod(total, 3600)
        minutes, secs = divmod(rem, 60)
        if use_hours:
            return f"{hours:02d}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}"

    return f"{_fmt(start)}–{_fmt(end)}"


def _render_header(meta: dict, summary: dict) -> str:
    title = _escape_md(str(meta.get("title", "untitled") or "untitled"), at_line_start=True)
    lines: list[str] = [f"# {title}", ""]

    meta_parts: list[str] = []
    url = meta.get("url")
    if url:
        meta_parts.append(f"> **來源**：{url}")
    channel = meta.get("channel")
    if channel:
        meta_parts.append(f"> **頻道**：{channel}")
    duration = meta.get("duration")
    n_chapters = len(summary.get("chapters", []))
    if duration is not None:
        meta_parts.append(
            f"> **時長**：{_fmt_time(float(duration))}　｜　**章節數**：{n_chapters}"
        )
    else:
        meta_parts.append(f"> **章節數**：{n_chapters}")
    provenance = str(summary.get("provenance", "") or "")
    label = _PROVENANCE_LABELS.get(provenance, provenance)
    meta_parts.append(f"> **逐字稿來源**：{label}")
    if meta_parts:
        lines.extend(meta_parts)
        lines.append("")

    warning = _provenance_warning(provenance)
    if warning:
        lines.append(warning)
        lines.append("")

    overall = str(summary.get("overall", "") or "")
    lines.extend(["## 一句話總結", "", overall, "", "---", "", "## 章節"])
    return "\n".join(lines)


def _render_chapter(chapter: dict, idx: int,
                    frames: list[Path] | None) -> str:
    title = _escape_md(str(chapter.get("title", "") or ""))
    timerange = _fmt_range(
        float(chapter.get("start", 0) or 0),
        float(chapter.get("end", 0) or 0),
    )
    zh = str(chapter.get("zh", "") or "")

    lines: list[str] = [
        f"### {idx:02d}. {title}　`{timerange}`",
        "",
        zh,
    ]

    if not _is_chinese(chapter):
        en = chapter.get("en")
        if en:
            lines.extend(["", f"**English** — {en}"])

    if frames and idx <= len(frames):
        frame = Path(frames[idx - 1])
        lines.extend(["", f"![{title}](frames/{frame.name})"])

    lines.append("")
    lines.append("---")
    return "\n".join(lines)


def render_markdown(summary: dict, meta: dict,
                    frames: list[Path] | None = None,
                    outdir: Path | None = None) -> Path:
    """輸出 {video_id}-{slug}.md，回傳寫入路徑。"""
    if not meta.get("id"):
        raise RenderError("meta 缺少必要欄位：id")

    video_id = str(meta["id"])
    title = meta.get("title", "untitled") or "untitled"
    slug = _slugify(title) or "untitled"

    out_dir = Path(outdir) if outdir is not None else Path.cwd()
    chapters = list(summary.get("chapters", []) or [])

    # 章節與圖片一對一時才在章節內嵌；否則全列於文末
    chapter_frames: list[Path] | None = None
    if frames and len(frames) == len(chapters):
        chapter_frames = [Path(p) for p in frames]

    parts: list[str] = [_render_header(meta, summary)]
    for i, ch in enumerate(chapters, 1):
        parts.append(_render_chapter(dict(ch), i, chapter_frames))

    if frames and chapter_frames is None:
        tail: list[str] = ["", "## 畫面截圖"]
        for p in frames:
            fp = Path(p)
            tail.append(f"![{fp.name}](frames/{fp.name})")
        parts.append("\n".join(tail))

    body = "\n".join(parts)
    if not body.endswith("\n"):
        body += "\n"

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{video_id}-{slug}.md"
    out_path.write_text(body, encoding="utf-8")
    return out_path
