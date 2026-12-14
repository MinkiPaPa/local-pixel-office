"""설정 저장/로드 / Configuration persistence."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from typing import Any

from local_pixel_office.constants import (
    CONFIG_FILE,
    DEFAULT_MAIL_CLIENT,
    DEFAULT_MAIL_WATCH_ENABLED,
    DEFAULT_MAIL_WATCH_INTERVAL_SEC,
    DEFAULT_MCP_CHAT_TIMEOUT_SEC,
    DEFAULT_MCP_MAX_TOOL_ROUNDS,
    DEFAULT_OLLAMA_HOST,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_RAG_CHUNK_OVERLAP,
    DEFAULT_RAG_CHUNK_SIZE,
    DEFAULT_RAG_EMBED_MODEL,
    DEFAULT_RAG_TOP_K,
    DEFAULT_SCHEDULE_ENABLED,
    DEFAULT_SCHEDULE_INTERVAL_SEC,
    DEFAULT_VSCODE_OPEN_AFTER_WRITE,
    DEFAULT_WEB_SEARCH_ENABLED,
    DEFAULT_WEB_SEARCH_MAX_RESULTS,
    DEFAULT_WEB_SEARCH_MODE,
    MAIL_WATCH_INTERVAL_MAX_SEC,
    MAIL_WATCH_INTERVAL_MIN_SEC,
    SCHEDULE_INTERVAL_MAX_SEC,
    SCHEDULE_INTERVAL_MIN_SEC,
    WEB_SEARCH_MODES,
    ZOOM_DEFAULT,
)
from local_pixel_office.ollama_host import validate_ollama_host
from local_pixel_office.persistence import write_text_atomically


def _normalize_outlook_graph_client_id(value: object) -> str:
    """Graph client_id 정규화 (빈 문자열 = 기본값) / Normalize optional Graph client id."""
    return str(value or "").strip()


def _normalize_web_search_mode(value: object) -> str:
    """웹 검색 모드 정규화 / Normalize persisted web search mode."""
    mode = str(value or DEFAULT_WEB_SEARCH_MODE).strip().lower()
    if mode in WEB_SEARCH_MODES:
        return mode
    return DEFAULT_WEB_SEARCH_MODE


def clamp_schedule_interval_sec(value: object) -> int:
    """스케줄 주기(초) 클램프 / Clamp schedule automation interval seconds."""
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        seconds = DEFAULT_SCHEDULE_INTERVAL_SEC
    return max(SCHEDULE_INTERVAL_MIN_SEC, min(SCHEDULE_INTERVAL_MAX_SEC, seconds))


def clamp_mail_watch_interval_sec(value: object) -> int:
    """메일 감시 주기(초) 클램프 / Clamp mail-watch poll interval seconds."""
    try:
        sec = int(value)
    except (TypeError, ValueError):
        sec = DEFAULT_MAIL_WATCH_INTERVAL_SEC
    return max(MAIL_WATCH_INTERVAL_MIN_SEC, min(MAIL_WATCH_INTERVAL_MAX_SEC, sec))


def _sanitize_loaded_ollama_host(
    raw_host: object,
    allow_remote: bool,
) -> tuple[str, str | None]:
    """로드된 Ollama 호스트 검증 / Validate persisted Ollama host on load."""
    host, error = validate_ollama_host(str(raw_host or DEFAULT_OLLAMA_HOST), allow_remote=allow_remote)
    if error or not host:
        return (
            DEFAULT_OLLAMA_HOST,
            f"저장된 Ollama 호스트가 유효하지 않아 기본값을 사용합니다.\n{error}",
        )
    return host, None


def sanitize_ollama_host(raw_host: object, allow_remote: bool) -> str:
    """Ollama 호스트 정규화 / Return a validated Ollama host string."""
    host, _warning = _sanitize_loaded_ollama_host(raw_host, allow_remote)
    return host


@dataclass
class AppConfig:
    """앱 설정 / Application settings."""

    ollama_host: str = DEFAULT_OLLAMA_HOST
    ollama_model: str = DEFAULT_OLLAMA_MODEL
    allowed_agent_models: list[str] = field(default_factory=list)
    sound_enabled: bool = True
    zoom: int = ZOOM_DEFAULT
    window_geometry: dict[str, int] | None = None
    agent_meta: dict[str, dict[str, Any]] = field(default_factory=dict)
    rag_enabled: bool = True
    rag_embed_model: str = DEFAULT_RAG_EMBED_MODEL
    rag_chunk_size: int = DEFAULT_RAG_CHUNK_SIZE
    rag_chunk_overlap: int = DEFAULT_RAG_CHUNK_OVERLAP
    rag_top_k: int = DEFAULT_RAG_TOP_K
    rag_watch_folder: str = ""
    web_search_enabled: bool = DEFAULT_WEB_SEARCH_ENABLED
    web_search_max_results: int = DEFAULT_WEB_SEARCH_MAX_RESULTS
    web_search_mode: str = DEFAULT_WEB_SEARCH_MODE
    mcp_enabled: bool = True
    # 터미널 MCP 고위험 인지 확인 / User acknowledged Terminal MCP risk
    mcp_terminal_risk_ack: bool = False
    # python/node 등 인터프리터 실행 옵트인 / Opt-in for interpreter executables
    mcp_terminal_allow_interpreters: bool = False
    # 터미널 명령마다 GUI 확인 / Confirm each terminal command in the UI before run
    mcp_terminal_confirm_each: bool = True
    # Excel/VS Code 쓰기 도구 Confirm / Confirm mutating Excel/VS Code MCP tools
    mcp_tool_confirm_writes: bool = True
    # Jamf Pro 인스턴스 연결 확인 (read-only) / User acknowledged Jamf Pro read-only access
    jamf_pro_ack: bool = False
    jamf_pro_url: str = ""
    jamf_pro_username: str = ""
    ollama_allow_remote: bool = False
    vscode_workspace: str = ""
    vscode_open_after_write: bool = True
    mcp_max_tool_rounds: int = DEFAULT_MCP_MAX_TOOL_ROUNDS
    mcp_chat_timeout_sec: float = DEFAULT_MCP_CHAT_TIMEOUT_SEC
    mail_client: str = DEFAULT_MAIL_CLIENT
    mail_watch_enabled: bool = DEFAULT_MAIL_WATCH_ENABLED
    mail_watch_interval_sec: int = DEFAULT_MAIL_WATCH_INTERVAL_SEC
    # 비우면 DEFAULT_OUTLOOK_GRAPH_CLIENT_ID / Empty uses default public client
    outlook_graph_client_id: str = ""
    # 감시 폴더 인덱싱 후 자동 분석 / Auto-analyze newly indexed watch files
    rag_watch_auto_analyze: bool = True
    rag_watch_auto_analyze_cooldown_sec: int = 30
    # 스케줄 자동화 / Scheduled agent automations
    schedule_enabled: bool = DEFAULT_SCHEDULE_ENABLED
    schedule_interval_sec: int = DEFAULT_SCHEDULE_INTERVAL_SEC
    # 예: ["jamf_os_summary", "rag_report"] / Enabled schedule job ids
    schedule_jobs: list[str] = field(default_factory=list)
    # 손상된 config.json을 기본값으로 덮지 않음 / Refuse overwrite after corrupt load
    _disk_corrupt: bool = field(default=False, repr=False, compare=False)

    @classmethod
    def load(cls) -> AppConfig:
        """설정 파일에서 로드 / Load from config file."""
        config, _warning = cls.load_with_status()
        return config

    @classmethod
    def load_with_status(cls) -> tuple[AppConfig, str | None]:
        """설정 로드 + 경고 메시지 / Load config and optional parse warning."""
        # 지연 import로 mail↔config 순환 방지 / Lazy import avoids mail↔config cycle
        from local_pixel_office.mail.inbox import normalize_mail_client

        if not CONFIG_FILE.exists():
            return cls(), None
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            allow_remote = bool(data.get("ollama_allow_remote", False))
            ollama_host, host_warning = _sanitize_loaded_ollama_host(
                data.get("ollama_host", DEFAULT_OLLAMA_HOST),
                allow_remote=allow_remote,
            )
            return (
                cls(
                    ollama_host=ollama_host,
                    ollama_model=data.get("ollama_model", DEFAULT_OLLAMA_MODEL),
                    allowed_agent_models=[
                        str(model).strip()
                        for model in data.get("allowed_agent_models", [])
                        if str(model).strip()
                    ],
                    sound_enabled=bool(data.get("sound_enabled", True)),
                    zoom=int(data.get("zoom", ZOOM_DEFAULT)),
                    window_geometry=data.get("window_geometry"),
                    agent_meta=data.get("agent_meta", {}),
                    rag_enabled=bool(data.get("rag_enabled", True)),
                    rag_embed_model=str(data.get("rag_embed_model", DEFAULT_RAG_EMBED_MODEL)),
                    rag_chunk_size=int(data.get("rag_chunk_size", DEFAULT_RAG_CHUNK_SIZE)),
                    rag_chunk_overlap=int(data.get("rag_chunk_overlap", DEFAULT_RAG_CHUNK_OVERLAP)),
                    rag_top_k=int(data.get("rag_top_k", DEFAULT_RAG_TOP_K)),
                    rag_watch_folder=str(data.get("rag_watch_folder", "")),
                    web_search_enabled=bool(data.get("web_search_enabled", DEFAULT_WEB_SEARCH_ENABLED)),
                    web_search_max_results=int(
                        data.get("web_search_max_results", DEFAULT_WEB_SEARCH_MAX_RESULTS)
                    ),
                    web_search_mode=_normalize_web_search_mode(
                        data.get("web_search_mode", DEFAULT_WEB_SEARCH_MODE)
                    ),
                    mcp_enabled=bool(data.get("mcp_enabled", True)),
                    mcp_terminal_risk_ack=bool(data.get("mcp_terminal_risk_ack", False)),
                    mcp_terminal_allow_interpreters=bool(
                        data.get("mcp_terminal_allow_interpreters", False)
                    ),
                    mcp_terminal_confirm_each=bool(
                        data.get("mcp_terminal_confirm_each", True)
                    ),
                    mcp_tool_confirm_writes=bool(
                        data.get("mcp_tool_confirm_writes", True)
                    ),
                    jamf_pro_ack=bool(data.get("jamf_pro_ack", False)),
                    jamf_pro_url=str(data.get("jamf_pro_url", "") or "").strip(),
                    jamf_pro_username=str(data.get("jamf_pro_username", "") or "").strip(),
                    ollama_allow_remote=bool(data.get("ollama_allow_remote", False)),
                    vscode_workspace=str(data.get("vscode_workspace", "")),
                    vscode_open_after_write=bool(
                        data.get("vscode_open_after_write", DEFAULT_VSCODE_OPEN_AFTER_WRITE)
                    ),
                    mcp_max_tool_rounds=int(
                        data.get("mcp_max_tool_rounds", DEFAULT_MCP_MAX_TOOL_ROUNDS)
                    ),
                    mcp_chat_timeout_sec=float(
                        data.get("mcp_chat_timeout_sec", DEFAULT_MCP_CHAT_TIMEOUT_SEC)
                    ),
                    mail_client=normalize_mail_client(
                        data.get("mail_client", DEFAULT_MAIL_CLIENT)
                    ),
                    mail_watch_enabled=bool(
                        data.get("mail_watch_enabled", DEFAULT_MAIL_WATCH_ENABLED)
                    ),
                    mail_watch_interval_sec=clamp_mail_watch_interval_sec(
                        data.get(
                            "mail_watch_interval_sec",
                            DEFAULT_MAIL_WATCH_INTERVAL_SEC,
                        )
                    ),
                    outlook_graph_client_id=_normalize_outlook_graph_client_id(
                        data.get("outlook_graph_client_id", "")
                    ),
                    rag_watch_auto_analyze=bool(
                        data.get("rag_watch_auto_analyze", True)
                    ),
                    rag_watch_auto_analyze_cooldown_sec=max(
                        0,
                        int(data.get("rag_watch_auto_analyze_cooldown_sec", 30)),
                    ),
                    schedule_enabled=bool(
                        data.get("schedule_enabled", DEFAULT_SCHEDULE_ENABLED)
                    ),
                    schedule_interval_sec=clamp_schedule_interval_sec(
                        data.get(
                            "schedule_interval_sec",
                            DEFAULT_SCHEDULE_INTERVAL_SEC,
                        )
                    ),
                    schedule_jobs=[
                        str(job).strip()
                        for job in data.get("schedule_jobs", [])
                        if str(job).strip()
                    ],
                ),
                host_warning,
            )
        except (json.JSONDecodeError, OSError, TypeError, ValueError):
            fallback = cls()
            fallback._disk_corrupt = True
            return (
                fallback,
                f"설정 파일을 읽을 수 없어 기본값을 사용합니다:\n{CONFIG_FILE}",
            )

    def save(self, *, recover_from_corrupt: bool = False) -> None:
        """설정 파일에 저장 / Save to config file."""
        if self._disk_corrupt and not recover_from_corrupt:
            # 손상 파일을 기본값으로 덮지 않음 / Do not wipe a corrupt config with defaults
            return
        if self._disk_corrupt and recover_from_corrupt:
            backup = CONFIG_FILE.with_name(CONFIG_FILE.name + ".corrupt.bak")
            try:
                if CONFIG_FILE.exists():
                    shutil.copy2(CONFIG_FILE, backup)
            except OSError:
                pass
        payload = {key: value for key, value in asdict(self).items() if key != "_disk_corrupt"}
        write_text_atomically(
            CONFIG_FILE,
            json.dumps(payload, indent=2, ensure_ascii=False),
            mode=0o600,
        )
        self._disk_corrupt = False
