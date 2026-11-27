"""Shared helpers for the three renderers.

render_md / render_pdf / render_html 各自複製了一份 _slugify 與 _is_chinese。
複製的版本會漂移：_slugify('') 在 md 回空字串、在 pdf 回 'untitled'，
所以無名影片在 md 會得到 "abc123-.md"。集中在這裡，行為只有一種。
"""

from __future__ import annotations

import re

__all__ = ["slugify", "is_chinese_chapter"]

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
