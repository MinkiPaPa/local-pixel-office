"""진단 번들 생성 / Build a redacted diagnostics zip for support."""

from __future__ import annotations

import json
import platform
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from local_pixel_office.app_logging import APP_LOG_FILE
from local_pixel_office.config import AppConfig
from local_pixel_office.constants import APP_DATA_DIR, CONFIG_FILE, MCP_FILE
from local_pixel_office.version import APP_NAME, APP_VERSION, BUNDLE_IDENTIFIER


def _redact_config(config: AppConfig) -> dict[str, object]:
    """비밀 제외 설정 스냅샷 / Config snapshot without secrets."""
    return {
        "ollama_host": config.ollama_host,
        "ollama_model": config.ollama_model,
        "mcp_enabled": config.mcp_enabled,
        "mcp_terminal_risk_ack": config.mcp_terminal_risk_ack,
        "mcp_terminal_confirm_each": config.mcp_terminal_confirm_each,
        "mcp_tool_confirm_writes": config.mcp_tool_confirm_writes,
        "jamf_pro_ack": config.jamf_pro_ack,
        "jamf_pro_url": config.jamf_pro_url,
        "jamf_pro_username": config.jamf_pro_username,
        "schedule_enabled": config.schedule_enabled,
        "schedule_interval_sec": config.schedule_interval_sec,
        "schedule_jobs": list(config.schedule_jobs or []),
        "rag_enabled": config.rag_enabled,
        "rag_watch_folder": bool(str(config.rag_watch_folder or "").strip()),
        "vscode_workspace": bool(str(config.vscode_workspace or "").strip()),
        "mail_client": config.mail_client,
        "mail_watch_enabled": config.mail_watch_enabled,
    }


def _tail_log(path: Path, max_bytes: int = 100_000) -> str:
    """로그 꼬리 / Tail of log file."""
    if not path.is_file():
        return "(no log file)"
    try:
        data = path.read_bytes()
    except OSError as exc:
        return f"(failed to read log: {exc})"
    if len(data) > max_bytes:
        data = data[-max_bytes:]
    return data.decode("utf-8", errors="replace")


def build_diagnostics_zip(dest: Path, config: AppConfig | None = None) -> Path:
    """
    진단 zip 생성 (비밀번호·토큰 제외).
    Write a support zip with version, redacted config, MCP list, and log tail.
    """
    cfg = config or AppConfig.load()
    dest = Path(dest)
    if dest.suffix.lower() != ".zip":
        dest = dest.with_suffix(".zip")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    meta = {
        "app": APP_NAME,
        "version": APP_VERSION,
        "bundle_id": BUNDLE_IDENTIFIER,
        "generated_at_utc": stamp,
        "python": sys.version,
        "platform": platform.platform(),
        "app_data_dir": str(APP_DATA_DIR),
    }
    mcp_summary: list[dict[str, object]] = []
    if MCP_FILE.is_file():
        try:
            raw = json.loads(MCP_FILE.read_text(encoding="utf-8"))
            for item in raw.get("servers", []):
                if not isinstance(item, dict):
                    continue
                mcp_summary.append(
                    {
                        "id": item.get("id"),
                        "enabled": item.get("enabled"),
                        "label": item.get("label"),
                        "transport": item.get("transport"),
                        "url": item.get("url"),
                        # command/args는 경로만 길이로 / Omit full command paths
                        "has_command": bool(str(item.get("command") or "").strip()),
                    }
                )
        except (json.JSONDecodeError, OSError, TypeError, ValueError):
            mcp_summary = [{"error": "failed to parse servers.json"}]

    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("meta.json", json.dumps(meta, indent=2, ensure_ascii=False))
        zf.writestr(
            "config_redacted.json",
            json.dumps(_redact_config(cfg), indent=2, ensure_ascii=False),
        )
        zf.writestr(
            "mcp_servers_summary.json",
            json.dumps(mcp_summary, indent=2, ensure_ascii=False),
        )
        zf.writestr("app_log_tail.txt", _tail_log(APP_LOG_FILE))
        zf.writestr(
            "README.txt",
            (
                f"{APP_NAME} diagnostics bundle\n"
                "Contains no Keychain passwords or Outlook tokens.\n"
                f"config path exists: {CONFIG_FILE.exists()}\n"
            ),
        )
    return dest
