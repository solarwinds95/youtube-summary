"""local_guard: local-only endpoint guard for provider configuration."""

from __future__ import annotations

import os
from urllib.parse import urlparse

__all__ = ["check_local_only", "enforce_local_only"]

# 啟動時合規白名單：只有這幾個 host 才被視為本地端點。
#
# 為什麼 192.168.88.3 在這裡：它是 Thunderbolt 4 直連的推論機
# （Mac Studio Ultra 128GB），提供 LM Studio(:1234) 與 bge-m3 embedding(:8090)。
# 該位址為靜態設定；192.168.88.0/24 這個網段沒有 DHCP、沒有 gateway，
# 只承載 TB4 點對點連線，因此位址不會漂移，也沒有第三方能從該網段冒充它。
# RTT 約 0.5ms，在資料外送（egress）判定上屬於本地端點，不是外部網路。
# 若哪天這個位址或網段用途改變（例如接入路由器、改用 DHCP），
# 這段註解就不成立，必須重新評估白名單。
#
# 不能只靠 loopback 判斷：本機 127.0.0.1 的 1234/8090 是關閉的，
# 真正的推論服務只在 192.168.88.3 上。
# 權限不可變更：改為 frozenset 防止外部模組意外/惡意修改白名單。
ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "192.168.88.3"})

# 輸出目錄白名單：僅允許寫入這些根目錄下的子路徑。
#
# The default is this machine's workspace. A second entry comes from
# $YT_ALLOWED_OUTPUT_DIRS (os.pathsep-separated) so that a different machine --
# a CI runner, another user -- can declare its own root without editing source.
# Widening the built-in tuple to include a home-relative path would silently
# allow writes into any user's home, which is what this guard exists to stop.
_DEFAULT_ALLOWED_OUTPUT_DIRS = ("/Volumes/Mini_4TB/ai_workspace",)
_EXTRA_ALLOWED_OUTPUT_DIRS = tuple(
    p for p in os.environ.get("YT_ALLOWED_OUTPUT_DIRS", "").split(os.pathsep) if p
)
ALLOWED_OUTPUT_DIRS = _DEFAULT_ALLOWED_OUTPUT_DIRS + _EXTRA_ALLOWED_OUTPUT_DIRS

# 二進位執行檔白名單：command 必須等於其中一項絕對路徑（不是目錄前綴）。
# 只有在 provider 無 baseUrl 時檢查；有 baseUrl 則忽略 command 二進位檢查。
ALLOWED_BINARIES = frozenset({
    "/opt/homebrew/bin/yt-dlp",
    "/opt/homebrew/bin/ffmpeg",
    "/opt/homebrew/bin/mlx-whisper-cli",
    "/usr/bin/say",
})

_LOCAL_SCHEMES = ("http", "https")


def _normalize_netloc(netloc: str) -> str:
    """Wrap a bare IPv6 address in brackets before urlparse sees it.

    ``http://::1:8000`` and ``http://[::1]:8000`` must be equivalent.
    IPv4 host:port and plain hostnames pass through unchanged.

    Malformed inputs (e.g. bare ``::``, triple colons) are returned as-is
    so urlparse can handle them without raising.
    """
    if not netloc:
        return netloc
    # If already bracketed or has no colon, pass through
    if netloc.startswith("[") or ":" not in netloc:
        return netloc
    # 超過 3 個冒號 → 可能是含多段壓縮的 IPv6（如 ::ffff:1.2.3.4），
    # 無法可靠判斷哪一段是 port，原樣放行讓 urlparse 自行解析。
    if netloc.count(":") > 3:
        return netloc
    head, _sep, tail = netloc.rpartition(":")
    if tail.isdigit():
        host, port = head, ":" + tail
    else:
        host, port = netloc, ""
    if ":" in host:  # looks like an IPv6 address
        return f"[{host}]{port}"
    return netloc


def _parse_url(url: str):
    parsed = urlparse(str(url))
    normalized = _normalize_netloc(parsed.netloc)
    if normalized != parsed.netloc:
        parsed = parsed._replace(netloc=normalized)
    return parsed


def _endpoint_is_local(url: str) -> bool:
    """Return True only when the URL's host is in ALLOWED_HOSTS."""
    try:
        parsed = _parse_url(str(url))
    except ValueError:
        return False
    if parsed.scheme not in _LOCAL_SCHEMES:
        # Only http/https endpoints are inspected; anything else is not a
        # known local endpoint.
        return False
    hostname = parsed.hostname
    if hostname is None:
        # Fail-safe: cannot determine the host, do not let it pass silently.
        return False
    return hostname.lower() in ALLOWED_HOSTS


def _output_dir_is_allowed(output_dir: str) -> bool:
    """Check if output_dir is in the ALLOWED_OUTPUT_DIRS whitelist.

    Uses os.path.realpath() for normalization and path prefix comparison
    with os.sep boundary to prevent prefix attacks (e.g. /Volumes/Mini_4TB/ai_workspace_evil).
    """
    if not isinstance(output_dir, str):
        return False
    # Normalize the output directory path
    real_output = os.path.realpath(output_dir)
    for allowed in ALLOWED_OUTPUT_DIRS:
        real_allowed = os.path.realpath(allowed)
        # Must be exact match or prefix with path separator boundary
        if real_output == real_allowed:
            return True
        if real_output.startswith(real_allowed + os.sep):
            return True
    return False


def _check_fallbacks(config: dict, violations: list[str]) -> None:
    """檢查 model.level fallbacks 是否為本地端點。

    Config 格式範例:
    {"providers": [...], "model": {"primary": "local", "fallbacks": ["https://api.openai.com/v1"]}}

    fallbacks 會被視為額外的 endpoint，必須通過 _endpoint_is_local 檢查。
    """
    fallbacks = config.get("model", {}).get("fallbacks", [])
    for fb_index, fallback_url in enumerate(fallbacks):
        if not isinstance(fallback_url, str) or not fallback_url:
            violations.append(f"model[{fb_index}] fallback must be a valid URL")
        elif not _endpoint_is_local(fallback_url):
            violations.append(f"non-local fallback endpoint: {fallback_url}")


def check_local_only(config: dict, output_dir: str) -> list[str]:
    """Return violation messages; an empty list means compliant.

    Behaviour:
      * Empty providers list -> [] (compliant). Zero providers contact no
        endpoints. This does not mean the configuration is complete: when there
        are no providers, "which endpoint should be used" is the caller's
        responsibility, not local_guard's.
      * `command` 欄位必須通過二進位白名單檢查（絕對路徑必須等於白名單項目）。
        有 baseUrl 時，command 二進位檢查會被跳過（baseUrl 會被單獨檢查）。
      * 模型級 `fallbacks` 欄位會被檢查作為額外端點：
        - 當 primary 在本地時，fallbacks 必須也為本地端點。
        - fallbacks 列舉於 model.primary 之下，格式為 url 清單。
      * output_dir 必須落在 ALLOWED_OUTPUT_DIRS 白名單內；不要求目錄已存在（呼叫端負責建立）。

    Violation messages format:
      - "providers must be a list"
      - "provider[{index}] must be an object"
      - "provider[{index}] missing baseUrl and no local command"
      - "non-local endpoint: {url}"
      - "output_dir is not a local directory: {path}"
      - "output_dir is not in allowed output dirs: {path}"
    """
    violations: list[str] = []

    if not isinstance(config, dict):
        violations.append("config must be an object")
        return violations

    # Check model-level fallbacks first
    _check_fallbacks(config, violations)

    providers = config.get("providers", [])
    if not isinstance(providers, list):
        violations.append("providers must be a list")
    else:
        for index, provider in enumerate(providers):
            if not isinstance(provider, dict):
                violations.append(f"provider[{index}] must be an object")
                continue
            command = provider.get("command")
            # Resolve command to absolute path for binary whitelist check
            # Per ticket: command.strip() must EQUAL an ALLOWED_BINARIES item.
            # No shutil.which, no PATH parsing, no bare names accepted.
            if isinstance(command, str) and command.strip():
                has_valid_command = command.strip() in ALLOWED_BINARIES
            else:
                has_valid_command = False

            base_url = provider.get("baseUrl")
            if base_url is not None:
                # 有 baseUrl 就一定要检查，不管有沒有 command
                if not isinstance(base_url, str) or not base_url:
                    violations.append(
                        f"provider[{index}] missing baseUrl and no local command"
                    )
                elif not _endpoint_is_local(base_url):
                    violations.append(f"non-local endpoint: {base_url}")
            elif not has_valid_command:
                violations.append(
                    f"provider[{index}] missing baseUrl and no local command"
                )

    if not isinstance(output_dir, str) or not output_dir:
        violations.append(f"output_dir is not a local directory: {output_dir}")
    elif not _output_dir_is_allowed(output_dir):
        violations.append(
            f"output_dir is not in allowed output dirs: {output_dir}"
        )

    return violations


def enforce_local_only(config: dict, output_dir: str) -> None:
    """Raise SystemExit listing every violation when not local-only."""
    violations = check_local_only(config, output_dir)
    if violations:
        lines = ["local-only guard: configuration is not compliant:"]
        lines.extend(f"  - {v}" for v in violations)
        raise SystemExit("\n".join(lines))
