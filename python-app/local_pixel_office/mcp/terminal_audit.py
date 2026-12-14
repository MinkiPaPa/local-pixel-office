"""터미널 MCP 감사 로그 / Append-only Terminal MCP audit log."""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from local_pixel_office.constants import MCP_DIR

logger = logging.getLogger(__name__)

# 감사 로그 파일 / Append-only JSONL audit file (not readable via Terminal MCP path jail)
TERMINAL_AUDIT_FILE = MCP_DIR / "terminal_audit.jsonl"
_AUDIT_LOCK = threading.Lock()
_MAX_COMMAND_CHARS = 500


def terminal_audit_path() -> Path:
    """감사 로그 경로 / Return the terminal audit log path."""
    return TERMINAL_AUDIT_FILE


def _truncate_command(command: str) -> str:
    """명령 문자열 길이 제한 / Cap command length stored in the audit log."""
    text = str(command or "")
    if len(text) <= _MAX_COMMAND_CHARS:
        return text
    return text[:_MAX_COMMAND_CHARS] + "…"


def append_terminal_audit(
    *,
    event: str,
    tool: str,
    command: str,
    cwd: str = "",
    exit_code: int | None = None,
    timed_out: bool = False,
    detail: str = "",
) -> None:
    """
    터미널 실행 이벤트를 JSONL에 기록 (stdout/stderr 제외).
    Append a terminal MCP event; never store command output (secret risk).
    """
    record: dict[str, Any] = {
        "ts": datetime.now(UTC).isoformat(),
        "event": str(event or "").strip() or "unknown",
        "tool": str(tool or "").strip(),
        "command": _truncate_command(command),
        "cwd": str(cwd or "").strip(),
    }
    if exit_code is not None:
        record["exit_code"] = int(exit_code)
    if timed_out:
        record["timed_out"] = True
    if detail:
        record["detail"] = str(detail)[:200]
    line = json.dumps(record, ensure_ascii=False)
    try:
        MCP_DIR.mkdir(parents=True, exist_ok=True)
        with _AUDIT_LOCK:
            with TERMINAL_AUDIT_FILE.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    except OSError as exc:
        logger.warning("Failed to append terminal audit: %s", exc)


def read_terminal_audit_tail(limit: int = 20) -> list[dict[str, Any]]:
    """최근 감사 항목 / Read the last N audit records (best-effort)."""
    path = TERMINAL_AUDIT_FILE
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    records: list[dict[str, Any]] = []
    for line in lines[-max(1, limit) :]:
        text = line.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            records.append(payload)
    return records


def format_terminal_audit_lines(records: list[dict[str, Any]]) -> str:
    """감사 기록을 사람이 읽기 쉬운 텍스트로 / Human-readable audit lines."""
    lines: list[str] = []
    for record in records:
        ts = str(record.get("ts") or "")[:19].replace("T", " ")
        event = str(record.get("event") or "?")
        tool = str(record.get("tool") or "")
        command = str(record.get("command") or "")
        cwd = str(record.get("cwd") or "")
        exit_code = record.get("exit_code")
        detail = str(record.get("detail") or "").strip()
        parts = [ts, event]
        if tool:
            parts.append(tool)
        if exit_code is not None:
            parts.append(f"exit={exit_code}")
        if detail:
            parts.append(detail)
        head = " | ".join(parts)
        body = command
        if cwd:
            body = f"{command}  (cwd: {cwd})" if command else f"(cwd: {cwd})"
        lines.append(f"{head}\n  {body}" if body else head)
    return "\n".join(lines)


def clear_terminal_audit() -> None:
    """감사 로그 파일 비우기 / Truncate the terminal audit JSONL file."""
    path = TERMINAL_AUDIT_FILE
    MCP_DIR.mkdir(parents=True, exist_ok=True)
    with _AUDIT_LOCK:
        path.write_text("", encoding="utf-8")


def summarize_terminal_trust(
    *,
    risk_ack: bool,
    confirm_each: bool,
    allow_interpreters: bool,
) -> str:
    """
    MCP UI용 터미널 신뢰 상태 한 줄.
    One-line Terminal MCP trust posture for settings UI.
    """
    ack = "동의함" if risk_ack else "미동의(도구 숨김)"
    confirm = "매번 확인" if confirm_each else "확인 생략"
    interp = "인터프리터 허용" if allow_interpreters else "인터프리터 차단"
    return f"터미널 신뢰: {ack} · {confirm} · {interp}"
