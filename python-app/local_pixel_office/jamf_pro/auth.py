"""Jamf Pro 인증·토큰·준비 상태 / Jamf Pro auth, token cache, and readiness."""

from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any

import requests

from local_pixel_office.config import AppConfig
from local_pixel_office.constants import JAMF_PRO_TIMEOUT_SEC
from local_pixel_office.jamf_pro.errors import JamfProError
from local_pixel_office.jamf_pro.http import _follow_jamf_http
from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url

# 프로세스 내 토큰 캐시 / In-process bearer token cache
_token: str | None = None
_token_expires_at: float = 0.0
_use_basic_fallback: bool = False
_token_lock = threading.RLock()


def reset_token_cache() -> None:
    """테스트용 토큰 캐시 초기화 / Clear in-process bearer token cache."""
    global _token, _token_expires_at, _use_basic_fallback
    with _token_lock:
        _token = None
        _token_expires_at = 0.0
        _use_basic_fallback = False


def _parse_token_expiry(payload: dict[str, Any]) -> float:
    """토큰 만료 epoch / Parse token expiry to epoch seconds."""
    raw = str(payload.get("expires") or payload.get("expires_at") or "").strip()
    if not raw:
        return time.time() + 20 * 60
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return parsed.timestamp()
    except ValueError:
        return time.time() + 20 * 60


def _request_token(
    base_url: str,
    username: str,
    password: str,
    *,
    session: requests.Session | None = None,
) -> str:
    """Bearer 토큰 발급 / Request Jamf Pro API bearer token."""
    global _use_basic_fallback
    # assert / _http_client 는 client 경유 (패치 호환)
    # Resolve assert/_http_client via client for patch compatibility
    from local_pixel_office.jamf_pro import client as jamf_client

    host_error = jamf_client.assert_jamf_pro_runtime_host(base_url)
    if host_error:
        raise JamfProError(host_error)
    response = _follow_jamf_http(
        jamf_client._http_client(session),
        "POST",
        f"{base_url}/api/v1/auth/token",
        base_url=base_url,
        auth=(username, password),
        headers={"Accept": "application/json"},
        timeout=JAMF_PRO_TIMEOUT_SEC,
    )
    if response.status_code == 404:
        with _token_lock:
            _use_basic_fallback = True
        raise JamfProError("token_endpoint_missing")
    if response.status_code in {401, 403}:
        raise JamfProError("Jamf Pro authentication failed. Check username and password.")
    if not response.ok:
        raise JamfProError(f"Jamf Pro token request failed (HTTP {response.status_code}).")
    try:
        payload = response.json()
    except ValueError as exc:
        raise JamfProError("Jamf Pro token response was not JSON.") from exc
    token = str(payload.get("token") or "").strip()
    if not token:
        raise JamfProError("Jamf Pro token response was empty.")
    global _token, _token_expires_at
    with _token_lock:
        _token = token
        _token_expires_at = _parse_token_expiry(payload)
        _use_basic_fallback = False
    return token


def _auth_headers(base_url: str, username: str, password: str, *, force: bool = False) -> dict[str, str]:
    """요청 인증 헤더 / Build Authorization headers, preferring bearer token."""
    global _token, _token_expires_at, _use_basic_fallback
    headers = {"Accept": "application/json"}
    with _token_lock:
        if _use_basic_fallback:
            return headers
        now = time.time()
        needs_refresh = force or not _token or now >= (_token_expires_at - 30)
        cached = _token
    if needs_refresh:
        try:
            _request_token(base_url, username, password)
        except JamfProError as exc:
            if str(exc) == "token_endpoint_missing":
                return headers
            # 토큰 발급 실패 시 Classic Basic Auth 시도 / Try basic auth when bearer issuance fails
            if "authentication failed" in str(exc).lower():
                with _token_lock:
                    _use_basic_fallback = True
                return headers
            raise
        with _token_lock:
            cached = _token
            if _use_basic_fallback:
                return {"Accept": "application/json"}
    if cached:
        headers["Authorization"] = f"Bearer {cached}"
    return headers


def _perform_authenticated_get(
    url: str,
    *,
    base_url: str,
    username: str,
    password: str,
    params: dict[str, Any] | None = None,
    session: requests.Session | None = None,
) -> requests.Response:
    """
    Jamf GET + 인증 폴백 (Bearer → Basic).
    Perform GET with bearer token, then fall back to Classic basic auth on 401/403.
    """
    # _auth_headers / _http_client / assert 는 client 패치 경로 사용
    # Use client module attributes so patches on client.* apply
    from local_pixel_office.jamf_pro import client as jamf_client

    host_error = jamf_client.assert_jamf_pro_runtime_host(base_url)
    if host_error:
        raise JamfProError(host_error)
    headers = jamf_client._auth_headers(base_url, username, password)
    auth = None
    if "Authorization" not in headers:
        auth = (username, password)
    http = jamf_client._http_client(session)
    response = _follow_jamf_http(
        http,
        "GET",
        url,
        base_url=base_url,
        headers=headers,
        auth=auth,
        params=params,
        timeout=JAMF_PRO_TIMEOUT_SEC,
    )
    if response.status_code in {401, 403} and auth is None:
        # Bearer 거부 시 Classic Basic Auth 재시도 / Retry with basic auth when bearer fails
        global _token, _use_basic_fallback
        with _token_lock:
            _token = None
            _use_basic_fallback = True
        response = _follow_jamf_http(
            http,
            "GET",
            url,
            base_url=base_url,
            headers={"Accept": "application/json"},
            auth=(username, password),
            params=params,
            timeout=JAMF_PRO_TIMEOUT_SEC,
        )
    return response


def jamf_pro_is_ready(config: AppConfig | None = None) -> tuple[bool, str]:
    """
    Jamf Pro MCP 사용 가능 여부.
    Whether Jamf Pro URL, username, password, and user ack are present.
    """
    # 비밀번호 존재 여부는 client 경유 (패치 호환)
    # Password presence via client so patches on client.has_jamf_pro_password work
    from local_pixel_office.jamf_pro import client as jamf_client

    cfg = config or AppConfig.load()
    if not cfg.jamf_pro_ack:
        return False, (
            "Jamf Pro MCP is blocked until you acknowledge the connection warning "
            "in MCP settings."
        )
    url, error = validate_jamf_pro_url(cfg.jamf_pro_url)
    if error or not url:
        return False, error or "Jamf Pro URL is not configured."
    if not str(cfg.jamf_pro_username or "").strip():
        return False, "Jamf Pro username is not configured."
    # 설정 URL 기준으로 비밀번호 바인딩 확인 / Check password bound to this config URL
    if not jamf_client.has_jamf_pro_password(for_url=url):
        return False, "Jamf Pro password is not stored. Save it in MCP settings."
    return True, url


def jamf_pro_connection_info(config: AppConfig | None = None) -> str:
    """
    로컬 Jamf Pro 연결 설정 (API 호출 없음).
    Return saved Jamf Pro URL/credentials status without calling Jamf Pro.
    """
    from local_pixel_office.jamf_pro import client as jamf_client

    cfg = config or AppConfig.load()
    url, url_error = validate_jamf_pro_url(cfg.jamf_pro_url)
    username = str(cfg.jamf_pro_username or "").strip()
    ready, ready_note = jamf_pro_is_ready(cfg)
    lines = [
        f"jamf_pro_url: {url or '(not configured)'}",
        f"username: {username or '(not configured)'}",
        f"password_stored: {jamf_client.has_jamf_pro_password(for_url=url or None)}",
        f"read_only_ack: {bool(cfg.jamf_pro_ack)}",
        f"ready_for_api_calls: {ready}",
    ]
    if url_error:
        lines.append(f"url_error: {url_error}")
    if not ready:
        lines.append(f"ready_note: {ready_note}")
    lines.append(
        "note: This tool reads Local Pixel Office settings only. "
        "Use jamf_pro_health to verify live API authentication."
    )
    return "\n".join(lines)


# MCP 도구명과 동일한 별칭 / Alias matching the MCP tool name
get_jamf_pro_connection_info = jamf_pro_connection_info


def _get_json(
    path: str,
    *,
    params: dict[str, Any] | None = None,
    config: AppConfig | None = None,
) -> Any:
    """Classic/Pro GET JSON / Perform a read-only GET against the configured Jamf Pro."""
    from local_pixel_office.jamf_pro import client as jamf_client

    cfg = config or AppConfig.load()
    ready, detail = jamf_pro_is_ready(cfg)
    if not ready:
        raise JamfProError(detail)
    base_url = detail
    username = str(cfg.jamf_pro_username).strip()
    password = jamf_client.get_jamf_pro_password() or ""
    url = f"{base_url}{path}"
    response = jamf_client._perform_authenticated_get(
        url,
        base_url=base_url,
        username=username,
        password=password,
        params=params,
    )
    if response.status_code == 401:
        raise JamfProError(
            "Jamf Pro authentication failed (HTTP 401). Use a Jamf Pro API account "
            "(not SSO login), re-save the password in MCP settings, and run "
            "'Jamf Pro login test'. Check username, password, and URL origin."
        )
    if response.status_code == 403:
        raise JamfProError(
            f"Jamf Pro denied access to {path} (HTTP 403). Authentication may have "
            "succeeded, but this API account lacks read privilege for the resource. "
            "In Jamf Pro, grant the API role read access to Configuration Profiles."
        )
    if response.status_code == 404:
        raise JamfProError(f"Jamf Pro object not found: {path}")
    if not response.ok:
        raise JamfProError(f"Jamf Pro request failed (HTTP {response.status_code}).")
    try:
        return response.json()
    except ValueError as exc:
        raise JamfProError("Jamf Pro response was not JSON.") from exc


def jamf_pro_health(config: AppConfig | None = None) -> str:
    """연결 상태 확인 / Check Jamf Pro credentials and API reachability."""
    from local_pixel_office.jamf_pro import client as jamf_client

    cfg = config or AppConfig.load()
    info = jamf_pro_connection_info(cfg)
    ready, detail = jamf_pro_is_ready(cfg)
    if not ready:
        return info + f"\napi_status: skipped\napi_error: {detail}"
    try:
        payload = jamf_client._get_json("/JSSResource/computers", config=cfg)
    except (JamfProError, requests.RequestException) as exc:
        return info + f"\napi_status: failed\napi_error: {exc}"
    computers = payload.get("computers") if isinstance(payload, dict) else None
    count = len(computers) if isinstance(computers, list) else "?"
    return (
        info
        + "\n"
        + f"api_status: ok\n"
        f"computers_listed: {count}\n"
        f"mode: read-only GET"
    )


def jamf_pro_test_login(
    url: str,
    username: str,
    password: str,
    *,
    session: requests.Session | None = None,
) -> str:
    """
    저장 없이 로그인 검증 (설정 UI용).
    Validate Jamf Pro credentials without persisting them.
    """
    from local_pixel_office.jamf_pro import client as jamf_client

    cleaned, error = validate_jamf_pro_url(url)
    if error or not cleaned:
        return f"Error: {error or 'Jamf Pro URL is invalid.'}"
    user = (username or "").strip()
    secret = (password or "").strip()
    if not user or not secret:
        return "Error: username and password are required."
    reset_token_cache()
    try:
        try:
            _request_token(cleaned, user, secret, session=session)
        except JamfProError as exc:
            if str(exc) not in {"token_endpoint_missing"} and (
                "authentication failed" not in str(exc).lower()
            ):
                return f"Error: {exc}"
        response = jamf_client._perform_authenticated_get(
            f"{cleaned}/JSSResource/computers",
            base_url=cleaned,
            username=user,
            password=secret,
            session=session,
        )
        if response.status_code in {401, 403}:
            return (
                "Error: Jamf Pro authentication failed. Use a Jamf Pro API account "
                "(not SSO login), verify username/password, and confirm the URL origin."
            )
        if not response.ok:
            return f"Error: Jamf Pro request failed (HTTP {response.status_code})."
        payload = response.json()
        computers = payload.get("computers") if isinstance(payload, dict) else None
        count = len(computers) if isinstance(computers, list) else "?"
        return (
            f"jamf_pro_url: {cleaned}\n"
            f"username: {user}\n"
            f"mode: read-only GET\n"
            f"computers_listed: {count}\n"
            "ok: true"
        )
    except (JamfProError, requests.RequestException, ValueError) as exc:
        return f"Error: {exc}"
