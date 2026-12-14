"""단일 인스턴스 잠금 / Single-instance app lock."""

from __future__ import annotations

import atexit
import logging
import os
from pathlib import Path

from local_pixel_office.constants import APP_DATA_DIR
from local_pixel_office.persistence import ensure_private_dir

logger = logging.getLogger(__name__)

_lock_handle: object | None = None


def _lock_path() -> Path:
    """잠금 파일 경로 / Path of the exclusive lock file."""
    return APP_DATA_DIR / "app.lock"


def try_acquire_app_lock() -> bool:
    """
    앱 단일 실행 잠금 시도.
    Try to acquire exclusive process lock; False if another instance holds it.
    """
    global _lock_handle
    if _lock_handle is not None:
        return True
    ensure_private_dir(APP_DATA_DIR, mode=0o700)
    # noqa: SIM115 - keep handle open for flock lifetime
    handle = open(_lock_path(), "a+", encoding="utf-8")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
    except OSError:
        handle.close()
        logger.warning("Another Local Pixel Office instance appears to be running.")
        return False
    _lock_handle = handle
    atexit.register(release_app_lock)
    return True


def release_app_lock() -> None:
    """잠금 해제 / Release exclusive app lock."""
    global _lock_handle
    handle = _lock_handle
    _lock_handle = None
    if handle is None:
        return
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        handle.close()
    except OSError:
        pass
