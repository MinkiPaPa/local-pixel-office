"""MCP tool 스키마 → Ollama 형식 / Convert MCP tools to Ollama tool schema."""

from __future__ import annotations

from typing import Any


def namespaced_tool_name(server_id: str, tool_name: str) -> str:
    """서버별 고유 tool 이름 / Build unique Ollama tool name."""
    safe_server = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in server_id)
    return f"{safe_server}__{tool_name}"


def split_namespaced_tool_name(namespaced: str) -> tuple[str, str] | None:
    """네임스페이스 tool 이름 분해 / Split namespaced tool name."""
    if "__" not in namespaced:
        return None
    server_id, tool_name = namespaced.split("__", 1)
    if not server_id or not tool_name:
        return None
    return server_id, tool_name


def mcp_tool_to_ollama(server_id: str, tool: Any) -> dict[str, Any]:
    """MCP Tool 객체를 Ollama tools 항목으로 변환 / Convert MCP tool to Ollama schema."""
    input_schema = getattr(tool, "inputSchema", None) or {
        "type": "object",
        "properties": {},
    }
    return {
        "type": "function",
        "function": {
            "name": namespaced_tool_name(server_id, tool.name),
            "description": tool.description or tool.name,
            "parameters": input_schema,
        },
    }


def tool_result_text(result: Any) -> str:
    """MCP tool 결과를 문자열로 / Convert MCP call result to plain text."""
    content = getattr(result, "content", None) or []
    parts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    if parts:
        return "\n".join(parts)
    if getattr(result, "isError", False):
        return "Tool returned an error with no text content."
    return ""
