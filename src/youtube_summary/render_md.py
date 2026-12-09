"""Markdown 輸出（ticket 08）。"""

from __future__ import annotations

import re
from pathlib import Path

from .summarize import _provenance_warning
from .render_common import fmt_range, fmt_time, _pick, _clip3, slugify
from .langs import LANG_DISPLAY
from .local_guard import _safe_mkdir, _safe_write_path, _write_no_follow


from .errors import RenderError
_PROVENANCE_LABELS: dict[str, str] = {
    "manual": "人工字幕（作者提供）",
    "auto": "YouTube 自動字幕（機器產生）",
    "whisper": "本地語音轉錄",
    "description": "影片說明欄（無字幕）",
}

_MD_SPECIAL = re.compile(r"([\`*_{}\[\]()#+\-.!])")
_MD_SPECIAL_NO_HASH = re.compile(r"([\`*_{}\[\]()+\-.!])")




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








def _render_header(meta: dict, summary: dict,
                   langs: list[str] | None = None) -> str:
    if langs is None:
        langs = ["zh-TW"]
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
            f"> **時長**：{fmt_time(float(duration))}　｜　**章節數**：{n_chapters}"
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

    overall_raw = summary.get("overall") or {}
    if isinstance(overall_raw, str):
        overall_raw = {"zh-TW": overall_raw}
    main_lang = langs[0]
    overall_main = _clip3(_pick(overall_raw, [main_lang, "zh-TW"]))
    lines.extend(["## 摘要", "", overall_main])
    # 主段會回退到 zh-TW（main_lang 沒有 overall 時）。若 zh-TW 也在 langs 內，
    # 下面的迴圈會把它再列一次 —— 同一句話出現兩次（H10 實測，2026-12-09）。
    # 先算出主段實際用的語言，其餘跳過它。
    _main_cands = [c for c in [main_lang, "zh-TW"] if _pick(overall_raw, [c])]
    _main_key = _main_cands[0] if _main_cands else None
    for lang in langs[1:]:
        if lang == _main_key:
            continue
        text = _clip3(_pick(overall_raw, [lang]))
        if text:
            lines.extend(["", f"**{LANG_DISPLAY[lang]}** — {text}"])
    lines.append("")
    lines.extend(["---", "", "## 章節"])
    return "\n".join(lines)


def _render_chapter(chapter: dict, idx: int,
                    langs: list[str] | None = None) -> str:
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
    timerange = fmt_range(
        float(chapter.get("start", 0) or 0),
        float(chapter.get("end", 0) or 0),
    )

    lines: list[str] = [
        f"### {idx:02d}. {_escape_md(title_main)}　`{timerange}`",
        "",
        body_main,
    ]

    for lang in langs[1:]:
        title_t = _pick(title_dict, [lang])
        body_t = _pick(body_dict, [lang])
        if title_t and body_t:
            lines.extend(["", f"**{LANG_DISPLAY[lang]}** — {_escape_md(title_t)}", "", body_t])

    lines.append("")
    lines.append("---")
    return "\n".join(lines)


def _render_transcript(summary: dict) -> str:
    """逐字稿區塊。放所有章節之後。

    沒有 text_timed 的章節優雅跳過：某些來源（未來的新 kind）可能沒有
    帶時間戳的版本，那時整段逐字稿就只寫 text。
    """
    chapters = summary.get("chapters") or []
    if not chapters:
        return ""

    parts: list[str] = ["---", "", "## 逐字稿", ""]
    written = 0
    for i, ch in enumerate(chapters, 1):
        body = str(ch.get("text_timed") or ch.get("text") or "").strip()
        # text_timed 的格式是「[hh:mm:ss] 句子[hh:mm:ss] 句子」，句子之間沒有
        # 分隔符（chapters.py:_timed_text 的設計，刻意不改——A/B 實測證明
        # 給 LLM 加換行會讓它逐句解釋、捏造專有名詞音譯）。
        # 只在輸出層拆：每個非行首的時間戳前插一個換行。
        # (?<!^) 確保行首那個時間戳不會被再加一次換行（MULTILINE 才有作用，
        # 這裡用 re.M）。
        body = re.sub(r"(?<!^)(\[\d{2}:\d{2}:\d{2}\])", r"\n\1", body, flags=re.M)

        if not body:
            continue
        title = _escape_md(_pick(ch.get("title"), ["zh-TW"]))
        timerange = fmt_range(
            float(ch.get("start", 0) or 0),
            float(ch.get("end", 0) or 0),
        )
        parts.append(f"### {i:02d}. {title}　`{timerange}`")
        parts.append("")
        parts.append("```")
        parts.append(body)
        parts.append("```")
        parts.append("")
        written += 1

    return "\n".join(parts) if written else ""


def render_markdown(summary: dict, meta: dict,
                    outdir: Path | None = None,
                    out_path: Path | None = None,
                    langs: list[str] | None = None) -> Path:
    """輸出 {video_id}-{slug}.md，回傳寫入路徑。

    out_path 若指定，解析後必須仍在 outdir 之內，否則拒絕寫入（工單安全-1）。
    """
    if not meta.get("id"):
        raise RenderError("meta 缺少必要欄位：id")

    title = meta.get("title", "untitled") or "untitled"
    slug = slugify(title) or "untitled"

    out_dir = Path(outdir) if outdir is not None else Path.cwd()

    chapters = list(summary.get("chapters", []) or [])

    parts: list[str] = [_render_header(meta, summary, langs)]
    for i, ch in enumerate(chapters):
        parts.append(_render_chapter(dict(ch), i + 1, langs))

    transcript_block = _render_transcript(summary)
    if transcript_block:
        parts.append(transcript_block)


    body = "\n".join(parts)
    if not body.endswith("\n"):
        body += "\n"

    out_dir.mkdir(parents=True, exist_ok=True)
    if out_path is not None:
        final_out = Path(out_path)
    else:
        final_out = out_dir / f"{slug}.md"
    # 寫入前拒絕 symlink，並確認解析後仍在 out_dir 內（工單安全-1）。
    final_out = _safe_write_path(final_out, root=out_dir)
    # out_path 可能指向一個還不存在的子目錄（finish_pipeline 覆蓋舊檔時）；
    # 不建就會 FileNotFoundError。
    _safe_mkdir(final_out.parent, root=out_dir)
    # O_NOFOLLOW：若檢查後路徑被換成 symlink，open 直接 ELOOP。
    _write_no_follow(final_out, body)
    return final_out
