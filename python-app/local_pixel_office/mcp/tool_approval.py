"""MCP 도구 실행 승인 정책 / Per-tool user confirmation policy."""

from __future__ import annotations

from typing import Any

from local_pixel_office.constants import (
    MCP_EXCEL_MODIFY_TOOLS,
    MCP_EXCEL_SERVER_ID,
    MCP_TERMINAL_SERVER_ID,
    MCP_VSCODE_MODIFY_TOOLS,
    MCP_VSCODE_SERVER_ID,
)


def requires_user_confirm(
    server_id: str,
    tool_name: str,
    *,
    terminal_confirm_each: bool,
    tool_confirm_writes: bool,
) -> bool:
    """
    사용자 Confirm이 필요한 도구인지.
    Whether this MCP tool must pause for Yes/No before invoke.
    """
    sid = str(server_id or "").strip()
    tool = str(tool_name or "").strip()
    if sid == MCP_TERMINAL_SERVER_ID and tool in {"run_command", "run_in_terminal"}:
        return bool(terminal_confirm_each)
    if sid == MCP_VSCODE_SERVER_ID and tool in MCP_VSCODE_MODIFY_TOOLS:
        return bool(tool_confirm_writes)
    if sid == MCP_EXCEL_SERVER_ID and tool in MCP_EXCEL_MODIFY_TOOLS:
        return bool(tool_confirm_writes)
    return False


def summarize_tool_call(
    server_id: str,
    tool_name: str,
    arguments: dict[str, Any] | None,
) -> str:
    """확인 다이얼로그용 요약 문구 / Human-readable summary for Confirm dialog."""
    args = arguments if isinstance(arguments, dict) else {}
    sid = str(server_id or "").strip() or "?"
    tool = str(tool_name or "").strip() or "?"
    if sid == MCP_TERMINAL_SERVER_ID:
        command = str(args.get("command") or "").strip() or "(empty command)"
        cwd = str(args.get("working_directory") or "").strip()
        cwd_line = f"\n작업 디렉터리: {cwd}" if cwd else ""
        return f"서버: {sid}\n도구: {tool}{cwd_line}\n\n명령:\n{command}"
    if sid == MCP_VSCODE_SERVER_ID:
        path = str(args.get("file_path") or args.get("path") or "").strip() or "(path?)"
        preview = str(args.get("content") or args.get("new_text") or "")[:200]
        extra = f"\n미리보기:\n{preview}" if preview.strip() else ""
        return f"서버: {sid}\n도구: {tool}\n파일: {path}{extra}"
    if sid == MCP_EXCEL_SERVER_ID:
        path = str(
            args.get("file_path")
            or args.get("file_name")
            or args.get("workbook")
            or ""
        ).strip() or "(workbook?)"
        detail_parts = []
        for key in ("sheet_name", "cell", "start_cell"):
            value = str(args.get(key) or "").strip()
            if value:
                detail_parts.append(f"{key}={value}")
        detail = ("\n" + ", ".join(detail_parts)) if detail_parts else ""
        return f"서버: {sid}\n도구: {tool}\n대상: {path}{detail}"
    # 일반 폴백 / Generic fallback
    keys = ", ".join(sorted(str(key) for key in list(args.keys())[:8])) or "(args none)"
    return f"서버: {sid}\n도구: {tool}\n인자 키: {keys}"


def approval_dialog_title(server_id: str) -> str:
    """확인 창 제목 / Dialog window title by server."""
    sid = str(server_id or "").strip()
    if sid == MCP_TERMINAL_SERVER_ID:
        return "Terminal MCP 확인"
    if sid == MCP_VSCODE_SERVER_ID:
        return "VS Code MCP 확인"
    if sid == MCP_EXCEL_SERVER_ID:
        return "Excel MCP 확인"
    return "MCP 도구 확인"
