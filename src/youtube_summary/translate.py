"""翻譯模組：把已產出的中文章節摘要與總結，譯成目標語言（spec §6）。

設計原則：
- zh-TW 永不翻譯（D10），由 needs_translation 第一行擋，這裡再加一道
  顯式守門（zh-TW 永不翻譯），讓意圖可見。
- 整批抛錯，不留半成品：先把全部譯文算出來（Phase 1），任何一個
  target/章節最終失敗就直接拋 SummaryError，什麼都不寫回；全部
  成功後再一次性寫回 summary（Phase 2）。
- 不搬 summarize.py 的 `_translate_en`，只 import 它的閘門函式
  (`_is_error_like`, `_violates_en`) 與 `_SUMMARIZE_MAX_TOKENS`。
"""

from __future__ import annotations

import re
from typing import Callable

from .errors import SummaryError
from .langs import LANG_DISPLAY, needs_translation
from .summarize import _SUMMARIZE_MAX_TOKENS, _is_error_like, _violates_en
from . import llm

# spec §6.5：只對這些目標語言套 _violates_en CJK 閘門；ja 與 zh-CN 不檢查。
_EN_GATE_TARGETS = ("en", "de", "fr", "nl", "ko")

# 譯文輸出分隔符（單一真實來源；prompt 與 parser 皆引用，避免重複定義）。
_TITLE_SEP = "<<<TITLE>>>"
_BODY_SEP = "<<<BODY>>>"
_END_SEP = "<<<END>>>"


def _context_line(src_lang: str, target: str) -> str:
    if src_lang == "zh":
        return "（此段為純翻譯，原文即中文摘要。）"
    return (
        f"（此中文摘要譯自{LANG_DISPLAY[src_lang]}影片，請譯成"
        f"{LANG_DISPLAY[target]}。）"
    )


def _build_translation_prompt(title: str, body: str, target: str,
                              src_lang: str) -> str:
    """單次翻譯 prompt（章節標題 + 摘要）。不用空行分割，以
    TITLE/BODY/END / <<<END>>> 分隔符切分輸出。"""
    return "\n".join([
        "你是專業譯者。以下是一段中文的影片章節，請譯成"
        + LANG_DISPLAY[target] + "。",
        _context_line(src_lang, target),
        "規則：",
        "- 只能翻譯，不得添加原文沒有的內容、形容詞或背景知識。",
        "- 保留原文中的數字、人名、機構名、產品名。",
        "- 段落與原文對應，不要合併或拆分段落。",
        "- 不要加任何說明、標註、譯註、前綴。",
        "輸入：",
        "【章節標題】",
        title,
        "【章節摘要】",
        body,
        "輸出格式（嚴格遵守，不可改動分隔行）：",
        _TITLE_SEP,
        "（標題譯文，單行）",
        _BODY_SEP,
        "（摘要譯文）",
        _END_SEP,
    ])


def _build_overall_translation_prompt(overall_zh: str, target: str) -> str:
    """一句話總結翻譯 prompt（只輸出譯文本身，不超過三行）。"""
    return "\n".join([
        "你是專業譯者。以下是一句話影片總結（中文），請譯成"
        + LANG_DISPLAY[target] + "。",
        "只能翻譯，不得添加內容。譯文不超過三行。只輸出譯文本身。",
        overall_zh,
    ])


def _parse_translation(raw: str) -> tuple[str, str]:
    """解析譯文，回傳 (title, body)。格式錯誤拋 SummaryError。"""
    pattern = (
        re.escape(_TITLE_SEP) + r"\s*(.+?)\s*"
        + re.escape(_BODY_SEP) + r"\s*(.+?)\s*"
        + re.escape(_END_SEP)
    )
    m = re.search(pattern, raw, re.S)
    if not m:
        raise SummaryError(f"翻譯格式不符分隔符：{raw[:60]}")
    title, body = m.group(1).strip(), m.group(2).strip()
    if not title or not body:
        raise SummaryError("翻譯標題或摘要為空")
    return title, body


def _translate_one(title_src: str, body_src: str, target: str,
                   src_lang: str,
                   llm_call: Callable[[str], str]) -> tuple[str, str]:
    """譯單章的標題與摘要（一次 LLM 呼叫產出兩者）。解析失敗重試
    一次（同 prompt），再失敗拋 SummaryError。"""
    prompt = _build_translation_prompt(title_src, body_src, target, src_lang)
    last_err: SummaryError | None = None
    for _attempt in range(2):
        raw = llm_call(prompt)
        if not raw or not raw.strip():
            last_err = SummaryError(f"{target} 譯文為空字串")
            continue
        try:
            title, body = _parse_translation(raw)
        except SummaryError as e:
            last_err = e
            continue  # 重試一次，同 prompt
        if _is_error_like(title) or _is_error_like(body):
            last_err = SummaryError(f"{target} 譯文仍是錯誤訊息")
            continue
        if target in _EN_GATE_TARGETS:
            if _violates_en(title) or _violates_en(body):
                last_err = SummaryError(f"{target} 譯文混入中文")
                continue
        return title, body
    raise last_err or SummaryError(f"{target} 譯文重試後仍失敗")


def _translate_overall(overall_src: str, target: str,
                       src_lang: str,
                       llm_call: Callable[[str], str]) -> str:
    """譯一句話總結（單純文字，不經 _parse_translation）。"""
    prompt = _build_overall_translation_prompt(overall_src, target)
    last_err: SummaryError | None = None
    for _attempt in range(2):
        raw = llm_call(prompt)
        if not raw or not raw.strip():
            last_err = SummaryError(f"{target} 總結譯文為空字串")
            continue
        text = raw.strip()
        if _is_error_like(text):
            last_err = SummaryError(f"{target} 總結仍是錯誤訊息")
            continue
        if target in _EN_GATE_TARGETS and _violates_en(text):
            last_err = SummaryError(f"{target} 總結混入中文")
            continue
        return text
    raise last_err or SummaryError(f"{target} 總結重試後仍失敗")


def translate_summary(summary: dict, src_lang: str,
                      out_langs: list[str],
                      llm_call: Callable[[str], str] | None = None) -> dict:
    """原地補上各語言的 title / body / overall。回傳 summary。

    zh-TW 永不翻譯；其餘目標依 needs_translation 決定。整批抛錯，
    不留半成品。
    """
    if llm_call is None:
        llm_call = llm.short_call(_SUMMARIZE_MAX_TOKENS)

    # Phase 0：決定要翻譯的目標（zh-TW 永遠排除，顯式守門）。
    targets_to_translate: list[str] = []
    for target in out_langs:
        if target == "zh-TW":
            continue  # zh-TW 永不翻譯（D10；needs_translation 第一行即擋）
        if needs_translation(src_lang, target):
            targets_to_translate.append(target)

    if not targets_to_translate:
        return summary

    # Phase 1：全部先算出來，任何失敗直接拋，不寫部分結果。
    overall_translations: dict[str, str] = {}
    for target in targets_to_translate:
        overall_src = (summary.get("overall") or {}).get("zh-TW")
        if not overall_src:
            raise SummaryError(
                f"overall 缺少 zh-TW 原文，無法翻譯 {target}"
            )
        overall_translations[target] = _translate_overall(
            overall_src, target, src_lang, llm_call
        )

    chapter_translations: list[tuple[dict, dict[str, tuple[str, str]]]] = []
    for chapter in summary.get("chapters", []):
        title_src = (chapter.get("title") or {}).get("zh-TW")
        body_src = (chapter.get("body") or {}).get("zh-TW")
        # 來源不存在就不能譯：靜默跳過會讓輸出缺一語言而不報錯。
        # 與 overall 的處理一致（上方 overall_src 缺時也拋 SummaryError）。
        if not title_src or not body_src:
            raise SummaryError(
                f"章節缺少 zh-TW 原文（title={bool(title_src)}，body={bool(body_src)}），"
                f"無法翻譯 {target}"
            )
        per_target: dict[str, tuple[str, str]] = {}
        for target in targets_to_translate:
            t_title, t_body = _translate_one(
                title_src, body_src, target, src_lang, llm_call
            )
            per_target[target] = (t_title, t_body)
        chapter_translations.append((chapter, per_target))

    # Phase 2：全部成功後才寫回（不留半成品）。
    for target, text in overall_translations.items():
        summary.setdefault("overall", {})[target] = text
    for chapter, per_target in chapter_translations:
        for target, (t_title, t_body) in per_target.items():
            chapter.setdefault("title", {})[target] = t_title
            chapter.setdefault("body", {})[target] = t_body

    return summary
