"""Jamf Pro MCP 도구 in-process 실행 / In-process Jamf Pro MCP tool dispatch."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from local_pixel_office.jamf_pro.client import (
    _extract_numeric_jamf_id,
    count_computers_by_os,
    explain_policy,
    get_computer,
    get_computer_group,
    get_jamf_pro_connection_info,
    get_mobile_configuration_profile,
    get_mobile_device,
    get_osx_configuration_profile,
    get_script,
    jamf_pro_health,
    list_categories,
    search_computer_groups,
    search_computers,
    search_mobile_configuration_profiles,
    search_mobile_devices,
    search_osx_configuration_profiles,
    search_policies,
    search_scripts,
    summarize_computer_os_versions,
)

JamfToolHandler = Callable[[dict[str, Any]], str]


def _query_arg(arguments: dict[str, Any]) -> str:
    """query 인자 추출 / Extract optional query argument."""
    return str(arguments.get("query") or "")


def _category_arg(arguments: dict[str, Any]) -> str:
    """category 인자 추출 / Extract optional Jamf category argument."""
    return str(arguments.get("category") or "").strip()


def _required_str(arguments: dict[str, Any], key: str) -> str:
    """필수 문자열 인자 / Required string argument."""
    return str(arguments.get(key) or "").strip()


def _profile_id_arg(arguments: dict[str, Any]) -> str:
    """
    profile_id / id / query 에서 프로필 ID 추출.
    Accept profile_id, id, or a numeric query for get_* profile tools.
    """
    for key in ("profile_id", "id", "query"):
        raw = str(arguments.get(key) or "").strip()
        if not raw:
            continue
        numeric = _extract_numeric_jamf_id(raw)
        if numeric is not None:
            return str(numeric)
        if key != "query":
            return raw
    return ""


JAMF_PRO_TOOL_HANDLERS: dict[str, JamfToolHandler] = {
    "jamf_pro_health": lambda _args: jamf_pro_health(),
    "get_jamf_pro_connection_info": lambda _args: get_jamf_pro_connection_info(),
    "search_computers": lambda args: search_computers(_query_arg(args)),
    "get_computer": lambda args: get_computer(_required_str(args, "computer_id")),
    "search_mobile_devices": lambda args: search_mobile_devices(_query_arg(args)),
    "get_mobile_device": lambda args: get_mobile_device(_required_str(args, "device_id")),
    "search_policies": lambda args: search_policies(_query_arg(args)),
    "explain_policy": lambda args: explain_policy(_required_str(args, "policy_id")),
    "search_computer_groups": lambda args: search_computer_groups(_query_arg(args)),
    "get_computer_group": lambda args: get_computer_group(_required_str(args, "group_id")),
    "search_scripts": lambda args: search_scripts(_query_arg(args)),
    "get_script": lambda args: get_script(_required_str(args, "script_id")),
    "list_categories": lambda args: list_categories(_query_arg(args)),
    "search_osx_configuration_profiles": lambda args: search_osx_configuration_profiles(
        _query_arg(args),
        category=_category_arg(args),
    ),
    "get_osx_configuration_profile": lambda args: get_osx_configuration_profile(
        _profile_id_arg(args)
    ),
    "search_mobile_configuration_profiles": lambda args: search_mobile_configuration_profiles(
        _query_arg(args),
        category=_category_arg(args),
    ),
    "get_mobile_configuration_profile": lambda args: get_mobile_configuration_profile(
        _profile_id_arg(args)
    ),
    "count_computers_by_os": lambda args: count_computers_by_os(
        str(args.get("os_version") or "")
    ),
    "summarize_computer_os_versions": lambda _args: summarize_computer_os_versions(),
}


def invoke_jamf_pro_tool(tool_name: str, arguments: dict[str, Any] | None = None) -> str:
    """
    GUI 프로세스에서 Jamf Pro API 직접 호출.
    Call Jamf Pro client functions in-process (same Keychain access as login test).
    """
    cleaned_name = str(tool_name or "").strip()
    handler = JAMF_PRO_TOOL_HANDLERS.get(cleaned_name)
    if handler is None:
        return f"Error: unknown jamf_pro tool `{cleaned_name}`."
    payload = dict(arguments or {})
    try:
        return handler(payload)
    except Exception as exc:  # noqa: BLE001 - surface to LLM
        return f"Error: {exc}"
