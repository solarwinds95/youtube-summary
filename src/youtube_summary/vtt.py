"""VTT parsing and source selection for YouTube summary pipeline."""

from __future__ import annotations

import re
import shutil
import subprocess


__all__ = ["parse_vtt", "pick_source", "to_taiwan"]

_OPENCC_BIN = shutil.which("opencc") or "/opt/homebrew/bin/opencc"

_OPENCC_ARGS = ["opencc", "-c", "s2twp.json"]


# ── VTT parsing ──────────────────────────────────────────────────────

def _parse_time_standard(time_str: str) -> float:
    """Parse standard time format HH:MM:SS.mmm or MM:SS.mmm into seconds."""
    if time_str.startswith("-"):
        raise ValueError(f"negative time: {time_str!r}")
    if ":" in time_str:
        parts = time_str.split(":")
        if len(parts) == 3:  # HH:MM:SS.mmm
            h, m, s = parts
            if int(h) > 23 or int(m) > 59 or float(s) >= 60:
                raise ValueError(f"time out of range: {time_str!r}")
            return int(h) * 3600 + int(m) * 60 + float(s)
        elif len(parts) == 2:  # MM:SS.mmm
            m, s = parts
            if int(m) > 59 or float(s) >= 60:
                raise ValueError(f"time out of range: {time_str!r}")
            return int(m) * 60 + float(s)
    raise ValueError(f"Cannot parse time: {time_str!r}")


_TIMING_LINE_RE = re.compile(r"^\s*(\S+)\s*-->\s*(\S*)")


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
    return _parse_time_standard(start_str), _parse_time_standard(end_str)


def _strip_html_and_time_markers(text: str) -> str:
    """Remove VTT inline tags only -- never plain text angle brackets.

    Deliberately NOT a blanket angle-bracket strip: captions can contain
    literal math such as "a < b > c"; removing everything between
    brackets would destroy the text.
    """
    # Auto-caption timestamp tags: <HH:MM:SS.mmm> or <MM:SS.mmm>
    text = re.sub(r"<\d{1,2}:\d{2}(?::\d{2})?\.\d{3}>", "", text)
    # Known VTT inline markup tags only
    text = re.sub(r"</?(?:c|b|i|u|ruby|rt|v|lang)(?:\.[^ >]+)?(?:\s[^>]*)?>", "", text)
    return text


def _merge_duplicate_rows(cues: list[dict]) -> list[dict]:
    """Merge auto-caption rows where the next cue repeats the previous text.

    YouTube auto-captions split one sentence across cues and repeat the
    preceding words. We merge only when the current text *repeats* the
    previous text; mere time adjacency is not duplication (normal captions
    are back-to-back).
    """
    if not cues:
        return cues
    merged: list[dict] = [dict(cues[0])]
    for cue in cues[1:]:
        prev = merged[-1]
        prev_text = prev["text"].strip()
        curr_text = cue["text"].strip()

        # Only merge when the current cue repeats part of the previous one.
        overlaps = bool(prev_text) and (
            curr_text.startswith(prev_text)
            or prev_text.endswith(curr_text)
            or curr_text in prev_text
        )
        if not overlaps:
            merged.append(dict(cue))
            continue

        tail = curr_text[len(prev_text):].strip() if curr_text.startswith(prev_text) else ""
        prev["end"] = cue["end"]
        prev["text"] = prev_text + (" " + tail if tail else "")
    return merged


def parse_vtt(text: str) -> list[dict]:
    """Parse a WebVTT document into a list of cue dicts.

    Each cue is ``{"start": float, "end": float, "text": str}``, sorted by
    start time. Handles:

    * ``WEBVTT`` / ``Kind:`` / ``Language:`` header lines
    * ``HH:MM:SS.mmm --> HH:MM:SS.mmm`` and short ``MM:SS.mmm`` timings
    * trailing cue settings such as ``align:start position:0%``
    * ``NOTE`` comment blocks (skipped entirely)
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
            cues.append(pending)
        pending = None
        buffer = []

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

        if line.startswith("NOTE"):
            flush()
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
    cues.sort(key=lambda c: (c["start"], c["end"]))
    return _merge_duplicate_rows(cues)


def pick_source(meta: dict, prefer: str = "auto") -> dict:
    """Select the best video source kind from available metadata.

    Priority order (实测依據):
    1. subtitles 有目標語言 → manual
    2. automatic_captions 有 → auto
    3. description 長度 > 200 → description
    4. 全無 → whisper

    語言偏好：中文片 zh-TW > zh-Hant > zh；英文片 en。
    """
    subtitles = meta.get("subtitles")
    auto_captions = meta.get("automatic_captions")
    description = meta.get("description", "")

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

    # Priority 1: subtitles has target language → manual
    if subtitle_langs:
        preferred_order = ["zh-TW", "zh-Hant", "zh-Hans", "zh", "en"]
        for lang in preferred_order:
            if lang in subtitle_langs:
                return {
                    "kind": "manual",
                    "lang": lang,
                    "reason": f"subtitles has language {lang}",
                }

    # Priority 2: automatic_captions has entry → auto
    if auto_langs:
        preferred_order = ["en", "zh-TW", "zh-Hant", "zh-Hans", "zh"]
        for lang in preferred_order:
            if lang in auto_langs:
                return {
                    "kind": "auto",
                    "lang": lang,
                    "reason": f"automatic_captions has language {lang}",
                }

    # Priority 3: description longer than 200 chars → description
    if isinstance(description, str) and len(description) > 200:
        return {"kind": "description", "lang": "", "reason": "description > 200 chars"}

    # Priority 4: nothing → whisper
    return {"kind": "whisper", "lang": "", "reason": "no suitable source"}


# ── to_taiwan ────────────────────────────────────────────────────────

_OPENCC_BIN = shutil.which("opencc") or "/opt/homebrew/bin/opencc"

_OPENCC_ARGS = ["opencc", "-c", "s2twp.json"]


def _to_taiwan_opencc(text: str) -> str:
    """Convert mainland Chinese to Taiwanese using opencc."""
    result = subprocess.run(
        [_OPENCC_BIN, "-c", "s2twp.json"],
        input=text,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"opencc conversion failed: {result.stderr!r}")
    return result.stdout


def to_taiwan(text: str, source_lang: str) -> str:
    """Convert text to Taiwanese Mandarin.

    - source_lang in ("zh-TW", "zh-Hant") → return as-is (already TW)
    - other source languages → convert via opencc s2twp
    """
    if source_lang in ("zh-TW", "zh-Hant"):
        return text

    try:
        return _to_taiwan_opencc(text)
    except RuntimeError:
        raise
