"""공개 URL 안전성 검증 / Public URL safety checks (SSRF guard)."""

from __future__ import annotations

import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse

from requests.adapters import HTTPAdapter
from requests.sessions import Session

# requests.Response에 기록한 peer IP 속성명
# Attribute name used to stamp the remote peer IP onto a requests.Response
RESPONSE_PEER_ATTR = "_lpo_peer_ip"

# 항상 차단할 호스트 / Always-blocked hostnames
BLOCKED_HOSTNAMES = frozenset({
    "localhost",
    "metadata.google.internal",
    "metadata.goog",
})

# 항상 차단할 IP / Always-blocked literal IPs
BLOCKED_IPS = frozenset({
    "169.254.169.254",
    "0.0.0.0",
    "::",
})


def _is_unsafe_ip(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """비공개·특수 IP 여부 / Whether IP is private, loopback, link-local, or reserved."""
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or str(address) in BLOCKED_IPS
    )


def _hostname_is_blocked(hostname: str) -> bool:
    """호스트명 차단 여부 / Whether hostname itself is blocked."""
    lowered = hostname.lower().rstrip(".")
    if lowered in BLOCKED_HOSTNAMES or lowered in BLOCKED_IPS:
        return True
    if lowered.endswith(".local") or lowered.endswith(".internal"):
        return True
    try:
        address = ipaddress.ip_address(lowered)
    except ValueError:
        return False
    return _is_unsafe_ip(address)


def _resolved_ips_are_safe(hostname: str) -> bool:
    """DNS 해석 후 IP 검사 / Resolve hostname and reject unsafe addresses."""
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        # 해석 실패는 차단 / Fail closed on DNS errors
        return False
    if not infos:
        return False
    for info in infos:
        ip_text = info[4][0]
        try:
            address = ipaddress.ip_address(ip_text)
        except ValueError:
            return False
        if _is_unsafe_ip(address):
            return False
    return True


def peer_ip_is_safe(peer_ip: str | None) -> bool:
    """연결 peer IP 안전 여부 / Whether connected peer IP is publicly safe."""
    if not peer_ip:
        return False
    try:
        address = ipaddress.ip_address(peer_ip)
    except ValueError:
        return False
    return not _is_unsafe_ip(address)


def _normalize_peer_ip(peer: object) -> str | None:
    """getpeername 결과를 IPv4/IPv6 문자열로 정규화.
    Normalize a getpeername() value to a comparable IP string.
    """
    if isinstance(peer, tuple) and peer:
        text = str(peer[0]).strip()
    elif isinstance(peer, str):
        text = peer.strip()
    else:
        return None
    if not text:
        return None
    text = text.split("%", 1)[0]
    if text.lower().startswith("::ffff:"):
        text = text[7:]
    return text


def _socket_peer_ip(sock: object) -> str | None:
    """SSLTransport/SSLSocket 래퍼를 풀어 peer IP를 읽음.
    Walk TLS wrappers (SSLSocket, SSLTransport) until getpeername() works.
    """
    seen: set[int] = set()
    current: object | None = sock
    while current is not None:
        ident = id(current)
        if ident in seen:
            break
        seen.add(ident)
        getter = getattr(current, "getpeername", None)
        if callable(getter):
            try:
                normalized = _normalize_peer_ip(getter())
            except (OSError, TypeError, ValueError):
                normalized = None
            if normalized:
                return normalized
        current = (
            getattr(current, "socket", None)
            or getattr(current, "_sock", None)
            or getattr(current, "sock", None)
        )
    return None


def _peer_from_http_connection(conn: object | None) -> str | None:
    """urllib3 커넥션 객체에서 peer IP 추출.
    Extract the remote peer IP from a urllib3 HTTP(S) connection.
    """
    if conn is None:
        return None
    return _socket_peer_ip(getattr(conn, "sock", None) or getattr(conn, "socket", None))


def extract_response_peer_ip(response: object) -> str | None:
    """
    requests Response에서 peer IP 추출.
    Extract remote peer IP from a requests Response (best-effort).

    urllib3는 본문을 읽은 뒤 소켓을 풀에 반환하므로 connection.sock이 사라질 수 있다.
    After urllib3 preloads the body it returns the socket to the pool, so sock
    is often gone. Prefer a value stamped by PeerCaptureHTTPAdapter.
    """
    stamped = getattr(response, RESPONSE_PEER_ATTR, None)
    if isinstance(stamped, str) and stamped.strip():
        return _normalize_peer_ip(stamped)

    try:
        raw = getattr(response, "raw", None)
        if raw is None:
            return None
        conn = getattr(raw, "_connection", None) or getattr(raw, "connection", None)
        peer = _peer_from_http_connection(conn)
        if peer:
            return peer
        return _socket_peer_ip(getattr(raw, "sock", None))
    except (OSError, AttributeError, TypeError, ValueError):
        return None


class PeerCaptureHTTPAdapter(HTTPAdapter):
    """본문 preload 전에 peer IP를 Response에 기록.
    Stamp the remote peer IP before urllib3 returns the socket to the pool.
    """

    def build_response(self, req: Any, resp: Any) -> Any:
        response = super().build_response(req, resp)
        peer = _peer_from_http_connection(
            getattr(resp, "_connection", None) or getattr(resp, "connection", None)
        )
        if peer:
            setattr(response, RESPONSE_PEER_ATTR, peer)
        return response


def ensure_peer_capture_adapter(session: Session) -> None:
    """세션에 peer 캡처 어댑터를 한 번만 장착.
    Mount the peer-capture adapter once so later requests keep the connection pool.
    """
    current = session.get_adapter("https://")
    if isinstance(current, PeerCaptureHTTPAdapter):
        return
    adapter = PeerCaptureHTTPAdapter()
    session.mount("https://", adapter)
    session.mount("http://", adapter)


def extract_httpx_response_peer_ip(response: object) -> str | None:
    """
    httpx Response에서 peer IP 추출.
    Extract remote peer IP from an httpx Response (best-effort).
    """
    try:
        extensions = getattr(response, "extensions", None) or {}
        stream = extensions.get("network_stream")
        if stream is None:
            stream = extensions.get("stream")
        extra = getattr(stream, "get_extra_info", None) if stream is not None else None
        peer = None
        if callable(extra):
            peer = extra("peername") or extra("server_addr")
        if peer is None and callable(extra):
            sock = extra("socket")
            if sock is not None and hasattr(sock, "getpeername"):
                peer = sock.getpeername()
        if isinstance(peer, tuple) and peer:
            return str(peer[0])
        if isinstance(peer, str) and peer:
            return peer
    except (OSError, AttributeError, TypeError, ValueError):
        return None
    return None


def validate_public_http_url(url: str) -> tuple[str | None, str | None]:
    """공개 HTTP(S) URL 검증 / Validate URL is http(s) and not an SSRF target."""
    cleaned = (url or "").strip()
    if not cleaned:
        return None, "URL is empty."
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        return None, "Only http:// and https:// URLs are allowed."
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        return None, "URL hostname is required."
    if _hostname_is_blocked(hostname):
        return None, f"Blocked host: {hostname}"
    if not _resolved_ips_are_safe(hostname):
        return None, f"Blocked or unresolvable host: {hostname}"
    return cleaned, None


def is_safe_public_http_url(url: str) -> bool:
    """공개 URL 여부 / Whether URL passes SSRF checks."""
    safe_url, error = validate_public_http_url(url)
    return safe_url is not None and error is None


def ip_is_blocked_for_onprem(ip_text: str, *, allow_loopback: bool = False) -> bool:
    """
    온프레미스 서비스용 IP 차단 (RFC1918은 허용).
    Block metadata/link-local/reserved IPs; allow private LAN. Loopback optional.
    """
    cleaned = (ip_text or "").strip().split("%", 1)[0]
    if cleaned.startswith("::ffff:"):
        cleaned = cleaned[7:]
    try:
        address = ipaddress.ip_address(cleaned)
    except ValueError:
        return True
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    if address.is_loopback:
        return not allow_loopback
    return bool(
        address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or str(address) in BLOCKED_IPS
    )


def hostname_has_blocked_onprem_ip(
    hostname: str,
    *,
    allow_loopback: bool = False,
) -> bool:
    """
    DNS 결과가 온프레미스 차단 IP인지 (요청 시점, fail-closed).
    True when DNS yields a blocked on-prem IP, or resolution fails.
    """
    host = (hostname or "").strip().lower().rstrip(".")
    if not host:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return ip_is_blocked_for_onprem(str(address), allow_loopback=allow_loopback)
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True
    if not infos:
        return True
    for info in infos:
        ip_text = str(info[4][0])
        if ip_is_blocked_for_onprem(ip_text, allow_loopback=allow_loopback):
            return True
    return False
