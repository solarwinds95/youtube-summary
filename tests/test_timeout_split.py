"""時間預算分級：只有章節摘要給 600 秒，其餘用 180 秒。

2026-12-02 使用者指示：「只要在匯出做的章節摘要用 600秒，其他不用啊」

守的突變：
  M1  DEFAULT_TIMEOUT 改回 600（全部一起放寬）→ test_default_is_180 紅
  M2  summarize_chapter 不傳 timeout → test_chapter_summary_uses_600 紅
  M3  summarize_overall 也傳 600 → test_others_use_default 紅
"""

import inspect

import pytest

from youtube_summary import llm, summarize


def test_default_is_180():
    """全域預設必須是 180，不是 600。守 M1：全部放寬會讓真卡死時多等 7 分鐘。"""
    assert llm.DEFAULT_TIMEOUT == 180


def test_chapter_summary_timeout_is_600():
    """章節摘要的專用常數是 600。沒有它，長章節（200-360 秒）必定超時。"""
    assert llm._CHAPTER_SUMMARY_TIMEOUT == 600


def test_chapter_summary_uses_600():
    """summarize_chapter 必須顯式傳 timeout=600。守 M2。"""
    src = inspect.getsource(summarize.summarize_chapter)
    assert "timeout=_CHAPTER_SUMMARY_TIMEOUT" in src, (
        "summarize_chapter 沒傳 timeout，會退回 DEFAULT_TIMEOUT=180，"
        "長章節摘要會超時"
    )


@pytest.mark.parametrize("fn_name", ["summarize_overall", "add_english"])
def test_others_use_default(fn_name):
    """這兩個函式本身不傳 timeout，沿用呼叫端建的 partial。

    守 M3：函式內部自己寫死 600 會蓋掉呼叫端的選擇。

    實際值視呼叫路徑（2026-12-04 使用者裁定 A）：
      summarize_overall → CLI 走 summarize_all，拿到 600 秒（輸入是全部
        章節摘要的串接，15 章已達 35,216 字）
      add_english → 目前 production 無呼叫者；單獨呼叫時落到 DEFAULT_TIMEOUT=180
    """
    src = inspect.getsource(getattr(summarize, fn_name))
    assert "timeout=" not in src, (
        f"{fn_name} 不該自己傳 timeout，應沿用 DEFAULT_TIMEOUT"
    )


def test_chapter_split_uses_long_timeout():
    """章節切分（chapters.py）也傳 timeout=_CHAPTER_SUMMARY_TIMEOUT=600。"""
    from youtube_summary import chapters
    src = inspect.getsource(chapters._default_llm_call)
    assert "timeout=_CHAPTER_SUMMARY_TIMEOUT" in src, (
        "_default_llm_call 應傳 timeout=_CHAPTER_SUMMARY_TIMEOUT，"
        "否則長逐字稿切章會超過 180 秒逾時"
    )
