"""Tests for summarize module (ticket 06)."""

import pytest

import json as _json


def _as_json(summary: str) -> str:
    """把純文字摘要包成 summarize_chapter 現在要求的 JSON 契約。"""
    return _json.dumps(
        {"summary": summary},
        ensure_ascii=False,
    )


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
        # 三種呼叫要用三種不同的回覆形狀：
        #   章節摘要 → JSON（summary only）
        #   中翻英   → 純英文文字
        #   一句話總結 → 純中文文字
        if "譯成英文" in prompt or "翻譯" in prompt:
            return self.default_zh
        return _as_json(self.default_zh)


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


# ── zh 污染修復（zh field pollution fix）─────────────────────────

def test_zh_contains_only_chinese_not_english():
    """英文片的 zh 字段只能是中文，不能混入英文。"""
    from youtube_summary.summarize import summarize_chapter

    calls = []
    def fake_llm(prompt):
        calls.append(prompt)
        if len(calls) == 1:
            return _as_json("這是一段中文摘要。")
        return "This is an English summary."

    chapter = {"title": "T", "text": "hello", "start": 0, "end": 1}
    out = summarize_chapter(chapter, "en", fake_llm)

    assert out["zh"] == "這是一段中文摘要。"
    assert "This is" not in out["zh"]
    assert out["zh"].isascii() is False  # 有中文字元
    assert out["en"] == "This is an English summary."


def test_chapter_prompt_does_not_ask_for_english():
    """摘要 prompt 不能再要求模型同時產出英文。"""
    from youtube_summary.summarize import summarize_chapter

    captured = []
    def fake_llm(prompt):
        captured.append(prompt)
        return _as_json("中文摘要") if len(captured) == 1 else "English"

    chapter = {"title": "T", "text": "hi", "start": 0, "end": 1}
    summarize_chapter(chapter, "en", fake_llm)

    first_prompt = captured[0]
    assert "英文摘要" not in first_prompt
    assert "English" not in first_prompt


def test_translation_prompt_contains_only_zh_summary():
    """第二輪 prompt 只能是「中文摘要 + 翻譯指令」，不能帶原文逐字稿。"""
    from youtube_summary.summarize import summarize_chapter

    captured = []
    def fake_llm(prompt):
        captured.append(prompt)
        return _as_json("中文摘要內容") if len(captured) == 1 else "English translation"

    chapter = {"title": "UniqueTitle", "text": "UniqueTranscriptText", "start": 0, "end": 1}
    summarize_chapter(chapter, "en", fake_llm)

    second_prompt = captured[1]
    assert "中文摘要內容" in second_prompt
    assert "UniqueTranscriptText" not in second_prompt
    assert "UniqueTitle" not in second_prompt


def test_chinese_video_skips_translation_call():
    """中文片只呼叫一次 LLM，en 為 None。"""
    from youtube_summary.summarize import summarize_chapter

    calls = []
    def fake_llm(prompt):
        calls.append(prompt)
        return _as_json("中文摘要")

    chapter = {"title": "T", "text": "中文", "start": 0, "end": 1}
    out = summarize_chapter(chapter, "zh-TW", fake_llm)

    assert len(calls) == 1
    assert out["en"] is None
    assert out["zh"] == "中文摘要"


# ── prompt 品質（防申報與防幻覺）──────────────────────────

def test_chapter_prompt_does_not_invite_absence_reporting():
    """prompt 不能讓模型開始申報「沒有數字、沒有專有名詞」。"""
    from youtube_summary.summarize import _build_chapter_prompt

    p = _build_chapter_prompt({"title": "T", "text": "hello"}, "en")
    assert "務必保留" not in p
    assert "不要列出「沒有什麼」" in p


def test_chapter_prompt_mentions_numbers_unconditionally():
    """數字要求改為命令句：逐字稿有的每一個數字都要保留。

    舊版是「若有就照原樣寫進摘要」（條件句），實測模型把它讀成「有就寫、
    沒有就算了」，結果 19 個硬事實只留下 9 個。改成命令句並明列不可改寫、
    不可模糊化。範例數字仍然不能出現在 prompt 裡 —— 模型會把它當成
    「應該要有的項目」而回報缺失。
    """
    from youtube_summary.summarize import _build_chapter_prompt

    p = _build_chapter_prompt({"title": "T", "text": "x"}, "en")
    assert "每一個數字" in p
    assert "不可模糊化" in p
    assert "2020 年" not in p, "範例讓模型把它當檢查項目，應該移除"


def test_translation_prompt_forbids_embellishment():
    """翻譯 prompt 必須明禁添加原文沒有的內容。"""
    from youtube_summary.summarize import _build_translation_prompt

    p = _build_translation_prompt("這段講大象。")
    assert "不得添加原文沒有的內容" in p
    assert "若原文只有一句，譯文也只有一句" in p


def test_translation_prompt_preserves_short_input():
    """短摘要在 prompt 裡原樣傳入（不被稀釋）。"""
    from youtube_summary.summarize import _build_translation_prompt

    zh = "這是一句短摘要。"
    p = _build_translation_prompt(zh)
    assert p.rstrip().endswith(zh)


# ── 輸出衛生：缺席申報與譯註檢測 ───────────────────────────

def test_violates_zh_detects_absence_reporting():
    from youtube_summary.summarize import _violates_zh

    assert _violates_zh("這段講大象，未提及具體年份。")
    assert _violates_zh("內容簡短，沒有提到人名。")
    assert _violates_zh("逐字稿未出現金額。")


def test_violates_zh_allows_normal_summary():
    from youtube_summary.summarize import _violates_zh

    assert not _violates_zh("這支影片在大象展區介紹牠的長鼻子，長度約 19 秒。")
    assert not _violates_zh("講者提到 2020 年有 16000 名員工。")


def test_clean_en_removes_note_block():
    from youtube_summary.summarize import _clean_en

    raw = 'Some animals have long noses.\n\nNote: I translated this carefully.'
    assert _clean_en(raw) == 'Some animals have long noses.'

    raw2 = 'Some animals have long noses.\n\n(Note: kept structure.)'
    assert _clean_en(raw2) == 'Some animals have long noses.'


def test_clean_en_preserves_normal_parentheses():
    from youtube_summary.summarize import _clean_en

    raw = 'The elephant has a long trunk (about 2 meters).'
    assert _clean_en(raw) == raw


def test_violates_en_detects_chinese_text():
    from youtube_summary.summarize import _violates_en

    assert _violates_en("This is 這段混入中文的譯文 in the middle of a sentence, which is wrong.")
    assert not _violates_en("This is a clean English translation of the summary.")


def test_summarize_chapter_retries_on_absence_reporting():
    """第一次回傳申報，重試後給乾淨摘要 —— 應該採用第二次。"""
    from youtube_summary.summarize import summarize_chapter

    responses = [
        _as_json("這段講大象，未提及具體年份。"),
        _as_json("這段講大象在展區前，長度很短。"),
    ]
    calls = []

    def fake_llm(prompt):
        calls.append(prompt)
        return responses[len(calls) - 1]

    out = summarize_chapter({"title": "T", "text": "x", "start": 0, "end": 1}, "zh-TW", fake_llm)
    assert out["zh"] == "這段講大象在展區前，長度很短。"
    assert len(calls) == 2


def test_summarize_chapter_raises_when_retry_also_violates():
    from youtube_summary.summarize import summarize_chapter
    from youtube_summary.errors import SummaryError

    def fake_llm(prompt):
        return _as_json("未提及年份，未出現金額。")

    try:
        summarize_chapter({"title": "T", "text": "x", "start": 0, "end": 1}, "zh-TW", fake_llm)
    except SummaryError as e:
        assert "缺席申報" in str(e)
    else:
        raise AssertionError("expected SummaryError")


def test_summarize_chapter_strips_en_note():
    """英文譯文尾巴的模型自我說明要清掉。"""
    from youtube_summary.summarize import summarize_chapter

    responses = [
        _as_json("這段講長鼻子，很酷。"),
        'Animals have long noses.\n\nNote: I kept it short.',
    ]
    calls = []

    def fake_llm(prompt):
        calls.append(prompt)
        return responses[min(len(calls), 2) - 1]

    out = summarize_chapter({"title": "T", "text": "x", "start": 0, "end": 1}, "en", fake_llm)
    assert out["zh"] == "這段講長鼻子，很酷。"
    assert out["en"] == "Animals have long noses."
    assert "Note" not in out["en"]


# ── 並行度：本地模型不是真並行，預設必須是 1 ──


def test_summarize_all_passes_chapter_timeout(monkeypatch):
    """summarize_all 建的 llm_call 必須帶 600 秒，不是預設 180 秒。

    2026-12-03 修的真 bug：summarize_all 原本只給 max_tokens，於是
    summarize_chapter 內「llm_call is None 才建 600 秒 partial」的分支
    永遠走不到，實際跑的是 180 秒。真實症狀：7 章影片第 4 章就逾時。

    守的突變：把 timeout=_CHAPTER_SUMMARY_TIMEOUT 拿掉 → 這條紅。
    """
    captured = []

    def fake_chat(prompt, *, max_tokens=None, temperature=None, timeout=None):
        captured.append({"timeout": timeout, "prompt_head": prompt[:30]})
        return '{"summary": "章節摘要"}'

    monkeypatch.setattr("youtube_summary.llm.chat", fake_chat)

    from youtube_summary.summarize import _CHAPTER_SUMMARY_TIMEOUT, summarize_all

    chapters = [{"index": 0, "title": "T", "start": 0, "end": 10,
                 "text": "內容", "text_timed": "[00:00:00] 內容", "source": "official"}]
    summarize_all(chapters, {"title": "T"}, "zh-TW")

    # 2026-12-04 使用者裁定 A：章節摘要與整體總結都是 600 秒，只有翻譯是 180。
    # 整體總結的輸入是全部章節摘要的串接（7 章 16,458 字、15 章 35,216 字），
    # 是第二長的 prompt，不能給 180。
    assert len(captured) >= 2, f"應有章節摘要 + 整體總結兩次呼叫，實際 {len(captured)}"
    assert captured[0]["timeout"] == _CHAPTER_SUMMARY_TIMEOUT, (
        f"章節摘要必須用 {_CHAPTER_SUMMARY_TIMEOUT} 秒，實際 {captured[0]['timeout']}"
    )
    assert captured[-1]["timeout"] == _CHAPTER_SUMMARY_TIMEOUT, (
        f"整體總結必須用 {_CHAPTER_SUMMARY_TIMEOUT} 秒，實際 {captured[-1]['timeout']}"
    )


def test_summarize_all_defaults_to_one_worker():
    """max_workers 預設必須是 1（序列）。

    2026-12-03 改回序列（使用者定案方案 A）。先前短暫改成 2，依據是
    4 章小規模的實測（worker=2 快 5-7 秒）。真實影片推翻它：
      7 章、每章 95-162 秒（cTggDQKJlZo）：
        worker=1：7/7 成功，總 1103.7s，單章 50.9-259.9s
        worker=2：891s 逾時失敗
    並行時每個請求都吃同一份 600 秒配額，但分到的算力減半；
    章節一長就撞逾時。序列慢 18 分鐘，但可預測、一定跑得完。

    守的突變：把預設改回 2 → 這條紅。
    """
    import inspect
    from youtube_summary.summarize import summarize_all

    sig = inspect.signature(summarize_all)
    assert sig.parameters["max_workers"].default == 1


def test_summarize_all_serial_makes_one_call_at_a_time():
    """明確傳 max_workers=1 時，不會有兩次 LLM 呼叫同時進行。

    這個測試驗的是「max_workers 參數真的會限制並行數」，不是預設值。
    預設值另外由 test_summarize_all_defaults_to_two_workers 守。
    """
    import threading
    from youtube_summary.summarize import summarize_all

    active = []
    max_concurrent = []
    lock = threading.Lock()

    def fake_llm(prompt):
        with lock:
            active.append(1)
            max_concurrent.append(len(active))
        import time
        time.sleep(0.01)
        with lock:
            active.pop()
        return _as_json("中文摘要內容。")

    chapters = [
        {"title": "A", "text": "a", "start": 0, "end": 1},
        {"title": "B", "text": "b", "start": 1, "end": 2},
        {"title": "C", "text": "c", "start": 2, "end": 3},
    ]
    summarize_all(chapters, {"title": "T"}, "zh-TW", fake_llm, max_workers=1)

    assert max(max_concurrent) == 1, f"偵測到並行：{max_concurrent}"


# ── prompt 標點必須全形 ─────────────────────────────

def test_translation_prompt_uses_fullwidth_periods():
    """翻譯 prompt 的指令句必須用全形句號，半形會被模型誤讀。"""
    from youtube_summary.summarize import _build_translation_prompt

    p = _build_translation_prompt("測試摘要內容")
    assert "背景知識。" in p
    assert "譯文也只有一句。" in p
    assert "不要說明。" in p


def test_translation_prompt_ends_with_zh_summary():
    from youtube_summary.summarize import _build_translation_prompt

    zh = "這是一句摘要。"
    assert _build_translation_prompt(zh).rstrip().endswith(zh)


# ── 譯文是錯誤訊息要攔下來 ─────────────────────────

def test_is_error_like_detects_no_source_text():
    from youtube_summary.summarize import _is_error_like

    assert _is_error_like("No Chinese source text was provided to translate.")
    assert _is_error_like("No Chinese abstract was provided for translation.")
    assert _is_error_like("No source text provided for translation.")
    assert _is_error_like("Nothing to translate here.")
    assert _is_error_like("無法翻譯此內容")


def test_is_error_like_allows_real_translation():
    from youtube_summary.summarize import _is_error_like

    assert not _is_error_like("The speaker is standing in front of an elephant.")
    assert not _is_error_like("This video shows long noses and is quite cool.")


def test_translate_en_retries_on_error_like():
    """第一次回錯誤訊息，第二次回真譯文 —— 要採用第二次。"""
    from youtube_summary.summarize import _translate_en

    responses = [
        "No Chinese source text was provided to translate.",
        "The speaker is standing in front of an elephant.",
    ]
    calls = []

    def fake_llm(prompt):
        calls.append(prompt)
        return responses[len(calls) - 1]

    assert _translate_en("中文摘要", fake_llm) == "The speaker is standing in front of an elephant."
    assert len(calls) == 2


def test_translate_en_raises_when_error_persists():
    import pytest
    from youtube_summary.summarize import _translate_en
    from youtube_summary.errors import SummaryError

    def fake_llm(prompt):
        return "No Chinese source text was provided to translate."

    with pytest.raises(SummaryError, match="錯誤訊息"):
        _translate_en("中文摘要", fake_llm)


# ── 標題不進 prompt，評價句被清掉 ─────────────────

def test_chapter_prompt_omits_title():
    """章節標題不該進 prompt，模型會覆述它。"""
    from youtube_summary.summarize import _build_chapter_prompt

    p = _build_chapter_prompt({"title": "UNIQUE_TITLE_X", "text": "body"}, "en")
    assert "UNIQUE_TITLE_X" not in p
    assert "body" in p


def test_chapter_prompt_says_dont_echo_title():
    from youtube_summary.summarize import _build_chapter_prompt

    p = _build_chapter_prompt({"title": "T", "text": "x"}, "en")
    assert "不要覆述章節標題" in p


def test_strip_meta_tail_removes_overall_tone_sentence():
    from youtube_summary.summarize import _strip_meta_tail

    text = "這段講長鼻子很酷。整體語氣輕鬆。"
    assert _strip_meta_tail(text) == "這段講長鼻子很酷。"


def test_strip_meta_tail_removes_main_intro_sentence():
    from youtube_summary.summarize import _strip_meta_tail

    text = "這段講大象。主要是在介紹長鼻子這個特徵。"
    assert _strip_meta_tail(text) == "這段講大象。"


def test_strip_meta_tail_preserves_lowercase_zhengti_inside_sentence():
    """「整體」出現在句中就不該被刪。"""
    from youtube_summary.summarize import _strip_meta_tail

    text = "整篇文章的語氣先嚴肅後輕鬆。這段講了兩個重點。"
    assert "整篇文章" in _strip_meta_tail(text)


def test_summarize_chapter_omits_title_echo():
    """實測模型行為：回傳含標題覆述與評價句的文字，應該被清掉。"""
    from youtube_summary.summarize import summarize_chapter

    def fake_llm(prompt):
        return _as_json("這段話表示內容已結束。章節標題為「End」。整體語氣平靜。")

    out = summarize_chapter({"title": "End", "text": "x", "start": 0, "end": 1}, "zh-TW", fake_llm)
    assert "章節標題為" not in out["zh"]
    assert "整體語氣" not in out["zh"]



def test_translation_uses_short_timeout(monkeypatch):
    """翻譯用 180 秒，不是章節摘要的 600 秒。

    2026-12-04 使用者定案：「只有章節摘要用 600 秒，其他不用」。
    翻譯的輸入是剛產出的中文摘要（約 1,000-2,300 字），比原逐字稿短，
    給 600 秒只會在真卡死時多等 7 分鐘。

    守的突變：把 summarize_all 傳給 summarize_chapter 的 short_call 改回 long_call
    → 這條紅。
    """
    captured = []

    def fake_chat(prompt, *, max_tokens=None, temperature=None, timeout=None):
        captured.append(timeout)
        if "譯成英文" in prompt or "English" in prompt[:200]:
            return "English translation only."
        if "各章節摘要" in prompt:
            return "整體總結。"
        return '{"summary": "這是中文摘要內容"}'

    monkeypatch.setattr("youtube_summary.llm.chat", fake_chat)

    from youtube_summary.summarize import _CHAPTER_SUMMARY_TIMEOUT, summarize_all

    ch = {"index": 0, "title": "T", "start": 0, "end": 10,
          "text": "Inhalt", "text_timed": "[00:00:00] Inhalt", "source": "official"}
    summarize_all([dict(ch)], {"title": "T"}, "de")

    assert len(captured) == 3, f"應為摘要/翻譯/總結三次，實際 {len(captured)}"
    assert captured[0] == _CHAPTER_SUMMARY_TIMEOUT, "章節摘要應 600 秒"
    assert captured[1] == 180, f"翻譯應 180 秒，實際 {captured[1]}"
    assert captured[2] == _CHAPTER_SUMMARY_TIMEOUT, (
        f"整體總結應 600 秒，實際 {captured[2]}"
    )
