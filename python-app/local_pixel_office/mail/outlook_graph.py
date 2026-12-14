"""New Outlook용 Microsoft Graph 수신함 조회 / Graph API inbox for New Outlook."""

from __future__ import annotations

import html
import json
import os
import re
import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from local_pixel_office.constants import (
    APP_DATA_DIR,
    DEFAULT_OUTLOOK_GRAPH_CLIENT_ID,
    MAIL_WATCH_FETCH_TOP,
)
from local_pixel_office.persistence import ensure_private_dir, write_text_atomically
from local_pixel_office.secure_store import (
    keychain_delete_password,
    keychain_get_password,
    keychain_set_password,
    migrate_file_secret_to_keychain,
)

OUTLOOK_GRAPH_TENANT = "common"
OUTLOOK_GRAPH_SCOPES = "Mail.Read User.Read offline_access"
OUTLOOK_GRAPH_TOKEN_FILE = APP_DATA_DIR / "outlook_graph_token.json"
OUTLOOK_GRAPH_TOKEN_KEYCHAIN_ACCOUNT = "outlook_graph_token"
OUTLOOK_GRAPH_AUTH_TIMEOUT_SEC = 300
OUTLOOK_GRAPH_POLL_INTERVAL_SEC = 5
OUTLOOK_GRAPH_TOKEN_MODE = 0o600

# 런타임 client_id 오버라이드 / Runtime client-id override from AppConfig
_client_id_override: str | None = None
_token_lock = threading.Lock()

# 하위 호환: 모듈 상수 (get_outlook_graph_client_id() 권장)
# Backward-compatible constant; prefer get_outlook_graph_client_id()
OUTLOOK_GRAPH_CLIENT_ID = DEFAULT_OUTLOOK_GRAPH_CLIENT_ID


@dataclass
class DeviceCodePrompt:
    """디바이스 코드 로그인 안내 / Device-code login prompt for the UI."""

    user_code: str
    verification_uri: str
    message: str
    device_code: str
    interval: int
    expires_in: int


def get_outlook_graph_client_id() -> str:
    """사용 중 Graph client_id / Active Graph OAuth client id."""
    if _client_id_override and _client_id_override.strip():
        return _client_id_override.strip()
    env = str(os.environ.get("OUTLOOK_GRAPH_CLIENT_ID") or "").strip()
    if env:
        return env
    return DEFAULT_OUTLOOK_GRAPH_CLIENT_ID


def set_outlook_graph_client_id(client_id: str | None) -> None:
    """설정에서 client_id 반영 / Apply client id from AppConfig."""
    global _client_id_override, OUTLOOK_GRAPH_CLIENT_ID
    cleaned = str(client_id or "").strip()
    _client_id_override = cleaned or None
    OUTLOOK_GRAPH_CLIENT_ID = get_outlook_graph_client_id()


def has_outlook_graph_token() -> bool:
    """토큰 파일·필수 필드 존재 / Token file exists with usable fields."""
    token = _load_token()
    if not token:
        return False
    return bool(
        str(token.get("refresh_token") or "").strip()
        or str(token.get("access_token") or "").strip()
    )


def is_outlook_graph_connected(*, validate: bool = False) -> bool:
    """
    Graph 연결 여부.
    Without validate: refresh/access token present.
    With validate: access token obtainable (may refresh).
    """
    if not has_outlook_graph_token():
        return False
    if not validate:
        return True
    return get_outlook_graph_access_token() is not None


def clear_outlook_graph_token() -> None:
    """Graph 토큰 삭제 / Remove stored Graph token."""
    with _token_lock:
        _clear_token_unlocked()


def _clear_token_unlocked() -> None:
    """락 보유 중 토큰 삭제 / Remove Keychain + file token while holding lock."""
    keychain_delete_password(OUTLOOK_GRAPH_TOKEN_KEYCHAIN_ACCOUNT)
    try:
        OUTLOOK_GRAPH_TOKEN_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def _load_token() -> dict[str, Any] | None:
    """
    토큰 로드 (Keychain 우선, 파일 폴백·이전).
    Load token JSON from Keychain first, migrate legacy file if needed.
    """
    raw = keychain_get_password(OUTLOOK_GRAPH_TOKEN_KEYCHAIN_ACCOUNT)
    if raw is None:
        raw = migrate_file_secret_to_keychain(
            OUTLOOK_GRAPH_TOKEN_KEYCHAIN_ACCOUNT,
            OUTLOOK_GRAPH_TOKEN_FILE,
            remove_file=True,
        )
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _token_payload_for_disk(data: dict[str, Any]) -> dict[str, Any]:
    """저장용 최소 필드 / Minimal fields persisted to Keychain/file."""
    expires_in = int(data.get("expires_in") or 3600)
    expires_at = data.get("expires_at")
    if not isinstance(expires_at, (int, float)):
        expires_at = time.time() + expires_in
    payload: dict[str, Any] = {
        "token_type": str(data.get("token_type") or "Bearer"),
        "scope": str(data.get("scope") or OUTLOOK_GRAPH_SCOPES),
        "expires_in": expires_in,
        "expires_at": float(expires_at),
        "access_token": str(data.get("access_token") or ""),
        "refresh_token": str(data.get("refresh_token") or ""),
        "saved_at": time.time(),
    }
    return payload


def _save_token(data: dict[str, Any]) -> None:
    """
    토큰 저장: Keychain 우선, 실패 시 0600 파일.
    Prefer Keychain; fall back to mode-0600 JSON file.
    """
    payload = _token_payload_for_disk(data)
    serialized = json.dumps(payload, indent=2, ensure_ascii=False)
    if keychain_set_password(OUTLOOK_GRAPH_TOKEN_KEYCHAIN_ACCOUNT, serialized):
        try:
            OUTLOOK_GRAPH_TOKEN_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        return
    ensure_private_dir(APP_DATA_DIR, mode=0o700)
    write_text_atomically(
        OUTLOOK_GRAPH_TOKEN_FILE,
        serialized,
        mode=OUTLOOK_GRAPH_TOKEN_MODE,
    )


def _token_expired(token: dict[str, Any], *, skew_sec: int = 120) -> bool:
    """액세스 토큰 만료 여부 / Whether access token is expired."""
    expires_at = token.get("expires_at")
    if isinstance(expires_at, (int, float)):
        return time.time() >= float(expires_at) - skew_sec
    saved_at = float(token.get("saved_at") or 0)
    expires_in = float(token.get("expires_in") or 0)
    if saved_at and expires_in:
        return time.time() >= saved_at + expires_in - skew_sec
    return True


def start_device_code_login() -> DeviceCodePrompt:
    """디바이스 코드 로그인 시작 / Start OAuth device-code login."""
    client_id = get_outlook_graph_client_id()
    response = requests.post(
        f"https://login.microsoftonline.com/{OUTLOOK_GRAPH_TENANT}/oauth2/v2.0/devicecode",
        data={
            "client_id": client_id,
            "scope": OUTLOOK_GRAPH_SCOPES,
        },
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()
    return DeviceCodePrompt(
        user_code=str(data.get("user_code") or ""),
        verification_uri=str(
            data.get("verification_uri")
            or data.get("verification_uri_complete")
            or "https://microsoft.com/devicelogin"
        ),
        message=str(data.get("message") or ""),
        device_code=str(data.get("device_code") or ""),
        interval=max(1, int(data.get("interval") or OUTLOOK_GRAPH_POLL_INTERVAL_SEC)),
        expires_in=max(60, int(data.get("expires_in") or OUTLOOK_GRAPH_AUTH_TIMEOUT_SEC)),
    )


def poll_device_code_login(
    prompt: DeviceCodePrompt,
    *,
    should_cancel: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """디바이스 코드 폴링 완료 / Poll until device-code auth completes."""
    deadline = time.time() + prompt.expires_in
    interval = prompt.interval
    client_id = get_outlook_graph_client_id()
    token_url = f"https://login.microsoftonline.com/{OUTLOOK_GRAPH_TENANT}/oauth2/v2.0/token"
    while time.time() < deadline:
        if should_cancel and should_cancel():
            raise RuntimeError("Microsoft 계정 로그인이 취소되었습니다.")
        response = requests.post(
            token_url,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "client_id": client_id,
                "device_code": prompt.device_code,
            },
            timeout=30,
        )
        payload = response.json()
        if response.ok and payload.get("access_token"):
            expires_in = int(payload.get("expires_in") or 3600)
            payload["expires_at"] = time.time() + expires_in
            with _token_lock:
                _save_token(payload)
            return payload
        error = str(payload.get("error") or "")
        if error in {"authorization_pending", "slow_down"}:
            if error == "slow_down":
                interval += 2
            slept = 0
            while slept < interval:
                if should_cancel and should_cancel():
                    raise RuntimeError("Microsoft 계정 로그인이 취소되었습니다.")
                chunk = min(1, interval - slept)
                time.sleep(chunk)
                slept += chunk
            continue
        if error == "authorization_declined":
            raise RuntimeError("Microsoft 계정 로그인이 거부되었습니다.")
        if error == "expired_token":
            raise RuntimeError("로그인 코드가 만료되었습니다. 다시 시도하세요.")
        raise RuntimeError(str(payload.get("error_description") or error or "login failed"))
    raise RuntimeError("Microsoft 계정 로그인 시간이 초과되었습니다.")


def refresh_outlook_graph_token() -> str | None:
    """리프레시 토큰으로 갱신 / Refresh access token when possible."""
    with _token_lock:
        token = _load_token()
        if not token:
            return None
        refresh = str(token.get("refresh_token") or "").strip()
        if not refresh:
            _clear_token_unlocked()
            return None
        # 네트워크 I/O 전에 스냅샷 / Snapshot credentials before releasing lock
        refresh_snapshot = refresh

    try:
        response = requests.post(
            f"https://login.microsoftonline.com/{OUTLOOK_GRAPH_TENANT}/oauth2/v2.0/token",
            data={
                "client_id": get_outlook_graph_client_id(),
                "grant_type": "refresh_token",
                "refresh_token": refresh_snapshot,
                "scope": OUTLOOK_GRAPH_SCOPES,
            },
            timeout=30,
        )
    except requests.RequestException:
        return None

    with _token_lock:
        # 다른 스레드가 이미 갱신했는지 확인 / Prefer a fresher token if raced
        current = _load_token()
        if current and not _token_expired(current):
            access = str(current.get("access_token") or "").strip()
            if access:
                return access
        if not response.ok:
            _clear_token_unlocked()
            return None
        payload = response.json()
        if not payload.get("access_token"):
            _clear_token_unlocked()
            return None
        if not payload.get("refresh_token"):
            payload["refresh_token"] = refresh_snapshot
        expires_in = int(payload.get("expires_in") or 3600)
        payload["expires_at"] = time.time() + expires_in
        _save_token(payload)
        return str(payload["access_token"])


def get_outlook_graph_access_token() -> str | None:
    """유효한 액세스 토큰 / Valid Graph access token or None."""
    with _token_lock:
        token = _load_token()
        if not token:
            return None
        access = str(token.get("access_token") or "").strip()
        if access and not _token_expired(token):
            return access
    return refresh_outlook_graph_token()


def complete_device_code_login_with_browser() -> None:
    """브라우저 안내 후 폴링 / Open browser and poll for device-code completion."""
    prompt = start_device_code_login()
    try:
        webbrowser.open(prompt.verification_uri)
    except Exception:
        pass
    poll_device_code_login(prompt)


def _strip_html(raw: str) -> str:
    """HTML 본문 정리 / Convert HTML mail body to plain text."""
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _graph_item_to_dict(
    item: dict[str, Any],
    *,
    max_body_chars: int,
    prefer_preview: bool = False,
) -> dict[str, str]:
    """Graph message JSON → 공통 dict / Map Graph message to shared dict."""
    sender_obj = ((item.get("from") or {}).get("emailAddress") or {})
    sender = sender_obj.get("address") or sender_obj.get("name") or ""
    body_obj = item.get("body") or {}
    if prefer_preview:
        body = str(item.get("bodyPreview") or body_obj.get("content") or "")
    else:
        body = str(body_obj.get("content") or item.get("bodyPreview") or "")
    if str(body_obj.get("contentType") or "").lower() == "html" and not prefer_preview:
        body = _strip_html(body)
    elif prefer_preview:
        body = html.unescape(body)
    body = body.strip()
    if len(body) > max_body_chars:
        body = body[:max_body_chars] + "\n...[truncated]"
    return {
        "id": str(item.get("id") or ""),
        "subject": str(item.get("subject") or "(제목 없음)"),
        "sender": str(sender or "(보낸 사람 없음)"),
        "date_received": str(item.get("receivedDateTime") or ""),
        "account": "Microsoft Graph / New Outlook",
        "body": body,
    }


def _graph_get_messages(url: str) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Graph messages GET + 401 retry / Fetch messages with token refresh on 401."""
    access = get_outlook_graph_access_token()
    if not access:
        return None, (
            "New Outlook 메일을 읽으려면 Microsoft 계정 연결이 필요합니다. "
            "설정에서 「Microsoft 계정 연결」을 실행하세요."
        )
    response = requests.get(
        url,
        headers={"Authorization": f"Bearer {access}"},
        timeout=30,
    )
    if response.status_code == 401:
        access = refresh_outlook_graph_token()
        if not access:
            return None, "Microsoft 로그인이 만료되었습니다. 설정에서 다시 연결하세요."
        response = requests.get(
            url,
            headers={"Authorization": f"Bearer {access}"},
            timeout=30,
        )
    if not response.ok:
        return None, f"Microsoft Graph 조회 실패: HTTP {response.status_code}"
    items = response.json().get("value") or []
    if not isinstance(items, list):
        return None, "Microsoft Graph 응답 형식이 올바르지 않습니다."
    return items, None


def _graph_get_json(url: str) -> tuple[dict[str, Any] | None, str | None]:
    """Graph 단건 JSON GET + 401 retry / Fetch one Graph JSON object with 401 retry."""
    access = get_outlook_graph_access_token()
    if not access:
        return None, (
            "New Outlook 메일을 읽으려면 Microsoft 계정 연결이 필요합니다. "
            "설정에서 「Microsoft 계정 연결」을 실행하세요."
        )
    response = requests.get(
        url,
        headers={"Authorization": f"Bearer {access}"},
        timeout=30,
    )
    if response.status_code == 401:
        access = refresh_outlook_graph_token()
        if not access:
            return None, "Microsoft 로그인이 만료되었습니다. 설정에서 다시 연결하세요."
        response = requests.get(
            url,
            headers={"Authorization": f"Bearer {access}"},
            timeout=30,
        )
    if response.status_code == 404:
        return None, "메시지를 찾을 수 없습니다."
    if not response.ok:
        return None, f"Microsoft Graph 조회 실패: HTTP {response.status_code}"
    payload = response.json()
    if not isinstance(payload, dict):
        return None, "Microsoft Graph 응답 형식이 올바르지 않습니다."
    return payload, None


def fetch_latest_inbox_via_graph(
    *,
    max_body_chars: int = 6_000,
) -> tuple[dict[str, str] | None, str | None]:
    """
    Graph API로 받은편지함 최신 메일.
    Fetch newest inbox message via Microsoft Graph.
    """
    url = (
        "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages"
        "?$top=1"
        "&$orderby=receivedDateTime desc"
        "&$select=id,subject,from,receivedDateTime,bodyPreview,body"
    )
    items, error = _graph_get_messages(url)
    if error:
        return None, error
    assert items is not None
    if not items:
        return None, "EMPTY"
    return _graph_item_to_dict(items[0], max_body_chars=max_body_chars), None


def fetch_recent_inbox_via_graph(
    *,
    top: int = MAIL_WATCH_FETCH_TOP,
    max_body_chars: int = 1_500,
) -> tuple[list[dict[str, str]] | None, str | None]:
    """
    Graph로 최근 N통 (감시용, bodyPreview 우선).
    Fetch recent N inbox messages for watch polling (preview-first).
    Returns newest-first list.
    """
    count = max(1, min(int(top), 50))
    url = (
        "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages"
        f"?$top={count}"
        "&$orderby=receivedDateTime desc"
        "&$select=id,subject,from,receivedDateTime,bodyPreview"
    )
    items, error = _graph_get_messages(url)
    if error:
        return None, error
    assert items is not None
    if not items:
        return None, "EMPTY"
    return [
        _graph_item_to_dict(item, max_body_chars=max_body_chars, prefer_preview=True)
        for item in items
    ], None


def fetch_inbox_message_by_id(
    message_id: str,
    *,
    max_body_chars: int = 6_000,
) -> tuple[dict[str, str] | None, str | None]:
    """
    Graph message id로 full body 단건 조회.
    Fetch one message by id including full body (for watch enrich).
    """
    mid = str(message_id or "").strip()
    if not mid:
        return None, "message id required"
    url = (
        f"https://graph.microsoft.com/v1.0/me/messages/{quote(mid, safe='')}"
        "?$select=id,subject,from,receivedDateTime,bodyPreview,body"
    )
    item, error = _graph_get_json(url)
    if error:
        return None, error
    assert item is not None
    return _graph_item_to_dict(item, max_body_chars=max_body_chars), None


def token_file_path() -> Path:
    """토큰 파일 경로 / Graph token file path."""
    return OUTLOOK_GRAPH_TOKEN_FILE
