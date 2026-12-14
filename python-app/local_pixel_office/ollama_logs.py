"""Ollama 로그 읽기 / Ollama log file access."""

from __future__ import annotations

from pathlib import Path

from local_pixel_office.constants import (
    OLLAMA_LOG_DIR,
    OLLAMA_LOG_TAIL_BYTES,
    OLLAMA_PRIMARY_LOG_FILE,
)


def list_log_files() -> list[Path]:
    """로그 파일 목록 (최신순) / List Ollama log files newest first."""
    if not OLLAMA_LOG_DIR.is_dir():
        return []
    files = [path for path in OLLAMA_LOG_DIR.glob("*.log") if path.is_file()]
    files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return files


def default_log_file() -> Path | None:
    """기본 로그 파일 / Default log file path."""
    primary = OLLAMA_LOG_DIR / OLLAMA_PRIMARY_LOG_FILE
    if primary.is_file():
        return primary
    files = list_log_files()
    return files[0] if files else None


def read_log_tail(path: Path, max_bytes: int = OLLAMA_LOG_TAIL_BYTES) -> str:
    """로그 파일 끝부분 읽기 / Read the tail of a log file."""
    if not path.is_file():
        return f"Log file not found: {path}"
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if size > max_bytes:
                handle.seek(size - max_bytes)
                handle.readline()
            data = handle.read()
        text = data.decode("utf-8", errors="replace")
        if size > max_bytes:
            return f"... ({max_bytes // 1024}KB truncated) ...\n{text}"
        return text
    except OSError as exc:
        return f"Error reading log file: {exc}"


def format_log_files_label(files: list[Path]) -> str:
    """로그 디렉터리 요약 / Summarize available log files."""
    if not files:
        return f"No log files found in {OLLAMA_LOG_DIR}"
    return f"{len(files)} log file(s) in {OLLAMA_LOG_DIR}"
