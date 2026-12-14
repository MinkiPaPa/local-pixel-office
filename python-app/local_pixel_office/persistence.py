"""공통 영속화 유틸 / Shared persistence helpers."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from local_pixel_office.constants import (
    AGENT_HISTORY_DIR,
    APP_DATA_DIR,
    CONFIG_FILE,
    LAYOUT_FILE,
    MAIL_WATCH_STATE_FILE,
    MCP_DIR,
    MCP_FILE,
    RAG_DIR,
    RAG_INDEX_FILE,
)

logger = logging.getLogger(__name__)


def write_text_atomically(
    path: Path,
    text: str,
    *,
    mode: int | None = None,
) -> None:
    """
    텍스트 파일 원자적 저장.
    Atomically write text via temp file + replace.
    mode가 있으면 최종 파일 권한을 설정합니다 (예: 0o600).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.tmp")
    tmp.write_text(text, encoding="utf-8")
    if mode is not None:
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
    tmp.replace(path)
    if mode is not None:
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def ensure_private_dir(path: Path, *, mode: int = 0o700) -> None:
    """디렉터리 생성 + 권한 / Create directory with restrictive permissions."""
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _chmod_if_exists(path: Path, mode: int) -> None:
    """존재 시 파일 권한 설정 / chmod existing file when present."""
    if not path.exists():
        return
    try:
        os.chmod(path, mode)
    except OSError as exc:
        logger.debug("chmod %s failed: %s", path, exc)


def harden_app_data_permissions() -> None:
    """
    앱 데이터 디렉터리·민감 파일 권한 강화.
    Restrict APP_DATA tree to owner-only access on startup.
    """
    ensure_private_dir(APP_DATA_DIR, mode=0o700)
    for directory in (AGENT_HISTORY_DIR, RAG_DIR, MCP_DIR, APP_DATA_DIR / "logs"):
        ensure_private_dir(directory, mode=0o700)
    for path in (
        CONFIG_FILE,
        LAYOUT_FILE,
        MCP_FILE,
        RAG_INDEX_FILE,
        MAIL_WATCH_STATE_FILE,
    ):
        _chmod_if_exists(path, 0o600)
    if AGENT_HISTORY_DIR.exists():
        for child in AGENT_HISTORY_DIR.glob("*.json"):
            _chmod_if_exists(child, 0o600)
