"""VTT parsing and source selection for YouTube summary pipeline."""

from __future__ import annotations

import os
import re
import shutil
import subprocess

from youtube_summary.textnorm import normalize_punct


__all__ = ["parse_vtt", "pick_source", "to_taiwan"]

# ── VTT parsing ──────────────────────────────────────────────────────

def _parse_time_standard(time_str: str) -> float:
    """Parse standard time format HH:MM:SS.mmm or MM:SS.mmm into seconds."""
    if time_str.startswith("-"):
        raise ValueError(f"negative time: {time_str!r}")
    if ":" in time_str:
        parts = time_str.split(":")
        if len(parts) == 3:  # HH:MM:SS.mmm
            h, m, s = parts
            sec_match = _SEC_MILLI_RE.fullmatch(s)
            if sec_match is None:
                raise ValueError(f"milliseconds must be exactly 3 digits: {time_str!r}")
            # Hours are unbounded: a caption track can describe a very long
            # recording, so only minutes and seconds have a hard ceiling.
            if int(m) > 59:
                raise ValueError(f"time out of range: {time_str!r}")
            if int(sec_match.group(1)) >= 60:
                raise ValueError(f"time out of range: {time_str!r}")
            return int(h) * 3600 + int(m) * 60 + float(s)
        elif len(parts) == 2:  # MM:SS.mmm
            m, s = parts
            sec_match = _SEC_MILLI_RE.fullmatch(s)
            if sec_match is None:
                raise ValueError(f"milliseconds must be exactly 3 digits: {time_str!r}")
            if int(m) > 59:
                raise ValueError(f"time out of range: {time_str!r}")
            if int(sec_match.group(1)) >= 60:
                raise ValueError(f"time out of range: {time_str!r}")
            return int(m) * 60 + float(s)
    raise ValueError(f"Cannot parse time: {time_str!r}")


_TIMING_LINE_RE = re.compile(r"^\s*(\S+)\s*-->\s*(\S*)")
_SEC_MILLI_RE = re.compile(r"^(\d{1,2})(?:\.(\d{3}))?$")

# ── 譯者/字幕組署名過濾 ────────────────────────────────────────────────

CREDIT_PATTERNS = [
    re.compile(r"^譯者\s*[:：]\s*(?P<tail>\S[^\n]{0,19})$"),
    re.compile(r"^字幕\s*[:：]\s*(?P<tail>\S[^\n]{0,19})$"),
    re.compile(r"^(Translator|Subtitles?|Captions?)\s*[:：]\s*(?P<tail>\S[^\n]{0,19})$"),
]
PUNCT = set("，。！？；：")


def _parse_timing_line(line: str):
    """Return (start, end) seconds when *line* is a WebVTT timing line.

    Returns None when the line is not a timing line. Cue settings after the
    end time (``align:start position:0%``) are ignored. A timing line with a
    missing end time is a malformed cue and raises ValueError.
    """
    match = _TIMING_LINE_RE.match(line)
    if match is None:
        return None
    start_str, end_str = match.group(1), match.group(2)
    if not end_str:
        raise ValueError(f"timing line is missing an end time: {line!r}")
    start = _parse_time_standard(start_str)
    end = _parse_time_standard(end_str)
    if end < start:
        raise ValueError(f"cue ends before it starts: {line!r}")
    return start, end


def _strip_html_and_time_markers(text: str) -> str:
    """Remove VTT inline tags only -- never plain text angle brackets.

    Deliberately NOT a blanket angle-bracket strip: captions can contain
    literal math such as "a < b > c"; removing everything between
    brackets would destroy the text.
    """
    # 先用佔位符標記「被移除的標籤位置」，區分「原有空格」與「標籤造成的間隙」
    text = re.sub(r"<\d{1,2}:\d{2}(?::\d{2})?\.\d{3}>", "\x00", text)
    # Known VTT inline markup tags only
    text = re.sub(r"</?(?:c|b|i|u|ruby|rt|v|lang)(?:\.[^ >]+)?(?:\s[^>]*)?>", "\x00", text)
    # 佔位符兩側都是 ASCII 詞字元 → 換成空格；否則直接刪除（中文不需要空格）
    text = re.sub(r"(?<=[a-zA-Z0-9_',.?!/-])\x00+(?=[a-zA-Z0-9_',.?!/-])", " ", text)
    text = text.replace("\x00", "")
    # 連續空白壓成一個
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()



# Auto-caption rows further apart than this are never the same sentence.
_MERGE_MAX_GAP = 0.5          # 多詞重疊容忍的 gap
_MERGE_STRICT_GAP = 0.1       # 單詞重疊容忍的 gap（更嚴）


def _merge_duplicate_rows(cues: list[dict]) -> list[dict]:
    """Merge auto-caption rows that repeat the tail of the preceding row.

    YouTube auto-captions split one sentence across adjacent cues and repeat
    the trailing words, e.g.::

        00:00:05.318 --> 00:00:07.974
        the cool thing about these guys is that they have really...

        00:00:07.974 --> 00:00:12.616
        really really long trunks

    A row is merged into the previous one only when BOTH hold:

    * the two rows are adjacent in time (gap within ``_MERGE_MAX_GAP``), and
    * the later text opens with the trailing words of the earlier text.

    Merging *concatenates* the two rows and drops the repeated overlap; it
    never discards a row outright. Keeping only the longer side would silently
    lose any words unique to the shorter one.

    Known limitation: a one-word coincidence between two genuinely separate
    sentences that happen to butt against each other (e.g. "I think so"
    followed by "so what do you think") is merged. Word overlap alone cannot
    tell that apart from a real duplicated caption tail, and tightening the
    rule would stop real auto-captions from merging. Concatenation makes the
    failure harmless -- no text is lost, the two sentences are merely joined.
    """
    if not cues:
        return cues

    merged: list[dict] = [dict(cues[0])]
    for cue in cues[1:]:
        prev = merged[-1]
        prev_words = _words(prev["text"])
        curr_words = _words(cue["text"])

        gap = cue["start"] - prev["end"]

        overlap = _tail_head_overlap(prev_words, curr_words)

        # 中文單字重疊證據不足：自動字幕的重複尾不會只重複一個漢字
        if overlap == 1 and _is_single_cjk(prev_words[-1]):
            overlap = 0

        # 合併條件：
        #   重疊 >= 2 詞  -> gap 容許較寬（_MERGE_MAX_GAP）
        #   重疊 == 1 詞  -> gap 必須很近（_MERGE_STRICT_GAP）
        #   重疊 == 0    -> 不合併
        if overlap >= 2:
            repeats = abs(gap) <= _MERGE_MAX_GAP
        elif overlap == 1:
            repeats = abs(gap) <= _MERGE_STRICT_GAP
        else:
            repeats = False

        if not repeats:
            merged.append(dict(cue))
            continue

        # Append only the words the later row adds, preserving everything the
        # earlier row already contributed.
        tail_words = _words_with_spans(cue["text"])[overlap:]
        tail = " ".join(w for w, _ in tail_words) if _is_spaced(cue["text"]) else "".join(w for w, _ in tail_words)
        prev["text"] = (prev["text"].rstrip() + (" " + tail if tail and _is_spaced(prev["text"]) else tail)).strip()
        prev["end"] = max(prev["end"], cue["end"])
    return merged


_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_WORD_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]|[0-9A-Za-z]+")


def _is_single_cjk(word: str) -> bool:
    """單一漢字（非 ASCII）不足以當作重複尾證據。"""
    return len(word) == 1 and not word.isascii()


def _words(text: str) -> list[str]:
    """Tokenise text into words; CJK characters count as one token each.

    Splitting CJK per character is required for auto-caption overlap
    detection: a whole Chinese clause tokenised as one unit can never share
    a tail with the next cue, so Chinese captions would never merge.
    """
    return [w.lower() for w in _WORD_RE.findall(text)]


def _words_with_spans(text: str) -> list[tuple[str, int]]:
    """Like :func:`_words` but keeps each token's character offset."""
    return [(m.group(0).lower(), m.start()) for m in _WORD_RE.finditer(text)]


def _is_spaced(text: str) -> bool:
    """True when the text is written with spaces (Latin script)."""
    return " " in text.strip()


def _tail_head_overlap(prev_words: list[str], curr_words: list[str]) -> int:
    """Length of the longest suffix of *prev_words* that prefixes *curr_words*."""
    max_k = min(len(prev_words), len(curr_words))
    for k in range(max_k, 0, -1):
        if prev_words[-k:] == curr_words[:k]:
            return k
    return 0


def parse_vtt(text: str) -> list[dict]:
    """Parse a WebVTT document into a list of cue dicts.

    Each cue is ``{"start": float, "end": float, "text": str}``, sorted by
    start time. Handles:

    * ``WEBVTT`` / ``Kind:`` / ``Language:`` header lines
    * ``HH:MM:SS.mmm --> HH:MM:SS.mmm`` and short ``MM:SS.mmm`` timings
    * trailing cue settings such as ``align:start position:0%``
    * ``NOTE`` comment blocks (skipped only when not inside a cue)
    * blank cues
    * inline markup ``<c>``, ``</c>``, ``<v Name>`` and timestamp tags
      ``<00:00:12.616>``
    * auto-caption rows that repeat the preceding text
    """
    lines = text.splitlines()
    cues: list[dict] = []
    pending: dict | None = None
    buffer: list[str] = []
    i = 0
    total = len(lines)

    def flush() -> None:
        """Commit the pending cue, if it has any text."""
        nonlocal pending, buffer
        if pending is None:
            return
        body = _strip_html_and_time_markers(" ".join(buffer)).strip()
        if body:
            pending["text"] = body
            pending["_lines"] = len(buffer)      # ← 新增這行
            cues.append(pending)
        pending = None
        buffer = []

    def _is_credit(cue: dict, cue_index: int) -> bool:
        """演者/字幕組署名判定。見工單 A+B+C 規則。"""
        if cue_index >= 2:
            return False        # 條件 A：只看前兩個
        if cue.get("_lines", 1) > 1:      # 多行不可能是署名
            return False        # 多行不是署名
        text = cue["text"]
        t = text.strip()
        for pat in CREDIT_PATTERNS:
            m = pat.fullmatch(t)
            if m:
                tail = m.group("tail")
                if any(c in tail for c in PUNCT):
                    return False   # 條件 C：含中文標點
                return True
        return False

    while i < total:
        raw = lines[i]
        line = raw.strip()

        if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Language:"):
            i += 1
            continue

        timing = _parse_timing_line(line)
        if timing is not None:
            flush()
            pending = {"start": timing[0], "end": timing[1], "text": ""}
            i += 1
            continue

        # NOTE 只有在「不在 cue 內」時才當註解
        if line.startswith("NOTE") and pending is None:
            i += 1
            # A NOTE block runs until a blank line.
            while i < total and lines[i].strip() != "":
                i += 1
            continue

        if not line:
            flush()
            i += 1
            continue

        if pending is None:
            # Stray text outside any cue (e.g. header leftovers): ignore it.
            i += 1
            continue

        buffer.append(line)
        i += 1

    flush()
    # Reorder by start time only. ``sort`` is stable, so cues that begin at
    # the same instant keep the order the document used.
    cues.sort(key=lambda c: c["start"])
    # 過濾譯者/字幕組署名（只看前兩個 cue）
    cues = [c for i, c in enumerate(cues) if not _is_credit(c, i)]
    for c in cues:
        c.pop("_lines", None)
    # 標點正規化：兩側皆為 CJK（含全形括弧/引號邊界）的半形標點轉全形
    for c in cues:
        c["text"] = normalize_punct(c["text"])
    return _merge_duplicate_rows(cues)


# Manual subtitles are preferred in the languages this tool targets; English
# falls back last because it needs no conversion. Automatic captions are the
# opposite: an English track is the most faithful, translated tracks least.
_PREFERRED_MANUAL_LANGS = ("zh-TW", "zh-Hant", "zh-Hans", "zh", "en")
_PREFERRED_AUTO_LANGS = ("en", "zh-TW", "zh-Hant", "zh-Hans", "zh")


def preferred_langs_for(source_lang: str | list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """來源語言 → 字幕軌偏好表。未知語言拋 ValueError。

    明確模式只用這張表，不退回他語（spec-transcribe §6.2）。

    **人工階段（manual）可用 ko / ja / en 的裸碼與區碼**（2026-12-07 裁定 A）。
    **自動階段（auto）排除這三語的裸碼與區碼**（見 `_AUTO_BARE_EXCLUDED`），只用 `-orig`。
    自動裸碼實測不可用（見下方數據），所以自動階段排除它。de / fr / nl 的裸碼兩階段都保留。

    `-orig` 優先（2026-12-07 實測，6 語言 × 1-3 支影片，下載 URL 驗證）：
        ko   裸碼 0/3 可用    -orig 3/3 可用   → 自動階段排除裸碼（人工階段保留）
        ja   裸碼 0/1 可用    -orig 1/1 可用   → 自動階段排除裸碼（人工階段保留）
        en   裸碼 0/3 可用    -orig 2/2 可用   → 自動階段排除裸碼（人工階段保留）
        de   裸碼 1/3 可用    -orig 3/3 可用   → 保留
        fr   裸碼 2/3 可用    -orig 3/3 可用   → 保留
        nl   裸碼 3/3 可用    -orig 3/3 可用   → 保留
    （zh 未取到含自動字幕的樣本，沿用既有繁中優先順序，不加 zh-orig。）
    裸碼的 URL 常回 HLS 播放清單（#EXTM3U）或 HTML 錯誤頁，不是 VTT 字幕。
    `-orig` 是 yt-dlp 產生的鍵（`yt_dlp/extractor/youtube/_video.py:4315`
    `f'{trans_code}-orig'`，2026.10.26 版）；:4332 另有備援分支。

    **自動裸碼已排除**（見 `_AUTO_BARE_EXCLUDED`）：實測 ko 0/3、ja 0/1、en 0/3 全部不可用，
    自動階段若選到它會得到 HLS 播放清單或 HTML 錯誤頁，parser 回 0 段（章節空 → 硬失敗）。
    自動階段沒有 -orig 時直接回 whisper，比選到垃圾好。
    **人工裸碼保留**：人工精確軌 17 支（en 7、ko 2、ja 8）全部可下載成 WEBVTT 且可解析。
    de / fr / nl 保留裸碼後備（實測部分可用）。
    acquire_transcript 另有一道保險：下載到的內容若不以 `WEBVTT` 開頭
    （實測 HLS 播放清單 `#EXTM3U` 或 HTML 錯誤頁），會退 whisper 重做。
    **合法 VTT 但 0 段（影片無語音）不會退**，那是真實的空結果。

    順序有意義：先列最想要的。`pick_source` 先依軌類（人工優先於自動）選，同一軌類內依表的順序找第一個存在的軌。
    zh 必須繁中優先（zh-TW/zh-Hant/zh-HK 先於 zh-Hans/zh-CN/zh-SG），
    否則繁體片會拿到簡中字幕。
    **zh 表不含 `-orig`**：實測 3 支中文影片都沒有 `zh-orig` 軌
    （只有 zh-TW / zh-Hant / zh-Hans / zh-CN 等形式）。

    接受 list/tuple（使用者 2026-12-07 裁定：auto 已支援 list，strict 沒道理不支援）：
    依序合併各語言的偏好表，去重後保留首次出現的順序。
    """
    table = {
        # 繁中優先，簡中在後；-orig 優先於裸碼（自動字幕的裸碼實測不可用，見 _AUTO_BARE_EXCLUDED）
        "zh": ("zh-TW", "zh-Hant", "zh-HK", "zh-Hans", "zh-CN", "zh-SG", "zh"),
        "en": ("en-orig", "en-US-orig", "en-GB-orig", "en", "en-US", "en-GB", "en-AU", "en-CA"),
        "de": ("de-orig", "de-DE-orig", "de", "de-DE", "de-AT", "de-CH"),
        "fr": ("fr-orig", "fr-FR-orig", "fr", "fr-FR", "fr-CA", "fr-BE"),
        "nl": ("nl-orig", "nl-NL-orig", "nl", "nl-NL", "nl-BE"),
        "ja": ("ja-orig", "ja-JP-orig", "ja", "ja-JP"),
        "ko": ("ko-orig", "ko-KR-orig", "ko", "ko-KR"),
    }

    if isinstance(source_lang, (list, tuple)):
        if not source_lang:
            raise ValueError("preferred_langs_for: 來源語言清單不可為空")
        merged: list[str] = []
        for one in source_lang:
            for lang in preferred_langs_for(one):
                if lang not in merged:
                    merged.append(lang)
        return tuple(merged)

    if source_lang not in table:
        raise ValueError(f"preferred_langs_for: 未知來源語言 {source_lang!r}")
    return table[source_lang]


# 語言代碼形狀：2-3 字母主碼，可選 1 個區碼（zh-TW、en、zh-Hans）
_LANG_CODE_RE = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})?$")

# 不是語音逐字稿的「字幕」軌（2026-12-04 實測 PTN7NnNhSUs）：
# 直播影片的 subtitles 可能只有 live_chat，那是聊天室訊息，時間軸與內容
# 都跟影片語音無關。把它當 manual 用會 parse 出 0 段逐字稿，然後整支失敗。
# 排除後會退到 automatic_captions 或 whisper。
_NON_TRANSCRIPT_LANGS = frozenset({"live_chat", "live-chat", "rechat"})

# 自動字幕的裸碼與區碼在 en/ja/ko 實測不可用（URL 回 HLS 播放清單或 HTML 錯誤頁）。
# 明確模式的自動階段排除這些鍵；人工階段不受影響。
_AUTO_BARE_EXCLUDED = frozenset({
    "en", "en-US", "en-GB", "en-AU", "en-CA",
    "ja", "ja-JP",
    "ko", "ko-KR",
})


def _looks_like_lang(value: str) -> bool:
    return bool(_LANG_CODE_RE.match(value))


def pick_source(
    meta: dict,
    source_lang: str | list[str] | tuple[str, ...] | None = None,
) -> dict:
    """Select the best video source kind from available metadata.

    Priority order:
    1. subtitles 有目標語言 → manual（作者上傳的字幕）
    2. automatic_captions 有 → auto（YouTube 自動產生）
    3. 全無 → whisper（下載音訊轉錄）

    說明欄（description）**不是**文字來源：作者寫的簡介資訊量不足，且時間軸是假的，
    不是影片的逐字內容。

    source_lang=None → 自動模式：沿用現行偏好（中文片 zh-TW > zh-Hant > zh；
    英文片 en；有 subtitles 就用，不限制語言）。
    source_lang 給定 → 明確模式：只選該語言的字幕軌，不退回他語，
    都無則回 whisper（見 spec-transcribe §6.2）。
    """
    if source_lang is not None:
        # 明確模式：嚴格，只查該語言的偏好表（spec-transcribe §6.1、§6.2）
        want = preferred_langs_for(source_lang)
        sub = meta.get("subtitles") or {}
        auto = meta.get("automatic_captions") or {}
        sub_langs = set(sub.keys()) if isinstance(sub, dict) else set()
        auto_langs_explicit = set(auto.keys()) if isinstance(auto, dict) else set()
        sub_langs -= _NON_TRANSCRIPT_LANGS
        auto_langs_explicit -= _NON_TRANSCRIPT_LANGS

        # 掃描順序（使用者 2026-12-07 裁定 B）：
        #   manual(-orig) > manual(裸碼/區碼) > auto(-orig) > auto(裸碼/區碼)
        # 軌類（manual/auto）優先於 -orig 標記：人工上傳字幕經過作者校對，
        # 品質高於任何自動字幕；自動字幕的 -orig 雖可用但沒人校對。
        # 軌類之內才讓 -orig 優先（實測裸碼常回 HLS 播放清單或 HTML 錯誤頁）。
        orig_langs = tuple(lang for lang in want if lang.endswith("-orig"))
        bare_langs = tuple(lang for lang in want if not lang.endswith("-orig"))

        for lang in orig_langs:
            if lang in sub_langs:
                return {
                    "kind": "manual",
                    "lang": lang,
                    "reason": f"explicit: subtitles has {lang}",
                }
        for lang in bare_langs:
            if lang in sub_langs:
                return {
                    "kind": "manual",
                    "lang": lang,
                    "reason": f"explicit: subtitles has {lang} (bare)",
                }
        for lang in orig_langs:
            if lang in auto_langs_explicit:
                return {
                    "kind": "auto",
                    "lang": lang,
                    "reason": f"explicit: automatic_captions has {lang}",
                }
        # 自動階段：排除 en/ja/ko 的裸碼與區碼（_AUTO_BARE_EXCLUDED）；其他語言不變。
        auto_bare = tuple(lang for lang in bare_langs if lang not in _AUTO_BARE_EXCLUDED)
        for lang in auto_bare:
            if lang in auto_langs_explicit:
                return {
                    "kind": "auto",
                    "lang": lang,
                    "reason": f"explicit: automatic_captions has {lang} (bare)",
                }

        # 沒有該語言字幕 → whisper 以 source_lang 轉錄，不退回他語
        return {"kind": "whisper", "lang": "", "reason": "explicit: no matching track"}

    subtitles = meta.get("subtitles")
    auto_captions = meta.get("automatic_captions")

    subtitle_langs: set[str] = set()
    if subtitles:
        if isinstance(subtitles, dict):
            subtitle_langs = set(subtitles.keys())
        elif isinstance(subtitles, list):
            for entry in subtitles:
                if isinstance(entry, dict):
                    if "language" in entry:
                        subtitle_langs.add(entry["language"])
                    if "ext" in entry and entry["ext"] == "vtt":
                        # Extract language from name or use ext as indicator
                        if "name" in entry:
                            subtitle_langs.add(entry["name"])
                elif isinstance(entry, str):
                    if _looks_like_lang(entry):
                        subtitle_langs.add(entry)

    auto_langs: set[str] = set()
    if auto_captions:
        if isinstance(auto_captions, dict):
            auto_langs = set(auto_captions.keys())
        elif isinstance(auto_captions, list):
            for entry in auto_captions:
                if isinstance(entry, dict):
                    if "language" in entry:
                        auto_langs.add(entry["language"])
                    if "ext" in entry and entry["ext"] == "vtt":
                        if "name" in entry:
                            auto_langs.add(entry["name"])  # Also check name for language info
                elif isinstance(entry, str):
                    if _looks_like_lang(entry):
                        auto_langs.add(entry)

    # 排掉直播聊天室等非逐字稿軌（見 _NON_TRANSCRIPT_LANGS 說明）。
    subtitle_langs -= _NON_TRANSCRIPT_LANGS
    auto_langs -= _NON_TRANSCRIPT_LANGS

    # Priority 1: subtitles 有目標語言 → manual（工單原則：有 subtitles 就用
    # manual，不管語言；偵好清單內的優先，否則取 subtitle_langs 裡的一個）
    if subtitle_langs:
        for lang in _PREFERRED_MANUAL_LANGS:
            if lang in subtitle_langs:
                return {
                    "kind": "manual",
                    "lang": lang,
                    "reason": f"subtitles has language {lang}",
                }
        chosen = next(iter(sorted(subtitle_langs)))
        return {
            "kind": "manual",
            "lang": chosen,
            "reason": f"subtitles has language {chosen}",
        }

    # Priority 2: automatic_captions has entry → auto
    if auto_langs:
        for lang in _PREFERRED_AUTO_LANGS:
            if lang in auto_langs:
                return {
                    "kind": "auto",
                    "lang": lang,
                    "reason": f"automatic_captions has language {lang}",
                }

    # Fallback: nothing → whisper
    return {"kind": "whisper", "lang": "", "reason": "no suitable source"}


# ── to_taiwan ────────────────────────────────────────────────────────

# ``opencc`` converts Simplified Chinese to Taiwanese Traditional. The binary
# is resolved once at import time. A missing binary is reported as
# RuntimeError so that callers only need to handle one exception type.
#
# Lookup order: PATH first (which is /usr/bin/opencc on Debian, /opt/homebrew
# on macOS), then the Homebrew location as a fallback for shells that do not
# have it on PATH. Hard-coding Homebrew alone breaks on any Linux box, which
# is where CI runs.
_OPENCC_BIN = (
    shutil.which("opencc")
    or shutil.which("opencc", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin")
    # Last resort: Homebrew on Apple Silicon. Only reached when neither PATH
    # nor the widened probe finds it; the caller turns a missing binary into a
    # RuntimeError naming this path, which is the useful message on macOS.
    or os.path.join("/opt", "homebrew", "bin", "opencc")
)
_OPENCC_ARGS = (_OPENCC_BIN, "-c", "s2twp.json")
_OPENCC_TIMEOUT_SECONDS = 30


def _to_taiwan_opencc(text: str) -> str:
    """Convert mainland Chinese to Taiwanese using opencc.

    Raises RuntimeError when the binary is missing, exits non-zero,
    or exceeds the timeout.
    """
    try:
        result = subprocess.run(
            _OPENCC_ARGS,
            input=text,
            capture_output=True,
            text=True,
            timeout=_OPENCC_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"opencc not found: {_OPENCC_BIN}") from exc
    if result.returncode != 0:
        raise RuntimeError(f"opencc conversion failed: {result.stderr!r}")
    return result.stdout


def to_taiwan(text: str, source_lang: str) -> str:
    """Convert text to Taiwanese Mandarin via opencc s2twp.

    不再依語言標籤跳過（2026-12-03 改）。原本 source_lang 是 zh-TW / zh-Hant
    就原樣回傳，但標籤不可信：實測影片 7dFc67U5fRY 的字幕被 YouTube 標成
    zh-Hant，內容卻是簡體「全球资本抛弃印尼」。照標籤跳過，標題就留在簡體。

    為什麼可以無條件轉（實測 opencc s2twp）：
      这是简体中文的测试。     → 這是簡體中文的測試。（轉繁）
      這是一個繁體中文的測試。  → 原樣不變（idempotent）
      軟件 硬件 資料庫          → 軟體 硬體 資料庫（字形與台灣用詞都轉）
    對已是繁體的輸入再跑一次無害；只有簡體輸入會被改動。

    呼叫端的責任：非中文來源（en / ja / de…）要先自行跳過，別把英文丟進來
    —— s2twp 對英文雖然原樣輸出，但沒必要多跑一次 subprocess。
    cli._to_taiwan_transcript / _to_taiwan_meta 都用 is_chinese_lang 擋掉了。
    whisper 路線（transcribe.py）會把偵測值當 source_lang 傳進來，
    只有偵測為 "zh" 的段才呼叫本函式。
    """
    return _to_taiwan_opencc(text)
