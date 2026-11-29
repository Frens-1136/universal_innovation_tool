"""Security controls: URL validation, SSRF protection, and safe file paths."""

from __future__ import annotations

import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlparse

from universal_innovation_tool.errors import ErrorCode, ToolError

_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "169.254.169.254",
}

_BLOCKED_SUFFIXES = (".local", ".internal", ".localhost", ".arpa")


def _is_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return _is_disallowed_ip(ip.ipv4_mapped)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(
    url: str,
    *,
    allow_private_network: bool = False,
    resolve_dns: bool = True,
) -> str:
    """Validate an HTTP(S) URL and block SSRF targets (loopback, private, link-local, metadata)."""
    cleaned = url.strip()
    if not cleaned:
        raise ToolError(ErrorCode.INVALID_INPUT, "URL must not be empty.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ToolError(
            ErrorCode.UNSUPPORTED_SOURCE,
            f"Unsupported URL scheme '{parsed.scheme}'. Only http and https are permitted.",
            details={"url": cleaned},
        )

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise ToolError(ErrorCode.INVALID_INPUT, "URL must include a valid hostname.")

    if parsed.username or parsed.password:
        raise ToolError(
            ErrorCode.INVALID_INPUT,
            "URLs with embedded credentials are not permitted.",
        )

    if not allow_private_network:
        if hostname in _BLOCKED_HOSTNAMES or any(
            hostname.endswith(suffix) for suffix in _BLOCKED_SUFFIXES
        ):
            raise ToolError(
                ErrorCode.PERMISSION_DENIED,
                f"Access to restricted or local host '{hostname}' is blocked.",
                details={"hostname": hostname},
            )

        try:
            ip_obj = ipaddress.ip_address(hostname)
        except ValueError:
            ip_obj = None

        if ip_obj is not None:
            if _is_disallowed_ip(ip_obj):
                raise ToolError(
                    ErrorCode.PERMISSION_DENIED,
                    f"Access to non-public IP address '{hostname}' is blocked.",
                    details={"hostname": hostname},
                )
        elif resolve_dns:
            try:
                addr_info = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
            except socket.gaierror as exc:
                raise ToolError(
                    ErrorCode.CONNECTION_FAILURE,
                    f"DNS resolution failed for '{hostname}'.",
                    details={"hostname": hostname, "reason": str(exc)},
                ) from exc

            for entry in addr_info:
                ip_str = str(entry[4][0])
                # Strip IPv6 zone index if present
                ip_clean = ip_str.split("%", 1)[0]
                resolved_ip = ipaddress.ip_address(ip_clean)
                if _is_disallowed_ip(resolved_ip):
                    raise ToolError(
                        ErrorCode.PERMISSION_DENIED,
                        f"Host '{hostname}' resolves to a restricted non-public IP.",
                        details={"hostname": hostname},
                    )

    return cleaned


def ensure_safe_path(base_dir: Path, target_path: Path) -> Path:
    """Resolve target_path and ensure it stays within base_dir (prevents path traversal)."""
    base_resolved = base_dir.resolve()
    target_resolved = (base_resolved / target_path).resolve()
    try:
        target_resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise ToolError(
            ErrorCode.PERMISSION_DENIED,
            "Path escapes the allowed base directory.",
            details={"path": str(target_path)},
        ) from exc
    return target_resolved
