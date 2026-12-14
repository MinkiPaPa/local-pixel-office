"""VS Code MCP 경로 검증 / VS Code MCP path validation."""

from __future__ import annotations

import os
from pathlib import Path

from local_pixel_office.constants import (
    RAG_INGEST_SKIP_DIR_NAMES,
    VSCODE_WORKSPACE_MAX_FILE_BYTES,
)
from local_pixel_office.path_jail import assert_path_inside_base, open_jailed, write_bytes_jailed
from local_pixel_office.vscode_workspace import get_vscode_workspace


def require_workspace_root() -> Path:
    """워크스페이스 루트 필수 / Require a configured workspace directory."""
    workspace = get_vscode_workspace()
    if workspace is None:
        raise ValueError(
            "VS Code workspace is not configured. "
            "Set it in Local Pixel Office → Settings → VS Code workspace."
        )
    return workspace.resolve()


def _real_path_within_workspace(workspace: Path, target: Path) -> str:
    """realpath 기준 워크스페이스 내부 확인 / Ensure real path stays in workspace."""
    workspace_real = os.path.realpath(workspace)
    if target.exists() or target.is_symlink():
        target_real = os.path.realpath(target)
    else:
        parent = target.parent
        if parent.exists() or parent.is_symlink():
            parent_real = os.path.realpath(parent)
        else:
            parent_real = workspace_real
        target_real = os.path.normpath(os.path.join(parent_real, target.name))
    if os.path.commonpath([workspace_real, target_real]) != workspace_real:
        raise ValueError(f"Path must stay inside workspace: {workspace}")
    return target_real


def resolve_vscode_path(file_path: str, must_exist: bool = True) -> Path:
    """워크스페이스 내부 파일 경로 해석 / Resolve file path inside workspace root."""
    workspace = require_workspace_root()
    raw = Path(file_path).expanduser()
    target = (workspace / raw).resolve() if not raw.is_absolute() else raw.resolve()
    try:
        target.relative_to(workspace)
    except ValueError as exc:
        raise ValueError(
            f"Path must stay inside workspace: {workspace}"
        ) from exc
    _real_path_within_workspace(workspace, target)
    # 사용 직전 심볼릭·realpath 재확인 / Re-check symlink and realpath at resolve time
    assert_path_inside_base(target, workspace)
    if must_exist and not target.exists():
        raise FileNotFoundError(f"File not found: {target}")
    if must_exist and target.is_dir():
        raise IsADirectoryError(f"Expected a file, got directory: {target}")
    return target


def read_text_limited(path: Path, max_bytes: int = VSCODE_WORKSPACE_MAX_FILE_BYTES) -> str:
    """크기 제한 텍스트 읽기 / Read text with byte-size guard."""
    workspace = require_workspace_root()
    assert_path_inside_base(path, workspace)
    fd = open_jailed(path, workspace, os.O_RDONLY)
    try:
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            data = handle.read(max_bytes + 1)
    finally:
        if fd >= 0:
            os.close(fd)
    if len(data) > max_bytes:
        raise ValueError(
            f"File too large ({len(data)} bytes). Limit is {max_bytes} bytes."
        )
    return data.decode("utf-8")


def write_text_atomic(path: Path, content: str) -> None:
    """UTF-8 텍스트 원자적 저장 / Atomically write UTF-8 text to disk."""
    encoded = content.encode("utf-8")
    if len(encoded) > VSCODE_WORKSPACE_MAX_FILE_BYTES:
        raise ValueError(
            f"Content too large ({len(encoded)} bytes). "
            f"Limit is {VSCODE_WORKSPACE_MAX_FILE_BYTES} bytes."
        )
    workspace = require_workspace_root()
    write_bytes_jailed(path, workspace, encoded)


def should_skip_dir(path: Path) -> bool:
    """목록에서 제외할 디렉터리 / Whether directory should be skipped in listings."""
    return any(part in RAG_INGEST_SKIP_DIR_NAMES for part in path.parts)
