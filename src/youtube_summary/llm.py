"""Shared LLM client for the YouTube summary pipeline."""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import urllib.request
from urllib.parse import urlparse


DEFAULT_BASE_URL = "http://192.168.88.3:1234"
DEFAULT_MODEL = "nvidia-nemotron-3.5-super-vl-120b-a12b-mlx"
DEFAULT_MAX_TOKENS = 4000
DEFAULT_TEMPERATURE = 0.3
# 120s：實測單次摘要呼叫 8-11s，但長逐字稿（大章節、大量 token）會明顯更久。
# 原本 60s 在大章節上不夠，曾造成整個 pipeline 失敗。
# 180s：同一模型、相近 prompt 規模下，實測延遲在 10-119s 之間摆动。
# 120s 太貼近延遲分布的尾部，執行中會直接失敗。
DEFAULT_TIMEOUT = 180

# Nemotron is a reasoning model: it emits a reasoning_content stream before
# the visible answer, and those tokens count against max_tokens. At the
# OpenAI-compatible layer this is exposed as `par` — parallel reasoning
# streams. Three streams is the measured sweet spot for this host: one
# stream takes 28s per chapter, which at 40 chapters dominates the run.
DEFAULT_PAR = 3

_PRIVATE_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
)


from .errors import LLMError
def assert_local(url: str) -> None:
    """Validate that url resolves only to local/private network addresses.

    Raises LLMError if any resolved host is outside loopback/RFC1918 ranges.
    """
    parsed = urlparse(url)
    host = parsed.hostname
    if host is None:
        raise LLMError(f"不合規：{url} 無法解析主機")

    # Try IP literal first
    try:
        addr = ipaddress.ip_address(host)
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        if not any(addr in net for net in _PRIVATE_NETWORKS):
            raise LLMError(
                f"不合規：{host} 不是本地端點（只允許 loopback 與 RFC1918 私有網段）"
            )
        return
    except ValueError:
        pass

    # Hostname -> resolve via getaddrinfo
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as exc:
        raise LLMError(
            f"不合規：{host} 無法解析（{exc}）"
        ) from exc

    for family, _, _, _, sockaddr in infos:
        ip = str(sockaddr[0])
        # Handle IPv4-mapped IPv6: ::ffff:192.168.x.x
        if ip.startswith("::ffff:"):
            ip = ip.split(":")[-1]
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if not any(addr in net for net in _PRIVATE_NETWORKS):
            raise LLMError(
                f"不合規：{host} 不是本地端點（只允許 loopback 與 RFC1918 私有網段）"
            )


def base_url() -> str:
    return os.environ.get("YT_LLM_BASE_URL", DEFAULT_BASE_URL)


def model() -> str:
    return os.environ.get("YT_LLM_MODEL", DEFAULT_MODEL)


def chat(
    prompt: str,
    *,
    max_tokens=None,
    temperature=None,
    timeout=None,
    par=None,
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
        "par": par if par is not None else DEFAULT_PAR,
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    effective_timeout = timeout if timeout is not None else DEFAULT_TIMEOUT

    # 本地模型的延遲分布很寬（實測同一 prompt 從 10s 到 119s），單次逾時
    # 不代表模型坏了，再試一次通常就快得多。其他錯誤不重試：連線被拒
    # 或 JSON 壞掉重試一萬次也不會變。
    data = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=effective_timeout) as resp:
                body = resp.read().decode("utf-8")
            try:
                data = json.loads(body)
            except json.JSONDecodeError as exc:
                # 模型回了一堆不是 JSON 的東西。重試也修不好，但不能讓
                # JSONDecodeError 漏到 CLI 層被記成 kind="unknown"。
                raise LLMError(
                    f"LLM 回應不是合法 JSON：{body[:120]}"
                ) from exc
            break
        except (TimeoutError, socket.timeout) as exc:
            if attempt == 1:
                raise LLMError(f"LLM 呼叫逾時（已重試 1 次）：{exc}") from exc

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
