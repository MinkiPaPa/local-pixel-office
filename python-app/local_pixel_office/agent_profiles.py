"""에이전트 역할·도구 프로필 / Agent role and tool profiles."""

from __future__ import annotations

from dataclasses import dataclass

from local_pixel_office.config import AppConfig
from local_pixel_office.mcp.terminal_paths import build_terminal_system_prompt
from local_pixel_office.vscode_workspace import build_vscode_system_prompt

AGENT_PROFILE_GENERAL = "general"
AGENT_PROFILE_CODING = "coding"
AGENT_PROFILE_DOCUMENT = "document"
AGENT_PROFILE_MAIL = "mail"
AGENT_PROFILE_JAMF = "jamf_pro"

AGENT_PROFILE_IDS = (
    AGENT_PROFILE_GENERAL,
    AGENT_PROFILE_CODING,
    AGENT_PROFILE_DOCUMENT,
    AGENT_PROFILE_MAIL,
    AGENT_PROFILE_JAMF,
)

AGENT_PROFILE_LABELS: dict[str, str] = {
    AGENT_PROFILE_GENERAL: "일반",
    AGENT_PROFILE_CODING: "코딩",
    AGENT_PROFILE_DOCUMENT: "문서",
    AGENT_PROFILE_MAIL: "메일",
    AGENT_PROFILE_JAMF: "Jamf",
}

# 팔레트 기본 프로필 / Default profile per character palette
PALETTE_DEFAULT_PROFILES: tuple[str, ...] = (
    AGENT_PROFILE_GENERAL,
    AGENT_PROFILE_DOCUMENT,
    AGENT_PROFILE_GENERAL,
    AGENT_PROFILE_MAIL,
    AGENT_PROFILE_CODING,
    AGENT_PROFILE_GENERAL,
)


@dataclass(frozen=True)
class AgentProfile:
    """프로필 정의 / Agent profile definition."""

    id: str
    label: str
    system_prompt: str
    emphasize_mcp: tuple[str, ...]


_PROFILES: dict[str, AgentProfile] = {
    AGENT_PROFILE_GENERAL: AgentProfile(
        id=AGENT_PROFILE_GENERAL,
        label="일반",
        system_prompt=(
            "You are a helpful office assistant. Use MCP tools when they clearly help. "
            "Prefer local knowledge search for document questions and search_web for current public facts."
        ),
        emphasize_mcp=(),
    ),
    AGENT_PROFILE_CODING: AgentProfile(
        id=AGENT_PROFILE_CODING,
        label="코딩",
        system_prompt=(
            "You are a coding-focused assistant. Prefer VS Code workspace MCP tools for file edits, "
            "reading code, and project changes. Use terminal MCP tools for shell commands in the workspace. "
            "When the user asks about Jamf Platform APIs or integration code, use jamf MCP documentation tools. "
            "When the user asks about computers, policies, or Smart Groups in their Jamf Pro instance, use jamf_pro MCP tools. "
            "Explain code changes clearly and keep diffs minimal."
        ),
        emphasize_mcp=("vscode", "terminal", "jamf", "jamf_pro"),
    ),
    AGENT_PROFILE_DOCUMENT: AgentProfile(
        id=AGENT_PROFILE_DOCUMENT,
        label="문서",
        system_prompt=(
            "You are a document and knowledge assistant. Prefer office/RAG search tools and Excel MCP "
            "for spreadsheets. Summarize indexed documents accurately and cite file names when possible."
        ),
        emphasize_mcp=("office", "excel"),
    ),
    AGENT_PROFILE_MAIL: AgentProfile(
        id=AGENT_PROFILE_MAIL,
        label="메일",
        system_prompt=(
            "You are an email drafting assistant. Use mail MCP tools with TO/내용 tagged format and "
            "open_mail_compose when the user wants to send email on macOS."
        ),
        emphasize_mcp=("mail",),
    ),
    AGENT_PROFILE_JAMF: AgentProfile(
        id=AGENT_PROFILE_JAMF,
        label="Jamf",
        system_prompt=(
            "You are a Jamf Pro IT assistant. Prefer jamf_pro MCP tools to search and "
            "explain the connected Jamf Pro instance (computers, mobile devices, policies, "
            "groups, scripts). For questions like what Jamf Pro URL is configured, call "
            "get_jamf_pro_connection_info. For live auth/API checks, call jamf_pro_health. "
            "For configuration profile lists, call search_osx_configuration_profiles "
            "(macOS, default) or search_mobile_configuration_profiles (iOS/iPadOS) "
            "immediately with an empty query. Do not invent results. "
            "When the user says 프로필 ID N, 프로필 N 상세, profile id N, or a bare "
            "numeric profile id, treat it as a Jamf Pro configuration profile on the "
            "connected instance — do not ask which system. Immediately call "
            "get_osx_configuration_profile or get_mobile_configuration_profile with that id "
            "(or search_* with the numeric query — both return full detail). "
            "Always include payload_settings / custom_settings key:value lines from the tool "
            "output in your reply (especially Custom Settings preference domain keys). "
            "Do not replace them with a one-line paraphrase. "
            "When the user names a category with profiles (e.g. 'Jamf 카테고리의 configuration "
            "profiles', 'Management 카테고리 프로필'), immediately call search_* with "
            "category set to that name and an empty query — do NOT call list_categories first. "
            "Only if no category name is given, call list_categories first, then search_*. "
            "Do not put the category name in the query argument. For questions like how many Macs or how many devices run "
            "macOS 26 / a specific OS version, call count_computers_by_os or "
            "summarize_computer_os_versions. Use explain_policy when the user points at a policy. "
            "Stay read-only: do not claim you can change Jamf objects. "
            "Use jamf documentation MCP tools for public API how-to questions."
        ),
        emphasize_mcp=("jamf_pro", "jamf"),
    ),
}


def normalize_agent_profile(profile: str | None, palette: int = 0) -> str:
    """프로필 ID 정규화 / Normalize profile id with palette fallback."""
    cleaned = str(profile or "").strip().lower()
    if cleaned in AGENT_PROFILE_IDS:
        return cleaned
    safe_palette = max(0, min(len(PALETTE_DEFAULT_PROFILES) - 1, palette))
    return PALETTE_DEFAULT_PROFILES[safe_palette]


def get_agent_profile(profile: str | None, palette: int = 0) -> AgentProfile:
    """프로필 조회 / Resolve agent profile."""
    profile_id = normalize_agent_profile(profile, palette)
    return _PROFILES[profile_id]


def build_profile_mcp_prompt(
    config: AppConfig,
    profile_id: str | None,
    palette: int = 0,
    user_query: str | None = None,
) -> str:
    """프로필별 MCP 시스템 프롬프트 / Build MCP system prompt for an agent profile."""
    profile = get_agent_profile(profile_id, palette)
    parts = [profile.system_prompt]
    if "vscode" in profile.emphasize_mcp:
        vscode_prompt = build_vscode_system_prompt(config)
        if vscode_prompt:
            parts.append(vscode_prompt)
    if "terminal" in profile.emphasize_mcp:
        terminal_prompt = build_terminal_system_prompt()
        if terminal_prompt:
            parts.append(terminal_prompt)
    if "mail" in profile.emphasize_mcp:
        parts.append(
            "For macOS email requests, use mail server tools with the "
            "TO/내용 tagged format and open_mail_compose."
        )
    if "jamf" in profile.emphasize_mcp:
        parts.append(
            "When the user asks about Jamf Platform APIs or how to write integrations, "
            "use jamf MCP documentation-search tools. That MCP reads public Jamf "
            "developer docs only and requires network access to developer.jamf.com."
        )
    needs_jamf_pro = "jamf_pro" in profile.emphasize_mcp
    if not needs_jamf_pro and user_query and config.jamf_pro_ack:
        # 일반 프로필도 Jamf 질문이면 jamf_pro 안내 / Jamf queries get jamf_pro hints on any profile
        from local_pixel_office.constants import MCP_JAMF_PRO_SERVER_ID
        from local_pixel_office.mcp.config_store import enabled_servers
        from local_pixel_office.rag.query_router import looks_like_jamf_query

        if looks_like_jamf_query(user_query) and any(
            server.id == MCP_JAMF_PRO_SERVER_ID for server in enabled_servers()
        ):
            needs_jamf_pro = True
    if needs_jamf_pro:
        from local_pixel_office.jamf_pro.prompt import build_jamf_pro_system_prompt

        parts.append(build_jamf_pro_system_prompt(config))
    # 사용자/번들 스킬 팩 / Optional local markdown skill packs
    from local_pixel_office.skills_loader import format_skills_system_prompt

    skills_prompt = format_skills_system_prompt(profile.id)
    if skills_prompt.strip():
        parts.append(skills_prompt)
    return "\n\n".join(part for part in parts if part.strip())
