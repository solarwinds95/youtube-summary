"""Shared LLM client for the YouTube summary pipeline."""

from __future__ import annotations

import http.client
import ipaddress
import json
import os
import socket
import time
import urllib.request
from urllib.parse import urlparse, urlsplit

from .errors import LLMError


DEFAULT_BASE_URL = "http://192.168.88.3:1234"
DEFAULT_MODEL = "nvidia-nemotron-3.5-super-vl-120b-a12b-mlx"
DEFAULT_MAX_TOKENS = 4000
DEFAULT_TEMPERATURE = 0.3
# 120s：實測單次摘要呼叫 8-11s，但長逐字稿（大章節、大量 token）會明顯更久。
# 原本 60s 在大章節上不夠，曾造成整個 pipeline 失敗。
# 180s：同一模型、相近 prompt 規模下，實測延遲在 10-119s 之間摆动。
# 120s 太貼近延遲分布的尾部，執行中會直接失敗。
# 180s（2026-12-02 起分兩級，見下）
DEFAULT_TIMEOUT = 180
# 章節摘要專用（2026-12-02 使用者指示）：主模型改 Nemotron 3.5 Super VL，
# ctx 1,048,576，實測長章節摘要會卡在 200-360 秒（MEMORY.md 已記載）。
# 也供 chapters.py 的 _default_llm_call 使用：切章的輸入是整份逐字稿，
# 148 分鐘影片約 53,000 tokens，180 秒不夠（2026-12-03 實測）。
# 只有「匯出用的章節摘要」需要這麼長；翻譯、一句話總結都用
# DEFAULT_TIMEOUT——那些輸入短、不會需要 10 分鐘，給 600 只會讓真卡死時
# 多等 7 分鐘才失敗。
_CHAPTER_SUMMARY_TIMEOUT = 600

# 模型端點白名單：只比對 host，不比對 port（使用者裁定，2026-11-30）。
#   127.0.0.1 / ::1 / localhost：本機
#   192.168.88.3：Ultra 128GB（TB4 直連推論機；LM Studio :1234、bge-m3 :8090）
# 其餘一律拒絕，包括整段 RFC1918（10/8、172.16/12、192.168/16）與 127/8 的其他位址。
# 逃生口：環境變數 YT_ALLOWED_LLM_HOSTS（逗號分隔，每項為 host 或 host:port，port 忽略）。
# 由操作者設定；程式碼不得自行讀取 URL 來擴充白名單。
DEFAULT_ALLOWED_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "192.168.88.3"})


def _normalize_host(host: str) -> str:
    """把 host 正規化成可比對的形式。

    IP 字面值經 ipaddress 正規化；IPv4-mapped IPv6（::ffff:a.b.c.d）視為 a.b.c.d，
    不讓另一種寫法繞過白名單。主機名稱轉小寫。
    """
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return host.lower()
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return str(addr)


def _host_of_env_item(item: str) -> str:
    """取出 YT_ALLOWED_LLM_HOSTS 一項的 host：去掉 port 與 IPv6 方括號；格式錯誤回傳空字串。"""
    try:
        ipaddress.ip_address(item)  # 裸 IP（含未加方括號的 IPv6）整段就是 host
        return item
    except ValueError:
        pass
    try:
        return urlsplit("//" + item).hostname or ""
    except ValueError:
        return ""


def _allowed_hosts() -> frozenset[str]:
    """目前生效的 host 白名單：預設四個，加上 YT_ALLOWED_LLM_HOSTS 追加的項目。

    回傳值已正規化（見 _normalize_host）。解析不出 host 的項目略過，
    不會因此放寬任何主機（fail-closed）。
    """
    hosts = {_normalize_host(h) for h in DEFAULT_ALLOWED_HOSTS}
    for item in os.environ.get("YT_ALLOWED_LLM_HOSTS", "").split(","):
        item = item.strip()
        if not item:
            continue
        host = _host_of_env_item(item)
        if host:
            hosts.add(_normalize_host(host))
    return frozenset(hosts)


def assert_local(url: str) -> None:
    """確認 url 的 host 在模型端點白名單內（只檢查 host，不檢查 port）。

    只做字面比對，不做 DNS 解析：主機名稱必須字面符合白名單（例如 localhost），
    所以結果只取決於 URL 與環境變數，不受解析結果影響。白名單見 _allowed_hosts()。
    不在白名單內一律拋 LLMError（含整段 RFC1918、127/8 其他位址與公開位址）。
    """
    parsed = urlparse(url)
    host = parsed.hostname
    if not host:
        raise LLMError(f"不合規：{url} 無法解析主機")
    if _normalize_host(host) not in _allowed_hosts():
        raise LLMError(
            f"不合規：{host} 不在模型端點白名單內"
            "（預設只允許 127.0.0.1、::1、localhost、192.168.88.3；"
            "可用 YT_ALLOWED_LLM_HOSTS 追加）"
        )


def base_url() -> str:
    return os.environ.get("YT_LLM_BASE_URL", DEFAULT_BASE_URL)


def model() -> str:
    return os.environ.get("YT_LLM_MODEL", DEFAULT_MODEL)


def _read_once_with_deadline(resp, timeout: float) -> str:
    """對非 HTTPResponse 的回應物件做一次讀取，但受 deadline 保護。

    為什麼要包 deadline：這些物件（測試替身、自訂包裝）的 read() 可能在
    慢速資料來源上阻塞很久。第二輪盲審抓到第一版直接 bypass 了 deadline
    （實測 deadline 2 秒、5.76 秒才返回）。

    為什麼只讀一次：它們的 read() 不像 HTTPResponse 會回 b""，進分塊迴圈
    會永遠不結束。一次讀完是安全的上界 —— 真正的分塊讀取只發生在
    HTTPResponse 上。

    已知限制（第三輪盲審指出，這裡明文記下）：逾時後 worker thread 仍會
    存活到 read() 返回為止。daemon 執行緒不會阻止程式結束，但若 reader
    永不返回，thread 與它持有的 resp 就會一直存在。production 的 chat()
    走 HTTPResponse 路徑，不受影響；這條路徑只服務測試替身與包裝物件。
    """
    import threading

    body: list[bytes] = []
    errors: list[BaseException] = []

    def _work() -> None:
        try:
            body.append(resp.read() or b"")
        except BaseException as exc:      # noqa: BLE001 - 原樣轉拋
            errors.append(exc)

    t = threading.Thread(target=_work, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise TimeoutError(f"讀取回應超過 {timeout} 秒仍未結束")
    if errors:
        raise errors[0]
    return (body[0] if body else b"").decode("utf-8")


def _read_with_deadline(resp, timeout: float) -> str:
    """讀完整個 HTTP 回應，總時間不超過 timeout 秒。

    為什麼不能只靠 urlopen(timeout=)：
    那個 timeout 作用在「單次 socket 操作」上。若伺服器每隔幾秒吐一個 byte
    （或 TCP 保持連線但不送資料），每次 read() 都在 timeout 內完成，
    整體卻可以無限拖下去。2026-12-04 實測：xSzizG0_LRY 跑了 80 分鐘、
    CPU 0%、連線 ESTABLISHED，模型端 state=loaded 沒在算 ——
    就是這種「連線活著但沒進展」的卡死，timeout 沒觸發。

    這裡改成：每讀一塊就檢查總耗時，超過 deadline 直接放棄。
    socket 的 timeout 仍保留（單次阻塞的上限），兩者是互補的。
    """
    deadline = time.monotonic() + timeout
    chunks: list[bytes] = []

    # 關鍵：一定要用 read1()，不能用 read(n)。
    # read(n) 會「湊滿 n bytes 才返回」，伺服器每 0.3 秒吐 1 byte 時，
    # 湊滿 65536 bytes 需要 5.5 小時 —— deadline 檢查永遠輪不到。
    # read1(n) 是「有多少拿多少」，拿到一點就返回，所以每輪都會回到
    # 迴圈開頭檢查時間。2026-12-04 實測：read(n) 版本 deadline=2 秒
    # 仍阻塞超過 60 秒；read1 版本 2.1 秒正確拋出。
    #
    # 沒有 read1 的回應物件（自訂包裝、罕見的 socket 包裝）退回 read——
    # 但【仍然走同一個 deadline 迴圈】，不是整段繞過。第二輪盲審抓到第一版
    # 用 isinstance 分岔後，非 HTTPResponse 分支完全不受 deadline 管
    # （實測 deadline 2 秒、5.76 秒才返回）。現在兩條路徑共用這個迴圈，
    # 只是每輪呼叫的讀取函式不同。
    #
    # read() 也不吞 TypeError：那代表回應物件壞了，吞掉會回空字串，
    # 上層只會看到「JSON 不合法」，查不到真因。
    # 只有真正的 HTTPResponse 才有可信的 read1。MagicMock 會自動生成任何
    # 屬性（而且都是 callable、永遠回同一段內容），所以不能用 getattr 判斷。
    # 非 HTTPResponse 的回應物件（測試替身、自訂包裝）不進分塊迴圈 ——
    # 它們的 read() 不會回空，迴圈永遠不結束。但仍受 deadline 保護：
    # 包一個一次性的讀取，外面套 deadline 檢查。
    if not isinstance(resp, http.client.HTTPResponse):
        return _read_once_with_deadline(resp, timeout)
    reader = resp.read1

    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(
                f"讀取回應超過 {timeout} 秒仍未結束（已收 "
                f"{sum(len(c) for c in chunks)} bytes）"
            )
        chunk = reader(65536)
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8")


def chat(
    prompt: str,
    *,
    max_tokens=None,
    temperature=None,
    timeout=None,
) -> str:
    """Send a chat completion to the configured local LLM endpoint."""
    url = base_url().rstrip("/") + "/v1/chat/completions"
    assert_local(url)

    payload = {
        "model": model(),
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS,
        "temperature": (
            temperature if temperature is not None else DEFAULT_TEMPERATURE
        ),
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    effective_timeout = timeout if timeout is not None else DEFAULT_TIMEOUT

    # 逾時不重試（2026-12-03 使用者定案：「拿掉：失敗快，接受本地模型偶發
    # 卡頓時會直接失敗」）。原本逾時會再試一次，實際效果是 caller 以為給
    # 600 秒、真實上限變成 1200 秒 —— 讀耗時數字會誤判成「模型很慢」。
    # 連線被拒或 JSON 壞掉本來就不重試（重試一萬次也不會變）。
    data = None
    try:
        with urllib.request.urlopen(req, timeout=effective_timeout) as resp:
            body = _read_with_deadline(resp, effective_timeout)
        try:
            data = json.loads(body)
        except json.JSONDecodeError as exc:
            # 模型回了一堆不是 JSON 的東西。重試也修不好，但不能讓
            # JSONDecodeError 漏到 CLI 層被記成 kind="unknown"。
            raise LLMError(
                f"LLM 回應不是合法 JSON：{body[:120]}"
            ) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise LLMError(
            f"LLM 呼叫逾時（{effective_timeout} 秒）：{exc}"
        ) from exc
    except urllib.error.HTTPError as exc:
        # 伺服器回的 4xx/5xx 不重試：重試只是把同一個錯請求再送一次，
        # 而且第一次的請求可能還在跑（實測 400 就是這樣來的）。
        # body 一定要帶進訊息 —— 少了它，只知道「Bad Request」，
        # 分不出是參數錯、模型不存在、還是 context 超長。
        try:
            detail = exc.read().decode("utf-8", errors="replace")
        except Exception:
            detail = ""
        raise LLMError(
            f"LLM HTTP {exc.code}：{detail.strip()[:300] or exc.reason}"
        ) from exc
    except urllib.error.URLError as exc:
        raise LLMError(f"LLM 連線失敗：{exc.reason}") from exc

    if data is None:
        raise LLMError("LLM 呼叫未取得回應")

    choices = data.get("choices", [])
    if not choices:
        raise LLMError("LLM 回應無 choices 欄位")

    msg = choices[0].get("message", {})
    content = msg.get("content") or ""
    finish_reason = choices[0].get("finish_reason", "unknown")

    if not content.strip():
        raise LLMError(
            f"LLM 回空 content（finish_reason={finish_reason}），檢查 max_tokens"
        )

    return content
