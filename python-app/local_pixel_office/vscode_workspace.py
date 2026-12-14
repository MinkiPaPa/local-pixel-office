"""VS Code 워크스페이스 설정 / VS Code workspace configuration helpers."""

from __future__ import annotations

from pathlib import Path

from local_pixel_office.config import AppConfig


def get_vscode_workspace(config: AppConfig | None = None) -> Path | None:
    """설정된 VS Code 워크스페이스 경로 / Configured VS Code workspace root."""
    app_config = config or AppConfig.load()
    raw = str(app_config.vscode_workspace or "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser().resolve()
    if not path.is_dir():
        return None
    return path


def is_vscode_workspace_configured(config: AppConfig | None = None) -> bool:
    """워크스페이스 설정 여부 / Whether a valid workspace root is configured."""
    return get_vscode_workspace(config) is not None


def build_vscode_system_prompt(config: AppConfig | None = None) -> str:
    """코드 편집 MCP 안내 프롬프트 / System prompt for VS Code file tools."""
    workspace = get_vscode_workspace(config)
    if workspace is None:
        return ""
    return (
        "The user wants code changes applied in their VS Code workspace.\n"
        f"Workspace root: {workspace}\n"
        "CRITICAL rules:\n"
        "1. Do NOT paste full source files only in chat. You MUST call MCP tools "
        "`write_file` or `edit_file` to save code on disk.\n"
        "2. When creating a new file, call `write_file` with the full content and "
        "`open_in_editor_after=true`.\n"
        "3. When the user asks to open or show a file, call `open_in_editor` only "
        "after the file exists. If it does not exist yet, call `write_file` first.\n"
        "Use MCP tools from the `vscode` server:\n"
        "- list_files — browse directories\n"
        "- read_file — read source before editing\n"
        "- write_file — create or overwrite a file\n"
        "- edit_file — replace an exact text span in an existing file\n"
        "- open_in_editor — reveal a file in VS Code\n"
        "Use paths relative to the workspace root when possible."
    )
