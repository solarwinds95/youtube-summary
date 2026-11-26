"""Chapter splitting unit tests — no LLM calls."""

from __future__ import annotations

from typing import Callable

import pytest

from youtube_summary.chapters import (
    split_chapters,
    _convert_official,
    _parse_llm_chapters,
    _fill_gaps,
    _even_split,
    _estimate_n,
    _strip_fence,
    _topic_split,
)


# ── helpers ────────────────────────────────────────────────────────

def _seg(start: float, end: float, text: str) -> dict:
    return {"start": start, "end": end, "text": text}


def _meta(title: str = "測試影片", chapters=None) -> dict:
    m = {"title": title, "duration": 100.0}
    if chapters is not None:
        m["chapters"] = chapters
    return m


def _chap(start_time: float, title: str) -> dict:
    return {"start_time": start_time, "title": title}


# ── fake LLM responses ────────────────────────────────────────────

def fake_llm_ok(prompt: str) -> str:
    return '```json\n[{"title": "開場", "start_index": 0}, {"title": "主題", "start_index": 5}]\n```'


def fake_llm_bad_json(prompt: str) -> str:
    return "這不是 JSON"


def fake_llm_unordered(prompt: str) -> str:
    return '```json\n[{"title": "B", "start_index": 5}, {"title": "A", "start_index": 0}]\n```'


def fake_llm_out_of_range(prompt: str) -> str:
    return '```json\n[{"title": "A", "start_index": 0}, {"title": "B", "start_index": 999}]\n```'


# ── transcripts ────────────────────────────────────────────────────

TRANSCRIPT_10 = [
    _seg(0.0, 2.0, "第一段"),
    _seg(2.0, 4.0, "第二段"),
    _seg(4.0, 6.0, "第三段"),
    _seg(6.0, 8.0, "第四段"),
    _seg(8.0, 10.0, "第五段"),
    _seg(10.0, 12.0, "第六段"),
    _seg(12.0, 14.0, "第七段"),
    _seg(14.0, 16.0, "第八段"),
    _seg(16.0, 18.0, "第九段"),
    _seg(18.0, 20.0, "第十段"),
]

TRANSCRIPT_2 = [
    _seg(0.0, 5.0, "第一段"),
    _seg(5.0, 10.0, "第二段"),
]

TRANSCRIPT_0 = []

# Transcript for TED official chapters test (start_times at 0, 88, 176, 309)
TRANSCRIPT_TED = [
    _seg(0.0, 10.0, "intro text"),
    _seg(85.0, 95.0, "break tension content here"),
    _seg(170.0, 180.0, "add more filler stuff"),
    _seg(300.0, 400.0, "change the tone ending here"),
]


# ── acceptance: empty transcript ─────────────────────────────────

def test_empty_transcript_returns_empty_list():
    """逐字稿 0 段時回傳 []，不拋錯。"""
    result = split_chapters(_meta(), TRANSCRIPT_0)
    assert result == []


# ── acceptance: short transcript ─────────────────────────────────

def test_short_transcript_single_chapter():
    """逐字稿只有 2 段時回傳 1 章，標題 == 影片標題。"""
    result = split_chapters(_meta(title="我的影片"), TRANSCRIPT_2)
    assert len(result) == 1
    assert result[0]["title"] == "我的影片"
    assert result[0]["start"] == 0.0
    assert result[0]["end"] == 10.0
    # text is raw concatenation, no cleaning
    assert result[0]["text"] == "第一段第二段"
    assert result[0]["source"] in ("official", "topic")


# ── acceptance: official chapters TED ────────────────────────────

def test_official_chapters_ted_example():
    """官方章節：TED 範例，4 章第一章 <Untitled> → 3 章，標題不含 <。"""
    meta = _meta(chapters=[
        _chap(0, "<Untitled Chapter 1>"),
        _chap(88, "break the tension"),
        _chap(176, "add more filler"),
        _chap(309, "change the tone"),
    ])
    result = split_chapters(meta, TRANSCRIPT_TED)

    # After filtering <Untitled>, 3 chapters remain
    assert len(result) == 3, f"expected 3 chapters, got {len(result)}: {[c['title'] for c in result]}"

    # No title contains < or >
    for ch in result:
        assert "<" not in ch["title"], f"title has <: {ch['title']!r}"
        assert ">" not in ch["title"], f"title has >: {ch['title']!r}"

    # First chapter starts at 0 (merged from filtered first)
    assert result[0]["start"] == 0.0, f"first start={result[0]['start']}"

    # Time continuity: end of n == start of n+1
    for i in range(len(result) - 1):
        assert result[i]["end"] == result[i + 1]["start"], (
            f"gap between ch {i} end={result[i]['end']} and ch {i+1} start={result[i+1]['start']}"
        )

    # Last chapter end = transcript[-1]["end"]
    assert result[-1]["end"] == 400.0, f"last end={result[-1]['end']}"

    # Source is official
    for ch in result:
        assert ch["source"] == "official", f"source={ch['source']}"


# ── acceptance: time continuity ──────────────────────────────────

def test_chapter_time_continuity():
    """章節時間連續：第 n 章的 end == 第 n+1 章的 start。"""
    meta = _meta(chapters=[
        _chap(0, "第一章"),
        _chap(50, "第二章"),
        _chap(100, "第三章"),
    ])
    transcript = [
        _seg(0.0, 10.0, "a"),
        _seg(45.0, 55.0, "b"),
        _seg(95.0, 110.0, "c"),
    ]
    result = split_chapters(meta, transcript)
    assert len(result) == 3
    for i in range(len(result) - 1):
        assert result[i]["end"] == result[i + 1]["start"]


# ── acceptance: first chapter start >= 0 ─────────────────────────

def test_first_chapter_starts_at_zero():
    """第一章 start >= 0。"""
    meta = _meta(chapters=[
        _chap(10, "第一章"),
        _chap(50, "第二章"),
    ])
    transcript = [
        _seg(0.0, 5.0, "a"),
        _seg(8.0, 12.0, "b"),
        _seg(45.0, 60.0, "c"),
    ]
    result = split_chapters(meta, transcript)
    assert len(result) == 2
    # First chapter starts at its official start_time mapped to transcript index
    assert result[0]["start"] >= 0.0


# ── acceptance: last chapter end == transcript[-1].end ───────────

def test_last_chapter_end_matches_transcript():
    """最後一章 end == 逐字稿最後一段的 end。"""
    meta = _meta(chapters=[
        _chap(0, "第一章"),
        _chap(50, "第二章"),
    ])
    transcript = [
        _seg(0.0, 10.0, "a"),
        _seg(25.0, 35.0, "b"),
        _seg(45.0, 60.0, "c"),
    ]
    result = split_chapters(meta, transcript)
    assert len(result) == 2
    assert result[-1]["end"] == 60.0


# ── acceptance: source field ─────────────────────────────────────

def test_source_field_official():
    """官方章節的 source 欄位為 official。"""
    meta = _meta(chapters=[
        _chap(0, "第一章"),
        _chap(50, "第二章"),
    ])
    transcript = [
        _seg(0.0, 10.0, "a"),
        _seg(25.0, 35.0, "b"),
        _seg(45.0, 60.0, "c"),
    ]
    result = split_chapters(meta, transcript)
    for ch in result:
        assert ch["source"] == "official"


def test_source_field_topic():
    """主題切分的 source 欄位為 topic。"""
    result = split_chapters(_meta(title="測試"), TRANSCRIPT_10, llm_call=fake_llm_ok)
    for ch in result:
        assert ch["source"] == "topic"


# ── acceptance: bad JSON fallback ────────────────────────────────

def test_bad_json_falls_back_to_even_split():
    """主題切分回傳壞 JSON → 退回平均切分，不拋錯。"""
    result = split_chapters(_meta(title="測試"), TRANSCRIPT_10, llm_call=fake_llm_bad_json)
    assert isinstance(result, list)
    assert len(result) > 0
    # All chapters should have valid structure
    for ch in result:
        assert "index" in ch
        assert "title" in ch
        assert "start" in ch
        assert "end" in ch
        assert "text" in ch
        assert "source" in ch


# ── acceptance: unordered start_index ────────────────────────────

def test_unordered_start_index_sorted():
    """主題切分回傳的 start_index 亂序 → 排序後才用。"""
    result = split_chapters(_meta(title="測試"), TRANSCRIPT_10, llm_call=fake_llm_unordered)
    assert len(result) == 2
    # Chapters should be sorted by start time
    assert result[0]["start"] <= result[1]["start"]
    # Titles should match the sorted order: A (index 0) then B (index 5)
    assert result[0]["title"] == "A"
    assert result[1]["title"] == "B"


# ── acceptance: out of range start_index ────────────────────────

def test_out_of_range_start_index_falls_back():
    """主題切分回傳的 start_index 超出範圍 → 退回平均切分。"""
    result = split_chapters(_meta(title="測試"), TRANSCRIPT_10, llm_call=fake_llm_out_of_range)
    assert isinstance(result, list)
    assert len(result) > 0
    # Should not crash; falls back to even split


# ── acceptance: gap filling ──────────────────────────────────────

def test_no_gap_between_chapters():
    """有段落沒被任何章節覆蓋 → 補進前一章，不留空隙。"""
    transcript = [
        _seg(0.0, 5.0, "段落一"),
        _seg(5.0, 10.0, "段落二"),
        _seg(10.0, 15.0, "段落三"),
    ]
    chapters = [
        {"index": 0, "title": "第一章", "start": 0.0, "end": 5.0, "text": "段落一", "source": "topic"},
        {"index": 1, "title": "第二章", "start": 10.0, "end": 15.0, "text": "段落三", "source": "topic"},
    ]
    _fill_gaps(chapters, transcript)
    # Chapter 0 should now cover the gap (段落二 at time 5.0)
    assert chapters[0]["end"] == 10.0
    assert "段落二" in chapters[0]["text"]


def test_gap_text_goes_to_previous_chapter():
    """空隙文字補進前一章（而非後一章）。"""
    transcript = [
        _seg(0.0, 5.0, "段落一"),
        _seg(5.0, 10.0, "隱藏段落"),
        _seg(10.0, 15.0, "段落三"),
    ]
    chapters = [
        {"index": 0, "title": "第一章", "start": 0.0, "end": 5.0, "text": "段落一", "source": "topic"},
        {"index": 1, "title": "第二章", "start": 10.0, "end": 15.0, "text": "段落三", "source": "topic"},
    ]
    _fill_gaps(chapters, transcript)
    # 隱藏段落 should be in chapter 0 (previous), not chapter 1
    assert "隱藏段落" in chapters[0]["text"]
    assert "隱藏段落" not in chapters[1]["text"]


# ── internal function tests ──────────────────────────────────────

def test_strip_fence_removes_json_markers():
    """_strip_fence 剝除 ```json 圍籬。"""
    result = _strip_fence('```json\n[{"title": "A"}]\n```')
    assert result == '[{"title": "A"}]'


def test_strip_fence_no_fence():
    """_strip_fence 對無圍籬的文字不做改變。"""
    result = _strip_fence('[{"title": "A"}]')
    assert result == '[{"title": "A"}]'


def test_estimate_n_basic():
    """_estimate_n 回傳合理的章節數。"""
    n = _estimate_n(600.0, 20)  # 10 minutes, 20 segments
    assert 1 <= n <= 12


def test_estimate_n_short_video():
    """短影片的章節數受段數上限。"""
    n = _estimate_n(300.0, 4)  # 5 minutes, only 4 segments
    assert n <= 2


def test_even_split_basic():
    """_even_split 平均切分。"""
    result = _even_split(TRANSCRIPT_10, 2)
    assert len(result) == 2
    # Time continuity
    assert result[0]["end"] == result[1]["start"]
    # Last chapter end
    assert result[-1]["end"] == 20.0


def test_convert_official_filters_untitled():
    """_convert_official 過濾 <Untitled> 標題。"""
    chapters_in = [
        {"start_time": 0, "title": "<Untitled Chapter 1>"},
        {"start_time": 50, "title": "Real Chapter"},
    ]
    transcript = [
        _seg(0.0, 10.0, "a"),
        _seg(45.0, 60.0, "b"),
    ]
    result = _convert_official(chapters_in, transcript)
    assert len(result) == 1
    assert result[0]["title"] == "Real Chapter"
    assert "<" not in result[0]["title"]


def test_official_chapter_uses_midpoint_for_index():
    """官方章節時間落在字幕段之間時，用中點對應，不產生零長度章節。"""
    from youtube_summary.chapters import split_chapters
    meta = {"title": "t", "chapters": [
        {"start_time": 0, "end_time": 5, "title": "Intro"},
        {"start_time": 5, "end_time": 17, "title": "Main"},
        {"start_time": 17, "end_time": 19, "title": "End"}]}
    transcript = [
        {"start": 1.2,   "end": 3.36,   "text": "intro words"},
        {"start": 5.318, "end": 12.616, "text": "main words"},
        {"start": 16.881,"end": 18.881, "text": "end words"}]
    ch = split_chapters(meta, transcript, llm_call=lambda p: "[]")
    assert len(ch) == 3
    for c in ch:
        assert c["end"] > c["start"], f"{c['title']} 零長度: {c}"
        assert c["text"].strip(), f"{c['title']} text 為空"


def test_official_chapter_text_not_shifted():
    """每章 text 必須屬於它自己的時段，不可吃掉下一章的內容。"""
    from youtube_summary.chapters import split_chapters
    meta = {"title": "t", "chapters": [
        {"start_time": 0, "end_time": 5, "title": "A"},
        {"start_time": 5, "end_time": 17, "title": "B"},
        {"start_time": 17, "end_time": 19, "title": "C"}]}
    transcript = [
        {"start": 1.2,   "end": 3.36,   "text": "aaa"},
        {"start": 5.318, "end": 12.616, "text": "bbb"},
        {"start": 16.881,"end": 18.881, "text": "ccc"}]
    ch = split_chapters(meta, transcript, llm_call=lambda p: "[]")
    assert "aaa" in ch[0]["text"], f"A 沒拿到自己的 text: {ch[0]['text']!r}"
    assert "aaa" not in ch[1]["text"], f"B 吃掉了 A 的內容: {ch[1]['text']!r}"
    assert "bbb" in ch[1]["text"]
    assert "bbb" not in ch[2]["text"]

