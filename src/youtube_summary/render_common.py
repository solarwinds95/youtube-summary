"""Shared helpers for the renderers and the summariser.

Slug generation, time formatting, and the Chinese-language test used to be
copied into each module. The copies drifted -- _slugify('') returned an empty
string in render_md but 'untitled' in render_pdf, so an untitled video got
the filename "abc123-.md" -- and now live here, one implementation each.
"""

from __future__ import annotations

import re
from pathlib import Path

__all__ = ["slugify", "is_chinese_lang", "is_chinese_chapter",
           "fmt_time", "fmt_range", "frame_src"]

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


def frame_src(frame: Path | str, root: Path | str | None = None) -> str:
    """圖片在文件裡的相對路徑：從 frames/ 那一層往後全部保留。

    使用者裁定（2026-11-29）：圖檔路徑含 video_id，避免不同影片互相覆蓋。
    所以輸出目錄長這樣（cli._extract_and_describe 每章寫一個子目錄）：

        out_dir/frames/<video_id>/chNNN/frame_12.0.jpg

    文件裡的相對路徑必須完整對應，否則 html 找不到圖：

        frames/<video_id>/chNNN/frame_12.0.jpg

    chNNN 是章節序號（從 000 起）。同一支影片不同章的圖，即使秒數相同也不會互相覆蓋。

    **不做層數驗證**：找**前面往後的第一個**"frames" 目錄名，把它之後的全部接起來。
    為什麼是第一個不是最後一個：video_id 可能剛好叫 "frames"
    （YouTube ID 是任意字串）。用最後一個會吃掉 video_id 那層：
    frames/frames/ch000/x.jpg → ch000/x.jpg（錯）
    用第一個：frames/frames/ch000/x.jpg（正確）

    只有路徑裡完全沒有 frames 那層時，才退回 frames/<檔名>
    （手動呼叫 renderer 的測試會走這條）。
    """
    p = Path(frame)

    # 有 root 時用相對路徑算，避免祖先目錄剛好也叫 frames 時抓錯層。
    # 例：/tmp/frames/abc/out/frames/vid1/ch000/x.jpg
    #   取第一個 frames -> frames/abc/out/frames/... （錯）
    #   相對 outdir      -> frames/vid1/ch000/x.jpg  （對）
    if root is not None:
        rel = None
        # 未解析（lexical）比對優先：這樣 symlink 指向 outdir 內另一目錄時，
        # 仍能得到 frames/<vid>/x.jpg，不會把 video_id 那層吃掉。
        # resolve 當後備，處理「路徑含 ../ 或 symlink 指向 root 外」的情況。
        for cand, root_c in ((p, Path(root)), (p.resolve(), Path(root).resolve())):
            try:
                rel = cand.relative_to(root_c)
                break
            except ValueError:
                continue

        if rel is not None:
            # 圖片在 outdir/frames/ 底下：相對路徑就是文件裡要的路徑。
            if rel.parts and rel.parts[0] == "frames":
                return rel.as_posix()
            # 在 outdir 內但不在 frames/ 下：慣例是 frames/<檔名>。
            # 不回退到「找第一個 frames」——那會吃到 outdir 的祖先目錄。
            return f"frames/{rel.name}"

    parts = p.parts
    for i, part in enumerate(parts):
        if part == "frames":
            return "/".join(parts[i:])
    return f"frames/{p.name}"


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
