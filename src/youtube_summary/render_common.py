"""Shared helpers for the renderers and the summariser.

Slug generation, time formatting, and the Chinese-language test used to be
copied into each module. The copies drifted -- _slugify('') returned an empty
string in render_md but 'untitled' in render_pdf, so an untitled video got
the filename "abc123-.md" -- and now live here, one implementation each.
"""

from __future__ import annotations

import re

__all__ = ["slugify", "is_chinese_lang", "is_chinese_chapter",
           "fmt_time", "fmt_range", "_pick", "_clip3"]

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


def is_chinese_lang(lang: str) -> bool:
    """True for zh and any zh-* variant (zh-TW, zh-Hans, ZH-Hant).

    Prefix rather than exact match because summarise.py sees whatever the
    source declared -- zh, zh-TW, zh-Hant -- and all of them mean the text is
    already Chinese and no translation pass is needed.
    """
    return str(lang or "").lower().startswith("zh")


def is_chinese_chapter(chapter: dict) -> bool:
    """True when the chapter's source language is Chinese."""
    return is_chinese_lang(chapter.get("lang", ""))


def _pick(d: dict | None, langs: list[str]) -> str:
    """依 langs 順序取第一個存在的非空鍵；都沒有回 ""。"""
    if not isinstance(d, dict):
        return ""
    for lang in langs:
        v = d.get(lang)
        if v and str(v).strip():
            return str(v)
    return ""


def _clip3(text: str) -> str:
    """截斷為最多 3 行非空行（用於一句話總結）。"""
    lines = [ln for ln in str(text or "").splitlines() if ln.strip()]
    return "\n".join(lines[:3])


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



def strip_fence(text: str) -> str:
    """剝掉 LLM 偶爾加的 ```json ... ``` 或 ``` ... ``` 圍欄。

    chapters.py 與 summarize.py 都要求模型直接輸出 JSON，兩邊都需要這一步；
    放在共用的地方，避免其中一邊 import 另一邊造成循環依賴。
    """
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    lines = lines[1:]                      # 去掉 ```json 或 ```
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()
