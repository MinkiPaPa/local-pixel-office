"""macOS Keychain 우선 비밀 저장 / Prefer Keychain, fall back to private files."""

from __future__ import annotations

import logging
import platform
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

KEYCHAIN_SERVICE_PREFIX = "local-pixel-office"


def _keychain_available() -> bool:
    """Keychain CLI 사용 가능 여부 / Whether macOS security CLI is usable."""
    return platform.system() == "Darwin"


def keychain_set_password(account: str, secret: str) -> bool:
    """
    Keychain에 비밀 저장 (비밀번호는 stdin, argv 비노출).
    Store secret in Keychain; password via stdin (`-w -`), never argv.
    """
    if not _keychain_available() or not account.strip():
        return False
    service = f"{KEYCHAIN_SERVICE_PREFIX}.{account.strip()}"
    try:
        # -w -: stdin에서 비밀번호 읽기 / Read password from stdin (avoid process-list leak)
        result = subprocess.run(
            [
                "security",
                "add-generic-password",
                "-U",
                "-s",
                service,
                "-a",
                account.strip(),
                "-w",
                "-",
            ],
            check=False,
            input=secret,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("Keychain set failed for %s: %s", account, exc)
        return False


def keychain_get_password(account: str) -> str | None:
    """Keychain에서 비밀 조회 / Read secret from macOS Keychain."""
    if not _keychain_available() or not account.strip():
        return None
    service = f"{KEYCHAIN_SERVICE_PREFIX}.{account.strip()}"
    try:
        result = subprocess.run(
            [
                "security",
                "find-generic-password",
                "-s",
                service,
                "-a",
                account.strip(),
                "-w",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return None
        secret = (result.stdout or "").rstrip("\n")
        return secret or None
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("Keychain get failed for %s: %s", account, exc)
        return None


def keychain_delete_password(account: str) -> bool:
    """Keychain 비밀 삭제 / Delete secret from macOS Keychain."""
    if not _keychain_available() or not account.strip():
        return False
    service = f"{KEYCHAIN_SERVICE_PREFIX}.{account.strip()}"
    try:
        result = subprocess.run(
            [
                "security",
                "delete-generic-password",
                "-s",
                service,
                "-a",
                account.strip(),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("Keychain delete failed for %s: %s", account, exc)
        return False


def migrate_file_secret_to_keychain(
    account: str,
    file_path: Path,
    *,
    remove_file: bool = True,
) -> str | None:
    """
    파일→Keychain 이전 후 내용 반환.
    Migrate file secret into Keychain and return its text.
    """
    existing = keychain_get_password(account)
    if existing is not None:
        if remove_file and file_path.exists():
            try:
                file_path.unlink(missing_ok=True)
            except OSError:
                pass
        return existing
    if not file_path.exists():
        return None
    try:
        secret = file_path.read_text(encoding="utf-8")
    except OSError:
        return None
    if not secret.strip():
        return None
    if keychain_set_password(account, secret) and remove_file:
        try:
            file_path.unlink(missing_ok=True)
        except OSError:
            pass
    return secret
