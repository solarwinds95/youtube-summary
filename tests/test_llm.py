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


def test_assert_local_ipv4_mapped_private_rejected():
    """[::ffff:192.168.1.5] 不在白名單（只有 192.168.88.3）→ 拒絕。
    規格過期反轉（2026-11-30 裁定）：舊測試要求整段 RFC1918 通過。"""
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://[::ffff:192.168.1.5]:1234/v1/chat/completions")


def test_assert_local_ipv4_mapped_public_rejected():
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://[::ffff:8.8.8.8]:1234/v1/chat/completions")


def test_assert_local_ipv4_mapped_public2_rejected():
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://[::ffff:172.32.0.1]:1234/v1/chat/completions")


def test_assert_local_other_private_subnet_rejected():
    """同網段的 192.168.1.50 → 拒絕：白名單是主機，不是網段。
    規格過期反轉（2026-11-30 裁定）。"""
    with pytest.raises(LLMError, match="不合規"):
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


# ── 模型端點白名單（host 層級，不檢查 port；2026-11-30 使用者裁定）────

@pytest.fixture(autouse=True)
def _no_extra_llm_hosts_from_shell(monkeypatch):
    """白名單測試必須與外層 shell 的 YT_ALLOWED_LLM_HOSTS 無關。"""
    monkeypatch.delenv("YT_ALLOWED_LLM_HOSTS", raising=False)


def test_B1_ultra_host_allowed():
    """B1 192.168.88.3 → 通過。守：白名單漏放模型主機會讓正常連線斷掉。"""
    assert_local("http://192.168.88.3:1234/v1/chat/completions")


def test_B2_loopback_ipv4_allowed():
    """B2 127.0.0.1 → 通過。"""
    assert_local("http://127.0.0.1:1234/v1/chat/completions")


def test_B3_localhost_allowed():
    """B3 localhost → 通過（字面比對，不做 DNS）。"""
    assert_local("http://localhost:1234/v1/chat/completions")


def test_B4_10_9_9_9_rejected():
    """B4 10.9.9.9 → 拒絕。守：拿掉白名單檢查，或改回 _PRIVATE_NETWORKS。"""
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://10.9.9.9:1234/v1/chat/completions")


def test_B5_192_168_1_1_rejected():
    """B5 192.168.1.1 → 拒絕。守：拿掉白名單檢查，或改回 _PRIVATE_NETWORKS。"""
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://192.168.1.1:1234/v1/chat/completions")


def test_B6_public_ip_rejected():
    """B6 8.8.8.8 → 拒絕。"""
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://8.8.8.8/v1/chat/completions")


def test_B7_172_16_0_1_rejected():
    """B7 172.16.0.1 → 拒絕。守：拿掉白名單檢查，或改回 _PRIVATE_NETWORKS。"""
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://172.16.0.1:1234/v1/chat/completions")


def test_B8_ipv6_loopback_allowed():
    """B8 ::1 → 通過。"""
    assert_local("http://[::1]:1234/v1/chat/completions")


def test_B9_env_extra_host_allowed(monkeypatch):
    """B9 設 YT_ALLOWED_LLM_HOSTS=10.0.0.5 後，10.0.0.5 → 通過。守：逃生口沒有接上。"""
    monkeypatch.setenv("YT_ALLOWED_LLM_HOSTS", "10.0.0.5")
    assert_local("http://10.0.0.5:1234/v1/chat/completions")


def test_B10_env_unset_extra_host_rejected():
    """B10 未設環境變數時，10.0.0.5 → 拒絕。守：預設白名單被加寬。"""
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://10.0.0.5:1234/v1/chat/completions")


def test_X1_only_127_0_0_1_not_whole_loopback_block():
    """127.0.0.2 → 拒絕：白名單是 127.0.0.1 這一台，不是整段 127/8。守：改回 ip.is_loopback。"""
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://127.0.0.2:1234/v1/chat/completions")


def test_X2_unspecified_address_rejected():
    """0.0.0.0 → 拒絕。"""
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://0.0.0.0:1234/v1/chat/completions")


def test_X3_port_not_checked_for_allowed_host():
    """192.168.88.3:8090（bge-m3 埠）→ 通過：只檢查 host。守：有人加上 port 檢查。"""
    assert_local("http://192.168.88.3:8090/v1/embeddings")


def test_X4_ipv4_mapped_form_of_allowed_host_allowed():
    """[::ffff:192.168.88.3] 與 192.168.88.3 是同一台 → 通過。"""
    assert_local("http://[::ffff:192.168.88.3]:1234/v1/chat/completions")


def test_X5_env_entry_with_port_is_host_only(monkeypatch):
    """YT_ALLOWED_LLM_HOSTS=10.0.0.5:1234 → 10.0.0.5 任何 port 都通過（環境變數中的 port 被忽略）。"""
    monkeypatch.setenv("YT_ALLOWED_LLM_HOSTS", "10.0.0.5:1234")
    assert_local("http://10.0.0.5:9999/v1/chat/completions")


def test_X6_env_extension_does_not_open_neighbours(monkeypatch):
    """追加 10.0.0.5 不會連帶放行 10.0.0.6。守：白名單被改成網段比對。"""
    monkeypatch.setenv("YT_ALLOWED_LLM_HOSTS", "10.0.0.5")
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://10.0.0.6:1234/v1/chat/completions")


def test_X7_public_name_rejected_without_dns_lookup(monkeypatch):
    """公開網域以字面拒絕，且不呼叫 getaddrinfo。守：改回先 DNS 解析再判 IP（結果會受解析影響）。"""
    import socket

    def no_dns(*args, **kwargs):
        raise AssertionError("不該做 DNS 解析")

    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    with pytest.raises(LLMError, match="不合規"):
        assert_local("https://api.openai.com/v1/chat/completions")


def test_X8_malformed_env_entry_is_skipped_fail_closed(monkeypatch):
    """格式錯誤的環境變數項目略過：不拋 ValueError，也不放寬白名單。"""
    monkeypatch.setenv("YT_ALLOWED_LLM_HOSTS", "[fd00::5, :1234")
    with pytest.raises(LLMError, match="不合規"):
        assert_local("http://[fd00::5]:1234/v1/chat/completions")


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


def test_chat_does_not_retry_on_timeout(monkeypatch):
    """逾時只送一次就拋。守的突變：把 timeout 重試加回去。

    2026-12-03 使用者定案拿掉重試：「失敗快，接受本地模型偶發卡頓時會直接
    失敗」。重試的真實效果是 caller 以為給 600 秒、上限卻變成 1200 秒，
    讀耗時數字會誤判。舊測試叫 test_chat_retries_once_on_timeout，斷言
    呼叫兩次——那正是被移除的行為。
    """
    import json as _json
    import urllib.request

    import pytest

    from youtube_summary import llm
    from youtube_summary.errors import LLMError

    calls = []

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return _json.dumps({
                "choices": [{"message": {"content": "第二次的回答"}, "finish_reason": "stop"}]
            }).encode()

    def fake_urlopen(req, timeout=None):
        calls.append(timeout)
        if len(calls) == 1:
            raise TimeoutError("timed out")
        return FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(LLMError, match="逾時"):
        llm.chat("測試")
    assert len(calls) == 1, f"逾時後不該重試，實際呼叫 {len(calls)} 次"


def test_chat_raises_on_timeout(monkeypatch):
    """逾時直接拋 LLMError。守的突變：把 exc 吞掉回傳空字串。"""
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


# ── 硬性讀取逾時（2026-12-04）────────────────────────────────


def test_read_with_deadline_bounds_a_slow_trickling_server():
    """慢速吐位元組的伺服器要能被 deadline 擋下。

    這是 2026-12-04 的實際事故：xSzizG0_LRY 跑 80 分鐘、CPU 0%、
    連線 ESTABLISHED、模型 state=loaded 沒在算。urlopen(timeout=) 沒觸發，
    因為每次 socket 操作都在 timeout 內完成。

    關鍵：必須用真正的 HTTPResponse（有 read1），因為 read(n) 會「湊滿
    n bytes 才返回」—— deadline 檢查永遠輪不到。用假的 read() 測，
    永遠測不出這個 bug（我第一版就是這樣自欺）。

    守的突變：把 read1 改回 read(n) → 這個測試會卡到外部 timeout。
    """
    import http.client
    import socket
    import threading
    import time

    from youtube_summary import llm

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        try:
            conn, _ = srv.accept()
            conn.recv(65536)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n")
            for _ in range(2000):
                try:
                    conn.sendall(b"x")
                except OSError:
                    break
                time.sleep(0.3)
            conn.close()
        except OSError:
            pass

    threading.Thread(target=serve, daemon=True).start()

    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=600)
        conn.request("GET", "/")
        resp = conn.getresponse()

        t0 = time.time()
        with pytest.raises(TimeoutError, match="讀取回應超過"):
            llm._read_with_deadline(resp, timeout=2.0)
        elapsed = time.time() - t0
        assert elapsed < 10, f"deadline 2 秒卻花了 {elapsed:.1f} 秒才拋"
    finally:
        srv.close()


def test_read_with_deadline_normal_body(monkeypatch):
    """正常 body 一次讀完就停，不誤觸逾時。"""
    from youtube_summary import llm

    class OnceResp:
        def __init__(self):
            self.done = False

        def read(self, size=-1):
            if self.done:
                return b""
            self.done = True
            return b'{"ok": true}'

    assert llm._read_with_deadline(OnceResp(), timeout=5) == '{"ok": true}'


def test_read_with_deadline_normal_body_complete():
    """正常 HTTPResponse 的 body 要完整讀回（read1 不該漏尾巴）。"""
    import http.client
    import socket
    import threading

    from youtube_summary import llm

    payload = b'{"ok": true, "data": "' + b"x" * 5000 + b'"}'

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        try:
            conn, _ = srv.accept()
            conn.recv(65536)
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Length: "
                + str(len(payload)).encode() + b"\r\n\r\n" + payload
            )
            conn.close()
        except OSError:
            pass

    threading.Thread(target=serve, daemon=True).start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/")
        resp = conn.getresponse()
        body = llm._read_with_deadline(resp, timeout=5.0)
        assert body.encode() == payload, f"body 不完整（{len(body)} vs {len(payload)}）"
    finally:
        srv.close()


def test_read_with_deadline_bounds_a_fake_endless_reader():
    """非 HTTPResponse 的 endless reader 也要受 deadline 管。

    第二輪盲審抓到：第一版用 isinstance 分岔後，非 HTTPResponse 分支整段
    繞過 deadline（實測 deadline 2 秒、5.76 秒才返回）。現在兩條路徑共用
    同一個 deadline 迴圈。

    守的突變：把非 HTTPResponse 改回「一次 read() 就 return」→ 這條紅。
    """
    import time

    from youtube_summary import llm

    class EndlessResp:
        def __init__(self):
            self.n = 0

        def read(self, size=-1):
            # 真的永不返回（模擬阻塞的 reader）。用 sleep 而非迴圈吐資料，
            # 才能測到「thread join 逾時」這條路徑。
            time.sleep(10)
            return b"x"

    t0 = time.time()
    with pytest.raises(TimeoutError, match="讀取回應超過"):
        llm._read_with_deadline(EndlessResp(), timeout=0.3)
    assert time.time() - t0 < 3, "應在 deadline 附近就拋，不能拖"


def test_read_with_deadline_does_not_swallow_reader_errors():
    """reader 拋的 TypeError 不能被吞成空字串。

    第二輪盲審抓到：舊版 except TypeError 會把回應物件的內部錯誤吞掉，
    上層只看到「JSON 不合法」，查不到真因。

    守的突變：加回 except TypeError: return "" → 這條紅。
    """
    from youtube_summary import llm

    class BrokenResp:
        def read(self, size=-1):
            raise TypeError("response object is broken")

    with pytest.raises(TypeError, match="broken"):
        llm._read_with_deadline(BrokenResp(), timeout=5.0)
