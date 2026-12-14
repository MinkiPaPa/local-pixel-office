"""에이전트 채팅 히스토리 저장 / Agent chat history persistence."""

from __future__ import annotations

import json
from pathlib import Path

from local_pixel_office.constants import AGENT_HISTORY_DIR
from local_pixel_office.models import ChatMessage, _trim_messages_for_persist
from local_pixel_office.persistence import write_text_atomically


def agent_history_path(agent_id: int) -> Path:
    """에이전트 히스토리 파일 경로 / Path to per-agent history JSON."""
    return AGENT_HISTORY_DIR / f"{agent_id}.json"


def save_agent_history(agent_id: int, messages: list[ChatMessage]) -> None:
    """에이전트 메시지 저장 / Persist chat messages for one agent."""
    from local_pixel_office.persistence import ensure_private_dir

    ensure_private_dir(AGENT_HISTORY_DIR, mode=0o700)
    payload = {"messages": _trim_messages_for_persist(messages)}
    write_text_atomically(
        agent_history_path(agent_id),
        json.dumps(payload, indent=2, ensure_ascii=False),
        mode=0o600,
    )


def load_agent_history(agent_id: int) -> list[ChatMessage]:
    """에이전트 메시지 로드 / Load chat messages for one agent."""
    path = agent_history_path(agent_id)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return []
    messages: list[ChatMessage] = []
    for item in data.get("messages", []):
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", ""))
        content = str(item.get("content", ""))
        if role in ("user", "assistant") and content:
            messages.append(ChatMessage(role=role, content=content))
    return messages


def delete_agent_history(agent_id: int) -> None:
    """에이전트 히스토리 삭제 / Remove persisted history for one agent."""
    path = agent_history_path(agent_id)
    if path.exists():
        path.unlink()


def messages_from_meta(meta: object) -> list[dict[str, str]]:
    """레거시 meta.messages 추출 / Read inline messages from legacy agent meta."""
    if not isinstance(meta, dict):
        return []
    raw = meta.get("messages", [])
    if not isinstance(raw, list):
        return []
    payload: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", ""))
        content = str(item.get("content", ""))
        if role in ("user", "assistant") and content:
            payload.append({"role": role, "content": content})
    return payload


def meta_without_messages(meta: dict[str, object]) -> dict[str, object]:
    """메시지 제외 메타 / Agent meta without inline chat history."""
    cleaned = dict(meta)
    cleaned.pop("messages", None)
    return cleaned
