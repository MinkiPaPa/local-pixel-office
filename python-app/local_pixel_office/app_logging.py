"""앱 로그·크래시 훅 / Application logging and crash dialog hook."""

from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from local_pixel_office.constants import APP_DATA_DIR
from local_pixel_office.persistence import ensure_private_dir
from local_pixel_office.version import APP_NAME, APP_VERSION

# 앱 로그 디렉터리 / Application log directory
APP_LOG_DIR = APP_DATA_DIR / "logs"
APP_LOG_FILE = APP_LOG_DIR / "app.log"
_MAX_BYTES = 2 * 1024 * 1024
_BACKUP_COUNT = 5


def setup_app_logging(*, level: int = logging.INFO) -> Path:
    """
    파일+콘솔 로깅 초기화.
    Initialize rotating file + stderr logging. Returns the log file path.
    """
    ensure_private_dir(APP_LOG_DIR, mode=0o700)
    root = logging.getLogger()
    if getattr(root, "_lpo_configured", False):
        return APP_LOG_FILE
    root.setLevel(level)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        APP_LOG_FILE,
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)
    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setFormatter(formatter)
    stream_handler.setLevel(logging.WARNING)
    root.addHandler(file_handler)
    root.addHandler(stream_handler)
    root._lpo_configured = True  # type: ignore[attr-defined]
    logging.getLogger(__name__).info(
        "%s %s logging started → %s", APP_NAME, APP_VERSION, APP_LOG_FILE
    )
    return APP_LOG_FILE


def install_crash_hook() -> None:
    """
    미처리 예외 시 로그 + GUI 안내.
    Log uncaught exceptions and show a user-facing dialog when Qt is available.
    """
    previous = sys.excepthook

    def _hook(exc_type, exc, tb) -> None:  # noqa: ANN001
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        logging.getLogger("local_pixel_office.crash").error(
            "Uncaught exception:\n%s", text
        )
        try:
            from PyQt6.QtWidgets import QApplication, QMessageBox

            app = QApplication.instance()
            if app is not None:
                QMessageBox.critical(
                    None,
                    f"{APP_NAME} 오류",
                    "예기치 않은 오류가 발생했습니다.\n\n"
                    f"로그 파일:\n{APP_LOG_FILE}\n\n"
                    f"{exc_type.__name__}: {exc}",
                )
        except Exception:  # noqa: BLE001 - crash path must not raise
            pass
        if previous is not sys.__excepthook__:
            previous(exc_type, exc, tb)
        else:
            sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _hook


def open_app_log_dir() -> Path:
    """로그 폴더 경로 반환 (없으면 생성) / Ensure and return the app log directory."""
    ensure_private_dir(APP_LOG_DIR, mode=0o700)
    return APP_LOG_DIR
