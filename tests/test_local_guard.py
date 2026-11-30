"""TDD tests for local_guard seam 1: check_local_only, and seam 2:
enforce_local_only."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from youtube_summary.local_guard import check_local_only, enforce_local_only


def _config(providers):
    return {"providers": providers}


# --- compliant -----------------------------------------------------------

def test_compliant_config_returns_empty_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Compliant config with allowed output dir."""
    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
    assert check_local_only(config, out_dir) == []


def test_whitelisted_lan_endpoint_is_compliant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """192.168.88.3 是白名單成員，必須放行。"""
    config = _config([{"baseUrl": "http://192.168.88.3:1234/v1"}])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == []


def test_empty_providers_is_compliant_because_no_endpoint_is_contacted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Zero providers contact no endpoints, so an empty list is compliant.

    This does not mean the configuration is complete: when there are no
    providers, "which endpoint should be used" is the caller's responsibility,
    not local_guard's.
    """
    config = _config([])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == []


def test_bare_ipv6_loopback_is_compliant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """http://::1:8000 must be treated the same as http://[::1]:8000."""
    config = _config([{"baseUrl": "http://::1:8000"}])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == []


def test_bracketed_ipv6_loopback_is_compliant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config([{"baseUrl": "http://[::1]:8000"}])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == []


def test_localhost_hostname_is_compliant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config([{"baseUrl": "http://localhost:8000"}])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == []


def test_provider_with_local_command_and_no_base_url_is_compliant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Compliant config with allowed output dir and absolute path command.

    Per ticket: bare names like "yt-dlp" are NOT accepted; only absolute
    paths that appear in ALLOWED_BINARIES are valid.
    """
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    # Use absolute path from ALLOWED_BINARIES — bare "yt-dlp" is a violation
    assert check_local_only(
        _config([{"command": "/opt/homebrew/bin/yt-dlp"}]
    ), out_dir) == []


def test_command_does_not_bypass_baseurl_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """有 command 不代表 baseUrl 不用检查。

    這是 ticket 01 退回記錄裡的「缺陷 2」。
    如果這個測試不存在，未來有人把 command 豁免寫回去，
    測試不會警告。

    注意：此測試驗證 command 型態並不豁免 baseUrl 檢查。
    若將來實際新增「command 豁免」功能，須同時檢查本地白名單路徑。
    """
    config = _config([{
        "command": "yt-dlp",
        "baseUrl": "https://api.openai.com/v1",
    }])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    violations = check_local_only(config, out_dir)
    # 關鍵：必须出现 non-local endpoint，不只是 output_dir 违规
    assert any("api.openai.com" in v for v in violations), \
        "有 command 時 baseUrl 仍必須被检查"


def test_command_type_errors_are_violations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """command 型別錯不算有效 command。"""
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    for bad in (True, 123, ["x"], {"a": 1}):
        v = check_local_only(_config([{"command": bad}]), out_dir)
        # 只有 command 型別錯 → 應報「缺 baseUrl」
        assert any("baseUrl" in x for x in v), f"command={bad!r} 應視為無效"


def test_command_and_local_baseurl_is_compliant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """有 command 且 baseUrl 是本地 → 合规。"""
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    v = check_local_only(
        _config([{"command": "yt-dlp", "baseUrl": "http://192.168.88.3:1234"}]),
        out_dir,
    )
    assert v == []


# --- violations ----------------------------------------------------------


def test_public_https_endpoint_is_a_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config([{"baseUrl": "https://api.openai.com"}])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == [
        "non-local endpoint: https://api.openai.com"
    ]


def test_lan_ip_address_is_a_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config([{"baseUrl": "http://192.168.1.99:8000"}])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == [
        "non-local endpoint: http://192.168.1.99:8000"
    ]


def test_provider_without_base_url_or_command_is_a_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config([{}])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == [
        "provider[0] missing baseUrl and no local command"
    ]


def test_output_dir_that_is_not_a_local_directory_is_a_violation(
    tmp_path: Path
) -> None:
    config = _config([])
    assert check_local_only(config, "/tmp/x") == [
        "output_dir is not in allowed output dirs: /tmp/x"
    ]


def test_existing_dir_outside_whitelist_is_violation(tmp_path: Path) -> None:
    """ /tmp 真實存在但不在白名單 → 應违规 """
    config = _config([])
    out_dir = str(tmp_path)
    result = check_local_only(config, out_dir)
    # /tmp-like path not in whitelist should get violation
    assert any("not in allowed output dirs" in v for v in result)


def test_providers_must_be_a_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = {"providers": "not-a-list"}
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == ["providers must be a list"]


def test_provider_entries_must_be_objects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config([1, "two", None])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == [
        "provider[0] must be an object",
        "provider[1] must be an object",
        "provider[2] must be an object",
    ]


def test_multiple_violations_are_all_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(
        [
            {"baseUrl": "https://api.openai.com"},
            {},
            {"command": None},
        ]
    )
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    assert check_local_only(config, out_dir) == [
        "non-local endpoint: https://api.openai.com",
        "provider[1] missing baseUrl and no local command",
        "provider[2] missing baseUrl and no local command",
    ]


# New tests from ticket 01 - Blocking issues

@pytest.mark.local_env
def test_real_default_whitelist_path_is_compliant() -> None:
    """预设白名单下的真实路径应该是合规。

    只在本機有效：ALLOWED_OUTPUT_DIRS 寫的是這台機器的 /Volumes 路徑，
    CI runner 上不存在。CI 用 local_env marker 跳過。
    """
    import youtube_summary.local_guard as lg
    # Use the already-existing default whitelist path, do NOT create new dirs
    real = "/Volumes/Mini_4TB/ai_workspace"
    # Verify it's in the default whitelist and is a directory
    assert os.path.isdir(real), f"Expected {real} to exist as a directory"
    # The default whitelist should contain this path
    assert real in lg.ALLOWED_OUTPUT_DIRS, f"Expected {real} in ALLOWED_OUTPUT_DIRS"
    # Test with a compliant config and this output_dir
    config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
    result = check_local_only(config, real)
    assert result == [], f"Expected no violations for default whitelist path {real}, got {result}"


def test_allowed_outdir_real_exists_is_compliant(tmp_path: Path, monkeypatch) -> None:
    """目录在白名单内 → 合规（/tmp 真实存在，所以能命中白名单分支）。"""
    out_dir = str(tmp_path / "youtube_summary")
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    try:
        os.makedirs(out_dir, exist_ok=True)
        config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
        assert check_local_only(config, out_dir) == []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "youtube_summary"),)


def test_not_in_whitelist_is_violation(tmp_path: Path) -> None:
    """目录真实存在，但不在白名单 → 违规"""
    out_dir = str(tmp_path)
    # Do NOT add to whitelist - should fail
    config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
    result = check_local_only(config, out_dir)
    # /tmp is not in the default whitelist, so should get a violation
    assert any("not in allowed output dirs" in v for v in result)


def test_prefix_attack_is_violation(tmp_path: Path) -> None:
    """前缀陷阱：/tmp/ai_workspace_evil → 违规（即使父目录相同也应被阻止）"""
    evil_dir = str(tmp_path / "ai_workspace_evil")
    os.makedirs(evil_dir, exist_ok=True)
    # Do NOT add evil_dir to whitelist - should fail
    config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
    result = check_local_only(config, evil_dir)
    assert any("not in allowed output dirs" in v for v in result)


def test_prefix_attack_same_parent_blocked(
    tmp_path: Path, monkeypatch
) -> None:
    """前缀陷阱 - 相同父目录下也應被阻止（使用 monkeypatch）"""
    allowed = tmp_path / "ai_workspace"
    allowed.mkdir()
    evil = tmp_path / "ai_workspace_evil"
    evil.mkdir()
    # monkeypatch auto-restore on function exit
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (str(allowed),)
    )
    assert check_local_only(_config([]), str(allowed)) == []  # 白名单内
    assert check_local_only(_config([]), str(evil)) != []  # 前綴陷阱必须擋


# ---- seam 2: enforce_local_only ------------------------------------------

def test_enforce_raises_system_exit_with_all_violations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(
        [
            {"baseUrl": "https://api.openai.com"},
            {},
        ]
    )
    with pytest.raises(SystemExit) as exc:
        enforce_local_only(config, str(tmp_path / "tmp_test"))
    message = str(exc.value)
    assert "non-local endpoint: https://api.openai.com" in message
    assert "provider[1] missing baseUrl and no local command" in message


def test_enforce_includes_output_dir_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that enforce_local_only catches output_dir violations."""
    config = _config([])
    # Use a path that doesn't exist as a directory
    bad_dir = str(tmp_path / "nonexistent_dir_xyz")
    with pytest.raises(SystemExit) as exc:
        enforce_local_only(config, bad_dir)
    message = str(exc.value)
    assert "output_dir is not in allowed output dirs" in message


def test_enforce_compliant_does_not_raise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
    enforce_local_only(config, out_dir)  # must not raise


def test_empty_providers_in_enforce_compliant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Empty providers + compliant output_dir should not raise in enforce_local_only."""
    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    config = _config([])
    enforce_local_only(config, out_dir)  # must not raise


def test_nonexistent_dir_in_whitelist_is_not_a_violation(
    tmp_path: Path, monkeypatch
) -> None:
    """白名單內但不存在的目錄 → 不違規（呼叫端負責 mkdir）"""
    missing = tmp_path / "does_not_exist"
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (str(missing),)
    )
    assert check_local_only(_config([]), str(missing)) == []


def test_non_http_scheme_is_a_violation_even_on_whitelisted_host(
    tmp_path: Path, monkeypatch
) -> None:
    """ftp:// 或 file:// 即使 host 在白名單內也必須拒絕。

    Runs everywhere: the scheme rule is about the URL, not the filesystem.
    The output directory is injected into the allowlist so the test does not
    depend on any real mount existing. It was previously marked local_env and
    used /Volumes/... + os.makedirs(), which meant CI skipped the only test
    covering the scheme rule -- widening _LOCAL_SCHEMES typed ftp:// would not
    have failed anything.
    """
    import youtube_summary.local_guard as lg
    # Save original ALLOWED_OUTPUT_DIRS to restore after test
    original_dirs = lg.ALLOWED_OUTPUT_DIRS
    try:
        # Use a temp dir we control and declare it allowed, instead of relying
        # on a machine-specific path being mounted.
        real = str(tmp_path / "out")
        os.makedirs(real, exist_ok=True)
        lg.ALLOWED_OUTPUT_DIRS = (real,)
        config = _config([{"baseUrl": "ftp://127.0.0.1/data"}])
        result = check_local_only(config, real)
        # ftp:// 雖然 host 在 127.0.0.1 白名單內，卻應該被拒絕
        assert len(result) > 0, f"ftp://127.0.0.1/data 應違規，但得到 {result}"

        config2 = _config([{"baseUrl": "file://127.0.0.1/etc/passwd"}])
        result2 = check_local_only(config2, real)
        assert len(result2) > 0, f"file://127.0.0.1/etc/passwd 應違規，但得到 {result2}"

        config3 = _config([{"baseUrl": "file://localhost/etc/passwd"}])
        result3 = check_local_only(config3, real)
        assert len(result3) > 0, f"file://localhost/etc/passwd 應違規，但得到 {result3}"
    finally:
        lg.ALLOWED_OUTPUT_DIRS = original_dirs


@pytest.mark.local_env
def test_default_whitelist_is_not_empty() -> None:
    """預設白名單必须非空，否则工具允许任何輸出目錄。

    只在本機有效：斷言的是這台機器的預設路徑字面值。
    CI 用 local_env marker 跳過。
    """
    # 讀取模組級預設值（在 monkeypatch 效應範圍之外）
    # 用 importlib 重新載入以取得乾淨狀態
    import importlib
    import youtube_summary.local_guard as lg_mod
    # 先存儲原始值，重新載入後驗證
    original_dirs = lg_mod.ALLOWED_OUTPUT_DIRS
    try:
        # 重新載入模組以取得乾淨狀態
        importlib.reload(lg_mod)
        assert lg_mod.ALLOWED_OUTPUT_DIRS, "預設白名單不得為空"
        assert "/Volumes/Mini_4TB/ai_workspace" in lg_mod.ALLOWED_OUTPUT_DIRS
    finally:
        # 還原原始值（雖然對本次驗證已無影響，為了良好習慣）
        lg_mod.ALLOWED_OUTPUT_DIRS = original_dirs

def test_enforce_lists_all_violations_for_three_or_more() -> None:
    """enforce 必須列出全部違規，不是只列前兩條。"""
    config = {
        "providers": [
            {"baseUrl": "https://api.openai.com"},
            {"baseUrl": "http://192.168.1.99"},
            {"name": "no-url-no-command"},
        ]
    }
    with pytest.raises(SystemExit) as exc:
        enforce_local_only(config, "/tmp/x")
    message = str(exc.value)
    assert "api.openai.com" in message
    assert "192.168.1.99" in message
    assert "missing baseUrl and no local command" in message
    assert "output_dir is not in allowed output dirs" in message
    # 至少 4 條違規都要列出
    assert message.count("  - ") >= 4, f"只列了 {message.count('  - ')} 條"

# --- Blocking 1: Fallback checking ---

def test_fallback_non_local_is_violation(tmp_path, monkeypatch):
    """Fallback to non-local endpoint should be violation."""
    config = {
        "providers": [{"baseUrl": "http://127.0.0.1:8000"}],
        "model": {"primary": "local", "fallbacks": ["https://api.openai.com/v1"]}
    }
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    violations = check_local_only(config, out_dir)
    # Should detect the fallback as non-local
    assert any("api.openai.com" in v for v in violations), \
        f"Expected fallback violation, got {violations}"


def test_fallback_local_is_compliant(tmp_path, monkeypatch):
    """Fallback to local endpoint should be compliant."""
    config = {
        "providers": [{"baseUrl": "http://127.0.0.1:8000"}],
        "model": {"primary": "local", "fallbacks": ["http://192.168.88.3:1234"]}
    }
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    violations = check_local_only(config, out_dir)
    assert violations == [], f"Expected no violations for local fallback, got {violations}"

# --- Blocking 2: ALLOWED_HOSTS frozenset ---

def test_allowed_hosts_is_frozenset():
    """ALLOWED_HOSTS should be frozenset, not mutable set."""
    import youtube_summary.local_guard as lg
    assert isinstance(lg.ALLOWED_HOSTS, frozenset)


def test_allowed_hosts_cannot_be_modified():
    """Trying to add to ALLOWED_HOSTS should fail with TypeError."""
    import youtube_summary.local_guard as lg
    try:
        lg.ALLOWED_HOSTS.add("evil.com")
        assert False, "Should not be able to add to frozenset"
    except AttributeError:
        pass  # Expected - frozenset is immutable

# --- Blocking 3: Command binary whitelist ---

def test_command_in_allowed_binaries_is_compliant(tmp_path, monkeypatch):
    """Command in ALLOWED_BINARIES should be compliant when no baseUrl."""
    config = _config([{"command": "/opt/homebrew/bin/yt-dlp"}])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    violations = check_local_only(config, out_dir)
    # yt-dlp in whitelist should be OK when no baseUrl
    # Currently may fail if yt-dlp not installed; skip if so
    import shutil
    if shutil.which("/opt/homebrew/bin/yt-dlp"):
        assert violations == [], f"Expected no violations for whitelisted command, got {violations}"
    else:
        pytest.skip("yt-dlp not installed, skipping binary whitelist test")


def test_command_not_in_allowed_binaries_is_violation(tmp_path, monkeypatch):
    """Command not in ALLOWED_BINARIES should be violation when no baseUrl."""
    config = _config([{"command": "curl"}])
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    violations = check_local_only(config, out_dir)
    # curl not in whitelist should be violation
    assert "provider[0] missing baseUrl and no local command" in violations, \
        f"curl 不在白名單卻沒產生精確的違規訊息，got {violations}"


def test_command_and_local_baseurl_still_compliant(tmp_path, monkeypatch):
    """Having both command (in whitelist) and local baseUrl should still be compliant."""
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    # When baseUrl is present and local, command binary check shouldn't matter
    v = check_local_only(
        _config([{"command": "/opt/homebrew/bin/yt-dlp", "baseUrl": "http://192.168.88.3:1234"}]),
        out_dir,
    )
    assert v == [], f"Expected no violations with local baseUrl, got {v}"


def test_whitelisted_command_is_compliant(tmp_path, monkeypatch):
    """Command in ALLOWED_BINARIES is compliant when no baseUrl is provided."""
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    v = check_local_only(
        _config([{"command": "/opt/homebrew/bin/yt-dlp"}]
    ), out_dir)
    assert v == [], f"Expected no violations for whitelisted command, got {v}"


def test_all_whitelisted_is_compliant(tmp_path, monkeypatch):
    """All four ALLOWED_BINARIES are compliant when used as commands."""
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    import youtube_summary.local_guard as lg
    binaries = list(lg.ALLOWED_BINARIES)
    for binary in binaries:
        v = check_local_only(_config([{"command": binary}]), out_dir)
        assert v == [], f"Expected {binary!r} to be compliant, got {v}"


# --- 殺手測試（工單 01 必須存在，函式名固定）-------------------------------

def test_non_whitelisted_host_is_violation(tmp_path, monkeypatch):
    """192.168.1.99 不在白名單 → 違規。"""
    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    cfg = {"providers": [{"baseUrl": "http://192.168.1.99:8000"}]}
    violations = check_local_only(cfg, out_dir)
    assert any("192.168.1.99" in v for v in violations)


def test_fallback_violation_in_second_position_is_caught(tmp_path, monkeypatch):
    """兩項 fallback，違規在第二位 → 仍被抓到。

    這條專門殺「迴圈只檢查第一項」的突變。
    """
    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    cfg = {
        "providers": [{"baseUrl": "http://127.0.0.1:8000"}],
        "model": {
            "primary": "http://127.0.0.1:8000",
            "fallbacks": [
                "http://192.168.88.3:1234",      # 第一項合規
                "https://api.openai.com/v1",     # 第二項違規
            ],
        },
    }
    violations = check_local_only(cfg, out_dir)
    assert any("api.openai.com" in v for v in violations), \
        f"第二位的違規 fallback 沒被抓到：{violations}"


def test_existing_dir_inside_whitelist_is_compliant(tmp_path, monkeypatch):
    """正向基線：output_dir 存在、是目錄、在白名單內 → []。

    防 _output_dir_is_allowed 回歸為全拒。
    """
    out_dir = str(tmp_path / "allowed")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    cfg = {"providers": [{"baseUrl": "http://127.0.0.1:8000"}]}
    assert check_local_only(cfg, out_dir) == []


def test_unresolved_model_id_in_fallbacks_is_violation(tmp_path, monkeypatch):
    """fallbacks 裡放未解析的模型 ID → 違規（scheme ∉ {http,https}）。

    這條防「解析失敗就丟掉該條目」的實作。
    """
    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(
        "youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,)
    )
    cfg = {
        "providers": [{"baseUrl": "http://127.0.0.1:8000"}],
        "model": {
            "primary": "http://127.0.0.1:8000",
            "fallbacks": ["ultra-local/gemma-4-26b-a4b-it-qat"],  # 未解析的模型 ID
        },
    }
    violations = check_local_only(cfg, out_dir)
    assert len(violations) > 0, \
        "未解析的模型 ID 被默默丟掉了，這是資料外送漏洞"


def test_missing_output_dir_is_not_a_guard_violation(tmp_path):
    """目錄不存在不該被誤報成「不是本地目錄」——呼叫端自己 mkdir。"""
    import youtube_summary.local_guard as lg

    target = Path(tmp_path) / "not_yet_created"
    assert not target.exists()

    original = lg.ALLOWED_OUTPUT_DIRS
    lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path),)
    try:
        violations = lg.check_local_only({"providers": []}, str(target))
    finally:
        lg.ALLOWED_OUTPUT_DIRS = original

    assert violations == [], f"白名單內但不存在的目錄不該違規：{violations}"


def test_output_dir_outside_whitelist_still_rejected(tmp_path):
    """白名單外的路徑（不管存不存在）仍要拒絕。"""
    import youtube_summary.local_guard as lg

    original = lg.ALLOWED_OUTPUT_DIRS
    lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "allowed"),)
    try:
        violations = lg.check_local_only({"providers": []}, "/etc/passwd")
    finally:
        lg.ALLOWED_OUTPUT_DIRS = original

    assert any("not in allowed output dirs" in v for v in violations)


# --- 模型端點白名單：startup guard 與 llm 共用同一份清單（2026-11-30） -----

def _guard_out_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """把輸出目錄放進白名單，讓測試只看端點違規。"""
    import youtube_summary.local_guard as lg

    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr(lg, "ALLOWED_OUTPUT_DIRS", (out_dir,))
    return out_dir


def _guard_passed(*args, **kwargs):
    """哨兵：守門放行後，cli.main 的第一個動作（_sweep_stale_tmp）。丟出它就代表守門沒擋。"""
    raise RuntimeError("GUARD_PASSED")


def test_L1_guard_accepts_env_extra_llm_host(tmp_path, monkeypatch):
    """YT_ALLOWED_LLM_HOSTS 追加的主機，startup guard 也要放行（兩份清單不分岔）。
    守：local_guard 改回只看自己的 ALLOWED_HOSTS。"""
    out_dir = _guard_out_dir(tmp_path, monkeypatch)
    monkeypatch.setenv("YT_ALLOWED_LLM_HOSTS", "10.0.0.5")
    violations = check_local_only(_config([{"baseUrl": "http://10.0.0.5:1234/v1"}]), out_dir)
    assert violations == [], f"追加的主機應放行，實際：{violations}"


def test_L2_guard_rejects_unlisted_private_host(tmp_path, monkeypatch):
    """未追加時 10.0.0.5 → 違規。守：guard 白名單被加寬成整段 RFC1918。"""
    out_dir = _guard_out_dir(tmp_path, monkeypatch)
    monkeypatch.delenv("YT_ALLOWED_LLM_HOSTS", raising=False)
    violations = check_local_only(_config([{"baseUrl": "http://10.0.0.5:1234/v1"}]), out_dir)
    assert any("non-local endpoint" in v for v in violations), violations


def test_L3_cli_guard_checks_the_real_endpoint(tmp_path, monkeypatch):
    """cli.main 把 YT_LLM_BASE_URL 交給 guard：指向未列入白名單的 10.9.9.9 → 啟動即拒絕。
    守：cli.py 改回寫死的 http://127.0.0.1:1234/v1（守門檢查不到真實端點）。"""
    import youtube_summary.cli as cli

    out_dir = _guard_out_dir(tmp_path, monkeypatch)
    monkeypatch.setenv("YT_LLM_BASE_URL", "http://10.9.9.9:1234")
    monkeypatch.delenv("YT_ALLOWED_LLM_HOSTS", raising=False)
    monkeypatch.setattr(cli, "_sweep_stale_tmp", _guard_passed)

    with pytest.raises(SystemExit) as exc:
        cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", out_dir])
    assert "10.9.9.9" in str(exc.value), str(exc.value)


def test_L4_cli_guard_passes_default_endpoint(tmp_path, monkeypatch):
    """未設 YT_LLM_BASE_URL → 預設 192.168.88.3 → 守門放行（哨兵才是通過的證據）。"""
    import youtube_summary.cli as cli

    out_dir = _guard_out_dir(tmp_path, monkeypatch)
    monkeypatch.delenv("YT_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("YT_ALLOWED_LLM_HOSTS", raising=False)
    monkeypatch.setattr(cli, "_sweep_stale_tmp", _guard_passed)

    with pytest.raises(RuntimeError, match="GUARD_PASSED"):
        cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", out_dir])


def test_L5_cli_guard_honours_env_extra_host(tmp_path, monkeypatch):
    """逃生口在 CLI 路徑也有效：YT_LLM_BASE_URL 指向 YT_ALLOWED_LLM_HOSTS 追加的 10.0.0.5 → 放行。
    守：cli 與 local_guard 其中一邊只認預設清單。"""
    import youtube_summary.cli as cli

    out_dir = _guard_out_dir(tmp_path, monkeypatch)
    monkeypatch.setenv("YT_LLM_BASE_URL", "http://10.0.0.5:1234")
    monkeypatch.setenv("YT_ALLOWED_LLM_HOSTS", "10.0.0.5")
    monkeypatch.setattr(cli, "_sweep_stale_tmp", _guard_passed)

    with pytest.raises(RuntimeError, match="GUARD_PASSED"):
        cli.main(["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "-o", out_dir])
