"""모델 전송 프롬프트 스냅샷 / Snapshot of messages sent to the model."""

from __future__ import annotations

import copy
import json
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ModelPromptSnapshot:
    """에이전트별 마지막 모델 요청 / Last outbound model request for one agent."""

    agent_id: int
    model: str
    user_query: str
    mcp_enabled: bool
    messages: list[dict[str, Any]] = field(default_factory=list)
    captured_at: float = field(default_factory=time.time)

    def to_display_dict(self) -> dict[str, Any]:
        """UI/복사 가능한 dict / Serializable dict for inspector UI."""
        return {
            "agent_id": self.agent_id,
            "model": self.model,
            "user_query": self.user_query,
            "mcp_enabled": self.mcp_enabled,
            "captured_at": self.captured_at,
            "messages": [sanitize_message_for_display(message) for message in self.messages],
        }


def sanitize_message_for_storage(message: dict[str, Any]) -> dict[str, Any]:
    """
    세션 메모리 보관용 메시지 (이미지 payload 제거).
    Copy message for session storage without image/base64 payloads.
    """
    cleaned = copy.deepcopy(message)
    images = cleaned.pop("images", None)
    if images is not None:
        count = len(images) if isinstance(images, list) else 1
        cleaned["images_omitted"] = count
    content = cleaned.get("content")
    if isinstance(content, list):
        parts: list[Any] = []
        for part in content:
            if isinstance(part, dict) and (
                part.get("type") == "image_url" or "image" in part
            ):
                parts.append({"type": "text", "text": "[image omitted]"})
            else:
                parts.append(part)
        cleaned["content"] = parts
    return cleaned


def sanitize_messages_for_storage(
    messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """메시지 목록에서 이미지 blob 제거 / Strip image blobs from message list."""
    return [sanitize_message_for_storage(message) for message in messages]


def sanitize_message_for_display(message: dict[str, Any]) -> dict[str, Any]:
    """
    멀티모달 content를 텍스트로 요약.
    Flatten multimodal content; omit raw image payloads.
    """
    role = str(message.get("role") or "")
    content = message.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                if part.get("type") == "text":
                    parts.append(str(part.get("text") or ""))
                elif part.get("type") == "image_url" or "image" in part:
                    parts.append("[image omitted]")
                else:
                    parts.append(f"[part:{part.get('type', 'unknown')}]")
            else:
                parts.append(str(part))
        text = "\n".join(piece for piece in parts if piece)
    else:
        text = str(content or "")
    omitted = message.get("images_omitted")
    if omitted:
        text = f"{text}\n[{omitted} image(s) omitted]".strip()
    payload: dict[str, Any] = {"role": role, "content": text}
    tool_calls = message.get("tool_calls")
    if isinstance(tool_calls, list) and tool_calls:
        names: list[str] = []
        for call in tool_calls:
            if not isinstance(call, dict):
                continue
            function = call.get("function") if isinstance(call.get("function"), dict) else {}
            name = str(function.get("name") or call.get("name") or "")
            if name:
                names.append(name)
        if names:
            payload["tool_calls"] = names
    return payload


def format_prompt_snapshot_text(snapshot: ModelPromptSnapshot) -> str:
    """사람이 읽기 쉬운 텍스트 / Human-readable prompt dump."""
    lines = [
        f"agent_id: {snapshot.agent_id}",
        f"model: {snapshot.model}",
        f"mcp_enabled: {snapshot.mcp_enabled}",
        f"user_query: {snapshot.user_query}",
        f"captured_at: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(snapshot.captured_at))}",
        f"message_count: {len(snapshot.messages)}",
        "",
        "=" * 60,
    ]
    for index, message in enumerate(snapshot.to_display_dict()["messages"], start=1):
        role = message.get("role", "")
        content = message.get("content", "")
        lines.append(f"[{index}] role={role}")
        if message.get("tool_calls"):
            lines.append(f"tool_calls: {', '.join(message['tool_calls'])}")
        lines.append(content)
        lines.append("-" * 60)
    return "\n".join(lines)


def format_prompt_snapshot_json(snapshot: ModelPromptSnapshot) -> str:
    """JSON 덤프 / Pretty JSON dump of sanitized snapshot."""
    return json.dumps(snapshot.to_display_dict(), indent=2, ensure_ascii=False)
