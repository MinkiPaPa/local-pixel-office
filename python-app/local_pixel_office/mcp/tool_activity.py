"""MCP tool 라벨·VS Code 변경 추적 / MCP tool labels and VS Code change tracking."""

from __future__ import annotations

from typing import Any

from local_pixel_office.constants import MCP_VSCODE_MODIFY_TOOLS, MCP_VSCODE_SERVER_ID
from local_pixel_office.mcp.ollama_tools import split_namespaced_tool_name

MCP_PROGRESS_CONNECT = "connect"
MCP_PROGRESS_ROUND = "round"
MCP_PROGRESS_TOOL_DONE = "tool_done"
MCP_PROGRESS_SUMMARIZE = "summarize"

TOOL_CHIP_RUNNING = "running"
TOOL_CHIP_DONE = "done"
TOOL_CHIP_ERROR = "error"


def short_tool_name(namespaced: str) -> str:
    """짧은 도구 이름 / Short tool name without server prefix."""
    return namespaced.split("__", 1)[-1]


def format_tool_chip(namespaced: str, arguments: dict[str, Any] | None = None) -> str:
    """MCP tool 칩 라벨 / Human-readable chip label for an MCP tool call."""
    short = short_tool_name(namespaced)
    args = arguments or {}
    file_path = args.get("file_path") or args.get("path")
    if file_path:
        return f"{short} {file_path}"
    query = args.get("query")
    if query:
        text = str(query).strip()
        if len(text) > 40:
            text = f"{text[:37]}..."
        return f"{short} {text}"
    category = args.get("category")
    if category:
        text = str(category).strip()
        if len(text) > 40:
            text = f"{text[:37]}..."
        return f"{short} category={text}"
    object_id = (
        args.get("policy_id")
        or args.get("computer_id")
        or args.get("device_id")
        or args.get("group_id")
        or args.get("script_id")
    )
    if object_id:
        return f"{short} {object_id}"
    os_version = args.get("os_version")
    if os_version:
        return f"{short} {os_version}"
    recipient = args.get("to") or args.get("TO")
    if recipient:
        return f"{short} {recipient}"
    command = args.get("command")
    if command:
        text = str(command).strip()
        if len(text) > 40:
            text = f"{text[:37]}..."
        return f"{short} {text}"
    return short


def format_mcp_progress_status(phase: str, payload: dict[str, Any] | None = None) -> str:
    """MCP 진행 상태 문구 / Human-readable MCP progress status line."""
    data = payload or {}
    if phase == MCP_PROGRESS_CONNECT:
        return "MCP 서버 연결 중..."
    if phase == MCP_PROGRESS_ROUND:
        round_num = int(data.get("round", 1))
        max_rounds = int(data.get("max_rounds", 1))
        step = str(data.get("step", "ollama"))
        if step == "tools":
            return f"라운드 {round_num}/{max_rounds} · MCP 도구 실행 중..."
        return f"라운드 {round_num}/{max_rounds} · Ollama 도구 선택 중..."
    if phase == MCP_PROGRESS_TOOL_DONE:
        round_num = int(data.get("round", 1))
        max_rounds = int(data.get("max_rounds", 1))
        tool_name = short_tool_name(str(data.get("tool_name", "")))
        if data.get("success", True):
            return f"라운드 {round_num}/{max_rounds} · {tool_name} 완료"
        return f"라운드 {round_num}/{max_rounds} · {tool_name} 오류"
    if phase == MCP_PROGRESS_SUMMARIZE:
        return "최종 답변 생성 중..."
    return "MCP 작업 중..."


def tool_result_success(tool_text: str) -> bool:
    """MCP tool 결과 성공 여부 / Whether MCP tool output indicates success."""
    lowered = tool_text.strip().lower()
    if not lowered:
        return True
    return not (
        lowered.startswith("error:")
        or lowered.startswith("error ")
        or "unknown tool" in lowered
    )


def vscode_changed_path(namespaced: str, arguments: dict[str, Any] | None = None) -> str | None:
    """VS Code write/edit 대상 경로 / Workspace-relative path changed by VS Code MCP."""
    split = split_namespaced_tool_name(namespaced)
    if split is None:
        return None
    server_id, tool_name = split
    if server_id != MCP_VSCODE_SERVER_ID or tool_name not in MCP_VSCODE_MODIFY_TOOLS:
        return None
    args = arguments or {}
    file_path = args.get("file_path")
    if not file_path:
        return None
    return str(file_path).strip() or None
