"""MCP 오류 메시지 / MCP error message helpers."""

from __future__ import annotations

from local_pixel_office.constants import (
    DEFAULT_MCP_CHAT_TIMEOUT_SEC,
    DEFAULT_MCP_MAX_TOOL_ROUNDS,
    MCP_CHAT_TIMEOUT_MAX_SEC,
    MCP_CHAT_TIMEOUT_MIN_SEC,
    MCP_TOOL_ROUNDS_MAX,
    MCP_TOOL_ROUNDS_MIN,
)


def clamp_mcp_max_tool_rounds(value: int) -> int:
    """MCP tool 라운드 상한 클램프 / Clamp MCP tool round limit."""
    return max(MCP_TOOL_ROUNDS_MIN, min(MCP_TOOL_ROUNDS_MAX, int(value)))


def clamp_mcp_chat_timeout_sec(value: float) -> float:
    """MCP 채팅 타임아웃 클램프 / Clamp MCP chat timeout seconds."""
    return max(
        MCP_CHAT_TIMEOUT_MIN_SEC,
        min(MCP_CHAT_TIMEOUT_MAX_SEC, float(value)),
    )


def format_mcp_timeout_error(
    timeout_sec: float,
    max_rounds: int,
) -> str:
    """MCP 타임아웃 사용자 안내 / User-facing MCP timeout guidance."""
    minutes = max(1, int(round(timeout_sec / 60)))
    return (
        f"MCP 작업 시간 제한({minutes}분)을 초과했습니다.\n"
        f"여러 파일을 수정하는 리팩토링은 작업을 나눠 요청하거나, "
        f"파일 → MCP 서버에서 '최대 tool 호출 횟수'·'채팅 시간 제한'을 늘려 보세요. "
        f"(현재 최대 {max_rounds}회 tool 호출)"
    )


def default_mcp_limits_message() -> str:
    """기본 MCP 제한 안내 / Default MCP limit summary."""
    return (
        f"기본 MCP 제한: tool 호출 {DEFAULT_MCP_MAX_TOOL_ROUNDS}회, "
        f"총 {int(DEFAULT_MCP_CHAT_TIMEOUT_SEC // 60)}분"
    )
