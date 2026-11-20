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

def test_compliant_config_returns_empty_list(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
    assert check_local_only(config, str(out_dir)) == []


def test_whitelisted_lan_endpoint_is_compliant() -> None:
    """192.168.88.3 是白名單成員，必須放行。"""
    config = _config([{"baseUrl": "http://192.168.88.3:1234/v1"}])
    assert check_local_only(config, "/tmp") == []

def test_empty_providers_is_compliant_because_no_endpoint_is_contacted() -> None:
    """Zero providers contact no endpoints, so an empty list is compliant.

    This does not mean the configuration is complete: when there are no
    providers, "which endpoint should be used" is the caller's responsibility,
    not local_guard's.
    """
    config = _config([])
    assert check_local_only(config, "/tmp") == []


def test_bare_ipv6_loopback_is_compliant() -> None:
    """http://::1:8000 must be treated the same as http://[::1]:8000."""
    config = _config([{"baseUrl": "http://::1:8000"}])
    assert check_local_only(config, "/tmp") == []


def test_bracketed_ipv6_loopback_is_compliant() -> None:
    config = _config([{"baseUrl": "http://[::1]:8000"}])
    assert check_local_only(config, "/tmp") == []


def test_localhost_hostname_is_compliant() -> None:
    config = _config([{"baseUrl": "http://localhost:8000"}])
    assert check_local_only(config, "/tmp") == []


def test_provider_with_local_command_and_no_base_url_is_compliant() -> None:
    config = _config([{"command": "yt-dlp"}])
    assert check_local_only(config, "/tmp") == []


# --- violations ----------------------------------------------------------

def test_public_https_endpoint_is_a_violation() -> None:
    config = _config([{"baseUrl": "https://api.openai.com"}])
    assert check_local_only(config, "/tmp") == [
        "non-local endpoint: https://api.openai.com"
    ]


def test_lan_ip_address_is_a_violation() -> None:
    config = _config([{"baseUrl": "http://192.168.1.99:8000"}])
    assert check_local_only(config, "/tmp") == [
        "non-local endpoint: http://192.168.1.99:8000"
    ]


def test_provider_without_base_url_or_command_is_a_violation() -> None:
    config = _config([{}])
    assert check_local_only(config, "/tmp") == [
        "provider[0] missing baseUrl and no local command"
    ]


def test_output_dir_that_is_not_a_local_directory_is_a_violation() -> None:
    config = _config([])
    assert check_local_only(config, "/tmp/x") == [
        "output_dir is not a local directory: /tmp/x"
    ]


def test_providers_must_be_a_list() -> None:
    config = {"providers": "not-a-list"}
    assert check_local_only(config, "/tmp") == ["providers must be a list"]


def test_provider_entries_must_be_objects() -> None:
    config = _config([1, "two", None])
    assert check_local_only(config, "/tmp") == [
        "provider[0] must be an object",
        "provider[1] must be an object",
        "provider[2] must be an object",
    ]


def test_multiple_violations_are_all_reported() -> None:
    config = _config(
        [
            {"baseUrl": "https://api.openai.com"},
            {},
            {"command": None},
        ]
    )
    assert check_local_only(config, "/tmp") == [
        "non-local endpoint: https://api.openai.com",
        "provider[1] missing baseUrl and no local command",
        "provider[2] missing baseUrl and no local command",
    ]


# --- seam 2: enforce_local_only ------------------------------------------

def test_enforce_raises_system_exit_with_all_violations() -> None:
    config = _config(
        [
            {"baseUrl": "https://api.openai.com"},
            {},
        ]
    )
    with pytest.raises(SystemExit) as exc:
        enforce_local_only(config, "/tmp")
    message = str(exc.value)
    assert "non-local endpoint: https://api.openai.com" in message
    assert "provider[1] missing baseUrl and no local command" in message


def test_enforce_includes_output_dir_violation() -> None:
    config = _config([])
    with pytest.raises(SystemExit) as exc:
        enforce_local_only(config, "/tmp/x")
    message = str(exc.value)
    assert "output_dir is not a local directory: /tmp/x" in message


def test_enforce_compliant_does_not_raise(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    config = _config([{"baseUrl": "http://127.0.0.1:8000"}])
    enforce_local_only(config, str(out_dir))  # must not raise
