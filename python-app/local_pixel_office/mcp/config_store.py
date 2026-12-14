"""MCP 서버 설정 저장/로드 / MCP server configuration persistence."""

from __future__ import annotations

import json
import logging
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from local_pixel_office.constants import (
    DEFAULT_MCP_JAMF_URL,
    MCP_ALLOWED_REMOTE_HOSTS,
    MCP_ALLOWED_SERVER_MODULES,
    MCP_EXCEL_SERVER_ID,
    MCP_FILE,
    MCP_JAMF_PRO_SERVER_ID,
    MCP_JAMF_SERVER_ID,
    MCP_MAIL_SERVER_ID,
    MCP_OFFICE_SERVER_ID,
    MCP_TERMINAL_SERVER_ID,
    MCP_TRANSPORT_HTTP,
    MCP_TRANSPORT_STDIO,
    MCP_VSCODE_SERVER_ID,
)
from local_pixel_office.persistence import write_text_atomically
from local_pixel_office.runtime_paths import (
    MCP_FROZEN_SERVER_FLAG,
    is_frozen,
    mcp_stdio_args,
    mcp_stdio_command,
    python_app_root,
)
from local_pixel_office.url_safety import validate_public_http_url

logger = logging.getLogger(__name__)

# 손상된 servers.json을 기본값으로 덮지 않음 / Refuse overwrite after a corrupt load
_servers_file_corrupt = False


def _python_app_root() -> Path:
    """python-app 루트 경로 / Root path of python-app package (or frozen Resources)."""
    return python_app_root()


def _interpreter_path(command: str | Path) -> Path:
    """
    인터프리터 경로 정규화 (venv 심볼릭을 base로 풀지 않음).
    Normalize interpreter path without resolving a venv symlink to base Python.
    Launching via .../.venv/bin/python keeps venv site-packages; the resolved
    base binary (e.g. /opt/anaconda3/bin/python3) does not.
    """
    return Path(command).expanduser().absolute()


def _is_allowed_python(command: str) -> bool:
    """허용된 Python/앱 실행 파일 여부 / Whether command is an allowed Python or frozen app binary."""
    try:
        command_path = _interpreter_path(command)
    except OSError:
        return False
    if is_frozen():
        # py2app MacOS/python 스텁은 --mcp-server 불가 → 앱 본체만 허용
        # Reject the py2app python stub; only the CFBundleExecutable may spawn MCP
        from local_pixel_office.runtime_paths import frozen_app_executable

        return command_path == _interpreter_path(frozen_app_executable())
    allowed = {_interpreter_path(sys.executable)}
    venv_bin = _python_app_root() / ".venv" / "bin"
    for name in ("python", "python3"):
        candidate = venv_bin / name
        if candidate.exists():
            allowed.add(_interpreter_path(candidate))
    return command_path in allowed


def _stdio_module_from_args(args: list[str]) -> str | None:
    """stdio args에서 모듈명 추출 / Extract MCP module name from stdio args."""
    if len(args) != 2:
        return None
    if args[0] == "-m" and args[1] in MCP_ALLOWED_SERVER_MODULES:
        return args[1]
    if args[0] == MCP_FROZEN_SERVER_FLAG and args[1] in MCP_ALLOWED_SERVER_MODULES:
        return args[1]
    return None


def validate_remote_mcp_url(
    url: str,
    *,
    resolve_dns: bool = False,
) -> tuple[str | None, str | None]:
    """
    원격 MCP HTTPS URL 검증 (allowlist 호스트·경로만).
    Validate remote MCP URL; only allowlisted HTTPS hosts and /mcp paths.
    DNS is optional so servers.json can load offline.
    """
    from urllib.parse import urlparse

    cleaned = (url or "").strip()
    if not cleaned:
        return None, "URL is empty."
    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        return None, "Remote MCP URL must use https."
    if parsed.username or parsed.password:
        return None, "Remote MCP URL must not include credentials."
    if parsed.port not in (None, 443):
        return None, "Remote MCP URL must use https port 443."
    if parsed.query or parsed.fragment:
        return None, "Remote MCP URL must not include query or fragment."
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        return None, "URL hostname is required."
    if hostname not in MCP_ALLOWED_REMOTE_HOSTS:
        return None, f"Remote MCP host is not allowlisted: {hostname}"
    path = (parsed.path or "/").rstrip("/") or "/"
    if path != "/mcp":
        return None, "Remote MCP path is not allowed."
    if resolve_dns:
        _, dns_error = validate_public_http_url(cleaned)
        if dns_error:
            return None, dns_error
    return cleaned, None


def validate_server_config(server: McpServerConfig) -> bool:
    """MCP 서버 설정 보안 검증 / Validate MCP server launch configuration."""
    transport = (server.transport or MCP_TRANSPORT_STDIO).strip().lower()
    if transport == MCP_TRANSPORT_HTTP:
        # 원격 HTTP는 Jamf 문서 MCP만 허용 / Only the Jamf docs MCP may use HTTP
        if server.id != MCP_JAMF_SERVER_ID:
            return False
        url, error = validate_remote_mcp_url(server.url)
        return error is None and bool(url)
    if transport != MCP_TRANSPORT_STDIO:
        return False
    if not _is_allowed_python(server.command):
        return False
    args = list(server.args)
    if _stdio_module_from_args(args) is None:
        return False
    root = _python_app_root().resolve()
    cwd = Path(server.cwd or str(root)).resolve()
    try:
        cwd.relative_to(root)
    except ValueError:
        # frozen 번들은 Resources 밖 cwd를 허용하지 않음 / Frozen apps still jail cwd under Resources
        return False
    return True


def sanitize_servers(servers: list[McpServerConfig]) -> list[McpServerConfig]:
    """검증 실패 서버 제거 / Drop servers that fail security validation."""
    return [server for server in servers if validate_server_config(server)]


def sanitize_server_warnings(servers: list[McpServerConfig]) -> list[str]:
    """검증 실패 서버 경고 / Warnings for servers that fail validation."""
    warnings: list[str] = []
    for server in servers:
        if validate_server_config(server):
            continue
        if server.is_remote() or (server.transport or "").strip().lower() == MCP_TRANSPORT_HTTP:
            warnings.append(
                f"{server.display_name()} (`{server.id}`): invalid remote MCP URL or host"
            )
            continue
        module = "?"
        if len(server.args) >= 2:
            module = str(server.args[1])
        warnings.append(
            f"{server.display_name()} (`{server.id}`): invalid module `{module}` or cwd"
        )
    return warnings


def _normalize_transport(value: object) -> str:
    """전송 방식 정규화 / Normalize MCP transport name."""
    transport = str(value or MCP_TRANSPORT_STDIO).strip().lower()
    if transport in {MCP_TRANSPORT_STDIO, MCP_TRANSPORT_HTTP}:
        return transport
    return MCP_TRANSPORT_STDIO


def parse_mcp_server_item(item: object) -> McpServerConfig | None:
    """
    번들·import용 MCP 항목 파싱 (알 수 없는 키 무시).
    Parse one MCP server dict for import; ignore unknown keys.
    """
    if not isinstance(item, dict):
        return None
    server_id = str(item.get("id") or "").strip()
    if not server_id:
        return None
    raw_args = item.get("args", [])
    args = [str(arg) for arg in raw_args] if isinstance(raw_args, list) else []
    transport = _normalize_transport(item.get("transport"))
    if "command" in item:
        command = str(item.get("command") or "")
    elif transport == MCP_TRANSPORT_HTTP:
        command = ""
    else:
        command = sys.executable
    try:
        return McpServerConfig(
            id=server_id,
            enabled=bool(item.get("enabled", True)),
            label=str(item.get("label", server_id)),
            command=command,
            args=args,
            cwd=str(item.get("cwd", "")),
            transport=transport,
            url=str(item.get("url", "")).strip(),
        )
    except (TypeError, ValueError):
        return None


@dataclass
class McpServerConfig:
    """MCP 서버 설정 / MCP server launch configuration."""

    id: str
    enabled: bool = True
    label: str = ""
    command: str = sys.executable
    args: list[str] = field(default_factory=list)
    cwd: str = ""
    transport: str = MCP_TRANSPORT_STDIO
    url: str = ""

    def display_name(self) -> str:
        """UI 표시 이름 / Human-readable server name."""
        return self.label or self.id

    def is_remote(self) -> bool:
        """원격 HTTP MCP 여부 / Whether this server uses remote HTTP transport."""
        return (self.transport or MCP_TRANSPORT_STDIO).strip().lower() == MCP_TRANSPORT_HTTP


def _heal_jamf_server_config(server: McpServerConfig) -> McpServerConfig:
    """Jamf 원격 MCP 기본값 복구 / Restore Jamf remote documentation MCP defaults."""
    url, _error = validate_remote_mcp_url(server.url or DEFAULT_MCP_JAMF_URL)
    label = (server.label or "").strip() or "Jamf Platform API (docs)"
    return McpServerConfig(
        id=MCP_JAMF_SERVER_ID,
        enabled=server.enabled,
        label=label,
        command="",
        args=[],
        cwd="",
        transport=MCP_TRANSPORT_HTTP,
        url=url or DEFAULT_MCP_JAMF_URL,
    )


def _heal_bundled_server_config(server: McpServerConfig) -> McpServerConfig:
    """
    번들 MCP 서버의 구 경로·타 인터프리터·frozen args 복구.
    Rewire bundled MCP servers after move, conda hijack, or frozen packaging.
    """
    if server.id == MCP_JAMF_SERVER_ID:
        return _heal_jamf_server_config(server)
    if server.is_remote():
        return server
    args = list(server.args)
    module_name = _stdio_module_from_args(args)
    # 구 -m / 신규 --mcp-server 모두 허용 후 현재 런타임 형식으로 정규화
    # Accept legacy -m or frozen flag, then normalize to the current runtime shape
    if module_name is None and len(args) == 2 and args[0] == "-m":
        module_name = args[1] if args[1] in MCP_ALLOWED_SERVER_MODULES else None
    if module_name is None:
        return server
    root = str(_python_app_root())
    desired_command = mcp_stdio_command()
    desired_args = mcp_stdio_args(module_name)
    try:
        same_python = _interpreter_path(server.command) == _interpreter_path(desired_command)
    except OSError:
        same_python = False
    if (
        same_python
        and list(server.args) == desired_args
        and (server.cwd or root) == root
        and validate_server_config(server)
    ):
        return server
    return McpServerConfig(
        id=server.id,
        enabled=server.enabled,
        label=server.label,
        command=desired_command,
        args=desired_args,
        cwd=root,
        transport=MCP_TRANSPORT_STDIO,
        url="",
    )


def heal_bundled_servers(servers: list[McpServerConfig]) -> tuple[list[McpServerConfig], bool]:
    """번들 MCP 서버 목록 복구 / Heal bundled MCP server configs in place."""
    healed = [_heal_bundled_server_config(server) for server in servers]
    changed = any(
        before.id != after.id
        or before.enabled != after.enabled
        or before.label != after.label
        or before.command != after.command
        or before.args != after.args
        or before.cwd != after.cwd
        or before.transport != after.transport
        or before.url != after.url
        for before, after in zip(servers, healed, strict=False)
    )
    return healed, changed


def default_servers() -> list[McpServerConfig]:
    """기본 MCP 서버 목록 / Default bundled MCP servers."""
    root = str(_python_app_root())
    command = mcp_stdio_command()

    def _stdio(server_id: str, label: str, module: str, *, enabled: bool = True) -> McpServerConfig:
        return McpServerConfig(
            id=server_id,
            enabled=enabled,
            label=label,
            command=command,
            args=mcp_stdio_args(module),
            cwd=root,
        )

    return [
        _stdio(MCP_OFFICE_SERVER_ID, "Local Pixel Office", "local_pixel_office.mcp.servers.office_server"),
        _stdio(MCP_EXCEL_SERVER_ID, "Local Excel", "local_pixel_office.mcp.servers.excel_server"),
        _stdio(MCP_MAIL_SERVER_ID, "System Mail (mailto)", "local_pixel_office.mcp.servers.mail_server"),
        _stdio(MCP_VSCODE_SERVER_ID, "VS Code Workspace", "local_pixel_office.mcp.servers.vscode_server"),
        _stdio(MCP_TERMINAL_SERVER_ID, "macOS Terminal", "local_pixel_office.mcp.servers.terminal_server"),
        McpServerConfig(
            id=MCP_JAMF_SERVER_ID,
            enabled=False,
            label="Jamf Platform API (docs)",
            command="",
            args=[],
            cwd="",
            transport=MCP_TRANSPORT_HTTP,
            url=DEFAULT_MCP_JAMF_URL,
        ),
        _stdio(
            MCP_JAMF_PRO_SERVER_ID,
            "Jamf Pro (read-only)",
            "local_pixel_office.mcp.servers.jamf_pro_server",
            enabled=False,
        ),
    ]


def _merge_missing_defaults(servers: list[McpServerConfig]) -> list[McpServerConfig]:
    """누락된 기본 서버 병합 / Append missing default servers."""
    existing = {server.id for server in servers}
    merged = list(servers)
    for default in default_servers():
        if default.id not in existing:
            merged.append(default)
    return merged


def mcp_servers_file_is_corrupt() -> bool:
    """servers.json 손상 여부 / Whether the last load found corrupt JSON."""
    return _servers_file_corrupt


def load_mcp_servers() -> list[McpServerConfig]:
    """MCP 설정 파일 로드 / Load MCP servers from disk."""
    global _servers_file_corrupt
    if not MCP_FILE.exists():
        _servers_file_corrupt = False
        servers = default_servers()
        save_mcp_servers(servers)
        return servers
    try:
        data = json.loads(MCP_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        # 손상 파일을 기본값으로 덮지 않음 / Keep the corrupt file; return in-memory defaults
        _servers_file_corrupt = True
        logger.error("MCP servers.json is corrupt; using defaults without overwrite: %s", MCP_FILE)
        return default_servers()
    _servers_file_corrupt = False
    raw_servers = data.get("servers", [])
    servers: list[McpServerConfig] = []
    for item in raw_servers:
        parsed = parse_mcp_server_item(item)
        if parsed is not None:
            servers.append(parsed)
    before_count = len(servers)
    servers = _merge_missing_defaults(servers)
    servers, healed = heal_bundled_servers(servers)
    servers = sanitize_servers(servers)
    # 기본 서버 추가·경로 복구·무효 서버 제거 시 저장
    # Persist when defaults merge, path heal, or invalid servers are dropped
    if len(servers) != before_count or healed:
        save_mcp_servers(servers)
    return servers or default_servers()


def save_mcp_servers(
    servers: list[McpServerConfig],
    *,
    recover_from_corrupt: bool = False,
) -> None:
    """MCP 설정 파일 저장 / Save MCP servers to disk."""
    global _servers_file_corrupt
    from local_pixel_office.mcp.pool_manager import mcp_pool_manager

    if _servers_file_corrupt and not recover_from_corrupt:
        logger.error("Refusing to overwrite corrupt MCP servers.json: %s", MCP_FILE)
        return
    if _servers_file_corrupt and recover_from_corrupt:
        backup = MCP_FILE.with_name(MCP_FILE.name + ".corrupt.bak")
        try:
            if MCP_FILE.exists():
                shutil.copy2(MCP_FILE, backup)
        except OSError:
            logger.exception("Failed to backup corrupt MCP servers.json")
    MCP_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {"servers": [asdict(server) for server in sanitize_servers(servers)]}
    write_text_atomically(
        MCP_FILE,
        json.dumps(payload, indent=2, ensure_ascii=False),
        mode=0o600,
    )
    _servers_file_corrupt = False
    mcp_pool_manager.invalidate(wait=False)


def enabled_servers(servers: list[McpServerConfig] | None = None) -> list[McpServerConfig]:
    """활성 MCP 서버만 반환 / Return enabled MCP servers only."""
    items = servers if servers is not None else load_mcp_servers()
    return [
        server
        for server in items
        if server.enabled and validate_server_config(server)
    ]


def server_to_stdio_params(server: McpServerConfig) -> dict[str, Any]:
    """stdio 실행 파라미터 / Build stdio launch parameters."""
    if server.is_remote() or not validate_server_config(server):
        raise ValueError(f"MCP server `{server.id}` failed security validation.")
    cwd = server.cwd or str(_python_app_root())
    return {
        "command": server.command,
        "args": list(server.args),
        "cwd": cwd,
    }


def server_to_http_url(server: McpServerConfig, *, resolve_dns: bool = True) -> str:
    """원격 MCP URL / Resolve validated remote MCP URL for connect."""
    if not server.is_remote() or not validate_server_config(server):
        raise ValueError(f"MCP server `{server.id}` failed security validation.")
    url, error = validate_remote_mcp_url(server.url, resolve_dns=resolve_dns)
    if error or not url:
        raise ValueError(error or f"MCP server `{server.id}` has an invalid URL.")
    return url
