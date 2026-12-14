"""Ollama 호스트 URL 검증 / Ollama host URL validation."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from local_pixel_office.constants import DEFAULT_OLLAMA_HOST

# 항상 차단할 호스트 / Always blocked hostnames or IPs
OLLAMA_BLOCKED_HOSTS = frozenset({
    "169.254.169.254",
    "metadata.google.internal",
})


def resolve_ollama_client_host(raw: str, allow_remote: bool = False) -> str:
    """클라이언트용 Ollama 호스트 확정 / Resolve safe Ollama host for API clients."""
    host, error = validate_ollama_host(raw, allow_remote=allow_remote)
    if error or not host:
        return DEFAULT_OLLAMA_HOST
    return host


def _normalize_host_url(raw: str) -> str:
    """호스트 URL 정규화 / Normalize host URL string."""
    value = raw.strip().rstrip("/")
    if not value:
        return DEFAULT_OLLAMA_HOST
    if "://" not in value:
        value = f"http://{value}"
    return value


def _is_loopback_address(host: str) -> bool:
    """루프백 주소 여부 / Whether hostname resolves to loopback."""
    lowered = host.lower()
    if lowered in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback


def _is_blocked_host(host: str) -> bool:
    """차단 대상 호스트 여부 / Whether host is always blocked."""
    lowered = host.lower()
    if lowered in OLLAMA_BLOCKED_HOSTS:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return lowered in OLLAMA_BLOCKED_HOSTS
    return str(address) in OLLAMA_BLOCKED_HOSTS


def validate_ollama_host(raw: str, allow_remote: bool = False) -> tuple[str | None, str | None]:
    """Ollama 호스트 검증 / Validate and normalize Ollama host URL."""
    try:
        normalized = _normalize_host_url(raw)
        parsed = urlparse(normalized)
        if parsed.scheme not in {"http", "https"}:
            return None, "Ollama 호스트는 http:// 또는 https:// 로 시작해야 합니다."
        if not parsed.hostname:
            return None, "Ollama 호스트 URL에 호스트명이 필요합니다."
        hostname = parsed.hostname.lower()
        if _is_blocked_host(hostname):
            return None, f"보안상 차단된 호스트입니다: {hostname}"
        if not allow_remote and not _is_loopback_address(hostname):
            return (
                None,
                "원격 Ollama 호스트는 기본적으로 허용되지 않습니다.\n"
                "설정에서 「원격 Ollama 호스트 허용」을 켜 주세요.",
            )
        # parsed.port는 범위 밖이면 ValueError / urlparse.port raises on out-of-range
        try:
            port = parsed.port
        except ValueError:
            return None, "포트 번호가 올바르지 않습니다. (0–65535)"
        if port is not None and not (1 <= port <= 65535):
            return None, "포트 번호가 올바르지 않습니다. (1–65535)"
        return normalized.rstrip("/"), None
    except Exception as exc:  # noqa: BLE001 - never raise into Qt slots
        return None, f"Ollama 호스트 URL이 올바르지 않습니다: {exc}"


def assert_ollama_runtime_safe(host: str, response: object | None = None) -> str | None:
    """
    원격 Ollama 요청 시점 DNS·peer 검사.
    Runtime DNS/peer checks for non-loopback Ollama hosts. Returns error or None.
    """
    from local_pixel_office.url_safety import (
        extract_response_peer_ip,
        hostname_has_blocked_onprem_ip,
        ip_is_blocked_for_onprem,
    )

    parsed = urlparse((host or "").strip())
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        return "Ollama host is missing."
    if _is_loopback_address(hostname):
        return None
    if hostname_has_blocked_onprem_ip(hostname, allow_loopback=False):
        return f"Ollama host resolved to a blocked address: {hostname}"
    if response is not None:
        peer = extract_response_peer_ip(response)
        if not peer:
            return "Ollama connection peer could not be verified."
        if ip_is_blocked_for_onprem(peer, allow_loopback=False):
            return f"Ollama connection peer is blocked: {peer}"
    return None

