"""
Jamf Pro 읽기 전용 MCP 서버 / Jamf Pro Classic API MCP server (GET only).

macOS 실행 / Run on macOS:
    python -m local_pixel_office.mcp.servers.jamf_pro_server

도구 / Tools:
    jamf_pro_health, get_jamf_pro_connection_info,
    search_computers, get_computer,
    search_mobile_devices, get_mobile_device,
    search_policies, explain_policy,
    search_computer_groups, get_computer_group,
    search_scripts, get_script,
    list_categories,
    search_osx_configuration_profiles, get_osx_configuration_profile,
    search_mobile_configuration_profiles, get_mobile_configuration_profile,
    count_computers_by_os, summarize_computer_os_versions
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

# client 파사드 경유 — 테스트 patch 경로 유지 / Via client facade for patch-compatible imports
from local_pixel_office.jamf_pro.client import (
    count_computers_by_os as _count_computers_by_os,
    explain_policy as _explain_policy,
    get_computer as _get_computer,
    get_computer_group as _get_computer_group,
    get_jamf_pro_connection_info as _get_jamf_pro_connection_info,
    get_mobile_configuration_profile as _get_mobile_configuration_profile,
    get_mobile_device as _get_mobile_device,
    get_osx_configuration_profile as _get_osx_configuration_profile,
    get_script as _get_script,
    jamf_pro_health as _jamf_pro_health,
    list_categories as _list_categories,
    search_computer_groups as _search_computer_groups,
    search_computers as _search_computers,
    search_mobile_configuration_profiles as _search_mobile_configuration_profiles,
    search_mobile_devices as _search_mobile_devices,
    search_osx_configuration_profiles as _search_osx_configuration_profiles,
    search_policies as _search_policies,
    search_scripts as _search_scripts,
    summarize_computer_os_versions as _summarize_computer_os_versions,
)

mcp = FastMCP("local-jamf-pro")


@mcp.tool()
def jamf_pro_health() -> str:
    """Jamf Pro 연결·자격증명·API 상태 확인 / Check saved settings and live Jamf Pro API auth."""
    return _jamf_pro_health()


@mcp.tool()
def get_jamf_pro_connection_info() -> str:
    """
    저장된 Jamf Pro URL·계정 설정 반환 (API 호출 없음).
    Return the saved Jamf Pro URL and credential status without calling Jamf Pro.
    Use this for questions like 'what URL is configured?'.
    """
    return _get_jamf_pro_connection_info()


@mcp.tool()
def search_computers(query: str = "") -> str:
    """컴퓨터 이름/ID 검색 / Search Jamf Pro computers by name."""
    return _search_computers(query)


@mcp.tool()
def get_computer(computer_id: str) -> str:
    """컴퓨터 인벤토리 요약 / Return a computer inventory summary."""
    return _get_computer(computer_id)


@mcp.tool()
def search_mobile_devices(query: str = "") -> str:
    """모바일 기기 이름/ID 검색 / Search Jamf Pro mobile devices by name."""
    return _search_mobile_devices(query)


@mcp.tool()
def get_mobile_device(device_id: str) -> str:
    """모바일 기기 요약 / Return a mobile device summary."""
    return _get_mobile_device(device_id)


@mcp.tool()
def search_policies(query: str = "") -> str:
    """정책 이름 검색 / Search Jamf Pro policies by name."""
    return _search_policies(query)


@mcp.tool()
def explain_policy(policy_id: str) -> str:
    """정책 의도·범위·패키지·스크립트 설명 / Explain a policy and related scripts (read-only)."""
    return _explain_policy(policy_id)


@mcp.tool()
def search_computer_groups(query: str = "") -> str:
    """컴퓨터 그룹/Smart Group 검색 / Search computer groups and Smart Groups."""
    return _search_computer_groups(query)


@mcp.tool()
def get_computer_group(group_id: str) -> str:
    """컴퓨터 그룹 기준·멤버 반환 / Return computer group criteria and members."""
    return _get_computer_group(group_id)


@mcp.tool()
def search_scripts(query: str = "") -> str:
    """스크립트 이름 검색 / Search Jamf Pro scripts by name."""
    return _search_scripts(query)


@mcp.tool()
def get_script(script_id: str) -> str:
    """스크립트 내용(잘림) 반환 / Return a script with truncated contents."""
    return _get_script(script_id)


@mcp.tool()
def list_categories(query: str = "") -> str:
    """
    Jamf Pro 카테고리 목록 반환.
    List Jamf Pro categories used by policies, configuration profiles, and scripts.
    Leave query empty to list categories. Use a query to match a category name.
    """
    return _list_categories(query)


@mcp.tool()
def search_osx_configuration_profiles(query: str = "", category: str = "") -> str:
    """
    macOS Configuration Profile 목록 검색.
    Search macOS configuration profiles by name. Leave query empty to list profiles.
    If query is a numeric Jamf ID (e.g. "42" or "id:42"), returns full profile detail
    including payload settings instead of a list entry.
    Set category to a Jamf Pro category name (from list_categories) to filter by category.
    """
    return _search_osx_configuration_profiles(query, category=category)


@mcp.tool()
def get_osx_configuration_profile(profile_id: str) -> str:
    """
    macOS Configuration Profile 상세 반환 (payload·Custom Settings 포함).
    Return one macOS configuration profile including payload settings.
    Custom Settings (com.apple.ManagedClient.preferences) preference domain keys
    appear under custom_settings: — quote those key:value lines to the user.
    profile_id must be the numeric Jamf Pro configuration profile id.
    """
    return _get_osx_configuration_profile(profile_id)


@mcp.tool()
def search_mobile_configuration_profiles(query: str = "", category: str = "") -> str:
    """
    모바일(iOS/iPadOS) Configuration Profile 목록 검색.
    Search mobile device configuration profiles by name. Leave query empty to list profiles.
    If query is a numeric Jamf ID (e.g. "42" or "id:42"), returns full profile detail
    including payload settings instead of a list entry.
    Set category to a Jamf Pro category name (from list_categories) to filter by category.
    """
    return _search_mobile_configuration_profiles(query, category=category)


@mcp.tool()
def get_mobile_configuration_profile(profile_id: str) -> str:
    """
    모바일 Configuration Profile 상세 반환 (payload 설정 포함).
    Return one mobile configuration profile with payload settings.
    profile_id must be the numeric Jamf Pro configuration profile id.
    """
    return _get_mobile_configuration_profile(profile_id)


@mcp.tool()
def count_computers_by_os(os_query: str = "") -> str:
    """
    관리 Mac OS 버전 건수 집계.
    Count managed Macs by OS version. Leave os_query empty for all versions,
    or pass a version prefix like "26" / "15.6".
    """
    return _count_computers_by_os(os_query)


@mcp.tool()
def summarize_computer_os_versions() -> str:
    """관리 Mac OS 버전 분포 요약 / Summarize OS version distribution for managed Macs."""
    return _summarize_computer_os_versions()


def main() -> None:
    """stdio MCP 서버 시작 / Start the Jamf Pro MCP server over stdio."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
