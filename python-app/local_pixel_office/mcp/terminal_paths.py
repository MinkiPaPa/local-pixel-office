"""터미널 MCP 경로·명령 검증 / Terminal MCP path and command validation."""

from __future__ import annotations

import shlex
from pathlib import Path

from local_pixel_office.constants import (
    APP_DATA_DIR,
    EXCEL_WORK_DIR,
    MAIL_WATCH_STATE_FILE,
    TERMINAL_ALLOWED_EXECUTABLES,
    TERMINAL_BLOCKED_BUILTINS,
    TERMINAL_BLOCKED_COMMAND_PATTERNS,
    TERMINAL_BLOCKED_ENV_ASSIGNMENT_PREFIXES,
    TERMINAL_BLOCKED_SHELL_EXECUTABLES,
    TERMINAL_BLOCKED_SHELL_METACHARACTERS,
    TERMINAL_BLOCKED_SHELL_PATTERNS,
    TERMINAL_COMMAND_OUTPUT_MAX_BYTES,
    TERMINAL_COMMAND_TIMEOUT_SEC_DEFAULT,
    TERMINAL_COMMAND_TIMEOUT_SEC_MAX,
    TERMINAL_INTERPRETER_BLOCKED_FLAGS,
    TERMINAL_INTERPRETER_EXECUTABLES,
    TERMINAL_OPT_IN_INTERPRETER_EXECUTABLES,
    TERMINAL_PYTHON_ALLOWED_MODULES,
)
from local_pixel_office.vscode_workspace import get_vscode_workspace

# 앱 데이터·시크릿 파일명 차단 / Block access to app-data secrets via argv paths
_TERMINAL_SENSITIVE_FILENAMES = frozenset(
    {
        "outlook_graph_token.json",
        "jamf_pro_password.txt",
        MAIL_WATCH_STATE_FILE.name,
    }
)


def terminal_allowed_roots() -> list[Path]:
    """
    허용 작업 디렉터리 (APP_DATA_DIR 제외 — 토큰 보호).
    Allowed working directories; APP_DATA_DIR excluded to protect OAuth tokens.
    """
    roots: list[Path] = []
    workspace = get_vscode_workspace()
    if workspace is not None:
        roots.append(workspace.resolve())
    roots.append(EXCEL_WORK_DIR.resolve())
    unique: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = str(root)
        if key in seen:
            continue
        seen.add(key)
        unique.append(root)
    return unique


def _path_is_under_app_data(path: Path) -> bool:
    """경로가 앱 데이터 아래인지 / Whether path resolves under APP_DATA_DIR."""
    try:
        resolved = path.expanduser().resolve()
        resolved.relative_to(APP_DATA_DIR.resolve())
        return True
    except (OSError, ValueError):
        return False


def reject_sensitive_terminal_paths(command: str) -> None:
    """
    명령 argv의 민감 경로 거부.
    Reject argv tokens that point at APP_DATA_DIR or known secret filenames.
    """
    argv = split_terminal_command(command)
    app_data = str(APP_DATA_DIR.resolve())
    app_data_lower = app_data.lower()
    for token in argv[1:]:
        lowered = token.lower()
        name = Path(token).name.lower()
        if name in _TERMINAL_SENSITIVE_FILENAMES:
            raise ValueError(
                f"Access to sensitive file `{Path(token).name}` is not allowed via terminal MCP."
            )
        # ~/.local-pixel-office 만 차단 (Documents/local-pixel-office 는 허용)
        # Block only APP_DATA_DIR (~/.local-pixel-office), not Documents work folder
        if app_data_lower in lowered or "/.local-pixel-office" in lowered or "\\.local-pixel-office" in lowered:
            raise ValueError(
                "Access to Local Pixel Office app data directory is not allowed via terminal MCP."
            )
        try:
            candidate = Path(token).expanduser()
            if candidate.is_absolute() and _path_is_under_app_data(candidate):
                raise ValueError(
                    "Access to Local Pixel Office app data directory is not allowed via terminal MCP."
                )
        except ValueError:
            raise
        except OSError:
            continue


def default_terminal_cwd() -> Path:
    """기본 작업 디렉터리 / Default cwd for terminal commands."""
    roots = terminal_allowed_roots()
    if not roots:
        raise ValueError(
            "No allowed terminal working directory is configured. "
            "Set VS Code workspace in Settings first."
        )
    return roots[0]


def resolve_terminal_cwd(working_directory: str = "") -> Path:
    """허용 경로 내 작업 디렉터리 해석 / Resolve cwd inside allowed roots."""
    roots = terminal_allowed_roots()
    if not roots:
        raise ValueError(
            "No allowed terminal working directory is configured. "
            "Set VS Code workspace in Settings first."
        )
    if not working_directory.strip():
        return default_terminal_cwd()
    raw = Path(working_directory).expanduser()
    candidate = raw.resolve() if raw.is_absolute() else (roots[0] / raw).resolve()
    # 앱 데이터 디렉터리는 cwd로 사용 불가 / Never allow APP_DATA_DIR as cwd
    if _path_is_under_app_data(candidate):
        raise ValueError(
            "Working directory under Local Pixel Office app data is not allowed."
        )
    for root in roots:
        try:
            candidate.relative_to(root)
            if not candidate.exists():
                raise FileNotFoundError(f"Working directory not found: {candidate}")
            if not candidate.is_dir():
                raise ValueError(f"Working directory must be a folder: {candidate}")
            return candidate
        except ValueError as exc:
            if "not found" in str(exc) or "must be a folder" in str(exc):
                raise
            continue
    allowed = ", ".join(str(root) for root in roots)
    raise ValueError(f"Working directory must be inside: {allowed}")


def clamp_terminal_timeout(timeout_sec: int | float | None) -> int:
    """타임아웃 상한 / Clamp terminal command timeout."""
    value = int(timeout_sec or TERMINAL_COMMAND_TIMEOUT_SEC_DEFAULT)
    return max(1, min(value, TERMINAL_COMMAND_TIMEOUT_SEC_MAX))


def _interpreters_opted_in() -> bool:
    """인터프리터 옵트인 여부 / Whether the user opted in to interpreter executables."""
    try:
        from local_pixel_office.config import AppConfig

        return bool(AppConfig.load().mcp_terminal_allow_interpreters)
    except Exception:
        return False


def _env_assignment_is_blocked(token: str) -> bool:
    """env KEY=value 위험 여부 / Whether an env assignment can inject interpreter options."""
    key = token.split("=", 1)[0].strip().upper()
    if not key:
        return True
    if key in {"ENV", "BASH_ENV", "SHELLOPTS", "IFS", "LD_PRELOAD"}:
        return True
    return any(key.startswith(prefix) for prefix in TERMINAL_BLOCKED_ENV_ASSIGNMENT_PREFIXES)


def _reject_disallowed_executable(executable: str) -> None:
    """허용 목록·셸·인터프리터 옵트인 검사 / Enforce allowlist, shell blocks, and interpreter opt-in."""
    name = Path(executable).name.lower()
    if name in TERMINAL_BLOCKED_SHELL_EXECUTABLES:
        raise ValueError(
            f"Shell launcher `{name}` is not allowed via terminal MCP. "
            "Run a specific program with arguments instead."
        )
    # 인터프리터는 기본 거부, 설정 옵트인 시에만 허용 / Interpreters require explicit opt-in
    if name in TERMINAL_OPT_IN_INTERPRETER_EXECUTABLES:
        if not _interpreters_opted_in():
            raise ValueError(
                f"Interpreter `{name}` is blocked unless you enable interpreter "
                "commands in MCP settings."
            )
        return
    if name not in TERMINAL_ALLOWED_EXECUTABLES:
        raise ValueError(
            f"Executable `{name}` is not on the terminal MCP allowlist."
        )


def _reject_wrapper_payload(argv: list[str]) -> None:
    """
    env/xcrun 래퍼 뒤 실제 실행 파일에도 allowlist·셸 차단 적용.
    Apply allowlist and shell blocks to the program after env/xcrun wrappers.
    """
    wrappers = {"env", "xcrun"}
    index = 0
    while index < len(argv):
        name = Path(argv[index]).name.lower()
        if name not in wrappers:
            break
        index += 1
        while index < len(argv) and "=" in argv[index] and not argv[index].startswith("-"):
            assignment = argv[index]
            if _env_assignment_is_blocked(assignment):
                key = assignment.split("=", 1)[0]
                raise ValueError(
                    f"Environment assignment `{key}` is not allowed via terminal MCP."
                )
            index += 1
        while index < len(argv) and argv[index].startswith("-"):
            index += 1
    if index <= 0 or index >= len(argv):
        return
    payload = argv[index:]
    executable = Path(payload[0]).name.lower()
    _reject_disallowed_executable(executable)
    if executable in TERMINAL_BLOCKED_BUILTINS:
        raise ValueError(
            f"Shell builtin `{executable}` is not supported. "
            "Use the working_directory argument instead of cd."
        )
    _reject_interpreter_inline_flags(payload)


_INTERPRETER_MODULE_FLAGS = frozenset({"-m", "--module"})
_AWK_EXECUTABLES = frozenset({"awk", "gawk", "nawk", "mawk"})
_BLOCKED_SHORT_FLAG_LETTERS = frozenset({"c", "e", "r", "p"})


def _is_blocked_interpreter_flag(token: str) -> bool:
    """인터프리터 인라인 실행 플래그 여부 / Whether token is a blocked -c/-e/-p style flag."""
    lowered = token.lower()
    if lowered in TERMINAL_INTERPRETER_BLOCKED_FLAGS:
        return True
    if lowered.startswith("--"):
        name = lowered.split("=", 1)[0]
        if name in TERMINAL_INTERPRETER_BLOCKED_FLAGS:
            return True
        return name in {"--print", "--eval", "--exec", "--command"}
    if not lowered.startswith("-") or len(lowered) < 2:
        return False
    body = lowered[1:]
    if not body or body.startswith("-"):
        return False
    letters = body.split("=", 1)[0]
    return any(ch in _BLOCKED_SHORT_FLAG_LETTERS for ch in letters if ch.isalpha())


def _reject_awk_code_execution(executable: str, tokens: list[str]) -> None:
    """awk system()/popen() 차단 / Reject awk programs that shell out."""
    if executable not in _AWK_EXECUTABLES:
        return
    for token in tokens:
        lowered = token.lower()
        if "system(" in lowered or "popen(" in lowered:
            raise ValueError("awk system()/popen() is not allowed via terminal MCP.")


def _reject_interpreter_inline_flags(argv: list[str]) -> None:
    """
    인터프리터 -c/-e/-p 차단 (-m 이후 재스캔, env/xcrun 래퍼 포함).
    Block interpreter inline-code flags, including after -m MODULE and wrappers.
    """
    if not argv:
        return
    for index, token in enumerate(argv):
        name = Path(token).name.lower()
        if name not in TERMINAL_INTERPRETER_EXECUTABLES:
            continue
        cursor = index + 1
        while cursor < len(argv):
            flag_token = argv[cursor]
            if flag_token == "--":
                break
            if flag_token.startswith("-"):
                if _is_blocked_interpreter_flag(flag_token):
                    raise ValueError(
                        f"Interpreter flag `{flag_token}` is not allowed via terminal MCP."
                    )
                flag_name = flag_token.split("=", 1)[0].lower()
                if flag_name in _INTERPRETER_MODULE_FLAGS and "=" not in flag_token:
                    if (
                        cursor + 1 < len(argv)
                        and name in {"python", "python3", "py"}
                        and argv[cursor + 1] not in TERMINAL_PYTHON_ALLOWED_MODULES
                    ):
                        raise ValueError(
                            f"python -m `{argv[cursor + 1]}` is not allowed via terminal MCP."
                        )
                    cursor += 2
                    continue
                cursor += 1
                continue
            break
        _reject_awk_code_execution(name, argv[index + 1 :])


def _token_needs_path_validation(token: str) -> bool:
    """argv 경로 검증 대상 여부 / Whether an argv token should be path-validated."""
    if not token or token.startswith("-"):
        return False
    if "://" in token:
        return False
    if token.startswith(("/", "~", ".")):
        return True
    return "/" in token or "\\" in token


def _resolve_terminal_argv_path(token: str, cwd: Path) -> Path:
    """argv 토큰을 절대 경로로 해석 / Resolve argv token to an absolute path."""
    expanded = Path(token).expanduser()
    if expanded.is_absolute():
        return expanded.resolve()
    return (cwd / expanded).resolve()


def _ensure_path_under_roots(path: Path, roots: list[Path]) -> None:
    """허용 루트 내부 경로인지 확인 / Ensure path stays inside allowed terminal roots."""
    for root in roots:
        try:
            path.relative_to(root)
            return
        except ValueError:
            continue
    allowed = ", ".join(str(root) for root in roots)
    raise ValueError(
        f"Path `{path}` is outside allowed terminal working directories: {allowed}"
    )


def validate_terminal_argv_paths(command: str, cwd: Path) -> None:
    """
    argv 내 파일 경로가 cwd 허용 루트 안인지 검증.
    Ensure argv file paths resolve inside allowed terminal working directories.
    """
    argv = split_terminal_command(command)
    roots = terminal_allowed_roots()
    if not roots:
        raise ValueError(
            "No allowed terminal working directory is configured. "
            "Set VS Code workspace in Settings first."
        )
    for token in argv[1:]:
        if not _token_needs_path_validation(token):
            continue
        resolved = _resolve_terminal_argv_path(token, cwd)
        _ensure_path_under_roots(resolved, roots)


def validate_terminal_command(command: str) -> None:
    """위험 명령 차단 / Reject dangerous shell command patterns."""
    cleaned = command.strip()
    if not cleaned:
        raise ValueError("command must not be empty.")
    for char in TERMINAL_BLOCKED_SHELL_METACHARACTERS:
        if char in cleaned:
            raise ValueError(f"Blocked shell metacharacter detected: {char!r}")
    lowered = cleaned.lower()
    for pattern in TERMINAL_BLOCKED_SHELL_PATTERNS:
        if pattern in lowered:
            raise ValueError(f"Blocked shell pattern detected: {pattern}")
    for pattern in TERMINAL_BLOCKED_COMMAND_PATTERNS:
        if pattern in lowered:
            raise ValueError(f"Blocked command pattern detected: {pattern}")
    # argv 기준 builtin/환경변수 할당 거부 / Reject shell builtins and env assignments
    argv = split_terminal_command(cleaned)
    executable = Path(argv[0]).name.lower()
    _reject_disallowed_executable(executable)
    _reject_wrapper_payload(argv)
    _reject_interpreter_inline_flags(argv)
    if executable in TERMINAL_BLOCKED_BUILTINS:
        raise ValueError(
            f"Shell builtin `{executable}` is not supported. "
            "Use the working_directory argument instead of cd."
        )
    if "=" in argv[0] and not Path(argv[0]).exists():
        raise ValueError(
            "Environment assignments like `FOO=bar` are not supported with shell=False."
        )
    # 앱 데이터·토큰 경로 차단 / Block app-data and token paths in argv
    reject_sensitive_terminal_paths(cleaned)


def split_terminal_command(command: str) -> list[str]:
    """argv 분리 / Split command into argv for shell=False execution."""
    cleaned = command.strip()
    if not cleaned:
        raise ValueError("command must not be empty.")
    try:
        argv = shlex.split(cleaned, posix=True)
    except ValueError as exc:
        raise ValueError(f"Invalid command quoting: {exc}") from exc
    if not argv:
        raise ValueError("command must not be empty.")
    return argv


def truncate_terminal_output(text: str) -> str:
    """출력 길이 제한 / Limit captured command output size."""
    if len(text.encode("utf-8")) <= TERMINAL_COMMAND_OUTPUT_MAX_BYTES:
        return text
    encoded = text.encode("utf-8")[:TERMINAL_COMMAND_OUTPUT_MAX_BYTES]
    return encoded.decode("utf-8", errors="ignore") + "\n... (output truncated)"


def shell_escape_for_applescript(command: str) -> str:
    """AppleScript용 명령 이스케이프 / Escape shell command for Terminal.app script."""
    return command.replace("\\", "\\\\").replace('"', '\\"')


def build_terminal_run_script(command: str, cwd: Path) -> str:
    """
    Terminal.app 실행 AppleScript (argv + exec, 셸 메타문자 재해석 최소화).
    AppleScript that runs argv via exec after cd, avoiding raw shell injection.
    """
    argv = split_terminal_command(command)
    exec_line = " ".join(shlex.quote(arg) for arg in argv)
    inner = f"cd {shlex.quote(str(cwd))} && exec {exec_line}"
    escaped_inner = shell_escape_for_applescript(inner)
    return (
        'tell application "Terminal"\n'
        "    activate\n"
        f'    do script "{escaped_inner}"\n'
        "end tell"
    )


def format_command_result(
    command: str,
    cwd: Path,
    returncode: int,
    stdout: str,
    stderr: str,
    *,
    timed_out: bool = False,
) -> str:
    """명령 실행 결과 포맷 / Format captured subprocess output."""
    lines = [
        f"cwd: {cwd}",
        f"command: {command}",
        f"exit_code: {returncode}",
    ]
    if timed_out:
        lines.append("status: timed out")
    if stdout.strip():
        lines.extend(["--- stdout ---", truncate_terminal_output(stdout.rstrip())])
    if stderr.strip():
        lines.extend(["--- stderr ---", truncate_terminal_output(stderr.rstrip())])
    if not stdout.strip() and not stderr.strip() and not timed_out:
        lines.append("(no output)")
    return "\n".join(lines)


def build_terminal_system_prompt() -> str:
    """터미널 MCP 안내 / System prompt for terminal MCP tools."""
    roots = terminal_allowed_roots()
    if not roots:
        return ""
    allowed = "\n".join(f"- {root}" for root in roots)
    return (
        "For macOS shell or Terminal requests, use terminal MCP tools.\n"
        "- run_command: execute a single allowlisted program with arguments "
        "(shell=False, no pipes/redirects/cd, no python -c/node -e).\n"
        "- run_in_terminal: open macOS Terminal.app and run the command visibly.\n"
        "- get_terminal_info: show allowed working directories.\n"
        "Pass the target folder via working_directory instead of using `cd`.\n"
        "File paths in arguments must stay inside allowed working directories.\n"
    "High risk after user ack: allowlist still includes brew, npm, pip, "
    "git, and interpreters running script files — treat as workspace RCE capability. "
    "Destructive tools (rm, find) are blocked; use VS Code MCP for file deletion.\n"
        "Stay inside these working directories:\n"
        f"{allowed}"
    )
