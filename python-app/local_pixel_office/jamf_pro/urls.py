"""Jamf Pro 서버 URL 검증 / Jamf Pro base URL validation."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from local_pixel_office.url_safety import (
    BLOCKED_HOSTNAMES,
    BLOCKED_IPS,
    hostname_has_blocked_onprem_ip,
)


def _jamf_literal_ip_is_blocked(hostname: str) -> bool:
    """
    리터럴 IP 차단 (루프백·링크로컬·메타데이터).
    Block loopback/link-local/metadata literal IPs; private LAN is allowed for on-prem Jamf.
    """
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return False
    return bool(
        address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or str(address) in BLOCKED_IPS
    )


def validate_jamf_pro_url(url: str) -> tuple[str | None, str | None]:
    """
    Jamf Pro 베이스 URL 검증 (https, 사용자 지정 온프레미스 허용).
    Validate Jamf Pro base URL. HTTPS only; on-prem private hosts are allowed.
    DNS is not resolved here so settings can load offline.
    """
    cleaned = (url or "").strip()
    if not cleaned:
        return None, "Jamf Pro URL is empty."
    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        return None, "Jamf Pro URL must use https."
    if parsed.username or parsed.password:
        return None, "Jamf Pro URL must not include credentials."
    if parsed.query or parsed.fragment:
        return None, "Jamf Pro URL must not include query or fragment."
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        return None, "Jamf Pro URL hostname is required."
    if hostname in BLOCKED_HOSTNAMES or hostname in BLOCKED_IPS:
        return None, f"Blocked host: {hostname}"
    if hostname == "127.0.0.1" or hostname == "::1":
        return None, f"Blocked host: {hostname}"
    if _jamf_literal_ip_is_blocked(hostname):
        return None, f"Blocked host: {hostname}"
    path = (parsed.path or "").rstrip("/")
    if path:
        return None, "Jamf Pro URL must be the server origin only (no path)."
    netloc = parsed.netloc
    return f"https://{netloc}", None


def assert_jamf_pro_runtime_host(url: str) -> str | None:
    """
    요청 직전 DNS 재검증 (루프백·메타데이터·링크로컬 차단, RFC1918 허용).
    Re-check DNS at request time. Private LAN is allowed; loopback/metadata are not.
    Returns an error string when blocked.
    """
    cleaned, error = validate_jamf_pro_url(url)
    if error or not cleaned:
        return error or "Jamf Pro URL is invalid."
    hostname = (urlparse(cleaned).hostname or "").lower().rstrip(".")
    if hostname_has_blocked_onprem_ip(hostname, allow_loopback=False):
        return f"Jamf Pro host resolved to a blocked address: {hostname}"
    return None
