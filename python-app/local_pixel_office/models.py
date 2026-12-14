"""데이터 모델 / Data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from local_pixel_office.agent_profiles import AGENT_PROFILE_GENERAL, normalize_agent_profile
from local_pixel_office.constants import (
    AGENT_PERSISTED_MESSAGE_LIMIT,
    AGENT_PERSISTED_MESSAGE_MAX_CHARS,
)


class AgentStatus(str, Enum):
    """에이전트 상태 / Agent status."""

    IDLE = "idle"
    THINKING = "thinking"
    RESPONDING = "responding"
    WAITING = "waiting"
    ERROR = "error"


@dataclass
class ChatMessage:
    """채팅 메시지 / Chat message."""

    role: str  # "user" | "assistant" | "system"
    content: str


@dataclass
class Agent:
    """Ollama 에이전트 / Ollama-backed agent."""

    id: int
    name: str
    model: str
    status: AgentStatus = AgentStatus.IDLE
    palette: int = 0
    hue_shift: int = 0
    seat_id: str | None = None
    profile: str = AGENT_PROFILE_GENERAL
    messages: list[ChatMessage] = field(default_factory=list)
    error_message: str | None = None
    is_streaming: bool = False

    def to_meta(self, *, include_messages: bool = False) -> dict[str, Any]:
        """직렬화용 메타데이터 / Metadata for persistence."""
        meta: dict[str, Any] = {
            "palette": self.palette,
            "hue_shift": self.hue_shift,
            "seat_id": self.seat_id,
            "profile": self.profile,
            "model": self.model,
            "name": self.name,
        }
        if include_messages:
            meta["messages"] = _trim_messages_for_persist(self.messages)
        return meta

    @classmethod
    def from_meta(cls, agent_id: int, meta: dict[str, Any], default_model: str) -> Agent:
        """저장된 메타데이터에서 복원 / Restore agent from persisted metadata."""
        messages: list[ChatMessage] = []
        for item in meta.get("messages", []):
            if not isinstance(item, dict):
                continue
            role = str(item.get("role", ""))
            content = str(item.get("content", ""))
            if role in ("user", "assistant") and content:
                messages.append(ChatMessage(role=role, content=content))
        return cls(
            id=agent_id,
            name=str(meta.get("name", f"Agent #{agent_id}")),
            model=str(meta.get("model", default_model)),
            palette=int(meta.get("palette", 0)),
            hue_shift=int(meta.get("hue_shift", 0)),
            seat_id=meta.get("seat_id"),
            profile=normalize_agent_profile(
                str(meta.get("profile", "")),
                int(meta.get("palette", 0)),
            ),
            messages=messages,
            status=AgentStatus.IDLE,
        )


def _trim_messages_for_persist(messages: list[ChatMessage]) -> list[dict[str, str]]:
    """저장용 메시지 축약 / Trim chat history for config persistence."""
    trimmed = messages[-AGENT_PERSISTED_MESSAGE_LIMIT:]
    payload: list[dict[str, str]] = []
    for message in trimmed:
        if message.role not in ("user", "assistant"):
            continue
        payload.append(
            {
                "role": message.role,
                "content": message.content[:AGENT_PERSISTED_MESSAGE_MAX_CHARS],
            }
        )
    return payload
