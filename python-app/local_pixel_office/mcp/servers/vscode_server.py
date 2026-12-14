"""
VS Code 워크스페이스 파일 편집 MCP 서버 / VS Code workspace file-edit MCP server.

macOS 실행 / Run on macOS:
    python -m local_pixel_office.mcp.servers.vscode_server
"""

from __future__ import annotations

from pathlib import Path

from mcp.server.fastmcp import FastMCP

from local_pixel_office.config import AppConfig
from local_pixel_office.constants import VSCODE_LIST_MAX_DEPTH, VSCODE_LIST_MAX_ENTRIES
from local_pixel_office.mcp.vscode_paths import (
    read_text_limited,
    require_workspace_root,
    resolve_vscode_path,
    should_skip_dir,
    write_text_atomic,
)
from local_pixel_office.vscode_cli import open_in_editor as reveal_in_vscode
from local_pixel_office.vscode_workspace import get_vscode_workspace

mcp = FastMCP("local-vscode")


def _should_open_after_write() -> bool:
    """저장 후 편집기 열기 설정 / Whether to open files after writes."""
    return bool(AppConfig.load().vscode_open_after_write)


@mcp.tool()
def get_workspace_info() -> str:
    """현재 VS Code 워크스페이스 경로를 반환합니다 / Return configured VS Code workspace root."""
    workspace = get_vscode_workspace()
    if workspace is None:
        return (
            "VS Code workspace is not configured. "
            "Set Local Pixel Office → Settings → VS Code workspace."
        )
    return f"workspace: {workspace}"


@mcp.tool()
def list_files(relative_path: str = "", max_depth: int = 2) -> str:
    """워크스페이스 파일·폴더 목록을 반환합니다 / List files under the workspace."""
    workspace = require_workspace_root()
    start = workspace if not relative_path.strip() else resolve_vscode_path(relative_path, must_exist=True)
    if not start.is_dir():
        raise ValueError("list_files target must be a directory.")

    depth_limit = max(1, min(int(max_depth), VSCODE_LIST_MAX_DEPTH))
    lines: list[str] = []
    count = 0

    def walk(current: Path, depth: int) -> None:
        nonlocal count
        if depth > depth_limit or count >= VSCODE_LIST_MAX_ENTRIES:
            return
        try:
            children = sorted(current.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
        except OSError:
            return
        for child in children:
            if count >= VSCODE_LIST_MAX_ENTRIES:
                lines.append("... (truncated)")
                return
            if should_skip_dir(child):
                continue
            # 심볼릭 링크는 탈출·순환 방지를 위해 스킵 / Skip symlinks (escape/cycle guard)
            try:
                if child.is_symlink():
                    continue
            except OSError:
                continue
            try:
                rel = child.relative_to(workspace)
            except ValueError:
                continue
            prefix = "[dir] " if child.is_dir() else ""
            lines.append(f"{prefix}{rel}")
            count += 1
            if child.is_dir() and depth < depth_limit:
                walk(child, depth + 1)

    walk(start, 1)
    if not lines:
        return "(empty)"
    return "\n".join(lines)


@mcp.tool()
def read_file(file_path: str) -> str:
    """워크스페이스 파일 내용을 읽습니다 / Read a text file from the workspace."""
    path = resolve_vscode_path(file_path, must_exist=True)
    content = read_text_limited(path)
    rel = path.relative_to(require_workspace_root())
    return f"path: {rel}\n---\n{content}"


@mcp.tool()
def write_file(file_path: str, content: str, open_in_editor_after: bool = True) -> str:
    """워크스페이스에 파일을 생성하거나 덮어씁니다 / Create or overwrite a workspace file."""
    path = resolve_vscode_path(file_path, must_exist=False)
    write_text_atomic(path, content)
    rel = path.relative_to(require_workspace_root())
    result = f"Wrote {rel} ({len(content)} chars)."
    if open_in_editor_after and _should_open_after_write():
        result += "\n" + reveal_in_vscode(path)
    return result


@mcp.tool()
def edit_file(
    file_path: str,
    old_text: str,
    new_text: str,
    open_in_editor_after: bool = True,
) -> str:
    """파일에서 old_text를 new_text로 한 번 치환합니다 / Replace one exact text span in a file."""
    path = resolve_vscode_path(file_path, must_exist=True)
    current = read_text_limited(path)
    if old_text not in current:
        raise ValueError("old_text was not found in the file. Read the file first.")
    updated = current.replace(old_text, new_text, 1)
    write_text_atomic(path, updated)
    rel = path.relative_to(require_workspace_root())
    result = f"Edited {rel}."
    if open_in_editor_after and _should_open_after_write():
        line = 1
        if new_text:
            before = updated.split(new_text, 1)[0]
            line = before.count("\n") + 1
        result += "\n" + reveal_in_vscode(path, line=line)
    return result


def _open_workspace_file(file_path: str, line: int = 1) -> str:
    """워크스페이스 파일을 VS Code에서 열기 / Open a workspace file in VS Code."""
    from local_pixel_office.path_jail import assert_path_inside_base

    path = resolve_vscode_path(file_path, must_exist=True)
    # 열기 직전 jail 재확인 / Re-check jail immediately before launching the editor
    assert_path_inside_base(path, require_workspace_root())
    return reveal_in_vscode(path, line=line)


@mcp.tool()
def open_in_editor(file_path: str, line: int = 1) -> str:
    """VS Code에서 파일을 엽니다 / Open a workspace file in Visual Studio Code."""
    return _open_workspace_file(file_path, line=line)


@mcp.tool()
def open_in_vscode(file_path: str, line: int = 1) -> str:
    """VS Code에서 파일을 엽니다 (open_in_editor 별칭) / Alias of open_in_editor."""
    return _open_workspace_file(file_path, line=line)


def main() -> None:
    """MCP 서버 실행 / Run MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
