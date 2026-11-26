"""_build_topic_prompt 的行為驗證（chapter-splitting prompt）。"""

import pytest

from youtube_summary.chapters import (
    _build_topic_prompt,
    _format_transcript,
    _max_chapter_suggestion,
)


def _seg(start, text):
    return {"start": start, "end": start + 1, "text": text}


# ── _format_transcript ──────────────────────────────────────────

def test_format_transcript_includes_index_start_and_text():
    segs = [_seg(0.0, "開場"), _seg(12.3, "主題")]
    out = _format_transcript(segs)
    assert out == "[0] 0.0s: 開場\n[1] 12.3s: 主題"


def test_format_transcript_empty_gives_empty_string():
    assert _format_transcript([]) == ""


def test_format_transcript_one_decimal_place():
    out = _format_transcript([_seg(5.6789, "x")])
    assert "5.7s" in out
    assert "5.6789" not in out


# ── _max_chapter_suggestion ──────────────────────────────────────

def test_max_suggestion_half_of_segments():
    assert _max_chapter_suggestion(60) == 12
    assert _max_chapter_suggestion(24) == 12
    assert _max_chapter_suggestion(10) == 5


def test_max_suggestion_never_zero():
    # 極短逐字稿不能建議 0 章
    assert _max_chapter_suggestion(0) == 1
    assert _max_chapter_suggestion(1) == 1
    assert _max_chapter_suggestion(3) == 1


def test_max_suggestion_capped_at_twelve():
    assert _max_chapter_suggestion(1000) == 12


# ── _build_topic_prompt ─────────────────────────────────────────

def test_prompt_contains_requested_chapter_count():
    prompt = _build_topic_prompt([_seg(0.0, "a")] * 4, 3)
    assert "請切成 3 個章節" in prompt


def test_prompt_contains_suggestion_range():
    # 20 段 → 建議上限 10
    prompt = _build_topic_prompt([_seg(0.0, "a")] * 20, 6)
    assert "章節數建議 1–10" in prompt


def test_prompt_suggestion_uses_half_segments_not_hardcoded():
    # 這是殺手測試：把 min(12, ...) 改成固定值就會紅
    short = _build_topic_prompt([_seg(0.0, "a")] * 6, 2)
    long = _build_topic_prompt([_seg(0.0, "a")] * 24, 2)
    assert "章節數建議 1–3" in short
    assert "章節數建議 1–12" in long


def test_prompt_includes_transcript_lines():
    prompt = _build_topic_prompt([_seg(1.5, "第一段"), _seg(3.5, "第二段")], 2)
    assert "[0] 1.5s: 第一段" in prompt
    assert "[1] 3.5s: 第二段" in prompt


def test_prompt_requests_json_output_format():
    prompt = _build_topic_prompt([_seg(0.0, "a")], 1)
    assert "JSON" in prompt
    assert "start_index" in prompt


def test_prompt_escapes_json_braces():
    # JSON 範例的 { } 必須是字面 brace，不是 f-string 佔位符
    prompt = _build_topic_prompt([_seg(0.0, "a")], 1)
    assert '{"title": "...", "start_index": 0}' in prompt


def test_prompt_specifies_chinese_title_length():
    prompt = _build_topic_prompt([_seg(0.0, "a")], 1)
    assert "8 字以內" in prompt
