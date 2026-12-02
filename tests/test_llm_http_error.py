"""`llm.chat` 必須處理 HTTPError，並把伺服器回的 body 帶進錯誤訊息。

實測：ctx 降到 262144 後，直接呼叫 LMS 14 秒完成，但經過 `llm.chat`
卻在 180 秒後拋 `HTTPError: 400 Bad Request` —— body 完全看不到，
無法判斷是請求格式錯、逾時重試撞車，還是伺服器忙碌。

守的突變：
  - 拿掉 HTTPError 分支 → test_http_400_raises_llmerror_with_body 紅
  - 錯誤訊息不含 body → test_body_is_included 紅
"""
import io
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from youtube_summary import llm  # noqa: E402
from youtube_summary.errors import LLMError  # noqa: E402


def _http_error(code: int, body: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "http://x/v1/chat/completions", code, "Bad Request",
        {},
        io.BytesIO(body.encode("utf-8")),
    )


def test_http_400_raises_llmerror_with_body(monkeypatch):
    """HTTP 400 要轉成 LLMError，不能讓 HTTPError 漏出去。"""
    def fake(_, timeout=None):
        raise _http_error(400, '{"error":"model_not_found"}')

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake)
    with pytest.raises(LLMError):
        llm.chat("hi")


def test_body_is_included(monkeypatch):
    """錯誤訊息要含伺服器回的 body —— 沒有它無法診斷。"""
    marker = "context length exceeded"

    def fake(_, timeout=None):
        raise _http_error(400, f'{{"error":"{marker}"}}')

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake)
    with pytest.raises(LLMError) as exc:
        llm.chat("hi")
    assert marker in str(exc.value), f"body 沒出現在錯誤訊息：{exc.value}"


def test_http_500_also_wrapped(monkeypatch):
    """非 400 的 HTTP 錯誤一樣要包成 LLMError。"""
    def fake(_, timeout=None):
        raise _http_error(500, "internal error")

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake)
    with pytest.raises(LLMError):
        llm.chat("hi")


def test_http_error_not_retried(monkeypatch):
    """HTTP 4xx/5xx 不重試 —— 重試只會多打一次同樣的錯請求。"""
    calls = []

    def fake(_, timeout=None):
        calls.append(1)
        raise _http_error(400, "bad")

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake)
    with pytest.raises(LLMError):
        llm.chat("hi")
    assert len(calls) == 1, f"重試了 {len(calls)} 次"
