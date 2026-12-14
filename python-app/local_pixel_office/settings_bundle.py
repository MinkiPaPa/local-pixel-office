"""설정 묶음보내기·가져오기 / Settings bundle export and import."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from local_pixel_office.config import (
    AppConfig,
    _normalize_outlook_graph_client_id,
    clamp_mail_watch_interval_sec,
    clamp_schedule_interval_sec,
    sanitize_ollama_host,
)
from local_pixel_office.constants import MCP_JAMF_PRO_SERVER_ID, MCP_TERMINAL_SERVER_ID
from local_pixel_office.layout_store import read_layout, validate_layout, write_layout
from local_pixel_office.mail.inbox import normalize_mail_client
from local_pixel_office.mcp.config_store import (
    McpServerConfig,
    load_mcp_servers,
    parse_mcp_server_item,
    sanitize_server_warnings,
    sanitize_servers,
    save_mcp_servers,
)
from local_pixel_office.persistence import write_text_atomically

SETTINGS_BUNDLE_VERSION = 1
SETTINGS_BUNDLE_MAX_BYTES = 5 * 1024 * 1024
SETTINGS_BUNDLE_MAX_MCP_SERVERS = 64
SETTINGS_BUNDLE_MAX_AGENT_META = 64


@dataclass
class SettingsImportResult:
    """가져오기 결과 / Settings bundle import outcome."""

    config: AppConfig
    warnings: list[str]


def _config_export_payload(config: AppConfig) -> dict[str, Any]:
    """보내기용 설정 / Config payload without per-agent chat history."""
    payload = asdict(config)
    payload.pop("_disk_corrupt", None)
    agent_meta: dict[str, Any] = {}
    for key, meta in payload.get("agent_meta", {}).items():
        if not isinstance(meta, dict):
            continue
        trimmed = {k: v for k, v in meta.items() if k != "messages"}
        agent_meta[str(key)] = trimmed
    payload["agent_meta"] = agent_meta
    return payload


def _reset_imported_risk_flags(config: AppConfig) -> tuple[AppConfig, list[str]]:
    """가져오기 후 고위험 권한 재확인 / Require re-ack of high-risk flags after import."""
    notes: list[str] = []
    terminal_ack = bool(config.mcp_terminal_risk_ack)
    allow_interpreters = bool(config.mcp_terminal_allow_interpreters)
    jamf_ack = bool(config.jamf_pro_ack)
    allow_remote = bool(config.ollama_allow_remote)
    if terminal_ack:
        notes.append(
            "Terminal MCP risk acknowledgement was reset. Re-confirm in MCP settings."
        )
    if allow_interpreters:
        notes.append(
            "Terminal interpreter opt-in was reset. Re-enable in MCP settings if needed."
        )
    if jamf_ack:
        notes.append(
            "Jamf Pro acknowledgement was reset. Re-confirm in MCP settings."
        )
    if allow_remote:
        notes.append(
            "Remote Ollama host permission was reset. Re-enable in Settings if needed."
        )
    host = config.ollama_host
    if allow_remote:
        host = sanitize_ollama_host(host, allow_remote=False)
    return (
        replace(
            config,
            mcp_terminal_risk_ack=False,
            mcp_terminal_allow_interpreters=False,
            jamf_pro_ack=False,
            ollama_allow_remote=False,
            ollama_host=host,
        ),
        notes,
    )


def export_settings_bundle(target: Path, config: AppConfig) -> None:
    """설정·MCP·레이아웃보내기 / Export config, MCP servers, and layout."""
    bundle = {
        "bundle_version": SETTINGS_BUNDLE_VERSION,
        "config": _config_export_payload(config),
        "mcp_servers": [asdict(server) for server in load_mcp_servers()],
        "layout": read_layout(),
    }
    write_text_atomically(target, json.dumps(bundle, indent=2, ensure_ascii=False))


def _strip_agent_meta_messages(raw: object) -> dict[str, Any]:
    """agent_meta에서 messages 제거 / Drop chat messages from imported agent_meta."""
    if not isinstance(raw, dict):
        return {}
    stripped: dict[str, Any] = {}
    for key, meta in raw.items():
        if not isinstance(meta, dict):
            continue
        stripped[str(key)] = {k: v for k, v in meta.items() if k != "messages"}
    return stripped


def _apply_config_bundle(config: AppConfig, data: dict[str, Any]) -> AppConfig:
    """설정 복원 / Restore AppConfig fields from bundle."""
    allow_remote = bool(data.get("ollama_allow_remote", config.ollama_allow_remote))
    ollama_host = sanitize_ollama_host(
        data.get("ollama_host", config.ollama_host),
        allow_remote=allow_remote,
    )
    raw_agent_meta = data.get("agent_meta", config.agent_meta)
    agent_meta = (
        _strip_agent_meta_messages(raw_agent_meta)
        if raw_agent_meta is not None
        else config.agent_meta
    )
    return AppConfig(
        ollama_host=ollama_host,
        ollama_model=str(data.get("ollama_model", config.ollama_model)),
        allowed_agent_models=[
            str(model).strip()
            for model in data.get("allowed_agent_models", config.allowed_agent_models)
            if str(model).strip()
        ],
        sound_enabled=bool(data.get("sound_enabled", config.sound_enabled)),
        zoom=int(data.get("zoom", config.zoom)),
        window_geometry=data.get("window_geometry", config.window_geometry),
        agent_meta=agent_meta,
        rag_enabled=bool(data.get("rag_enabled", config.rag_enabled)),
        rag_embed_model=str(data.get("rag_embed_model", config.rag_embed_model)),
        rag_chunk_size=int(data.get("rag_chunk_size", config.rag_chunk_size)),
        rag_chunk_overlap=int(data.get("rag_chunk_overlap", config.rag_chunk_overlap)),
        rag_top_k=int(data.get("rag_top_k", config.rag_top_k)),
        rag_watch_folder=str(data.get("rag_watch_folder", config.rag_watch_folder)),
        web_search_enabled=bool(data.get("web_search_enabled", config.web_search_enabled)),
        web_search_max_results=int(
            data.get("web_search_max_results", config.web_search_max_results)
        ),
        web_search_mode=str(data.get("web_search_mode", config.web_search_mode)),
        mcp_enabled=bool(data.get("mcp_enabled", config.mcp_enabled)),
        mcp_terminal_risk_ack=bool(
            data.get("mcp_terminal_risk_ack", config.mcp_terminal_risk_ack)
        ),
        mcp_terminal_allow_interpreters=bool(
            data.get("mcp_terminal_allow_interpreters", config.mcp_terminal_allow_interpreters)
        ),
        mcp_terminal_confirm_each=bool(
            data.get("mcp_terminal_confirm_each", config.mcp_terminal_confirm_each)
        ),
        mcp_tool_confirm_writes=bool(
            data.get("mcp_tool_confirm_writes", config.mcp_tool_confirm_writes)
        ),
        jamf_pro_ack=bool(data.get("jamf_pro_ack", config.jamf_pro_ack)),
        jamf_pro_url=str(data.get("jamf_pro_url", config.jamf_pro_url) or "").strip(),
        jamf_pro_username=str(
            data.get("jamf_pro_username", config.jamf_pro_username) or ""
        ).strip(),
        ollama_allow_remote=allow_remote,
        vscode_workspace=str(data.get("vscode_workspace", config.vscode_workspace)),
        vscode_open_after_write=bool(
            data.get("vscode_open_after_write", config.vscode_open_after_write)
        ),
        mcp_max_tool_rounds=int(data.get("mcp_max_tool_rounds", config.mcp_max_tool_rounds)),
        mcp_chat_timeout_sec=float(
            data.get("mcp_chat_timeout_sec", config.mcp_chat_timeout_sec)
        ),
        mail_client=normalize_mail_client(data.get("mail_client", config.mail_client)),
        mail_watch_enabled=bool(
            data.get("mail_watch_enabled", config.mail_watch_enabled)
        ),
        mail_watch_interval_sec=clamp_mail_watch_interval_sec(
            data.get("mail_watch_interval_sec", config.mail_watch_interval_sec)
        ),
        outlook_graph_client_id=_normalize_outlook_graph_client_id(
            data.get("outlook_graph_client_id", config.outlook_graph_client_id)
        ),
        rag_watch_auto_analyze=bool(
            data.get("rag_watch_auto_analyze", config.rag_watch_auto_analyze)
        ),
        rag_watch_auto_analyze_cooldown_sec=max(
            0,
            int(
                data.get(
                    "rag_watch_auto_analyze_cooldown_sec",
                    config.rag_watch_auto_analyze_cooldown_sec,
                )
            ),
        ),
        schedule_enabled=bool(data.get("schedule_enabled", config.schedule_enabled)),
        schedule_interval_sec=clamp_schedule_interval_sec(
            data.get("schedule_interval_sec", config.schedule_interval_sec)
        ),
        schedule_jobs=[
            str(job).strip()
            for job in data.get("schedule_jobs", config.schedule_jobs)
            if str(job).strip()
        ],
    )


def import_settings_bundle(source: Path, config: AppConfig) -> SettingsImportResult:
    """설정 묶음 가져오기 / Import settings bundle and persist to disk."""
    try:
        bundle_size = source.stat().st_size
    except OSError as exc:
        raise ValueError(f"Cannot read settings bundle: {exc}") from exc
    if bundle_size > SETTINGS_BUNDLE_MAX_BYTES:
        raise ValueError(
            f"Settings bundle is too large ({bundle_size} bytes). "
            f"Maximum allowed size is {SETTINGS_BUNDLE_MAX_BYTES} bytes."
        )
    raw = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Invalid settings bundle: root must be an object.")
    version = int(raw.get("bundle_version", 0))
    if version != SETTINGS_BUNDLE_VERSION:
        raise ValueError(f"Unsupported settings bundle version: {version}")

    warnings: list[str] = []
    config_data = raw.get("config")
    if not isinstance(config_data, dict):
        raise ValueError("Invalid settings bundle: missing config object.")
    agent_meta = config_data.get("agent_meta")
    if isinstance(agent_meta, dict) and len(agent_meta) > SETTINGS_BUNDLE_MAX_AGENT_META:
        raise ValueError(
            f"Settings bundle contains too many agent_meta entries "
            f"({len(agent_meta)} > {SETTINGS_BUNDLE_MAX_AGENT_META})."
        )
    from local_pixel_office.jamf_pro.credentials import clear_jamf_pro_password
    from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url

    previous_url, _previous_error = validate_jamf_pro_url(config.jamf_pro_url)
    updated = _apply_config_bundle(config, config_data)
    updated, risk_notes = _reset_imported_risk_flags(updated)
    warnings.extend(risk_notes)
    new_url, _new_error = validate_jamf_pro_url(updated.jamf_pro_url)
    if previous_url and previous_url != (new_url or ""):
        clear_jamf_pro_password()
        warnings.append(
            "Jamf Pro password was cleared because the server URL changed."
        )
    updated.save()

    mcp_servers = raw.get("mcp_servers")
    if isinstance(mcp_servers, list):
        if len(mcp_servers) > SETTINGS_BUNDLE_MAX_MCP_SERVERS:
            raise ValueError(
                f"Settings bundle contains too many MCP servers "
                f"({len(mcp_servers)} > {SETTINGS_BUNDLE_MAX_MCP_SERVERS})."
            )
        parsed: list[McpServerConfig] = []
        for item in mcp_servers:
            server = parse_mcp_server_item(item)
            if server is not None:
                parsed.append(server)
            elif isinstance(item, dict):
                warnings.append(
                    f"Skipped invalid MCP server entry: {item.get('id', '?')}"
                )
        warnings.extend(sanitize_server_warnings(parsed))
        servers = sanitize_servers(parsed)
        # UI와 동일: ack 없으면 터미널 강제 off / Match dialog: force-disable terminal without ack
        if not updated.mcp_terminal_risk_ack:
            forced_off = False
            next_servers: list[McpServerConfig] = []
            for server in servers:
                if server.id == MCP_TERMINAL_SERVER_ID and server.enabled:
                    next_servers.append(replace(server, enabled=False))
                    forced_off = True
                else:
                    next_servers.append(server)
            servers = next_servers
            if forced_off:
                warnings.append(
                    "Terminal MCP was disabled because mcp_terminal_risk_ack is false."
                )
        # ack 없으면 Jamf Pro 서버 강제 off / Force-disable Jamf Pro MCP without ack
        if not updated.jamf_pro_ack:
            forced_off = False
            next_servers: list[McpServerConfig] = []
            for server in servers:
                if server.id == MCP_JAMF_PRO_SERVER_ID and server.enabled:
                    next_servers.append(replace(server, enabled=False))
                    forced_off = True
                else:
                    next_servers.append(server)
            servers = next_servers
            if forced_off:
                warnings.append(
                    "Jamf Pro MCP was disabled because jamf_pro_ack is false."
                )
        save_mcp_servers(servers)

    layout = raw.get("layout")
    if isinstance(layout, dict):
        validate_layout(layout)
        write_layout(layout)

    return SettingsImportResult(config=updated, warnings=warnings)
