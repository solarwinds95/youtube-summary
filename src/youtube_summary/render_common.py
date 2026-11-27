"""Shared helpers for the three renderers.

render_md / render_pdf / render_html 各自複製了一份 _slugify 與 _is_chinese。
複製的版本會漂移：_slugify('') 在 md 回空字串、在 pdf 回 'untitled'，
所以無名影片在 md 會得到 "abc123-.md"。集中在這裡，行為只有一種。
"""

from __future__ import annotations

import re

__all__ = ["slugify", "is_chinese_chapter", "fmt_time", "fmt_range"]

# 保留 CJK、英數、連字符；其餘換成連字符。
_NON_SLUG = re.compile(r"[^\w\u4e00-\u9fff-]+", re.UNICODE)
_MULTI_DASH = re.compile(r"-{2,}")
_SLUG_MAX = 50


def slugify(text: str, fallback: str = "untitled") -> str:
    """Make a filesystem-safe slug, capped at 50 characters.

    Returns `fallback` when nothing survives -- an empty slug produces
    filenames like "abc123-.md", which is worse than a generic name.
    """
    s = _NON_SLUG.sub("-", str(text or "").strip())
    s = _MULTI_DASH.sub("-", s).strip("-")
    s = s[:_SLUG_MAX].strip("-")
    return s or fallback


def is_chinese_chapter(chapter: dict) -> bool:
    """True when the chapter's source language is Chinese."""
    lang = str(chapter.get("lang", "") or "")
    return lang.lower().startswith("zh")


def fmt_time(seconds: float, force_hours: bool = False) -> str:
    """Format seconds as mm:ss, or hh:mm:ss when the value reaches an hour.

    force_hours pads a short value to hh:mm:ss so both ends of a range can
    share a shape -- 59:50 next to 01:00:10 reads as a typo.
    """
    total = int(round(float(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours or force_hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def fmt_range(start: float, end: float) -> str:
    """'hh:mm:ss–hh:mm:ss' or 'mm:ss–mm:ss', both ends in the same shape."""
    use_hours = max(float(start), float(end)) >= 3600
    return f"{fmt_time(start, use_hours)}–{fmt_time(end, use_hours)}"
