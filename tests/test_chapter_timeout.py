"""切章要用長 timeout，不能吃全域 180 秒。

守的突變：
  M1 移除 timeout=_CHAPTER_SUMMARY_TIMEOUT → test_chapter_uses_long_timeout 紅
  M2 timeout 改成 DEFAULT_TIMEOUT        → test_chapter_uses_long_timeout 紅
"""

from __future__ import annotations


def test_chapter_uses_long_timeout(monkeypatch):
    """切章呼叫 LLM 時必須傳 600 秒 timeout。"""
    from youtube_summary import chapters, llm

    captured = {}

    def fake_chat(prompt, **kwargs):
        captured.update(kwargs)
        return '{"chapters": []}'

    monkeypatch.setattr(llm, "chat", fake_chat)
    chapters._default_llm_call("test prompt")
    assert captured.get("timeout") == llm._CHAPTER_SUMMARY_TIMEOUT
