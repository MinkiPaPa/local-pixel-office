"""VS Code CLI 연동 / Open files in Visual Studio Code only."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from local_pixel_office.constants import (
    VSCODE_CLI_BLOCKLIST_MARKERS,
    VSCODE_CLI_COMMANDS,
    VSCODE_CLI_OPEN_TIMEOUT_SEC,
    VSCODE_MAC_APP_PATHS,
    VSCODE_MAC_CLI_RELATIVE,
)


def is_blocked_cli_path(path: str) -> bool:
    """Cursor 등 비허용 CLI 경로 여부 / Whether CLI path points to a blocked editor."""
    resolved = str(Path(path).resolve()).lower()
    return any(marker in resolved for marker in VSCODE_CLI_BLOCKLIST_MARKERS)


def _macos_vscode_cli_candidates() -> list[Path]:
    """macOS VS Code 번들 CLI 후보 / Bundled VS Code CLI paths on macOS."""
    candidates: list[Path] = []
    for app_root in VSCODE_MAC_APP_PATHS:
        cli = Path(app_root) / VSCODE_MAC_CLI_RELATIVE
        if cli.is_file():
            candidates.append(cli)
    return candidates


def _macos_vscode_app_candidates() -> list[Path]:
    """macOS VS Code 앱 번들 후보 / Installed VS Code .app bundles on macOS."""
    return [Path(app_root) for app_root in VSCODE_MAC_APP_PATHS if Path(app_root).is_dir()]


def find_vscode_cli() -> str | None:
    """설치된 VS Code CLI 탐색 / Find VS Code shell command, never Cursor's `code` shim."""
    # macOS: PATH의 `code`는 Cursor가 가로채는 경우가 많아 번들 CLI를 우선 사용
    # macOS: prefer bundled CLI because PATH `code` is often shadowed by Cursor
    if sys.platform == "darwin":
        bundled = _macos_vscode_cli_candidates()
        if bundled:
            return str(bundled[0])

    for command in VSCODE_CLI_COMMANDS:
        found = shutil.which(command)
        if found and not is_blocked_cli_path(found):
            return found
    return None


def _run_vscode_cli(command: str, target: str) -> bool:
    """VS Code CLI로 파일 열기 / Open file via VS Code CLI."""
    try:
        result = subprocess.run(
            [command, "-g", target],
            check=False,
            capture_output=True,
            text=True,
            timeout=VSCODE_CLI_OPEN_TIMEOUT_SEC,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _open_with_macos_app(app: Path, target: str) -> bool:
    """macOS 앱으로 파일 열기 / Open file via macOS app bundle."""
    try:
        result = subprocess.run(
            ["open", "-a", str(app), str(Path(target.split(":", 1)[0]))],
            check=False,
            capture_output=True,
            text=True,
            timeout=VSCODE_CLI_OPEN_TIMEOUT_SEC,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def open_in_editor(path: Path, line: int = 1) -> str:
    """파일을 VS Code에서 열기 / Reveal file in Visual Studio Code."""
    resolved = path.expanduser().resolve()
    if resolved.is_symlink():
        return "Error: symbolic links are not allowed."
    if not resolved.is_file():
        return f"Error: file not found: {resolved}"
    # 워크스페이스가 있으면 열기 직전 jail 재확인 / Re-check workspace jail before launch
    from local_pixel_office.path_jail import assert_path_inside_base
    from local_pixel_office.vscode_workspace import get_vscode_workspace

    workspace = get_vscode_workspace()
    if workspace is not None:
        try:
            assert_path_inside_base(resolved, workspace)
        except ValueError as exc:
            return f"Error: {exc}"

    safe_line = max(1, int(line))
    target = f"{resolved}:{safe_line}"

    command = find_vscode_cli()
    if command and _run_vscode_cli(command, target):
        return f"Opened in VS Code ({command}): {target}"

    if sys.platform == "darwin":
        apps = _macos_vscode_app_candidates()
        if apps and _open_with_macos_app(apps[0], target):
            return f"Opened in VS Code ({apps[0].stem}): {target}"

    if command is None:
        return (
            "Error: Visual Studio Code was not found. Install VS Code and run "
            "'Shell Command: Install code command in PATH' from the Command Palette."
        )
    return f"Error: failed to open {target} in Visual Studio Code."
