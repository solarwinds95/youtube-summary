"""Chapter splitting for YouTube summary pipeline."""

from __future__ import annotations

import json
import re
from typing import Callable

from . import llm
from .llm import _CHAPTER_SUMMARY_TIMEOUT


from .errors import ChapterError
# ── helpers ────────────────────────────────────────────────────────

def _fmt_hms(sec: float) -> str:
    """秒數轉 hh:mm:ss。負數與超長都照樣格式化，不在這裡裁切。"""
    total = int(sec)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


# 片段自帶的時間戳前綴。whisper 轉錄會留 `[0.0]`、VTT 行內標記會留
# `[00:00:12.616]` 或 `<00:00:12.616>`。留著會跟 _timed_text 加的那層
# 疊成 `[00:00:12] [00:00:12.616] ...`，模型看到兩層時間戳會先複述整份
# 逐字稿再開始分析（實測單章 200 秒仍未進摘要）。
_LEADING_STAMP = re.compile(
    r"^\s*(?:\[\s*\d+(?:\.\d+)?\s*\]|"
    r"\[\s*\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*\]|"
    r"<\s*\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*>)"
)


def _strip_leading_stamp(text: str) -> str:
    """剝掉片段開頭的時間戳，只留一句話。

    只剝「開頭」那一層：內容中間的 `[示意圖]` 這類標註是原文的一部分，
    動它會改變語意。
    """
    return _LEADING_STAMP.sub("", text, count=1).lstrip()


def _timed_text(segments: list[dict]) -> str:
    """把逐字稿片段串成「[hh:mm:ss] 句子」的形式，給摘要 LLM 看。

    摘要要能指出「這段話發生在第幾秒」才有辦法據此抽幀，而純文字沒有
    任何時間資訊。另一個欄位 text 保持乾淨：renderer 與既有的視覺線索
    判斷都靠它，時間戳混進去會污染輸出。

    不加標點、不改字，只前綴時間。任何內容改寫留給逐字稿那條線處理。
    時間戳用「] 」(右括號加一個空格) 與句子隔開，讓 LLM 一眼看出句子起點；
    句子之間不再加分隔符，這樣把時間戳正則移除後還原逐字稿，內容一字不差。
    """
    return "".join(
        f"[{_fmt_hms(seg['start'])}] {_strip_leading_stamp(seg['text'])}"
        for seg in segments
    )


def _find_transcript_index(time_sec: float, transcript: list[dict]) -> int:
    """Find the index of the transcript segment whose start <= time_sec,
    choosing the latest such segment. Returns 0 if all starts are after."""
    best = 0
    for i, seg in enumerate(transcript):
        if seg["start"] <= time_sec:
            best = i
        else:
            break
    return best


def _strip_fence(text: str) -> str:
    """Remove ```json ... ``` fencing from LLM output."""
    t = text.strip()
    if t.startswith("```"):
        newline_idx = t.find("\n")
        if newline_idx >= 0:
            t = t[newline_idx + 1:]
        else:
            t = ""
        if t.endswith("```"):
            t = t[:-3]
    return t.strip()


def _estimate_n(duration_sec: float, n_segments: int,
                min_chapters: int = 3, max_chapters: int = 12) -> int:
    """Estimate chapter count. Cannot exceed half of transcript segments."""
    by_duration = max(min_chapters, min(max_chapters, int(duration_sec // 300)))
    by_segments = max(1, n_segments // 2)
    return max(1, min(by_duration, by_segments, max_chapters))


_CHAPTER_WORD = {"zh": "第 {n} 章", "ja": "第 {n} 章", "ko": "{n}장", "en": "Chapter {n}"}
# 其餘（de/fr/nl/other/None）退回 "Chapter {n}"


def _chapter_label(n: int, lang: str | None) -> str:
    """章節的自動編號標題；跟隨來源語言（使用者 2026-12-08 裁定 A）。

    lang 是內部代碼（zh/en/ja/ko/de/fr/nl），可能為 None 或 "other"。
    其他語言的譯文由 translate_summary 在翻譯階段自然補上。
    """
    tpl = _CHAPTER_WORD.get((lang or "").lower(), "Chapter {n}")
    return tpl.format(n=n)


# ── official chapters ────────────────────────────────────────────

def _convert_official(meta_chapters: list[dict], transcript: list[dict],
                      lang: str | None = None) -> list[dict]:
    """Convert official chapters from metadata to standard chapter format.

    Filters out titles matching ^<.*>$. If the first original chapter is
    filtered, its time period merges into the next (start stays 0).
    """
    # Filter out chapters with titles matching ^<.*>$
    filtered = [
        c for c in meta_chapters
        if not re.match(r"^<.*>$", str(c.get("title", "")))
    ]

    if not filtered:
        return []

    # Check if first original chapter was filtered
    first_filtered = (
        len(meta_chapters) > 0 and
        re.match(r"^<.*>$", str(meta_chapters[0].get("title", "")))
    )

    chapters = []
    for i, chap in enumerate(filtered):
        if i == 0 and first_filtered:
            start_index = 0
        else:
            # 用章節時間中點對應字幕索引，避免章節起點剛好落在兩段之間
            # 導致 _find_transcript_index 提前斷掉而產生零長度章節。
            start_time = chap.get("start_time", 0)
            if i + 1 < len(filtered):
                next_raw = filtered[i + 1].get("start_time", start_time + 1)
            else:
                next_raw = chap.get("end_time", start_time + 1)
            if next_raw <= start_time:
                next_raw = start_time + 1
            mid = (start_time + next_raw) / 2
            start_index = _find_transcript_index(mid, transcript)

        if i + 1 < len(filtered):
            next_start_time = filtered[i + 1].get("start_time", 0)
            if i + 2 < len(filtered):
                next_next_raw = filtered[i + 2].get("start_time", next_start_time + 1)
            else:
                next_next_raw = filtered[i + 1].get("end_time", next_start_time + 1)
            if next_next_raw <= next_start_time:
                next_next_raw = next_start_time + 1
            next_mid = (next_start_time + next_next_raw) / 2
            next_start_index = _find_transcript_index(next_mid, transcript)
            # 保險：兩章中點若落在同一個段落前，會導致零長度；往下挪一段。
            if next_start_index <= start_index:
                next_start_index = min(start_index + 1, len(transcript) - 1)
            end = transcript[next_start_index]["start"]
            text_end = next_start_index
        else:
            end = transcript[-1]["end"]
            text_end = len(transcript)

        start_time_out = transcript[start_index]["start"]
        segs = transcript[start_index:text_end]
        text_content = "".join(t["text"] for t in segs)

        chapters.append({
            "index": len(chapters),
            "title": str(chap.get("title") or "").strip() or _chapter_label(len(chapters) + 1, lang),
            "start": start_time_out,
            "end": end,
            "text": text_content,
            "text_timed": _timed_text(segs),
            "source": "official",
        })

    return chapters


# ── LLM chapter parsing ──────────────────────────────────────────

def _parse_llm_chapters(raw_text: str, transcript: list[dict], meta: dict) -> list[dict] | None:
    """Parse LLM response into chapter list. Returns None on failure."""
    text = _strip_fence(raw_text)

    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None

    if not isinstance(data, list) or len(data) == 0:
        return None

    # Validate items and collect start_index/title pairs
    parsed = []
    for item in data:
        if not isinstance(item, dict):
            return None
        title = item.get("title")
        start_index = item.get("start_index")
        if not isinstance(title, str) or not title.strip() or not isinstance(start_index, int):
            return None
        parsed.append({"title": title, "start_index": start_index})

    # Sort by start_index
    parsed.sort(key=lambda c: c["start_index"])

    # Check bounds - any start_index out of range?
    for c in parsed:
        if c["start_index"] < 0 or c["start_index"] >= len(transcript):
            return None

    # Build chapter list
    result = []
    for i, c in enumerate(parsed):
        if i + 1 < len(parsed):
            end = transcript[parsed[i + 1]["start_index"]]["start"]
            text_end = parsed[i + 1]["start_index"]
        else:
            end = transcript[-1]["end"]
            text_end = len(transcript)

        start_time = transcript[c["start_index"]]["start"]
        segs = transcript[c["start_index"]:text_end]
        text_content = "".join(t["text"] for t in segs)

        # 零長度章節要跳過（2026-12-04 第二輪盲審抓到單段路徑仍有這個洞）。
        # LLM 回重複的 start_index 時，這一章的 segs 是空的：沒有內容、
        # 也沒有時間範圍。照樣送進 summarize_all 會產出空摘要，而且
        # 編輯器會渲染出一個「沒有內文的章節」。多段路徑已在
        # _segment_topic_split 擋掉，這裡是單段路徑的對應修正。
        if not segs:
            continue

        result.append({
            "index": len(result),
            "title": c["title"],
            "start": start_time,
            "end": end,
            "text": text_content,
            "text_timed": _timed_text(segs),
            "source": "topic",
        })

    # 判斷「這份切法能不能用」（2026-12-04 第三輪盲審抓到我原本的 `or None`
    # 是死碼：最後一章的 text_end 一定是 len(transcript)，segs 永不为空，
    # 所以 result 永遠至少一章 —— 就算 LLM 回的全是重複索引也一樣）。
    #
    # 兩個問題要一起擋：
    #   1. 結果為空 → 不可用
    #   2. 第一章不從索引 0 起算 → 開頭那段內容不屬於任何章節，會被丟掉
    #      （實測：全重複索引 @10 時回單章，前 50 秒的內容整個消失）
    #
    # 回 None 讓 _topic_split 退化成 _even_split，那條路徑保證涵蓋整份逐字稿。
    if not result:
        return None
    # 用索引判斷，不用時間（2026-12-04 第四輪盲審指出）：
    # transcript[0].start == transcript[1].start 時（vtt.py 註解明說會有
    # 同時開始的 cue），用時間比較會漏擋 @1 的首章，實測仍丟「第0句」。
    if parsed and parsed[0]["start_index"] > 0:
        return None

    return result


# ── gap filling ────────────────────────────────────────────────────

def _fill_gaps(chapters: list[dict], transcript: list[dict]) -> None:
    """Fill gaps between chapters by extending previous chapter's end and text.

    If transcript segments exist between the end of one chapter and the start
    of the next, those segments are appended to the previous chapter.
    """
    for i in range(len(chapters) - 1):
        current = chapters[i]
        next_chap = chapters[i + 1]

        # Find transcript segments in the gap between current end and next start
        gap_segs = [seg for seg in transcript
                    if current["end"] <= seg["start"] < next_chap["start"]]

        if gap_segs:
            current["end"] = next_chap["start"]
            current["text"] += "".join(seg["text"] for seg in gap_segs)
            # text_timed 也要補（2026-12-04 盲審抓到）。
            # 摘要只讀 text_timed（summarize.py:123），這裡只補 text 的話，
            # 那些補進來的句子在摘要階段根本看不到 —— 實測 text ≠ text_timed。
            # 用 _timed_text 產生帶時間戳的版本，直接接在後面。
            current["text_timed"] = (
                current.get("text_timed", "") + _timed_text(gap_segs)
            )


# ── even split ────────────────────────────────────────────────────

def _even_split(transcript: list[dict], n: int, lang: str | None = None) -> list[dict]:
    """Split transcript into n roughly equal chapters."""
    total = len(transcript)
    if total == 0 or n <= 0:
        return []

    # Compute boundaries
    indices = [0]
    idx = 0
    base_size = total // n
    remainder = total % n

    for i in range(n):
        size = base_size + (1 if i < remainder else 0)
        idx += size
        indices.append(idx)

    # Build chapters
    chapters = []
    for i in range(len(indices) - 1):
        start_idx = indices[i]
        end_idx = indices[i + 1]

        if i < len(indices) - 2:
            # Not last chapter: end is next chapter's start
            end_time = transcript[indices[i + 1]]["start"]
        else:
            # Last chapter
            end_time = transcript[-1]["end"]

        start_time = transcript[start_idx]["start"]
        segs = transcript[start_idx:end_idx]
        text_content = "".join(t["text"] for t in segs)

        chapters.append({
            "index": i,
            "title": _chapter_label(i + 1, lang),
            "start": start_time,
            "end": end_time,
            "text": text_content,
            # text_timed 一定要有（2026-12-04 第四輪盲審抓到功能回歸）。
            # 摘要只讀 text_timed（summarize.py:123），少了它會退回純文字，
            # 但 prompt 仍寫「每句前面用 [hh:mm:ss] 標了時間」，模型只能猜。
            # 這條路徑原本沒有 text_timed，第一輪補上首章退化條件後才暴露。
            "text_timed": _timed_text(segs),
            "source": "topic",
        })

    return chapters


# ── topic split via LLM ──────────────────────────────────────────

def _format_transcript(transcript: list[dict]) -> str:
    """Format transcript segments as `[idx] 12.3s: text` lines."""
    return "\n".join(
        f"[{i}] {seg['start']:.1f}s: {seg['text']}"
        for i, seg in enumerate(transcript)
    )


def _max_chapter_suggestion(n_segments: int) -> int:
    """Upper bound for chapter count suggestion: at most half the segments, capped at 12."""
    return min(12, max(1, n_segments // 2))


def _build_topic_prompt(transcript: list[dict], n: int) -> str:
    """Build the chapter-splitting prompt."""
    max_suggestion = _max_chapter_suggestion(len(transcript))
    return (
        f"以下是一支影片的逐字稿，含時間戳。請切成 {n} 個章節，每章給一個 8 字以內的中文標題。\n"
        f"只輸出 JSON：[{{\"title\": \"...\", \"start_index\": 0}}, ...]\n"
        f"start_index 是該章節第一段逐字稿的索引。\n"
        f"章節數建議 1–{max_suggestion}，依實際內容轉折決定，不要硬湊。\n\n"
        f"{_format_transcript(transcript)}"
    )


def _topic_split(transcript: list[dict], n: int, llm_call: Callable[[str], str],
                 lang: str | None = None) -> list[dict]:
    """Split transcript into chapters using LLM for topic boundaries."""
    prompt = _build_topic_prompt(transcript, n)

    # Call LLM
    raw_response = llm_call(prompt)

    # Parse response
    chapters = _parse_llm_chapters(raw_response, transcript, {})

    if chapters is None:
        # Fall back to even split
        return _even_split(transcript, n, lang)

    # Fill gaps
    _fill_gaps(chapters, transcript)

    return chapters


# ── 長影片分段切章（2026-12-04）─────────────────────────────────

# 為什麼要分段：沒有官方章節時，_topic_split 會把整份逐字稿丟給 LLM 一次。
# 20 分鐘影片約 5,000 字沒問題；148 分鐘約 30,000-50,000 字時，模型必須
# 「讀完全文再規劃全局」，reasoning 吃光 10,000 max_tokens，正文回空
# （實測 xSzizG0_LRY：finish_reason=length）。
#
# 分段後每段只送一部分逐字稿，prompt 規模回到可處理的範圍。
#
# 2026-12-04 實測（qwen3.6-35b-a3b，sYdN4b14rHU 的前三段）：
#   20 分鐘一段 → prompt 15,136-15,198 字元（約 10,100 token）
#   completion_tokens 3,483-4,515，耗時 60-75 秒
# 比原本估的 7,100 字元高很多，因為中文逐字稿每個時間戳前綴的膨脹比預期大。
# 但 completion 只有 4,500 上下（章節 JSON 極短），10,000 的預算有 2 倍餘裕。
#
# 30 分鐘一段的 prompt 會更大，那段時期曾讓 reasoning 吃光預算；20 分鐘
# 是實測可穩定完成的長度，代價是多幾次 LLM 呼叫（每次 60-75 秒）。
_SEGMENT_TARGET_SEC = 1200.0    # 20 分鐘
# 最後一段若短於這個秒數，併回前一段 —— 否則會產出一個只有幾十秒的碎章節。
_SEGMENT_MIN_TAIL_SEC = 60.0
# 合併後總章數上限（2026-12-04 改成按時長算）。
#
# 原本固定 12 章。對 3 小時的聽證會這種影片，12 章等於每章 15 分鐘，太粗。
# 改成「每 8 分鐘一章」為基準，下限 12（短片不因時長公式變少）、上限 30
# （避免章節多到讀者失去焦點）。
#
#   30 分鐘 → max(12, 3) = 12
#   148 分鐘 → max(12, 18) = 18（99 分鐘 → max(12, 12) = 12）
#   3 小時  → max(12, 22) = 22
_MAX_TOTAL_CHAPTERS = 12          # 下限
_MAX_TOTAL_CHAPTERS_CAP = 30      # 上限
_CHAPTER_MINUTES_FOR_CAP = 8      # 每 8 分鐘一章


def _max_chapters_for(duration_sec: float) -> int:
    """依影片長度決定總章節上限。

    短片維持 12（不因公式變成 3 章）；長片按每 8 分鐘一章放大，
    上限 30（再多讀者就找不到重點了）。
    """
    by_duration = int(duration_sec // (_CHAPTER_MINUTES_FOR_CAP * 60))
    return max(_MAX_TOTAL_CHAPTERS, min(by_duration, _MAX_TOTAL_CHAPTERS_CAP))


def _split_transcript_by_duration(transcript: list[dict],
                                  target_sec: float = _SEGMENT_TARGET_SEC,
                                  min_tail_sec: float = _SEGMENT_MIN_TAIL_SEC,
                                 ) -> list[list[dict]]:
    """把逐字稿切成數段，每段累積時長盡量接近但會超過 target_sec。

    邊界落在「讓累積時長超過 target_sec 的那一段結束處」，所以永遠不會
    切斷一句話（2026-12-04 使用者定案）。

    回傳至少一段；只有一段時就是原封不動的 transcript。
    """
    if not transcript:
        return []
    if target_sec <= 0:
        return [transcript]

    chunks: list[list[dict]] = []
    start_idx = 0
    base = transcript[0]["start"]
    for i, seg in enumerate(transcript):
        elapsed = seg["end"] - base
        if elapsed < target_sec:
            continue
        # 這一段讓累積時長超過門檻 → 切在它結束處
        chunks.append(transcript[start_idx:i + 1])
        start_idx = i + 1
        if start_idx < len(transcript):
            base = transcript[start_idx]["start"]

    if start_idx < len(transcript):
        tail = transcript[start_idx:]
        tail_sec = tail[-1]["end"] - tail[0]["start"]
        if chunks and tail_sec < min_tail_sec:
            # 尾巴太短，併回前一段，避免碎章節
            chunks[-1] = chunks[-1] + tail
        else:
            chunks.append(tail)

    return chunks or [transcript]


def _widen_offsets(part: list[dict], origin: float) -> list[dict]:
    """把一段逐字稿的索引與時間軸還原成整支影片的絕對座標。

    _topic_split 內部用 enumerate 產生索引、用 seg["start"] 當時間；
    餵給它的是整支影片的子集，索引會從 0 重來。這裡先把 start/end 平移，
    _topic_split 回來的 start/end 就會是絕對時間。
    """
    return [dict(seg, start=seg["start"] - origin, end=seg["end"] - origin)
            for seg in part]


def _segment_topic_split(transcript: list[dict],
                         llm_call: Callable[[str], str],
                         target_sec: float = _SEGMENT_TARGET_SEC,
                         lang: str | None = None
                        ) -> list[dict]:
    """分段跑 _topic_split，再把結果接起來。

    每段各自估章節數（用該段自己的時長），最後重新編號 index。
    段落之間不重疊，所以不需要去重（使用者定案）。
    """
    parts = _split_transcript_by_duration(transcript, target_sec)
    if len(parts) <= 1:
        duration = transcript[-1]["end"] - transcript[0]["start"]
        n = _estimate_n(duration, len(transcript))
        return _topic_split(transcript, n, llm_call, lang)

    merged: list[dict] = []
    for part in parts:
        offset = part[0]["start"]
        local = _widen_offsets(part, offset)
        duration = local[-1]["end"] - local[0]["start"]
        n = _estimate_n(duration, len(local))
        chapter_parts = _topic_split(local, n, llm_call, lang)
        for ch in chapter_parts:
            start_abs = ch["start"] + offset
            end_abs = ch["end"] + offset
            # text_timed 必須用「絕對時間」重建（2026-12-04）。
            # _topic_split 內部是拿平移後的 segs 產生 text_timed，時間戳從 0
            # 起算；摘要 prompt 會告訴模型「每句前面標了它在影片中的時間」，
            # 用相對時間會讓第二段以後的所有時間引用偏掉，讀者回查影片就
            # 對不上。這裡改用原始 transcript 重新產生一次。
            segs = [s for s in part if start_abs <= s["start"] < end_abs]
            if not segs:
                # 零長度章節：start_abs == end_abs（LLM 回了重複的 start_index，
                # 或兩個相鄰章節的起點相同）。原本的「整段都算這一章」會把
                # 整個 30 分鐘塞進來，實測產生 14,115 字（逐字稿 11,910 +
                # 重複 2,205），而且沒有任何報錯（2026-12-04 盲審抓到）。
                #
                # 正確做法：這種章節沒有自己的內容，直接跳過。章節數少一個
                # 遠比多一份重複內容好讀者。
                continue
            merged.append(dict(
                ch,
                start=start_abs,
                end=end_abs,
                text="".join(t["text"] for t in segs),
                text_timed=_timed_text(segs),
                index=len(merged),
            ))

    # 總章數上限：依影片時長決定（2026-12-04 改），超過就均勻合併相鄰章節。
    duration_total = parts[-1][-1]["end"] - parts[0][0]["start"] if parts else 0.0
    limit = _max_chapters_for(duration_total)
    if len(merged) > limit:
        merged = _merge_to_limit(merged, limit)
    return merged


def _merge_to_limit(chapters: list[dict], limit: int) -> list[dict]:
    """把相鄰章節均勻合併到 limit 個。

    不是砍掉多餘的（那會丟內容），是把相鄰幾章併成一章：
    每組大小頂多差 1，合併後保留第一組的 title、時間範圍取全組。

    合併後的 text 是各組串接，text_timed 也是串接 —— 兩者都來自同一批
    segments，串起來仍是完整且不重疊的逐字稿。
    """
    total = len(chapters)
    if limit <= 0 or total <= limit:
        return chapters

    base = total // limit
    extra = total % limit

    out: list[dict] = []
    idx = 0
    for i in range(limit):
        size = base + (1 if i < extra else 0)
        group = chapters[idx:idx + size]
        idx += size
        if not group:
            continue
        out.append(dict(
            group[0],
            start=group[0]["start"],
            end=group[-1]["end"],
            text="".join(c.get("text", "") for c in group),
            text_timed="".join(c.get("text_timed", "") for c in group),
            index=len(out),
        ))
    return out


# ── default LLM call (real HTTP) ─────────────────────────────────

# Chapter splitting wants reproducible boundaries: the same transcript must
# map to the same chapter start times on every run, so temperature sits below
# the summarisation default, which the shared client applies otherwise.
# Verified at 0.1 — five runs on an eight-segment fixture produced identical
# boundaries (0, 200, 320). Titles may vary by a word between runs
# (AI 工具實際應用 vs AI 工具的實際應用), which does not affect downstream
# stages because they key on index and start.
_CHAPTER_TEMPERATURE = 0.1
# 分段後的逐字稿（一段最多 20 分鐘）會傳給 LLM。推理模型的思考也計入
# max_tokens，4000 不夠會被截斷成空 content，所以這裡獨立定義，
# 不碰 llm.DEFAULT_MAX_TOKENS。
#
# 2026-12-04 實測（qwen3.6-35b-a3b，三段）：
#   prompt 15,136-15,198 字元（≈10,100 token）
#   completion_tokens 3,483-4,515，其中 reasoning 9,518-12,639 字元
#   輸出的章節 JSON 只有 167-179 字元
#
# 2026-12-05 上調 10,000 → 16,000：
# 一支 148 分鐘影片的 8 段逐段實測全過（completion 2,535-3,808，
# 平均 2,950），但同一天稍早同一支影片在切章節時失敗一次
# （finish_reason=length、content 空）。重跑就過，因此判定是
# reasoning 的間歇性失控，不是常態不足。
#
# 16,000 讓失控時多撐約 60%，代價只是一次失敗多花一分鐘。
# 不跟章節摘要的 24,000 對齊——切章只需輸出 150-180 字的 JSON，
# 給太多只會在真失控時浪費更多時間。
_CHAPTER_MAX_TOKENS = 16000


def _default_llm_call(prompt: str) -> str:
    """Real LLM call via the shared client, tuned for determinism.

    切章的輸入是整份逐字稿，148 分鐘影片約 53,000 tokens。
    用全域預設 180 秒會逾時（實測：預估 234 秒，180 秒就失敗）。
    與章節摘要同級——都是「長輸入 + 需要推理」的呼叫，所以用 600 秒。
    """
    try:
        return llm.chat(
            prompt,
            temperature=_CHAPTER_TEMPERATURE,
            max_tokens=_CHAPTER_MAX_TOKENS,
            timeout=_CHAPTER_SUMMARY_TIMEOUT,
        )
    except llm.LLMError as exc:
        raise ChapterError(str(exc)) from exc


# ── public API ────────────────────────────────────────────────────

def split_chapters(meta: dict, transcript: list[dict],
                   llm_call: Callable[[str], str] | None = None,
                   lang: str | None = None) -> list[dict]:
    """Split transcript into chapters.

    Returns [{"index", "title", "start", "end", "text", "source"}]
    where source is "official" or "topic".
    """
    # 0 segments → empty list
    if not transcript:
        return []

    # Less than 3 segments → single chapter with video title
    if len(transcript) < 3:
        title = str(meta.get("title") or "").strip() or _chapter_label(1, lang)
        return [{
            "index": 0,
            "title": title,
            "start": transcript[0]["start"],
            "end": transcript[-1]["end"],
            "text": "".join(t["text"] for t in transcript),
            # text_timed 一定要有（2026-12-04 第五輪盲審指出）。
            # 摘要只讀 text_timed（summarize.py:123），少了它會退回純文字，
            # 但 prompt 仍宣稱「每句前面用 [hh:mm:ss] 標了時間」，模型只能
            # 猜時間。短影音（<3 段的逐字稿）正好走這條路，是真實會發生的
            # 情境，不是理論邊界。
            "text_timed": _timed_text(transcript),
            "source": "topic",
        }]

    # Try official chapters first
    meta_chapters = meta.get("chapters")
    if meta_chapters:
        official = _convert_official(meta_chapters, transcript, lang)
        if len(official) >= 2:
            return official

    # Topic split via LLM
    duration = transcript[-1]["end"] - transcript[0]["start"]

    if llm_call is None:
        llm_call = _default_llm_call

    # 長影片分段切章（2026-12-04）：整份逐字稿一次丟給 LLM，148 分鐘的
    # 影片會讓 reasoning 吃光 max_tokens、正文回空（實測 finish_reason=
    # length）。超過門檻就分段各自切，再串接。邊界落在段落之間，
    # 不會切斷句子，所以段落之間不重疊、不需要去重。
    if duration > _SEGMENT_TARGET_SEC:
        chapters = _segment_topic_split(transcript, llm_call, lang=lang)
    else:
        n = _estimate_n(duration, len(transcript))
        chapters = _topic_split(transcript, n, llm_call, lang)

    # Ensure gaps are filled
    _fill_gaps(chapters, transcript)

    return chapters
