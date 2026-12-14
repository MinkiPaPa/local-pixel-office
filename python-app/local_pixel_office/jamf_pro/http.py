"""Jamf Pro HTTP·리다이렉트 안전 헬퍼 / Jamf Pro HTTP and redirect safety helpers."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

from local_pixel_office.constants import JAMF_PRO_MAX_REDIRECTS
from local_pixel_office.jamf_pro.errors import JamfProError

logger = logging.getLogger(__name__)


def _origin_host_port(url: str) -> tuple[str, int]:
    """origin 호스트·포트 / Hostname and effective port for an origin URL."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.port:
        port = parsed.port
    elif parsed.scheme == "https":
        port = 443
    else:
        port = 80
    return host, port


def _assert_jamf_request_url(base_url: str, request_url: str) -> None:
    """
    요청 URL이 설정 origin과 같은 https 호스트인지 검사.
    Reject hops that leave the configured Jamf origin (do not use origin-only URL validator).
    """
    # 테스트가 client.hostname_has_blocked_onprem_ip 를 패치하므로 client 경유
    # Resolve via client so unittest.mock.patch on client.* still applies
    from local_pixel_office.jamf_pro import client as jamf_client

    parsed = urlparse(request_url)
    if parsed.scheme != "https":
        raise JamfProError("Jamf Pro redirect must use https.")
    if parsed.username or parsed.password:
        raise JamfProError("Jamf Pro redirect must not include credentials.")
    expected_host, expected_port = _origin_host_port(base_url)
    actual_host, actual_port = _origin_host_port(request_url)
    if not expected_host or actual_host != expected_host or actual_port != expected_port:
        raise JamfProError("Jamf Pro request redirected to an unexpected host.")
    if jamf_client.hostname_has_blocked_onprem_ip(actual_host, allow_loopback=False):
        raise JamfProError(f"Jamf Pro host resolved to a blocked address: {actual_host}")


def _assert_same_origin(base_url: str, response: requests.Response) -> None:
    """동일 origin HTTPS 유지. 차단 peer는 읽힌 경우에만 거부.
    Keep the https origin. Reject a blocked peer only when the socket IP is
    actually available. urllib3 often returns the connection to the pool
    before callers can read sock; missing peer is then an instrumentation
    gap, not a credential or TLS failure. HTTPS hostname verification plus
    per-hop DNS checks already ran in _assert_jamf_request_url.
    """
    # peer/IP 헬퍼는 client 네임스페이스에서 조회 (패치 호환)
    # Look up peer/IP helpers on client so patches on client.* work
    from local_pixel_office.jamf_pro import client as jamf_client

    _assert_jamf_request_url(base_url, str(response.url))
    peer = jamf_client.extract_response_peer_ip(response)
    if not peer:
        logger.debug(
            "Jamf Pro peer IP was not available on the response; "
            "relying on HTTPS origin and DNS checks."
        )
        return
    if peer in jamf_client.BLOCKED_IPS or jamf_client.ip_is_blocked_for_onprem(
        peer, allow_loopback=False
    ):
        raise JamfProError("Jamf Pro connection peer is blocked.")


def _is_http_redirect(response: requests.Response) -> bool:
    """리다이렉트 응답 여부 / Whether the response is an HTTP redirect."""
    if getattr(response, "is_redirect", False):
        return True
    return response.status_code in {301, 302, 303, 307, 308}


def _follow_jamf_http(
    http: Any,
    method: str,
    url: str,
    *,
    base_url: str,
    **kwargs: Any,
) -> requests.Response:
    """
    동일 origin https hop만 수동 follow.
    Follow redirects only to the same https origin; re-check host/port/DNS/peer each hop.
    """
    current_method = method.upper()
    current_url = url
    kwargs = dict(kwargs)
    kwargs["allow_redirects"] = False
    for hop in range(JAMF_PRO_MAX_REDIRECTS + 1):
        _assert_jamf_request_url(base_url, current_url)
        if current_method == "POST":
            response = http.post(current_url, **kwargs)
        else:
            response = http.get(current_url, **kwargs)
        _assert_same_origin(base_url, response)
        if not _is_http_redirect(response):
            return response
        headers = getattr(response, "headers", {}) or {}
        location = str(headers.get("Location") or headers.get("location") or "").strip()
        try:
            response.close()
        except Exception:
            pass
        if not location:
            raise JamfProError("Jamf Pro redirect without Location header.")
        if hop >= JAMF_PRO_MAX_REDIRECTS:
            raise JamfProError("Jamf Pro request redirected too many times.")
        next_url = urljoin(current_url, location)
        _assert_jamf_request_url(base_url, next_url)
        if response.status_code in {301, 302, 303}:
            current_method = "GET"
            kwargs.pop("data", None)
            kwargs.pop("json", None)
            kwargs.pop("files", None)
        current_url = next_url
    raise JamfProError("Jamf Pro request redirected too many times.")


def _http_client(session: requests.Session | None):
    """세션이면 peer 캡처 어댑터를 장착, 없으면 모듈 requests.
    Mount the peer-capture adapter on a Session. Tests patch the module-level
    requests API, so session=None still returns the requests module.
    """
    # 반드시 client.requests 를 반환해야 client.requests.get/post 패치가 동작함
    # Must return client.requests so unittest.mock.patch on client.requests works
    from local_pixel_office.jamf_pro import client as jamf_client

    if session is None:
        return jamf_client.requests
    jamf_client.ensure_peer_capture_adapter(session)
    return session
