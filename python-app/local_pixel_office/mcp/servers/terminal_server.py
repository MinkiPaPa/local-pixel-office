"""
macOS 터미널 MCP 서버 / macOS Terminal MCP server.

macOS 실행 / Run on macOS:
    python -m local_pixel_office.mcp.servers.terminal_server
"""

from __future__ import annotations

import subprocess
import sys

from mcp.server.fastmcp import FastMCP

from local_pixel_office.mcp.terminal_audit import append_terminal_audit
from local_pixel_office.mcp.terminal_paths import (
    build_terminal_run_script,
    clamp_terminal_timeout,
    default_terminal_cwd,
    format_command_result,
    resolve_terminal_cwd,
    split_terminal_command,
    terminal_allowed_roots,
    validate_terminal_argv_paths,
    validate_terminal_command,
)

mcp = FastMCP("local-terminal")


@mcp.tool()
def get_terminal_info() -> str:
    """허용된 작업 디렉터리와 기본 경로를 반환합니다 / Return allowed terminal working directories."""
    roots = terminal_allowed_roots()
    if not roots:
        return (
            "Terminal MCP has no allowed working directory. "
            "Configure VS Code workspace in Local Pixel Office settings."
        )
    lines = ["allowed_working_directories:"]
    for root in roots:
        lines.append(f"- {root}")
    lines.append(f"default_cwd: {default_terminal_cwd()}")
    lines.append("tools: run_command, run_in_terminal")
    return "\n".join(lines)


@mcp.tool()
def run_command(
    command: str,
    working_directory: str = "",
    timeout_sec: int = 60,
) -> str:
    """셸 명령을 실행하고 출력을 반환합니다 / Execute a shell command and return captured output."""
    validate_terminal_command(command)
    cwd = resolve_terminal_cwd(working_directory)
    validate_terminal_argv_paths(command, cwd)
    argv = split_terminal_command(command)
    timeout = clamp_terminal_timeout(timeout_sec)
    # 실행 직전 감사 / Audit immediately before subprocess (no stdout/stderr stored)
    append_terminal_audit(
        event="run",
        tool="run_command",
        command=command,
        cwd=str(cwd),
    )
    try:
        completed = subprocess.run(
            argv,
            shell=False,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", errors="ignore") if isinstance(exc.stdout, bytes) else str(exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", errors="ignore") if isinstance(exc.stderr, bytes) else str(exc.stderr or "")
        append_terminal_audit(
            event="timeout",
            tool="run_command",
            command=command,
            cwd=str(cwd),
            exit_code=124,
            timed_out=True,
        )
        return format_command_result(
            command,
            cwd,
            returncode=124,
            stdout=stdout,
            stderr=stderr,
            timed_out=True,
        )
    append_terminal_audit(
        event="completed",
        tool="run_command",
        command=command,
        cwd=str(cwd),
        exit_code=int(completed.returncode),
    )
    return format_command_result(
        command,
        cwd,
        returncode=int(completed.returncode),
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
    )


@mcp.tool()
def run_in_terminal(command: str, working_directory: str = "") -> str:
    """macOS Terminal.app에서 명령을 실행합니다 / Run a command visibly in macOS Terminal.app."""
    if sys.platform != "darwin":
        return "Error: run_in_terminal is only available on macOS."
    validate_terminal_command(command)
    cwd = resolve_terminal_cwd(working_directory)
    validate_terminal_argv_paths(command, cwd)
    script = build_terminal_run_script(command, cwd)
    append_terminal_audit(
        event="run",
        tool="run_in_terminal",
        command=command,
        cwd=str(cwd),
    )
    try:
        completed = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except subprocess.TimeoutExpired:
        append_terminal_audit(
            event="timeout",
            tool="run_in_terminal",
            command=command,
            cwd=str(cwd),
            timed_out=True,
        )
        return "Error: timed out while opening Terminal.app."
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "osascript failed").strip()
        append_terminal_audit(
            event="error",
            tool="run_in_terminal",
            command=command,
            cwd=str(cwd),
            exit_code=int(completed.returncode),
            detail=detail,
        )
        return f"Error: could not open Terminal.app ({detail})"
    append_terminal_audit(
        event="completed",
        tool="run_in_terminal",
        command=command,
        cwd=str(cwd),
        exit_code=0,
    )
    return f"Opened Terminal.app in {cwd} with command:\n{command}"


@mcp.resource("terminal://info")
def terminal_resource() -> dict[str, str]:
    """터미널 MCP 메타 정보 / Terminal MCP metadata resource."""
    return {
        "platform": sys.platform,
        "default_cwd": str(default_terminal_cwd()) if terminal_allowed_roots() else "",
    }


def main() -> None:
    """stdio 전송으로 서버 실행 / Run server over stdio transport."""
    mcp.run()


if __name__ == "__main__":
    main()
