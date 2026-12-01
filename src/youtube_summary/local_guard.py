"""local_guard: local-only endpoint guard for provider configuration."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from urllib.parse import urlparse

from . import llm as _llm  # 單一白名單來源：見 llm._allowed_hosts()
from .errors import FetchError

__all__ = ["check_local_only", "enforce_local_only"]

# 啟動時合規白名單：只有這幾個 host 才被視為本地端點。
# 預設值的單一來源是 llm.DEFAULT_ALLOWED_HOSTS；判斷時用 llm._allowed_hosts()，
# 因此 YT_ALLOWED_LLM_HOSTS 追加的主機在這裡同樣生效。兩份清單會分岔，所以只留一份。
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
ALLOWED_HOSTS = _llm.DEFAULT_ALLOWED_HOSTS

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


def _normalize_host_for_allowlist(hostname: str) -> str:
    """把 host 正規化成白名單裡的形式。

    IPv4-mapped IPv6（``::ffff:192.168.88.3``）代表同一個位址，
    但字面值不同。llm.assert_local 已經做過這個正規化
    （llm.py:51-52），local_guard 原本沒有，所以同一個端點
    在兩邊得到相反結果：``[::ffff:192.168.88.3]`` 被 llm 放行、
    被這裡拒絕。同一個位址不該有兩種答案。

    無法解析時原樣回傳小寫，交由白名單比對決定。
    """
    import ipaddress

    lowered = hostname.lower()
    # 去掉方括號（urlparse 對 [::1] 有時保留）
    bare = lowered.strip("[]")
    try:
        addr = ipaddress.ip_address(bare)
    except ValueError:
        return lowered
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return str(addr.ipv4_mapped)
    return str(addr)


def _endpoint_is_local(url: str) -> bool:
    """Return True only when the URL's host is on the effective allowlist (llm._allowed_hosts)."""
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
    return _normalize_host_for_allowlist(hostname) in _llm._allowed_hosts()


def _output_dir_is_allowed(output_dir: str) -> bool:
    """Check if output_dir is in the ALLOWED_OUTPUT_DIRS whitelist.

    Uses os.path.realpath() for normalization and path prefix comparison
    with os.sep boundary to prevent prefix attacks (e.g. /Volumes/Mini_4TB/ai_workspace_evil).
    """
    if not isinstance(output_dir, str):
        return False
    # 安全-10：outdir 本身是 symlink 一律拒絕。
    # 與 reject_symlinks_in_tree 對齊（SEC-05 撤銷了 A5 例外）。
    # 這裡不依賴 realpath 的結果——realpath 會跟隨 symlink，正好掩蓋這件事。
    if os.path.islink(output_dir):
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


def _safe_write_path(p: Path | str, root: Path | str) -> Path:
    """寫入前的 symlink 與越界檢查（工單安全-1）。回傳未解析的 p。

    呼叫端必須寫入回傳值，不可改寫 resolve() 的結果：resolve() 會跟隨 symlink，
    拿它決定寫入位置，就等於讓 symlink 替你選目標。

    1. p 本身是 symlink（含懸空 symlink）→ 拒絕。
    2. p 解析後必須仍在 root 解析後的目錄之內，否則拒絕（擋父目錄 symlink 越界）。
       root 本身是 symlink 不拒絕：解析後在白名單內就是合法用法（工單 A5）。

    白名單由 main() 對 root 以 _output_dir_is_allowed 驗過（realpath 比對）。
    落在 root 之內就落在白名單之內，所以這裡不逐檔重驗全域白名單。
    直接呼叫 renderer 的測試用的是 tmp_path，不在全域白名單內，逐檔重驗會讓這些測試失敗。
    """
    path = Path(p)
    if path.is_symlink():
        raise FetchError("symlink_escape", f"{path} 是 symlink，拒絕寫入")
    real_root = Path(root).resolve()
    real_target = path.resolve()
    if not real_target.is_relative_to(real_root):
        raise FetchError(
            "symlink_escape",
            f"{path} 解析後為 {real_target}，不在輸出目錄 {real_root} 之內，拒絕寫入",
        )
    return path



def _write_no_follow(path: Path | str, text: str) -> None:
    """寫入但不跟隨 symlink。open 本身就會拒絕：路徑若是 symlink，os.open 回 ELOOP。"""
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


# 輸出樹裡不掃描的目錄（相對於輸出根）。
# 這些是快照/備份區，不是本工具的產出；備份工具會在那裡建立 symlink
# （例如 backup/openclaw-full/latest -> 某個時間戳目錄），那不是攻擊。
# 這是白名單，所以只放真正不會被本工具寫入的地方。
UNSCANNED_SUBDIRS = frozenset({"backup"})


def reject_symlinks_in_tree(root: Path | str) -> None:
    """掃描輸出樹，任何 symlink 或硬連結就中止（安全-5）。

    使用者的要求是「不許用 symlink」，不是「用到時拒絕」。差別在時機：
    逐點檢查只擋住「寫入那一刻」的那條路徑，輸出樹裡其他地方的 symlink
    仍然存在，而且 ffmpeg/yt-dlp 這類子程序根本不會問我們。

    所以在程式啟動時、任何寫入之前，先把整棵樹掃一遍：

    1. root 本身是 symlink -> 中止（A5 例外撤銷：輸出根不接受 symlink）。
    2. 樹中任何一層是 symlink -> 中止。
    3. 一般檔案的 st_nlink > 1（硬連結）-> 中止。
       is_symlink() 對硬連結回傳 False，但硬連結一樣能把寫入導到外部。

    目錄的 st_nlink > 1 是正常的（每個子目錄都會 +1），不檢查。

    UNSCANNED_SUBDIRS 底下的路徑跳過，理由見該常數的註解。
    """
    import stat as _stat

    base = Path(root)
    if base.is_symlink():
        raise SystemExit(
            f"輸出目錄本身是 symlink（不允許）：{base}\n"
            f"   請改用真實目錄，或移除該連結後重試。"
        )
    if not base.is_dir():
        return

    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        here = Path(dirpath)
        # 剪掉不掃描的子目錄（只比對相對於 base 的第一層名稱）
        rel = here.relative_to(base)
        if rel.parts and rel.parts[0] in UNSCANNED_SUBDIRS:
            dirnames[:] = []
            continue
        if not rel.parts:
            dirnames[:] = [d for d in dirnames if d not in UNSCANNED_SUBDIRS]

        for name in dirnames + filenames:
            p = here / name
            st = p.lstat()
            if _stat.S_ISLNK(st.st_mode):
                raise SystemExit(
                    f"輸出樹內有 symlink（不允許）：{p}\n"
                    f"   指向：{os.readlink(p)}\n"
                    f"   請移除後重試。"
                )
            if _stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
                raise SystemExit(
                    f"輸出樹內有硬連結（不允許）：{p}（nlink={st.st_nlink}）\n"
                    f"   硬連結不是 symlink，但一樣能把寫入導到外部。\n"
                    f"   請移除以一般檔案取代後重試。"
                )


def _safe_mkdir(p: Path | str, root: Path | str) -> Path:
    """建立目錄，但拒絕經由 symlink 建立（安全-4）。

    為什麼需要：`Path.mkdir(parents=True, exist_ok=True)` 會跟隨 symlink。
    實測 link -> outside 時呼叫 link/ch000 的 mkdir，會在 outside 底下建立
    ch000，之後所有寫入都進外部目錄。寫入前的 _safe_write_path 只看最後
    一個路徑元件，看不到父層的 symlink。

    規則（與 safe_rmtree_within 一致）：
    1. p 必須在 root 之下（或等於 root）。
    2. p 到 root 之間的任何一層都不能是 symlink。
    3. p 本身不是 symlink。
    root 本身可以是 symlink（A5：outdir 是 symlink 但解析後在白名單內）。

    回傳 p（未解析），呼叫端用它繼續寫入。
    """
    target, base = Path(p), Path(root)
    if target == base:
        # 要建立的目錄就是 root 本身。root 是 symlink 屬合法用法（A5），
        # 由呼叫端的白名單負責，這裡不重複判斷。
        target.mkdir(parents=True, exist_ok=True)
        return target
    if target.is_symlink():
        raise FetchError("symlink_escape", f"{target} 是 symlink，拒絕建立目錄")

    # base 本身是 symlink 時（例如 macOS 的 /tmp -> /private/tmp，或 A5 的
    # outdir），它上層的 symlink 不算違規——那是呼叫端選定的根。從 base
    # 的解析後位置開始往上檢查，只檢查「base 之下」這一段。
    base_real = base.resolve()
    cur = target
    while cur != base and cur != cur.parent:
        if cur.is_symlink():
            raise FetchError(
                "symlink_escape",
                f"{cur} 是 symlink，拒絕經由它建立 {target}",
            )
        # 走到 base 的解析後等價位置就停（base 是 symlink 時 cur 走不到 base）
        if cur.resolve() == base_real:
            break
        cur = cur.parent
    if cur != base and cur.resolve() != base_real:
        raise FetchError(
            "symlink_escape", f"{target} 不在 {base} 之內，拒絕建立目錄"
        )

    try:
        target.resolve().relative_to(base.resolve())
    except ValueError:
        raise FetchError(
            "symlink_escape",
            f"{target} 解析後不在 {base} 之內，拒絕建立目錄",
        ) from None

    target.mkdir(parents=True, exist_ok=True)
    return target


def safe_rmtree_within(path: Path | str, root: Path | str) -> int:
    """只在 path 嚴格位於 root 之下、且 path 到 root 之間沒有任何 symlink 時才刪除。

    回傳 1 表示已嘗試刪除（ignore_errors=True，失敗也回 1，與原行為一致），0 表示略過。root 本身不檢查：outdir 是 symlink 且解析後在白名單內，
    屬於合法用法（工單 A5），清理照常進行。

    安全-1 追加：main() 的 finally 會清 out/.tmp/<vid>。只看最後一層 is_symlink() 不夠：
    .tmp 是 symlink 時，<vid> 本身不是 symlink，rmtree 會跟著進到外部目錄刪資料。
    所以逐層檢查 path 到 root 之間的每一層，再確認解析後仍在 root 之內。
    """
    target, base = Path(path), Path(root)
    if target == base:
        return 0  # 絕不刪 root 本身
    cur = target
    while cur != base and cur != cur.parent:
        if cur.is_symlink():
            return 0
        cur = cur.parent
    if cur != base:
        return 0  # target 不在 root 之下
    try:
        target.resolve().relative_to(base.resolve())
    except ValueError:
        return 0  # 含 .. 等，解析後跑到 root 之外
    if not target.is_dir():
        return 0  # 不存在，或不是目錄
    shutil.rmtree(target, ignore_errors=True)
    return 1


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
