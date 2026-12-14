"""MCP 채팅 결과 / MCP chat result metadata."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class McpChatResult:
    """MCP 채팅 응답 메타 / MCP-enabled chat response with metadata."""

    text: str
    hit_tool_round_limit: bool = False
