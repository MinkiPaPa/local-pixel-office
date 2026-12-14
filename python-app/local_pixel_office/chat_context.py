"""채팅 컨텍스트 유틸 / Chat context helpers."""

from __future__ import annotations

from local_pixel_office.constants import CHAT_CONTEXT_MESSAGE_LIMIT
from local_pixel_office.models import ChatMessage


def trim_messages_for_context(
    messages: list[ChatMessage],
    limit: int = CHAT_CONTEXT_MESSAGE_LIMIT,
) -> list[ChatMessage]:
    """Ollama 전송용 최근 메시지만 유지 / Keep recent messages for Ollama context."""
    if limit <= 0 or len(messages) <= limit:
        return list(messages)
    return list(messages[-limit:])
