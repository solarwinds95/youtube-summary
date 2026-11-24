"""Tests for summarize module (ticket 06)."""

import pytest

from youtube_summary.summarize import (
    SummaryError,
    _provenance_warning,
    add_english,
    summarize_chapter,
    summarize_overall,
)


# ── fake llm_call ────────────────────────────────────────────────

class _CallLog:
    """記錄所有傳入的 prompt，並回傳預設內容。"""

    def __init__(self, default_zh="這是章節摘要內容", default_overall="整體總結"):
        self.calls: list[str] = []
        self.default_zh = default_zh
        self.default_overall = default_overall

    def __call__(self, prompt: str) -> str:
        self.calls.append(prompt)
        if "整支影片" in prompt or "一句話總結" in prompt:
            return self.default_overall
        return self.default_zh


# ── summarize_chapter ────────────────────────────────────────────

def test_chinese_source_has_no_en():
    """中文原片：只有 zh，en 必須是 None。"""
    log = _CallLog(default_zh="這段講了什麼")
    chapter = {"title": "第一章", "text": "逐字稿內容……"}
    result = summarize_chapter(chapter, "zh", llm_call=log)
    assert result["zh"] == "這段講了什麼"
    assert result["en"] is None
    # 只呼叫一次（不產英文）
    assert len(log.calls) == 1


def test_english_source_has_both():
    """英文原片：zh + en 都有。"""
    log = _CallLog(default_zh="English chapter summary")
    chapter = {"title": "Chapter 1", "text": "transcript content……"}
    result = summarize_chapter(chapter, "en", llm_call=log)
    assert result["zh"] == "English chapter summary"
    assert result["en"] is not None
    # 中文摘要 + 英文翻譯 = 兩次呼叫
    assert len(log.calls) == 2


def test_other_language_source_has_both():
    """日文/德文等非中文：zh + en 都有。"""
    for lang in ("ja", "de"):
        log = _CallLog(default_zh="Non-Chinese summary")
        chapter = {"title": "タイトル", "text": "トランスクリプト……"}
        result = summarize_chapter(chapter, lang, llm_call=log)
        assert result["zh"] == "Non-Chinese summary"
        assert result["en"] is not None
        assert len(log.calls) == 2


def test_empty_summary_raises():
    """章節摘要為空字串 → SummaryError。"""
    log = _CallLog(default_zh="")
    chapter = {"title": "第一章", "text": "內容"}
    with pytest.raises(SummaryError):
        summarize_chapter(chapter, "zh", llm_call=log)


def test_whitespace_summary_raises():
    """章節摘要只有空白 → SummaryError。"""
    log = _CallLog(default_zh="   \n\t ")
    chapter = {"title": "第一章", "text": "內容"}
    with pytest.raises(SummaryError):
        summarize_chapter(chapter, "zh", llm_call=log)


# ── summarize_overall ────────────────────────────────────────────

def test_summarize_overall_returns_string():
    log = _CallLog(default_overall="這是整體總結")
    chapters = [
        {"zh": "第一章摘要", "text": "章一逐字稿"},
        {"zh": "第二章摘要", "text": "章二逐字稿"},
    ]
    meta = {"title": "測試影片"}
    result = summarize_overall(chapters, meta, llm_call=log)
    assert result == "這是整體總結"
    # prompt 應包含章節摘要，而非逐字稿
    assert "第一章摘要" in log.calls[-1]
    assert "章一逐字稿" not in log.calls[-1]


def test_overall_uses_summaries_not_transcript():
    """整體總結只餵章節摘要，不餵逐字稿。"""
    log = _CallLog(default_overall="總結")
    chapters = [
        {"zh": "ZH-SUMMARY-ONE", "text": "TRANSCRIPT-TEXT-ONE"},
        {"zh": "ZH-SUMMARY-TWO", "text": "TRANSCRIPT-TEXT-TWO"},
    ]
    meta = {"title": "測試影片"}
    summarize_overall(chapters, meta, llm_call=log)
    prompt = log.calls[-1]
    assert "ZH-SUMMARY-ONE" in prompt
    assert "ZH-SUMMARY-TWO" in prompt
    assert "TRANSCRIPT-TEXT-ONE" not in prompt
    assert "TRANSCRIPT-TEXT-TWO" not in prompt


def test_summarize_overall_empty_chapters_raises():
    """章節列表為空 → SummaryError。"""
    log = _CallLog()
    with pytest.raises(SummaryError):
        summarize_overall([], {"title": "x"}, llm_call=log)


def test_summarize_overall_empty_result_raises():
    """summarize_overall 回空字串 → SummaryError。"""
    log = _CallLog(default_overall="")
    chapters = [{"zh": "摘要", "text": "內容"}]
    with pytest.raises(SummaryError):
        summarize_overall(chapters, {"title": "x"}, llm_call=log)


# ── add_english ────────────────────────────────────────────────

def test_add_english_skips_chinese():
    """中文原片：add_english 不補英文，en 保持 None。"""
    log = _CallLog()
    chapters = [
        {"lang": "zh", "zh": "中文摘要一", "en": None},
        {"lang": "zh-TW", "zh": "中文摘要二", "en": None},
    ]
    result = add_english(chapters, llm_call=log)
    assert len(result) == 2
    assert result[0]["en"] is None
    assert result[1]["en"] is None
    # 不應該呼叫 llm_call（沒有非中文章節需要英文）
    assert len(log.calls) == 0


def test_add_english_adds_to_non_chinese():
    """非中文章節：補英文。"""
    log = _CallLog(default_zh="English translation")
    chapters = [
        {"lang": "en", "zh": "英文章節中文摘要", "en": None},
    ]
    result = add_english(chapters, llm_call=log)
    assert result[0]["en"] == "English translation"
    # 應該有一次呼叫（補英文）
    assert len(log.calls) == 1


def test_add_english_skips_if_en_exists():
    """已有英文的章節不重複產生。"""
    log = _CallLog()
    chapters = [
        {"lang": "en", "zh": "摘要", "en": "已有英文"},
    ]
    result = add_english(chapters, llm_call=log)
    assert result[0]["en"] == "已有英文"
    assert len(log.calls) == 0


# ── provenance warnings ────────────────────────────────────────

def test_auto_provenance_warns():
    """provenance=auto 時警告非空。"""
    warning = _provenance_warning("auto")
    assert warning is not None
    assert "自動字幕" in warning


def test_manual_provenance_is_none():
    """provenance=manual 時警告為 None。"""
    assert _provenance_warning("manual") is None


def test_whisper_provenance_warns():
    assert _provenance_warning("whisper") is not None


def test_description_provenance_warns():
    assert _provenance_warning("description") is not None


def test_unknown_provenance_is_none():
    assert _provenance_warning("unknown") is None
