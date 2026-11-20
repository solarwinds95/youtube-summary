"""local_guard: local-only endpoint guard for provider configuration."""

from __future__ import annotations

import ipaddress
import os
from urllib.parse import urlparse

__all__ = ["check_local_only", "enforce_local_only"]

_LOCAL_SCHEMES = ("http", "https")


def _is_loopback_hostname(hostname: str | None) -> bool:
    """Return True only for loopback hosts (localhost, 127.x, ::1)."""
    if hostname is None:
        return False
    name = hostname.strip().lower()
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        # Fail-safe: a host we cannot interpret is not treated as local.
        return False


def _normalize_netloc(netloc: str) -> str:
    """Wrap a bare IPv6 address in brackets before urlparse sees it.

    ``http://::1:8000`` and ``http://[::1]:8000`` must be equivalent.
    IPv4 host:port and plain hostnames pass through unchanged.
    """
    if not netloc or ":" not in netloc or netloc.startswith("["):
        return netloc
    head, sep, tail = netloc.rpartition(":")
    if tail.isdigit():
        host, port = head, ":" + tail
    else:
        host, port = netloc, ""
    if ":" in host:  # looks like an IPv6 address
        return f"[{host}]{port}"
    return netloc


def _parse_url(url: str):
    parsed = urlparse(url)
    normalized = _normalize_netloc(parsed.netloc)
    if normalized != parsed.netloc:
        parsed = parsed._replace(netloc=normalized)
    return parsed


def _endpoint_is_local(url: str) -> bool:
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
    return _is_loopback_hostname(hostname)


def check_local_only(config: dict, output_dir: str) -> list[str]:
    """Return violation messages; an empty list means compliant.

    Behaviour:
      * Empty providers list -> [] (compliant). Zero providers contact no
        endpoints. This does not mean the configuration is complete: when there
        are no providers, "which endpoint should be used" is the caller's
        responsibility, not local_guard's.
      * output_dir must be an existing local directory.
    """
    violations: list[str] = []

    if not isinstance(config, dict):
        violations.append("config must be an object")
        return violations

    providers = config.get("providers", [])
    if not isinstance(providers, list):
        violations.append("providers must be a list")
    else:
        for index, provider in enumerate(providers):
            if not isinstance(provider, dict):
                violations.append(f"provider[{index}] must be an object")
                continue
            if provider.get("command"):
                # A local command contacts no remote endpoint.
                continue
            base_url = provider.get("baseUrl")
            if not isinstance(base_url, str) or not base_url:
                violations.append(
                    f"provider[{index}] missing baseUrl and no local command"
                )
                continue
            if not _endpoint_is_local(base_url):
                violations.append(f"non-local endpoint: {base_url}")

    if not isinstance(output_dir, str) or not os.path.isdir(output_dir):
        violations.append(f"output_dir is not a local directory: {output_dir}")

    return violations


def enforce_local_only(config: dict, output_dir: str) -> None:
    """Raise SystemExit listing every violation when not local-only."""
    violations = check_local_only(config, output_dir)
    if violations:
        lines = ["local-only guard: configuration is not compliant:"]
        lines.extend(f"  - {v}" for v in violations)
        raise SystemExit("\n".join(lines))
