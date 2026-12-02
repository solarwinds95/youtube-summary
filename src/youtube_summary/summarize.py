"""章節摘要生成（ticket 06）。"""

from __future__ import annotations

import functools
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from . import llm


from .errors import SummaryError
from .render_common import is_chinese_lang, strip_fence
# Nemotron 是推理模型，思考也算進 max_tokens。章節摘要、翻譯、
# 一句話總結的 prompt 都比下面 DEFAULT_MAX_TOKENS 能容納的長，
# 尤其是中翻英（整章中文摘要翻成英文）。
# 4000 實測會在 finish_reason=length 被截斷成空 content。
_SUMMARIZE_MAX_TOKENS = 10000

# 一章最多幾張圖。不是美學上限，是總量控制：抽幀與 PDF 都隨張數線性變貴，
# 而一章 8 個以上的獨立視覺重點其實很少見（實測 99 分鐘影片每章 2-4 個）。
MAX_VISUAL_POINTS = 8

# 「[hh:mm:ss] 」→ 只取時間部分。容忍前後空白與缺秒的形式（LLM 偶爾回 mm:ss）。
_TIMESTAMP_RE = re.compile(r"^\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{1,2})\s*$")

_PROVENANCE_WARNINGS: dict[str, str | None] = {
    "auto": "⚠️ 本摘要基於 YouTube 自動字幕，數字與專有名詞可能有誤",
    "whisper": "ℹ️ 本摘要基於本地語音轉錄，可能有辨識誤差",
    "manual": None,
    "description": "⚠️ 本影片無字幕，摘要僅基於說明欄",
}


def _provenance_warning(provenance: str) -> str | None:
    """回傳對應來源的警告訊息；manual 為 None，未知來源亦回 None。"""
    return _PROVENANCE_WARNINGS.get(provenance)


# ── 輸出衛生：模型會申報缺席、會自帶譯註 ────────────────────
#
# 兩輪 prompt 否定指令（「不要列出沒有什麼」「不要說明」）都無效：
# 模型換種說法照舊。所以改成產出後驗證，命中就重試一次，再命中就拋錯。

# 中文摘要裡不該出現的「缺席申報」句式。
_ABSENCE_PATTERNS = (
    re.compile(r"未提及"),
    re.compile(r"未出現"),
    re.compile(r"未提到"),
    re.compile(r"沒有提及"),
    re.compile(r"沒有提到"),
    re.compile(r"沒有出現"),
    re.compile(r"未包含"),
)

# 英文譯文尾巴常見的模型自我說明，連同之前的空行一起吃掉。
_EN_NOTE_PATTERN = re.compile(
    r"\n*[（(]?\s*(?:note|註|备注|備註)[:：].*?[）)]?\s*$",
    re.IGNORECASE | re.DOTALL,
)

# 英文譯文裡不該出現的中文（證明它把原文也貼回去了）。
_CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]")

# 模型有時不回譯文，而是抱怨輸入有問題。這些不是譯文。
_ERROR_LIKE_PATTERNS = (
    re.compile(r"no\s+\w+(?:\s+\w+){0,6}\s+(?:was\s+)?provided", re.IGNORECASE),
    re.compile(r"nothing\s+to\s+translate", re.IGNORECASE),
    re.compile(r"無法翻譯|未提供|請提供.{0,4}文", re.IGNORECASE),
)


def _is_error_like(text: str) -> bool:
    """譯文其實是模型在抱怨輸入，而非翻譯結果。"""
    return any(p.search(text) for p in _ERROR_LIKE_PATTERNS)



def _violates_zh(text: str) -> bool:
    """中文摘要是否含有缺席申報句式。"""
    return any(p.search(text) for p in _ABSENCE_PATTERNS)


# 模型會在摘要尾巴加一句對整段的評價或再總結（「整體語氣輕鬆」、
# 「這主要介紹了…」）。那不是摘要，是模型對自己輸出的描述。
_META_TAIL_PATTERNS = (
    re.compile(r"[^。]*整體[^。]*。?\s*$"),
    re.compile(r"[^。]*(?:主要(?:是)?在|主要在於)[^。]*。?\s*$"),
    re.compile(r"[^。]*這是一段[^。]*的(?:內容|說明|描述)[^。]*。?\s*$"),
    re.compile(r"[^。]*章節標題為[^。]*。?\s*$"),
)


def _strip_meta_tail(text: str) -> str:
    """去掉模型在結尾加的評價句（「整體語氣輕鬆」那一類）。"""
    out = text
    for pat in _META_TAIL_PATTERNS:
        out = pat.sub("", out)
    # 清理殘留的空行與空白
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    return "\n".join(lines).strip()


def _clean_en(text: str) -> str:
    """移除譯文尾巴的模型自我說明。"""
    return _EN_NOTE_PATTERN.sub("", text).strip()


def _violates_en(text: str) -> bool:
    """英文譯文是否混入中文（門檻：> 10% 字元是 CJK）。"""
    if not text:
        return False
    cjk = len(_CJK_PATTERN.findall(text))
    return cjk > 0 and cjk / max(len(text), 1) > 0.1


def _build_chapter_prompt(chapter: dict, lang: str) -> str:
    """Build the Chinese-summary prompt.

    餵 text_timed（每句前面帶 [hh:mm:ss]），因為摘要要同時指出「哪個重點
    出現在第幾秒」，後續抽幀就會去那幾秒抓畫面。餵沒有時間軸的純文字時，
    模型只能猜時間，截圖與內容就對不起來。
    """
    title = chapter.get("title", "")
    text = chapter.get("text_timed") or chapter.get("text", "")
    return "\n".join([
        "以下是逐字稿，每句前面用 [hh:mm:ss] 標了它在影片中的時間。",
        "請只根據逐字稿內容寫摘要。",
        "",
        "逐字稿：",
        text,
        "",
        "請輸出一個 JSON 物件，只有兩個欄位：",
        '  "summary"：這段內容的重點整理，使用台灣用詞。長度由內容決定，'
        "不設句數上限。",
        '  "visual_points"：這段話裡值得截圖說明的重點，陣列，每項兩個欄位：',
        '      "t"：該重點在影片中的時間，格式 hh:mm:ss（照逐字稿上的時間寫，不要自己換算）。',
        '      "note"：一句話說明這個重點，15–30 字，句尾加句號。',
        "",
        "visual_points 的規則：",
        f"- 最多 {MAX_VISUAL_POINTS} 項。",
        "- 只挑「畫面上有東西可看」的重點：圖表、簡報、產品畫面、示範操作、"
        "具體的人物發言。純口述、沒有對應畫面的內容不要列。",
        "- 若整段都沒有可看的畫面，visual_points 給空陣列 []。",
        "- 時間必須落在這一章的時間範圍內，不要寫到別章的時間。",
        "",
        "summary 的規則：",
        "- 逐字稿裡出現的每一個數字（年份、金額、人數、百分比、倍數）都必須"
        "原樣保留，不可改寫、不可四捨五入、不可模糊化成「接近某數」。"
        "讀者要拿這些數字做決策，寫錯比不寫更糟。",
        "- 每一個提到的人名、機構名、產品名都要保留。",
        "- 逐字稿裡的論點、因果、轉折都要交代，不要只留結論。"
        "讀者看完摘要應該不需要回頭看影片。",
        "- 不要覆述章節標題，不要說明你做了什麼，不要列出「沒有什麼」，"
        "不要評價逐字稿的品質。",
        "- 不要加入逐字稿沒有的推論或背景知識。",
        "",
        "只輸出 JSON，不要加 ``` 圍欄，不要加任何說明文字。",
        "直接從 { 開始，不要複述逐字稿、不要解釋你的分析過程、"
        "不要說「讓我看看」或「首先」。第一個字元就是左大括號。",
    ])


def _parse_hms(value: object) -> float | None:
    """把 hh:mm:ss / mm:ss 轉成秒數。看不懂就回 None（呼叫端據此丟棄）。"""
    if not isinstance(value, str):
        return None
    m = _TIMESTAMP_RE.match(value)
    if m is None:
        return None
    h = int(m.group(1) or 0)
    mi = int(m.group(2))
    se = int(m.group(3))
    return float(h * 3600 + mi * 60 + se)


def _parse_summary_json(raw_text: str, chapter_start: float,
                        chapter_end: float) -> tuple[str, list[tuple[float, str]]]:
    """解析摘要 JSON，回 (summary, [(秒數, 說明)])。

    三種東西會被丟掉，因為它們都會讓後面的抽幀產生一張無用的截圖：
      - 時間寫成看不懂的格式（不猜、不補 0）
      - 時間落在章節範圍外（會抓到別章或影片外的畫面）
      - 說明是空白（那張圖沒有任何資訊價值）

    張數上限在最後套用，保留 LLM 給的順序（它照重要性排）。
    """
    text = strip_fence(raw_text)
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError) as e:
        raise SummaryError(f"摘要不是合法 JSON：{text[:60]}") from e

    if not isinstance(data, dict):
        raise SummaryError("摘要 JSON 最外層不是物件")

    summary = data.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise SummaryError("摘要 JSON 缺少 summary 欄位")

    raw_points = data.get("visual_points")
    points: list[tuple[float, str]] = []
    if isinstance(raw_points, list):
        for item in raw_points:
            if not isinstance(item, dict):
                continue
            sec = _parse_hms(item.get("t"))
            note = item.get("note")
            if sec is None or not isinstance(note, str) or not note.strip():
                continue
            if not (chapter_start <= sec <= chapter_end):
                continue
            points.append((sec, note.strip()))

    return summary.strip(), points[:MAX_VISUAL_POINTS]


def _summarize_and_points(chapter: dict, prompt: str,
                          llm_call: Callable[[str], str]
                          ) -> tuple[str, list[tuple[float, str]]]:
    """摘要 + 視覺重點，JSON 解析失敗就重試一次。

    兩次都失敗時拋錯而不是退化成「只有摘要」：靜默退化會讓使用者拿到
    一份沒有圖的文件，卻無從得知模型其實沒照格式回答。寧可大聲失敗。

    重試前把原始回覆附在 prompt 裡，讓模型看到自己剛才輸出了什麼。
    """
    start = float(chapter.get("start", 0) or 0)
    end = float(chapter.get("end", 0) or 0)

    first_err: SummaryError | None = None
    for attempt in range(2):
        if attempt == 0:
            raw = llm_call(prompt)
        else:
            hint = (
                "\n\n上一版摘要提到了「沒有哪些資訊」，那不是摘要。"
                "請只寫這段講了什麼，不要提逐字稿缺少什麼。"
                if first_err and "缺席申報" in str(first_err)
                else "\n\n上一次的輸出不是規定的 JSON 格式，請只輸出 JSON 物件。"
            )
            raw = llm_call(prompt + hint)
        if not raw or not raw.strip():
            first_err = SummaryError("摘要為空字串")
            continue
        try:
            zh, points = _parse_summary_json(raw, start, end)
        except SummaryError as e:
            first_err = e
            continue
        if not zh.strip():
            first_err = SummaryError("摘要為空字串")
            continue
        # 缺席申報（「未提及年份」這類）不是摘要。它原先由 _summarize_zh 擋，
        # 改成 JSON 契約後改在這裡擋：最後一次嘗試仍然命中就拋錯，
        # 不是靜默清掉 —— 清掉會留下一段被削過的摘要而不說明原因。
        if _violates_zh(zh):
            first_err = SummaryError(f"摘要仍含缺席申報：{zh[:40]}")
            continue
        cleaned = _strip_meta_tail(zh)
        if not cleaned:
            first_err = SummaryError("摘要去掉評價句後為空")
            continue
        return cleaned, points

    raise first_err or SummaryError("摘要重試後仍失敗")


def _build_translation_prompt(zh_summary: str) -> str:
    """Build a pure translation prompt from a finished Chinese summary."""
    return (
        "請將以下中文摘要譯成英文，保持段落對應，不逐句硬譯。\n"
        "**只能翻譯，不得添加原文沒有的內容、形容詞或背景知識。**\n"
        "若原文只有一句，譯文也只有一句。\n"
        "只輸出英文譯文本身，不要中文、不要說明。\n\n"
        f"{zh_summary}"
    )
def _build_overall_prompt(chapters: list[dict], meta: dict) -> str:
    title = meta.get("title", "這支影片")
    lines = [f"影片標題：{title}", "", "各章節摘要："]
    for i, c in enumerate(chapters, 1):
        lines.append(f"{i}. {c.get('zh', '')}")
    lines.append("")
    lines.append("請用 1–2 句中文給出整支影片的一句話總結，不要重複章節摘要原文。")
    return "\n".join(lines)


def _summarize_zh(prompt: str, llm_call: Callable[[str], str]) -> str:
    """產生中文摘要；命中缺席申報就重試一次，再命中則拋錯。"""
    zh = llm_call(prompt)
    if not zh or not zh.strip():
        raise SummaryError("章節摘要為空字串")
    zh = zh.strip()

    if not _violates_zh(zh):
        cleaned = _strip_meta_tail(zh)
        if not cleaned:
            raise SummaryError("摘要去掉評價句後為空")
        return cleaned

    retry_prompt = (
        prompt
        + "\n\n上一版摘要提到了「沒有哪些資訊」，那不是摘要。"
        "請只寫這段講了什麼，不要提逐字稿缺少什麼。"
    )
    zh = llm_call(retry_prompt)
    if not zh or not zh.strip():
        raise SummaryError("章節摘要為空字串")
    zh = zh.strip()

    if _violates_zh(zh):
        raise SummaryError(f"摘要仍含缺席申報：{zh[:40]}")
    cleaned = _strip_meta_tail(zh)
    if not cleaned:
        raise SummaryError("摘要去掉評價句後為空")
    return cleaned


def _translate_en(zh_summary: str, llm_call: Callable[[str], str]) -> str:
    """把中文摘要譯成英文；清掉譯註，命中錯誤訊息就重試一次。"""
    prompt = _build_translation_prompt(zh_summary)

    for attempt in range(2):
        en = llm_call(prompt)
        if not en or not en.strip():
            if attempt == 1:
                raise SummaryError("英文摘要為空字串")
            continue

        en = _clean_en(en)
        if not en:
            raise SummaryError("英文摘要清掉譯註後為空")

        if _is_error_like(en):
            if attempt == 1:
                raise SummaryError(f"英文摘要仍是錯誤訊息：{en[:40]}")
            continue

        if _violates_en(en):
            raise SummaryError("英文摘要混入中文")

        return en

    raise SummaryError("英文摘要重試後仍失敗")


def summarize_chapter(chapter: dict, lang: str,
                      llm_call: Callable[[str], str] | None = None) -> dict:
    """產出單章中文摘要；非中文原片同時產出英文。

    回傳章節資料副本，含 zh 與 en 欄位。
    中文原片：en 為 None；其他語言（英文、日、德…）：zh + en 都有。
    """
    if llm_call is None:
        llm_call = functools.partial(llm.chat, max_tokens=_SUMMARIZE_MAX_TOKENS)

    want_english = not is_chinese_lang(lang)
    prompt = _build_chapter_prompt(chapter, lang)

    zh, visual_points = _summarize_and_points(chapter, prompt, llm_call)

    result = dict(chapter)
    result["lang"] = lang
    result["zh"] = zh
    result["visual_points"] = visual_points
    result["en"] = None

    if want_english:
        en = _translate_en(result["zh"], llm_call)
        result["en"] = en

    return result


def summarize_overall(chapters: list[dict], meta: dict,
                      llm_call: Callable[[str], str] | None = None) -> str:
    """產出整支影片的一句話中文總結（map-reduce，只餵章節摘要）。"""
    if llm_call is None:
        llm_call = functools.partial(llm.chat, max_tokens=_SUMMARIZE_MAX_TOKENS)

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
        llm_call = functools.partial(llm.chat, max_tokens=_SUMMARIZE_MAX_TOKENS)

    result: list[dict] = []
    for chapter in chapters:
        new_chapter = dict(chapter)
        lang = chapter.get("lang", "zh")

        if is_chinese_lang(lang):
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
                  max_workers: int = 1) -> tuple[list[dict], str]:
    """並行產出所有章節摘要與整體總結。

    max_workers 預設 1：本地模型（LM Studio）對同一模型的請求會排隊，
    並行不會變快，只會讓每次呼叫的延遲被放大。實測 3 workers 時單次呼叫
    從 10s 漲到 40-50s，直接撞上 llm.DEFAULT_TIMEOUT。
    """
    if llm_call is None:
        llm_call = functools.partial(llm.chat, max_tokens=_SUMMARIZE_MAX_TOKENS)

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
