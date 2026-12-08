import pytest

from youtube_summary.errors import SummaryError
from youtube_summary.summarize import _violates_en as summarize_violates_en

from youtube_summary.translate import (
    translate_summary,
    _build_translation_prompt,
    _parse_translation,
    _translate_one,
)


class FakeLLM:
    """確定性替身：依序回傳給定的 responses，並記錄所有收到的 prompt。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, prompt):
        self.calls.append(prompt)
        if not self.responses:
            return ""
        return self.responses.pop(0)


def _translated_response(title, body):
    return f"<<<TITLE>>>\n{title}\n<<<BODY>>>\n{body}\n<<<END>>>"


def _mk_summary(n=2):
    return {
        "overall": {"zh-TW": "這支影片講的是 AI 產業的近況。"},
        "chapters": [
            {
                "title": {"zh-TW": f"第 {i} 章標題"},
                "body": {"zh-TW": f"這是第 {i} 章的摘要內容。"},
                "index": i,
            }
            for i in range(n)
        ],
    }


# --- spec §10.1.2 的 9 條 + 第 10 條（2026-12-08 新增） ---


def test_translate_summary_fills_title_body_overall_for_target():
    summary = _mk_summary(2)
    fake = FakeLLM([
        "Overall translated.",
        _translated_response("Chapter 1 Title", "Chapter 1 body."),
        _translated_response("Chapter 2 Title", "Chapter 2 body."),
    ])
    result = translate_summary(summary, "zh", ["zh-TW", "en"], llm_call=fake)
    assert result["chapters"][0]["title"]["en"] == "Chapter 1 Title"
    assert result["chapters"][0]["body"]["en"] == "Chapter 1 body."
    assert result["overall"]["en"] == "Overall translated."


def test_translate_zh_tw_only_makes_zero_llm_calls():
    """D10：out_langs=["zh-TW"] 時不得呼叫 LLM。"""
    summary = _mk_summary(2)
    fake = FakeLLM([])
    result = translate_summary(summary, "zh", ["zh-TW"], llm_call=fake)
    assert fake.calls == []
    assert "en" not in result["chapters"][0]["title"]
    assert "zh-TW" in result["chapters"][0]["title"]


def test_translate_zh_cn_one_call_per_chapter_plus_overall():
    """每章 + overall 各一次呼叫：N 章 + 1。"""
    summary = _mk_summary(3)
    fake = FakeLLM([
        "Overall CN.",
        _translated_response("T1", "B1"),
        _translated_response("T2", "B2"),
        _translated_response("T3", "B3"),
    ])
    result = translate_summary(summary, "zh", ["zh-TW", "zh-CN"], llm_call=fake)
    assert len(fake.calls) == 3 + 1
    assert result["chapters"][0]["title"]["zh-CN"] == "T1"
    assert result["overall"]["zh-CN"] == "Overall CN."


def test_parse_translation_requires_delimiters():
    with pytest.raises(SummaryError):
        _parse_translation("這是沒有分隔符的純文字")


def test_parse_translation_rejects_empty_title_or_body():
    with pytest.raises(SummaryError):
        _parse_translation("<<<TITLE>>>\n\n<<<BODY>>>\n內容\n<<<END>>>")
    with pytest.raises(SummaryError):
        _parse_translation("<<<TITLE>>>\n標題\n<<<BODY>>>\n\n<<<END>>>")


def test_parse_translation_retries_once_then_raises():
    fake = FakeLLM(["no delimiters here", "still no delimiters"])
    with pytest.raises(SummaryError):
        _translate_one("標題", "內容", "en", "zh", fake)
    assert len(fake.calls) == 2


def test_context_line_pure_translation_when_src_zh():
    prompt = _build_translation_prompt("標題", "內容。", "en", "zh")
    assert "純翻譯" in prompt
    assert "譯自" not in prompt


def test_context_line_names_source_when_src_foreign():
    prompt = _build_translation_prompt("標題", "內容。", "en", "ja")
    assert "譯自" in prompt
    assert "日本語" in prompt


def test_violates_en_check_skipped_for_ja_and_zh_cn():
    """ja 與 zh-CN 不套 CJK 閘門，含大量東亞字元的譯文不應被擋。"""
    summary = _mk_summary(1)
    # 呼叫順序：overall_ja, overall_zh-CN, ch1_ja, ch1_zh-CN
    fake = FakeLLM([
        "全体概要（ja）",              # overall ja
        "全体概要（zh-CN）",           # overall zh-CN
        _translated_response("タイトル", "本文です。"),  # ch1 ja（全 CJK，不套閘門）
        _translated_response("標題", "本文。"),          # ch1 zh-CN
    ])
    result = translate_summary(summary, "zh", ["zh-TW", "ja", "zh-CN"], llm_call=fake)
    assert result["chapters"][0]["title"]["ja"] == "タイトル"
    assert result["overall"]["zh-CN"] == "全体概要（zh-CN）"


def test_violates_en_does_not_flag_korean():
    """第 10 條：純諺文韓文字串經 _violates_en 必須回 False（不含 CJK）。"""
    korean = "안녕하세요. 오늘은 한국어 문법을 배워봅시다. 은/는 과 이/가 의 차이입니다."
    assert summarize_violates_en(korean) is False

def test_translate_raises_when_chapter_missing_zh_tw_source():
    """章節缺 zh-TW 原文時必須拋錯，不可靜默跳過。

    守的突變：`if not title_src or not body_src:` 被改成 `if False:`
    → 本測試必紅（不拋錯、靜默產出缺語言結果）。
    """
    from youtube_summary.translate import translate_summary
    from youtube_summary.errors import SummaryError
    import pytest

    summary = {
        "overall": {"zh-TW": "總結"},
        "chapters": [
            {"title": {}, "body": {"zh-TW": "有 body 沒 title"}},
        ],
    }
    with pytest.raises(SummaryError, match="缺少 zh-TW 原文"):
        translate_summary(summary, "zh", ["en"], lambda p: "<<<TITLE>>>\nA\n<<<BODY>>>\nB\n<<<END>>>")
