"""Tests for the shared LLM client (src/youtube_summary/llm.py)."""

from unittest.mock import patch, MagicMock

import pytest

import json

from youtube_summary.llm import (
    assert_local,
    base_url,
    model,
    chat,
    LLMError,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
)


# ── assert_local: 合規通過 ──────────────────────────────────────────

def test_assert_local_loopback_ip():
    assert_local("http://127.0.0.1:1234/v1/chat/completions")


def test_assert_local_private_ip():
    assert_local("http://192.168.88.3:1234/v1/chat/completions")


def test_assert_local_ipv6_loopback():
    assert_local("http://[::1]:1234/v1/chat/completions")

# ── assert_local: IPv4-mapped IPv6 (::ffff:) ───────────────────────

def test_assert_local_ipv4_mapped_loopback():
    assert_local("http://[::ffff:127.0.0.1]:1234/v1/chat/completions")


def test_assert_local_ipv4_mapped_private():
    assert_local("http://[::ffff:192.168.1.5]:1234/v1/chat/completions")


def test_assert_local_ipv4_mapped_public_rejected():
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://[::ffff:8.8.8.8]:1234/v1/chat/completions")


def test_assert_local_ipv4_mapped_public2_rejected():
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://[::ffff:172.32.0.1]:1234/v1/chat/completions")


def test_assert_local_other_private_subnet():
    assert_local("http://192.168.1.50:1234/v1/chat/completions")


def test_assert_local_hostname_resolves_local(monkeypatch):
    """localhost 解析到 127.0.0.1，應通過。"""
    assert_local("http://localhost:8080/v1/chat/completions")


# ── assert_local: 不合規應拋 LLMError ───────────────────────────────

def test_assert_local_public_ip_rejected():
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://8.8.8.8/v1/chat/completions")


def test_assert_local_public_domain_rejected(monkeypatch):
    """api.openai.com 解析到公共 IP，應拋 LLMError。"""

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host == "api.openai.com":
            # 回傳一個公共 IPv4 (sockaddr: (ip, port))
            return [
                (2, 1, 6, "", ("20.37.135.49", 443)),
            ]
        raise OSError(f"unknown host {host}")

    monkeypatch.setattr("socket.getaddrinfo", fake_getaddrinfo)
    with pytest.raises(LLMError, match="不合規"):
        assert_local("https://api.openai.com/v1/chat/completions")


# ── base_url / model ────────────────────────────────────────────────

def test_base_url_default(monkeypatch):
    monkeypatch.delenv("YT_LLM_BASE_URL", raising=False)
    assert base_url() == DEFAULT_BASE_URL


def test_base_url_env(monkeypatch):
    monkeypatch.setenv("YT_LLM_BASE_URL", "http://10.0.0.5:9999")
    assert base_url() == "http://10.0.0.5:9999"


def test_model_default(monkeypatch):
    monkeypatch.delenv("YT_LLM_MODEL", raising=False)
    assert model() == DEFAULT_MODEL


def test_model_env(monkeypatch):
    monkeypatch.setenv("YT_LLM_MODEL", "custom-model")
    assert model() == "custom-model"


# ── chat: mock urlopen ────────────────────────────────────────────

def _make_mock_response(content, finish_reason="stop"):
    """Build a mock urlopen context manager returning a JSON body."""
    body = {
        "choices": [
            {"message": {"role": "assistant", "content": content},
             "finish_reason": finish_reason}
        ]
    }
    mock_resp = MagicMock()
    mock_resp.read.return_value = (
        json.dumps(body).encode("utf-8")
    )
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False
    return mock_resp


def test_chat_normal_returns_content(monkeypatch):
    """正常回應：回傳 content 字串，不含 reasoning_content。"""

    mock_resp = _make_mock_response("這是章節標題")

    with patch("urllib.request.urlopen", return_value=mock_resp) as m:
        result = chat("切分這段逐字稿")
        assert result == "這是章節標題"
        # 確認請求已發出
        assert m.called


def test_chat_empty_content_raises(monkeypatch):
    """content 空白 → LLMError，訊息含 finish_reason。"""

    mock_resp = _make_mock_response("", finish_reason="length")

    with patch("urllib.request.urlopen", return_value=mock_resp):
        with pytest.raises(LLMError, match="finish_reason"):
            chat("prompt")


def test_chat_whitespace_content_raises(monkeypatch):
    """content 只有空白 → LLMError。"""

    mock_resp = _make_mock_response("   \n\t ", finish_reason="stop")

    with patch("urllib.request.urlopen", return_value=mock_resp):
        with pytest.raises(LLMError, match="finish_reason"):
            chat("prompt")


def test_chat_rejects_non_local_url(monkeypatch):
    """base_url 指向公共 IP → chat 應在發請求前拋 LLMError。"""
    monkeypatch.setenv("YT_LLM_BASE_URL", "http://8.8.8.8:1234")
    with pytest.raises(LLMError, match="不合規"):
        chat("prompt")


def test_default_timeout_is_120_seconds():
    """本地大模型單次呼叫可能超過 60s，預設值必須留裕度。"""
    from youtube_summary.llm import DEFAULT_TIMEOUT

    assert DEFAULT_TIMEOUT >= 120


# ── 逾時重試 ────────────────────────────────────

def test_default_timeout_is_at_least_180():
    from youtube_summary.llm import DEFAULT_TIMEOUT

    assert DEFAULT_TIMEOUT >= 180


def test_chat_retries_once_on_timeout(monkeypatch):
    """第一次逾時，第二次成功——應該採用第二次。"""
    import json as _json
    import urllib.request

    from youtube_summary import llm

    calls = []

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return _json.dumps({
                "choices": [{"message": {"content": "重試後的回答"}, "finish_reason": "stop"}]
            }).encode()

    def fake_urlopen(req, timeout=None):
        calls.append(timeout)
        if len(calls) == 1:
            raise TimeoutError("timed out")
        return FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    out = llm.chat("測試")
    assert out == "重試後的回答"
    assert len(calls) == 2, f"應該呼叫兩次，實際 {len(calls)}"


def test_chat_raises_after_retries_exhausted(monkeypatch):
    import urllib.request

    import pytest

    from youtube_summary import llm
    from youtube_summary.errors import LLMError

    def fake_urlopen(req, timeout=None):
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(LLMError, match="逾時"):
        llm.chat("測試")


# ── 非 JSON 回應要包成 LLMError ─────────────────

def test_chat_wraps_json_decode_error(monkeypatch):
    """模型回非 JSON 時，必須是 LLMError，不能是 JSONDecodeError。"""
    import urllib.request

    from youtube_summary.llm import chat, LLMError
    from youtube_summary.errors import LLMError as _  # noqa: F401

    class BadResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"this is not json at all"

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: BadResp())

    with pytest.raises(LLMError, match="不是合法 JSON"):
        chat("測試")


def test_chat_json_error_does_not_retry(monkeypatch):
    """非 JSON 不該重試（重試也還是非 JSON）。"""
    import urllib.request

    from youtube_summary.llm import chat, LLMError
    from youtube_summary.errors import LLMError as _  # noqa: F401

    calls = []

    class BadResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"nope"

    def fake(req, timeout=None):
        calls.append(1)
        return BadResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake)

    with pytest.raises(LLMError):
        chat("測試")

    assert len(calls) == 1, f"非 JSON 不該重試，但呼叫了 {len(calls)} 次"
