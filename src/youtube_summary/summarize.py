"""章節摘要生成（ticket 06）。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from . import llm


class SummaryError(RuntimeError):
    """摘要生成失敗。"""


_PROVENANCE_WARNINGS: dict[str, str | None] = {
    "auto": "⚠️ 本摘要基於 YouTube 自動字幕，數字與專有名詞可能有誤",
    "whisper": "ℹ️ 本摘要基於本地語音轉錄，可能有辨識誤差",
    "manual": None,
    "description": "⚠️ 本影片無字幕，摘要僅基於說明欄",
}


def _provenance_warning(provenance: str) -> str | None:
    """回傳對應來源的警告訊息；manual 為 None，未知來源亦回 None。"""
    return _PROVENANCE_WARNINGS.get(provenance)


def _is_chinese_lang(lang: str) -> bool:
    return lang.lower().startswith("zh")


def _build_chapter_prompt(chapter: dict, lang: str, want_english: bool) -> str:
    title = chapter.get("title", "")
    text = chapter.get("text", "")
    parts = [
        f"章節標題：{title}",
        "",
        "逐字稿內容：",
        text,
        "",
        "請用 2–4 句中文摘要這段講了什麼，使用台灣用詞。",
        "**務必保留逐字稿中出現的年份、金額、人數、百分比等具體數字**"
        "（例如「2020 年」「16000 名員工」「13%」都要寫進摘要）。",
        "保留人名、機構名、產品名等專有名詞。",
        "只輸出摘要本身，不要前綴、不要標題、不要說明你在做什麼。",
    ]
    if want_english:
        parts.append("另外請提供對應的英文摘要（段落對齊，不逐句）。")
    return "\n".join(parts)


def _build_overall_prompt(chapters: list[dict], meta: dict) -> str:
    title = meta.get("title", "這支影片")
    lines = [f"影片標題：{title}", "", "各章節摘要："]
    for i, c in enumerate(chapters, 1):
        lines.append(f"{i}. {c.get('zh', '')}")
    lines.append("")
    lines.append("請用 1–2 句中文給出整支影片的一句話總結，不要重複章節摘要原文。")
    return "\n".join(lines)


def summarize_chapter(chapter: dict, lang: str,
                      llm_call: Callable[[str], str] | None = None) -> dict:
    """產出單章中文摘要；非中文原片同時產出英文。

    回傳章節資料副本，含 zh 與 en 欄位。
    中文原片：en 為 None；其他語言（英文、日、德…）：zh + en 都有。
    """
    if llm_call is None:
        llm_call = llm.chat

    want_english = not _is_chinese_lang(lang)
    prompt = _build_chapter_prompt(chapter, lang, want_english)

    zh = llm_call(prompt)
    if not zh or not zh.strip():
        raise SummaryError("章節摘要為空字串")

    result = dict(chapter)
    result["lang"] = lang
    result["zh"] = zh.strip()
    result["en"] = None

    if want_english:
        en_prompt = (
            prompt
            + "\n\n請將上述中文摘要譯成英文，保持段落對應，不逐句翻譯。"
        )
        en = llm_call(en_prompt)
        if not en or not en.strip():
            raise SummaryError("英文摘要為空字串")
        result["en"] = en.strip()

    return result


def summarize_overall(chapters: list[dict], meta: dict,
                      llm_call: Callable[[str], str] | None = None) -> str:
    """產出整支影片的一句話中文總結（map-reduce，只餵章節摘要）。"""
    if llm_call is None:
        llm_call = llm.chat

    if not chapters:
        raise SummaryError("章節列表為空")

    prompt = _build_overall_prompt(chapters, meta)
    result = llm_call(prompt)
    if not result or not result.strip():
        raise SummaryError("整體總結為空字串")

    return result.strip()


def add_english(chapters: list[dict],
                llm_call: Callable[[str], str] | None = None) -> list[dict]:
    """為非中文原片的章節補英文摘要；中文原片 en 保持 None。"""
    if llm_call is None:
        llm_call = llm.chat

    result: list[dict] = []
    for chapter in chapters:
        new_chapter = dict(chapter)
        lang = chapter.get("lang", "zh")

        if _is_chinese_lang(lang):
            new_chapter["en"] = None
            result.append(new_chapter)
            continue

        if chapter.get("en"):
            result.append(new_chapter)
            continue

        en_prompt = (
            f"章節標題：{chapter.get('title', '')}\n\n"
            f"中文摘要：{chapter.get('zh', '')}\n\n"
            "請將上述中文摘要譯成英文，保持段落對應。"
        )
        en = llm_call(en_prompt)
        if not en or not en.strip():
            raise SummaryError("英文摘要為空字串")
        new_chapter["en"] = en.strip()
        result.append(new_chapter)

    return result


def summarize_all(chapters: list[dict], meta: dict, lang: str,
                  llm_call: Callable[[str], str] | None = None,
                  max_workers: int = 3) -> tuple[list[dict], str]:
    """並行產出所有章節摘要與整體總結。

    max_workers 用於 ThreadPoolExecutor；測試時可設為 1。
    """
    if llm_call is None:
        llm_call = llm.chat

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(summarize_chapter, c, lang, llm_call): i
            for i, c in enumerate(chapters)
        }
        indexed: dict[int, dict] = {}
        for future in as_completed(futures):
            idx = futures[future]
            indexed[idx] = future.result()

    summarized = [indexed[i] for i in range(len(chapters))]
    overall = summarize_overall(summarized, meta, llm_call)

    return summarized, overall
