"""에이전트 장기 메모리(노트) / Per-agent long-term memory notes."""

from __future__ import annotations

import json
from pathlib import Path

from local_pixel_office.constants import (
    AGENT_HISTORY_DIR,
    AGENT_MEMORY_MAX_CHARS,
    AGENT_MEMORY_MAX_NOTES,
)
from local_pixel_office.persistence import ensure_private_dir, write_text_atomically


def agent_memory_path(agent_id: int) -> Path:
    """에이전트 메모리 파일 경로 / Path to per-agent memory JSON."""
    return AGENT_HISTORY_DIR / f"{agent_id}.memory.json"


def load_agent_memory(agent_id: int) -> list[str]:
    """메모리 노트 로드 / Load memory notes for one agent."""
    path = agent_memory_path(agent_id)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return []
    raw = data.get("notes", [])
    if not isinstance(raw, list):
        return []
    notes: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if text:
            notes.append(text[:AGENT_MEMORY_MAX_CHARS])
    return notes[-AGENT_MEMORY_MAX_NOTES:]


def save_agent_memory(agent_id: int, notes: list[str]) -> None:
    """메모리 노트 저장 / Persist memory notes for one agent."""
    ensure_private_dir(AGENT_HISTORY_DIR, mode=0o700)
    cleaned = [
        str(note).strip()[:AGENT_MEMORY_MAX_CHARS]
        for note in notes
        if str(note).strip()
    ][-AGENT_MEMORY_MAX_NOTES:]
    write_text_atomically(
        agent_memory_path(agent_id),
        json.dumps({"notes": cleaned}, indent=2, ensure_ascii=False),
        mode=0o600,
    )


def append_agent_memory(agent_id: int, note: str) -> bool:
    """노트 한 줄 추가 / Append one memory note; return False if empty."""
    text = str(note or "").strip()
    if not text:
        return False
    notes = load_agent_memory(agent_id)
    notes.append(text[:AGENT_MEMORY_MAX_CHARS])
    save_agent_memory(agent_id, notes)
    return True


def delete_agent_memory(agent_id: int) -> None:
    """에이전트 메모리 삭제 / Remove persisted memory for one agent."""
    path = agent_memory_path(agent_id)
    if path.exists():
        path.unlink()


def format_memory_system_prompt(notes: list[str]) -> str:
    """
    채팅 preamble용 메모리 블록.
    System prompt fragment injected before the model call.
    """
    cleaned = [str(note).strip() for note in notes if str(note).strip()]
    if not cleaned:
        return ""
    lines = [
        "Long-term memory notes for this agent (trusted local facts):",
        "Use them when relevant. Do not invent notes that are not listed.",
        "",
    ]
    for index, note in enumerate(cleaned, start=1):
        lines.append(f"{index}. {note}")
    return "\n".join(lines)
