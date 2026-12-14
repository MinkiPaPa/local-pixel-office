"""Jamf Pro 비밀번호 Keychain 저장 / Jamf Pro password Keychain storage."""

from __future__ import annotations

import hashlib
import os

from local_pixel_office.constants import (
    JAMF_PRO_ENV_PASSWORD,
    JAMF_PRO_ENV_URL,
    JAMF_PRO_ENV_USERNAME,
    JAMF_PRO_PASSWORD_FILE,
    JAMF_PRO_PASSWORD_KEYCHAIN_ACCOUNT,
    JAMF_PRO_PASSWORD_ORIGIN_FILE,
)
from local_pixel_office.secure_store import (
    keychain_delete_password,
    keychain_get_password,
    keychain_set_password,
    migrate_file_secret_to_keychain,
)


def _injected_jamf_pro_password() -> str | None:
    """
    env 비밀번호는 URL origin이 현재 설정과 같을 때만 허용한다.
    Honor env-injected password only when the env URL matches the current origin.
    """
    raw = os.environ.get(JAMF_PRO_ENV_PASSWORD, "").strip()
    if not raw:
        return None
    env_url = os.environ.get(JAMF_PRO_ENV_URL, "").strip()
    if not env_url:
        return None
    from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url

    cleaned, error = validate_jamf_pro_url(env_url)
    if error or not cleaned:
        return None
    current = _current_jamf_url()
    if not current or cleaned != current:
        return None
    return raw


def _password_origin_path():
    """비밀번호 바인딩 URL 파일 / File recording the URL bound to the stored password."""
    return JAMF_PRO_PASSWORD_ORIGIN_FILE


def _read_password_origin() -> str:
    """저장된 비밀번호 바인딩 URL / Read the URL the password is bound to."""
    try:
        return _password_origin_path().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _write_password_origin(url: str) -> None:
    """비밀번호 바인딩 URL 기록 / Persist the URL bound to the stored password."""
    path = _password_origin_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(url, encoding="utf-8")
        path.chmod(0o600)
    except OSError:
        pass


def _clear_password_origin() -> None:
    """비밀번호 바인딩 URL 삭제 / Delete the password origin marker."""
    try:
        _password_origin_path().unlink(missing_ok=True)
    except OSError:
        pass


def _current_jamf_url() -> str:
    """현재 설정의 Jamf URL / Current validated Jamf Pro URL from config."""
    from local_pixel_office.config import AppConfig
    from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url

    cleaned, error = validate_jamf_pro_url(AppConfig.load().jamf_pro_url)
    if error or not cleaned:
        return ""
    return cleaned


def _resolved_jamf_url(for_url: str | None = None) -> str:
    """검사에 쓸 Jamf URL / Resolve validated URL for password binding checks."""
    if for_url is not None:
        from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url

        cleaned, error = validate_jamf_pro_url(str(for_url or "").strip())
        if error or not cleaned:
            return ""
        return cleaned
    return _current_jamf_url()


def get_jamf_pro_password(*, for_url: str | None = None) -> str | None:
    """
    Jamf Pro 비밀번호 조회.
    Load Jamf Pro password from env, Keychain, or file when bound to for_url/config URL.
    """
    injected = _injected_jamf_pro_password()
    if injected and for_url is None:
        return injected
    current = _resolved_jamf_url(for_url)
    origin = _read_password_origin()
    # origin이 없거나 URL이 다르면 저장 비밀을 반환하지 않음
    # Never auto-bind or return a secret that is not explicitly bound to this URL
    if not origin or not current or origin != current:
        return None
    raw = keychain_get_password(JAMF_PRO_PASSWORD_KEYCHAIN_ACCOUNT)
    if not raw:
        raw = migrate_file_secret_to_keychain(
            JAMF_PRO_PASSWORD_KEYCHAIN_ACCOUNT,
            JAMF_PRO_PASSWORD_FILE,
        )
    return raw


def has_jamf_pro_password(*, for_url: str | None = None) -> bool:
    """저장된 비밀번호 여부 / Whether a Jamf Pro password is stored for the URL."""
    secret = get_jamf_pro_password(for_url=for_url)
    return bool(secret and secret.strip())


def set_jamf_pro_password(password: str, *, bound_url: str | None = None) -> bool:
    """Jamf Pro 비밀번호 저장 / Store Jamf Pro password in Keychain."""
    secret = (password or "").strip()
    if not secret:
        return False
    stored = False
    if keychain_set_password(JAMF_PRO_PASSWORD_KEYCHAIN_ACCOUNT, secret):
        try:
            JAMF_PRO_PASSWORD_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        stored = True
    else:
        # Keychain 실패 시 0600 파일 폴백 / Fall back to mode-0600 file
        try:
            JAMF_PRO_PASSWORD_FILE.parent.mkdir(parents=True, exist_ok=True)
            JAMF_PRO_PASSWORD_FILE.write_text(secret, encoding="utf-8")
            JAMF_PRO_PASSWORD_FILE.chmod(0o600)
            stored = True
        except OSError:
            return False
    origin = (bound_url or "").strip() or _current_jamf_url()
    if origin:
        _write_password_origin(origin)
    return stored


def clear_jamf_pro_password() -> None:
    """Jamf Pro 비밀번호 삭제 / Delete stored Jamf Pro password."""
    keychain_delete_password(JAMF_PRO_PASSWORD_KEYCHAIN_ACCOUNT)
    try:
        JAMF_PRO_PASSWORD_FILE.unlink(missing_ok=True)
    except OSError:
        pass
    _clear_password_origin()


def build_jamf_pro_subprocess_env() -> dict[str, str] | None:
    """
    jamf_pro MCP stdio 자식에 자격증명 주입.
    Inject Jamf credentials into the jamf_pro MCP subprocess environment.
    """
    from local_pixel_office.config import AppConfig
    from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url

    cfg = AppConfig.load()
    password = get_jamf_pro_password()
    username = str(cfg.jamf_pro_username or "").strip()
    url, error = validate_jamf_pro_url(cfg.jamf_pro_url)
    if error or not url or not username or not password:
        return None
    # 비밀번호는 Keychain에서 자식이 직접 읽음 / Child reads password from Keychain, not env
    return {
        JAMF_PRO_ENV_URL: url,
        JAMF_PRO_ENV_USERNAME: username,
    }


def jamf_pro_credential_fingerprint() -> tuple[str, str, str]:
    """
    MCP 풀 재연결용 자격증명 지문 (비밀번호 원문 미포함).
    Credential fingerprint for MCP pool reconnect without exposing the password.
    """
    from local_pixel_office.config import AppConfig
    from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url

    cfg = AppConfig.load()
    url, _error = validate_jamf_pro_url(cfg.jamf_pro_url)
    username = str(cfg.jamf_pro_username or "").strip()
    secret = get_jamf_pro_password() or ""
    digest = hashlib.sha256(secret.encode("utf-8")).hexdigest() if secret else ""
    return (url or "", username, digest)
