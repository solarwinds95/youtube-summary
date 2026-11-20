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

def test_compliant_config_returns_empty_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Compliant config with allowed output dir."""
    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
        assert check_local_only(config, out_dir) == []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "out"),)


def test_whitelisted_lan_endpoint_is_compliant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """192.168.88.3 是白名單成員，必須放行。"""
    config = _config([{"baseUrl": "http://192.168.88.3:1234/v1"}])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_empty_providers_is_compliant_because_no_endpoint_is_contacted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Zero providers contact no endpoints, so an empty list is compliant.

    This does not mean the configuration is complete: when there are no
    providers, "which endpoint should be used" is the caller's responsibility,
    not local_guard's.
    """
    config = _config([])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_bare_ipv6_loopback_is_compliant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """http://::1:8000 must be treated the same as http://[::1]:8000."""
    config = _config([{"baseUrl": "http://::1:8000"}])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_bracketed_ipv6_loopback_is_compliant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config([{"baseUrl": "http://[::1]:8000"}])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_localhost_hostname_is_compliant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config([{"baseUrl": "http://localhost:8000"}])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_provider_with_local_command_and_no_base_url_is_compliant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config([{"command": "yt-dlp"}])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_command_does_not_bypass_baseurl_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """有 command 不代表 baseUrl 不用检查。

    這是 ticket 01 退回記錄裡的「缺陷 2」。
    如果這個測試不存在，未來有人把 command 豁免寫回去，
    測試不會警告。

    注意：此測試驗證 command 型別並不豁免 baseUrl 檢查。
    若將來實際新增「command 豁免」功能，須同時檢查本地白名單路徑。
    """
    config = _config([{
        "command": "yt-dlp",
        "baseUrl": "https://api.openai.com/v1",
    }])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        violations = check_local_only(config, out_dir)
        # 關鍵：必须出现 non-local endpoint，不只是 output_dir 违规
        assert any("api.openai.com" in v for v in violations), \
            "有 command 時 baseUrl 仍必須被检查"
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_command_type_errors_are_violations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """command 型別錯不算有效 command。"""
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        for bad in (True, 123, ["x"], {"a": 1}):
            v = check_local_only(_config([{"command": bad}]), out_dir)
            # 只有 command 型別錯 → 应报「缺 baseUrl」
            assert any("baseUrl" in x for x in v), f"command={bad!r} 应视为无效"
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_command_and_local_baseurl_is_compliant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """有 command 且 baseUrl 是本地 → 合规。"""
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        v = check_local_only(
            _config([{"command": "yt-dlp", "baseUrl": "http://192.168.88.3:1234"}]),
            out_dir,
        )
        assert v == []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


# --- violations ----------------------------------------------------------


def test_public_https_endpoint_is_a_violation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config([{"baseUrl": "https://api.openai.com"}])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == [
            "non-local endpoint: https://api.openai.com"
        ]
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_lan_ip_address_is_a_violation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config([{"baseUrl": "http://192.168.1.99:8000"}])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == [
            "non-local endpoint: http://192.168.1.99:8000"
        ]
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_provider_without_base_url_or_command_is_a_violation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config([{}])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == [
            "provider[0] missing baseUrl and no local command"
        ]
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_output_dir_that_is_not_a_local_directory_is_a_violation(tmp_path: Path) -> None:
    config = _config([])
    assert check_local_only(config, "/tmp/x") == [
        "output_dir is not a local directory: /tmp/x"
    ]


def test_existing_dir_outside_whitelist_is_violation(tmp_path: Path) -> None:
    """ /tmp 真實存在但不在白名單 → 應违规 """
    config = _config([])
    out_dir = str(tmp_path)
    result = check_local_only(config, out_dir)
    # /tmp-like path not in whitelist should get violation
    assert any("not in allowed output dirs" in v for v in result)


def test_providers_must_be_a_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = {"providers": "not-a-list"}
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == ["providers must be a list"]
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_provider_entries_must_be_objects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config([1, "two", None])
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == [
            "provider[0] must be an object",
            "provider[1] must be an object",
            "provider[2] must be an object",
        ]
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


def test_multiple_violations_are_all_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(
        [
            {"baseUrl": "https://api.openai.com"},
            {},
            {"command": None},
        ]
    )
    import youtube_summary.local_guard as lg
    out_dir = str(tmp_path / "tmp_test")
    os.makedirs(out_dir, exist_ok=True)
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        assert check_local_only(config, out_dir) == [
            "non-local endpoint: https://api.openai.com",
            "provider[1] missing baseUrl and no local command",
            "provider[2] missing baseUrl and no local command",
        ]
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "tmp_test"),)


# New tests from ticket 01

def test_real_default_whitelist_path_is_compliant() -> None:
    """预设白名单下的真实路径应该是合规。"""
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
    import youtube_summary.local_guard as lg
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        os.makedirs(out_dir, exist_ok=True)
        config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
        assert check_local_only(config, out_dir) == []
    finally:
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "youtube_summary"),)


def test_not_in_whitelist_is_violation(tmp_path: Path) -> None:
    """目录真实存在，但不在白名单 → 违规"""
    out_dir = str(tmp_path)
    import youtube_summary.local_guard as lg
    # Do NOT add to whitelist - should fail
    try:
        config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
        result = check_local_only(config, out_dir)
        # /tmp is not in the default whitelist, so should get a violation
        assert any("not in allowed output dirs" in v for v in result)
    finally:
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path),)


def test_prefix_attack_is_violation(tmp_path: Path) -> None:
    """前缀陷阱：/tmp/ai_workspace_evil → 违规（即使父目录相同也应被阻止）"""
    evil_dir = str(tmp_path / "ai_workspace_evil")
    os.makedirs(evil_dir, exist_ok=True)
    import youtube_summary.local_guard as lg
    # Do NOT add evil_dir to whitelist - should fail
    try:
        config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
        result = check_local_only(config, evil_dir)
        assert any("not in allowed output dirs" in v for v in result)
    finally:
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path),)


def test_prefix_attack_same_parent_blocked(tmp_path: Path, monkeypatch) -> None:
    """前缀陷阱 - 相同父目录下也應被阻止（使用 monkeypatch）"""
    allowed = tmp_path / "ai_workspace"
    allowed.mkdir()
    evil = tmp_path / "ai_workspace_evil"
    evil.mkdir()
    import youtube_summary.local_guard as lg
    try:
        monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (str(allowed),))

        assert check_local_only(_config([]), str(allowed)) == []      # 白名单内
        assert check_local_only(_config([]), str(evil)) != []         # 前綴陷阱必须擋
    finally:
        lg.ALLOWED_OUTPUT_DIRS = (str(allowed),)


# ---- seam 2: enforce_local_only ------------------------------------------

def test_enforce_raises_system_exit_with_all_violations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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


def test_enforce_includes_output_dir_violation(tmp_path: Path, monkeypatch) -> None:
    config = _config([])
    # Use a path that's clearly not in the whitelist
    bad_dir = str(tmp_path / "definitely_not_in_whitelist")
    os.makedirs(bad_dir, exist_ok=True)
    with pytest.raises(SystemExit) as exc:
        enforce_local_only(config, bad_dir)
    message = str(exc.value)
    assert "output_dir is not a local directory" in message


def test_enforce_compliant_does_not_raise(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    import youtube_summary.local_guard as lg
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
        enforce_local_only(config, out_dir)  # must not raise
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "out"),)


def test_empty_providers_in_enforce_compliant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty providers + compliant output_dir should not raise in enforce_local_only."""
    out_dir = str(tmp_path / "out")
    os.makedirs(out_dir, exist_ok=True)
    import youtube_summary.local_guard as lg
    monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (out_dir,))
    try:
        config = _config([])
        enforce_local_only(config, out_dir)  # must not raise
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(tmp_path / "out"),)


def test_nonexistent_dir_in_whitelist_is_violation(tmp_path: Path, monkeypatch) -> None:
    """白名單內但不存在的目錄 → 違規（因為 isdir 會擋）"""
    missing = tmp_path / "does_not_exist"
    import youtube_summary.local_guard as lg
    try:
        monkeypatch.setattr("youtube_summary.local_guard.ALLOWED_OUTPUT_DIRS", (str(missing),))
        # Note: isdir will return False for non-existent dir, so check_local_only
        # should detect it's not a real directory
        assert check_local_only(_config([]), str(missing)) != []
    finally:
        import youtube_summary.local_guard as lg
        lg.ALLOWED_OUTPUT_DIRS = (str(missing),)


def test_default_whitelist_is_not_empty() -> None:
    """預設白名單必须非空，否则工具允许任何輸出目錄。"""
    import youtube_summary.local_guard as local_guard
    assert local_guard.ALLOWED_OUTPUT_DIRS, "預設白名單不得為空"
    assert "/Volumes/Mini_4TB/ai_workspace" in local_guard.ALLOWED_OUTPUT_DIRS
