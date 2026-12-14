"""Jamf Pro API 응답 텍스트 포맷 / Format Jamf Pro payloads for the LLM."""

from __future__ import annotations

from typing import Any

from local_pixel_office.constants import JAMF_PRO_MAX_TEXT_CHARS, JAMF_PRO_SCRIPT_MAX_CHARS


def truncate_text(text: str, limit: int = JAMF_PRO_MAX_TEXT_CHARS) -> str:
    """긴 텍스트 자르기 / Truncate long tool output."""
    cleaned = text or ""
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 20)].rstrip() + "\n... (truncated)"


def format_named_list(
    collection: str,
    records: list[dict[str, Any]],
    *,
    query: str = "",
    total_available: int | None = None,
) -> str:
    """id/name 목록 / Format a Classic API name list."""
    shown = len(records)
    if total_available is not None and total_available > shown:
        header = f"{collection}: {shown} of {total_available}"
    else:
        header = f"{collection}: {shown}"
    if query:
        header += f" (query: {query})"
    if not records:
        return header + "\n(no matches)"
    lines = [header]
    # 상한 note는 본문 앞쪽에 두어 truncate 시에도 남긴다
    # Put the truncation note near the top so MAX_TEXT_CHARS cuts do not drop it
    if total_available is not None and total_available > shown:
        lines.append(
            f"note: truncated to {shown} of {total_available}; "
            "pass a name query or category to narrow the list."
        )
    for item in records:
        jamf_id = item.get("id", "")
        name = item.get("name", "")
        extra = ""
        if "is_smart" in item:
            extra = "  smart" if item.get("is_smart") else "  static"
        category = str(item.get("category") or "").strip()
        if category:
            extra += f"  category={category}"
        lines.append(f"- id={jamf_id}  {name}{extra}")
    return "\n".join(lines)


def _as_dict(value: Any) -> dict[str, Any]:
    """dict 보장 / Return value if it is a dict."""
    return value if isinstance(value, dict) else {}


def format_computer_detail(payload: Any) -> str:
    """컴퓨터 인벤토리 요약 / Summarize a Classic computer record."""
    computer = _as_dict(_as_dict(payload).get("computer"))
    general = _as_dict(computer.get("general"))
    hardware = _as_dict(computer.get("hardware"))
    location = _as_dict(computer.get("location"))
    groups = _as_dict(computer.get("groups_accounts"))
    computer_groups = groups.get("computer_group_memberships")
    group_names: list[str] = []
    if isinstance(computer_groups, list):
        group_names = [str(name) for name in computer_groups[:20] if name]
    lines = [
        f"id: {general.get('id', '')}",
        f"name: {general.get('name', '')}",
        f"serial_number: {general.get('serial_number', '')}",
        f"udid: {general.get('udid', '')}",
        f"mac_address: {general.get('mac_address', '')}",
        f"ip_address: {general.get('ip_address', '')}",
        f"last_contact_time: {general.get('last_contact_time', '')}",
        f"username: {location.get('username', general.get('username', ''))}",
        f"realname: {location.get('realname', '')}",
        f"model: {hardware.get('model', '')}",
        f"os_version: {hardware.get('os_version', '')}",
        f"groups: {', '.join(group_names) if group_names else '(none listed)'}",
    ]
    return "\n".join(lines)


def _scope_names(scope: dict[str, Any], collection: str, item_key: str) -> list[str]:
    """스코프 이름 목록 / Collect names from a policy scope collection."""
    block = _as_dict(scope.get(collection))
    items = block.get(item_key)
    records: list[Any]
    if isinstance(items, list):
        records = items
    elif isinstance(items, dict):
        records = [items]
    else:
        records = []
    names: list[str] = []
    for item in records[:20]:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("id") or "").strip()
            if name:
                names.append(name)
        elif item:
            names.append(str(item))
    return names


def format_policy_explain(payload: Any, scripts_detail: list[dict[str, Any]]) -> str:
    """정책 설명 / Explain policy intent, scope, and scripts."""
    policy = _as_dict(_as_dict(payload).get("policy"))
    general = _as_dict(policy.get("general"))
    scope = _as_dict(policy.get("scope"))
    package_block = _as_dict(policy.get("package_configuration"))
    packages = package_block.get("packages")
    package_items: list[Any]
    if isinstance(packages, dict):
        maybe = packages.get("package")
        package_items = maybe if isinstance(maybe, list) else ([maybe] if maybe else [])
    elif isinstance(packages, list):
        package_items = packages
    else:
        package_items = []
    package_names = []
    for item in package_items[:15]:
        if isinstance(item, dict):
            package_names.append(str(item.get("name") or item.get("id") or ""))
    all_computers = bool(scope.get("all_computers"))
    lines = [
        f"policy_id: {general.get('id', '')}",
        f"name: {general.get('name', '')}",
        f"enabled: {general.get('enabled', '')}",
        f"category: {_as_dict(general.get('category')).get('name', general.get('category', ''))}",
        f"frequency: {general.get('frequency', '')}",
        f"trigger: {general.get('trigger', '')}",
        f"trigger_checkin: {general.get('trigger_checkin', '')}",
        f"trigger_enrollment: {general.get('trigger_enrollment', '')}",
        f"offline: {general.get('offline', '')}",
        f"scope_all_computers: {all_computers}",
        f"scope_computers: {', '.join(_scope_names(scope, 'computers', 'computer')) or '(none)'}",
        f"scope_computer_groups: {', '.join(_scope_names(scope, 'computer_groups', 'computer_group')) or '(none)'}",
        f"exclusions_computers: {', '.join(_scope_names(_as_dict(scope.get('exclusions')), 'computers', 'computer')) or '(none)'}",
        f"exclusions_groups: {', '.join(_scope_names(_as_dict(scope.get('exclusions')), 'computer_groups', 'computer_group')) or '(none)'}",
        f"packages: {', '.join(name for name in package_names if name) or '(none)'}",
        "scripts:",
    ]
    if not scripts_detail:
        lines.append("- (none)")
    for item in scripts_detail:
        if "error" in item:
            lines.append(f"- id={item.get('id')}  fetch_error={item.get('error')}")
            continue
        script = _as_dict(item.get("script")) or item
        name = script.get("name", "")
        sid = script.get("id", "")
        info = str(script.get("info") or script.get("notes") or "").strip()
        contents = str(script.get("script_contents") or "")
        preview = truncate_text(contents, JAMF_PRO_SCRIPT_MAX_CHARS)
        lines.append(f"- id={sid}  name={name}")
        if info:
            lines.append(f"  notes: {info}")
        if preview:
            lines.append("  contents:")
            for row in preview.splitlines()[:80]:
                lines.append(f"    {row}")
    lines.append(
        "read_only_note: This assistant cannot change, enable, or deploy the policy."
    )
    return "\n".join(lines)


def format_group_detail(payload: Any) -> str:
    """컴퓨터 그룹 요약 / Summarize a computer group / Smart Group."""
    group = _as_dict(_as_dict(payload).get("computer_group"))
    criteria = group.get("criteria")
    criterion_items: list[Any]
    if isinstance(criteria, dict):
        maybe = criteria.get("criterion")
        criterion_items = maybe if isinstance(maybe, list) else ([maybe] if maybe else [])
    elif isinstance(criteria, list):
        criterion_items = criteria
    else:
        criterion_items = []
    computers = group.get("computers")
    computer_items: list[Any]
    if isinstance(computers, list):
        computer_items = computers
    elif isinstance(computers, dict):
        maybe = computers.get("computer")
        computer_items = maybe if isinstance(maybe, list) else ([maybe] if maybe else [])
    else:
        computer_items = []
    lines = [
        f"id: {group.get('id', '')}",
        f"name: {group.get('name', '')}",
        f"is_smart: {group.get('is_smart', '')}",
        "criteria:",
    ]
    if not criterion_items:
        lines.append("- (none)")
    for item in criterion_items[:20]:
        if not isinstance(item, dict):
            continue
        lines.append(
            f"- {item.get('name', '')} {item.get('search_type', '')} {item.get('value', '')}"
        )
    lines.append(f"computers: {len(computer_items)}")
    for item in computer_items[:25]:
        if isinstance(item, dict):
            lines.append(f"- id={item.get('id', '')}  {item.get('name', '')}")
    return "\n".join(lines)


def format_script_detail(payload: Any) -> str:
    """스크립트 요약 / Summarize a script record with truncated contents."""
    script = _as_dict(_as_dict(payload).get("script")) or _as_dict(payload)
    contents = str(script.get("script_contents") or "")
    preview = truncate_text(contents, JAMF_PRO_SCRIPT_MAX_CHARS)
    lines = [
        f"id: {script.get('id', '')}",
        f"name: {script.get('name', '')}",
        f"category: {script.get('category', '')}",
        f"info: {script.get('info', '')}",
        f"priority: {script.get('priority', '')}",
        "contents:",
        preview or "(empty)",
    ]
    return "\n".join(lines)


def format_configuration_profile_detail(
    payload: Any,
    *,
    profile_key: str,
) -> str:
    """Configuration Profile 요약 / Summarize a macOS or mobile configuration profile."""
    from local_pixel_office.jamf_pro.payload_plist import format_payload_settings_block

    profile = _as_dict(_as_dict(payload).get(profile_key))
    general = _as_dict(profile.get("general"))
    scope = _as_dict(profile.get("scope"))
    # Classic API는 보통 general.payloads 에 mobileconfig plist 문자열을 둔다
    # Classic API usually stores the mobileconfig plist string in general.payloads
    raw_payloads = general.get("payloads")
    if raw_payloads in (None, ""):
        raw_payloads = profile.get("payloads")
    category = general.get("category")
    category_name = ""
    if isinstance(category, dict):
        category_name = str(category.get("name") or "")
    elif category:
        category_name = str(category)
    lines = [
        f"id: {general.get('id', '')}",
        f"name: {general.get('name', '')}",
        f"description: {general.get('description', '')}",
        f"category: {category_name}",
        f"distribution_method: {general.get('distribution_method', '')}",
        f"level: {general.get('level', '')}",
        f"user_removable: {general.get('user_removable', '')}",
        f"redeploy_on_update: {general.get('redeploy_on_update', '')}",
        f"scope_all_computers: {scope.get('all_computers', '')}",
        f"scope_all_jss_users: {scope.get('all_jss_users', '')}",
        f"scope_all_mobile_devices: {scope.get('all_mobile_devices', '')}",
    ]
    computer_groups = _scope_names(scope, "computer_groups", "computer_group")
    if computer_groups:
        lines.append(f"scope_computer_groups: {', '.join(computer_groups[:20])}")
    lines.extend(format_payload_settings_block(raw_payloads))
    lines.append(
        "read_only_note: This assistant cannot create, edit, or deploy configuration profiles."
    )
    return "\n".join(lines)
