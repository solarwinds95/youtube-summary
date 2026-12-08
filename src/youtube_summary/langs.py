"""語言代碼的常數、正規化與驗證。

三個概念必須分開（spec §3.1）：
  - src_lang：影片來源語言，值是 SOURCE_LANGS 之一
  - out_langs：輸出語言的有序清單，值是 OUTPUT_LANGS 之一
  - body/title/overall 的鍵：⊆ OUTPUT_LANGS
"""
from __future__ import annotations

from .errors import CLIError

SOURCE_LANGS = ("zh", "en", "de", "fr", "nl", "ja", "ko")
OUTPUT_LANGS = ("zh-TW", "zh-CN", "en", "de", "fr", "nl", "ja", "ko")

LANG_DISPLAY = {
    "zh-TW": "繁體中文",
    "zh-CN": "简体中文",
    "en": "English",
    "de": "Deutsch",
    "fr": "Français",
    "nl": "Nederlands",
    "ja": "日本語",
    "ko": "한국어",
}


def normalize_source_lang(raw: str | None) -> str:
    """任何 zh/zh-*/zh_* → "zh"；en/de/fr/nl/ja/ko 精確或加分隔符匹配；其餘拋錯。

    注意：不用裸前綴匹配（startswith("en") 會誤中 "english"），
    不接受 "zhuang"、"zhx" 這種誤中。
    """

    if not raw:
        return "zh"
    low = raw.strip().lower()
    if low == "zh" or low.startswith(("zh-", "zh_")):
        return "zh"
    for code in ("en", "de", "fr", "nl", "ja", "ko"):
        if low == code or low.startswith(code + "-") or low.startswith(code + "_"):
            return code
    raise CLIError(f"不支援的來源語言：{raw}（可用：zh,en,de,fr,nl,ja,ko）")


def parse_out_langs(raw: str) -> list[str]:
    """逗號分隔、去空白、去空項，保留順序與重複（重複由 validate 擋）。"""
    return [x.strip() for x in raw.split(",") if x.strip()]


def validate_out_langs(langs: list[str]) -> None:
    if not langs:
        raise CLIError("--out-lang 不能為空")
    invalid = [x for x in langs if x not in OUTPUT_LANGS]
    if invalid:
        raise CLIError(f"不支援的輸出語言：{invalid}（可用：{','.join(OUTPUT_LANGS)}）")
    if len(set(langs)) != len(langs):
        raise CLIError(f"--out-lang 有重複：{langs}")


def needs_translation(src_lang: str, target: str) -> bool:
    """zh-TW 永遠不是翻譯目標（它是所有譯文的來源）；其餘目標都要翻。

    2026-12-08 修訂：舊版對外語來源回 True，會把 summarize_chapter 已產生的
    中文摘要再「中翻中」一次，違反 D10（預設 zh-TW 零次 LLM 呼叫），
    且每翻一次都有用詞漂移的損耗。
    """
    if target == "zh-TW":
        return False
    return True


_WHISPER_LANGS = ("zh", "en", "de", "fr", "nl", "ja", "ko")


def map_track_lang(track: str | None) -> str:
    """字幕軌語言 → 內部代碼；未知回 "other"（寬鬆，不拋錯）。

    為什麼寬鬆：處理的是影片上的字幕軌清單，不是使用者輸入。
    使用者輸入走 normalize_source_lang（嚴格）。
    """
    if not track:
        return "other"
    low = str(track).strip().lower()
    if low.startswith("zh"):
        return "zh"
    for code in _WHISPER_LANGS:
        if code == "zh":
            continue
        if low == code or low.startswith(code + "-") or low.startswith(code + "_"):
            return code
    return "other"


def resolve_explicit_source(source_lang: str | None, lang: str | None) -> str | None:
    """回傳內部來源代碼（明確模式）或 None（自動模式）。

    --source-lang 優先於 --lang（使用者裁定）。
    """
    raw = source_lang or lang
    if raw is None:
        return None
    return normalize_source_lang(raw)
