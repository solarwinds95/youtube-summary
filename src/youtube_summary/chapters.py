"""Chapter splitting for YouTube summary pipeline."""

from __future__ import annotations

import json
import re
import urllib.request
from typing import Callable


class ChapterError(Exception):
    """Raised when chapter splitting fails irrecoverably."""


# ── helpers ────────────────────────────────────────────────────────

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


# ── official chapters ────────────────────────────────────────────

def _convert_official(meta_chapters: list[dict], transcript: list[dict]) -> list[dict]:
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
            start_time = chap.get("start_time", 0)
            start_index = _find_transcript_index(start_time, transcript)

        if i + 1 < len(filtered):
            next_start_time = filtered[i + 1].get("start_time", 0)
            next_start_index = _find_transcript_index(next_start_time, transcript)
            end = transcript[next_start_index]["start"]
            text_end = next_start_index
        else:
            end = transcript[-1]["end"]
            text_end = len(transcript)

        start_time_out = transcript[start_index]["start"]
        text_content = "".join(t["text"] for t in transcript[start_index:text_end])

        chapters.append({
            "index": len(chapters),
            "title": chap.get("title", ""),
            "start": start_time_out,
            "end": end,
            "text": text_content,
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
        if not isinstance(title, str) or not isinstance(start_index, int):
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
        text_content = "".join(t["text"] for t in transcript[c["start_index"]:text_end])

        result.append({
            "index": i,
            "title": c["title"],
            "start": start_time,
            "end": end,
            "text": text_content,
            "source": "topic",
        })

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
        gap_parts = []
        for seg in transcript:
            if current["end"] <= seg["start"] < next_chap["start"]:
                gap_parts.append(seg["text"])

        if gap_parts:
            current["end"] = next_chap["start"]
            current["text"] += "".join(gap_parts)


# ── even split ────────────────────────────────────────────────────

def _even_split(transcript: list[dict], n: int) -> list[dict]:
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
        text_content = "".join(t["text"] for t in transcript[start_idx:end_idx])

        chapters.append({
            "index": i,
            "title": f"第 {i + 1} 章",
            "start": start_time,
            "end": end_time,
            "text": text_content,
            "source": "topic",
        })

    return chapters


# ── topic split via LLM ──────────────────────────────────────────

def _topic_split(transcript: list[dict], n: int, llm_call: Callable[[str], str]) -> list[dict]:
    """Split transcript into chapters using LLM for topic boundaries."""
    # Format transcript for prompt
    lines = []
    for i, seg in enumerate(transcript):
        lines.append(f"[{i}] {seg['start']:.1f}s: {seg['text']}")
    transcript_text = "\n".join(lines)

    max_chapters_suggestion = min(12, max(1, len(transcript) // 2))
    prompt = (
        f"以下是一支影片的逐字稿，含時間戳。請切成 {n} 個章節，每章給一個 8 字以內的中文標題。\n"
        f"只輸出 JSON：[{{\"title\": \"...\", \"start_index\": 0}}, ...]\n"
        f"start_index 是該章節第一段逐字稿的索引。\n"
        f"章節數建議 1–{max_chapters_suggestion}，依實際內容轉折決定，不要硬湊。\n\n"
        f"{transcript_text}"
    )

    # Call LLM
    raw_response = llm_call(prompt)

    # Parse response
    chapters = _parse_llm_chapters(raw_response, transcript, {})

    if chapters is None:
        # Fall back to even split
        return _even_split(transcript, n)

    # Fill gaps
    _fill_gaps(chapters, transcript)

    return chapters


# ── default LLM call (real HTTP) ─────────────────────────────────

def _default_llm_call(prompt: str) -> str:
    """Real LLM call via HTTP to Nemotron on the local Ultra."""
    payload = {
        "model": "nvidia-nemotron-3.5-super-vl-120b-a12b-mlx",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 4000,
        "temperature": 0.3,
    }

    req = urllib.request.Request(
        "http://192.168.88.3:1234/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    msg = data["choices"][0]["message"]
    content = msg.get("content") or ""

    if not content.strip():
        finish = data["choices"][0].get("finish_reason", "unknown")
        raise ChapterError(
            f"LLM 回空 content（finish_reason={finish}），檢查 max_tokens"
        )

    return content


# ── public API ────────────────────────────────────────────────────

def split_chapters(meta: dict, transcript: list[dict],
                   llm_call: Callable[[str], str] | None = None) -> list[dict]:
    """Split transcript into chapters.

    Returns [{"index", "title", "start", "end", "text", "source"}]
    where source is "official" or "topic".
    """
    # 0 segments → empty list
    if not transcript:
        return []

    # Less than 3 segments → single chapter with video title
    if len(transcript) < 3:
        return [{
            "index": 0,
            "title": meta.get("title", ""),
            "start": transcript[0]["start"],
            "end": transcript[-1]["end"],
            "text": "".join(t["text"] for t in transcript),
            "source": "topic",
        }]

    # Try official chapters first
    meta_chapters = meta.get("chapters")
    if meta_chapters:
        official = _convert_official(meta_chapters, transcript)
        if len(official) >= 2:
            return official

    # Topic split via LLM
    duration = transcript[-1]["end"] - transcript[0]["start"]
    n = _estimate_n(duration, len(transcript))

    if llm_call is None:
        llm_call = _default_llm_call

    chapters = _topic_split(transcript, n, llm_call)

    # Ensure gaps are filled
    _fill_gaps(chapters, transcript)

    return chapters
