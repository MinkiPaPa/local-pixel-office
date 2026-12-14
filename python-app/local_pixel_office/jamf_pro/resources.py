"""Jamf Pro 리소스 검색·조회·인벤토리 / Jamf Pro resource search, get, and inventory."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import requests

from local_pixel_office.config import AppConfig
from local_pixel_office.constants import (
    JAMF_PRO_CLASSIC_FALLBACK_MAX,
    JAMF_PRO_MAX_RESULTS,
)
from local_pixel_office.jamf_pro.errors import JamfProError
from local_pixel_office.jamf_pro.formatters import (
    format_computer_detail,
    format_group_detail,
    format_named_list,
    format_policy_explain,
    format_script_detail,
    truncate_text,
)
from local_pixel_office.jamf_pro.inventory import scan_computer_inventory
from local_pixel_office.jamf_pro.records import (
    _filter_by_name,
    _named_records,
    _parse_jamf_id,
    _safe_match_query,
)

logger = logging.getLogger(__name__)


def _api_get_json(*args: Any, **kwargs: Any) -> Any:
    """client._get_json 경유 (패치 호환) / Call via client._get_json for patch compatibility."""
    from local_pixel_office.jamf_pro import client as jamf_client

    return jamf_client._get_json(*args, **kwargs)


def search_computers(query: str, config: AppConfig | None = None) -> str:
    """컴퓨터 검색 / Search computers by name or list a page."""
    cleaned = str(query or "").strip()
    try:
        if cleaned:
            match = _safe_match_query(cleaned)
            payload = _api_get_json(
                f"/JSSResource/computers/match/{quote(match, safe='')}",
                config=config,
            )
            records = _named_records(payload, "computers")[:JAMF_PRO_MAX_RESULTS]
        else:
            payload = _api_get_json("/JSSResource/computers", config=config)
            records = _named_records(payload, "computers")[:JAMF_PRO_MAX_RESULTS]
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return format_named_list("computers", records, query=cleaned)


def get_computer(computer_id: str | int, config: AppConfig | None = None) -> str:
    """컴퓨터 상세 / Fetch one computer inventory summary."""
    try:
        jamf_id = _parse_jamf_id(computer_id)
        payload = _api_get_json(f"/JSSResource/computers/id/{jamf_id}", config=config)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return truncate_text(format_computer_detail(payload))


def search_mobile_devices(query: str, config: AppConfig | None = None) -> str:
    """모바일 기기 검색 / Search mobile devices by name."""
    cleaned = str(query or "").strip()
    try:
        if cleaned:
            match = _safe_match_query(cleaned)
            payload = _api_get_json(
                f"/JSSResource/mobiledevices/match/{quote(match, safe='')}",
                config=config,
            )
            records = _named_records(payload, "mobile_devices")[:JAMF_PRO_MAX_RESULTS]
        else:
            payload = _api_get_json("/JSSResource/mobiledevices", config=config)
            records = _named_records(payload, "mobile_devices")[:JAMF_PRO_MAX_RESULTS]
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return format_named_list("mobile_devices", records, query=cleaned)


def get_mobile_device(device_id: str | int, config: AppConfig | None = None) -> str:
    """모바일 기기 상세 / Fetch one mobile device summary."""
    try:
        jamf_id = _parse_jamf_id(device_id)
        payload = _api_get_json(f"/JSSResource/mobiledevices/id/{jamf_id}", config=config)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    device = payload.get("mobile_device") if isinstance(payload, dict) else None
    general = device.get("general") if isinstance(device, dict) else {}
    if not isinstance(general, dict):
        general = {}
    lines = [
        f"id: {general.get('id', device_id)}",
        f"name: {general.get('name', '')}",
        f"serial_number: {general.get('serial_number', '')}",
        f"udid: {general.get('udid', '')}",
        f"os_version: {general.get('os_version', '')}",
        f"model: {general.get('model', '')}",
        f"username: {general.get('username', '')}",
        f"last_inventory_update: {general.get('last_inventory_update', '')}",
    ]
    return truncate_text("\n".join(lines))


def search_policies(query: str, config: AppConfig | None = None) -> str:
    """정책 검색 / Search policies by name."""
    try:
        payload = _api_get_json("/JSSResource/policies", config=config)
        records = _filter_by_name(_named_records(payload, "policies"), query)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return format_named_list("policies", records, query=str(query or "").strip())


def explain_policy(policy_id: str | int, config: AppConfig | None = None) -> str:
    """정책 의도·범위·스크립트 설명 / Explain a policy and related scripts."""
    try:
        jamf_id = _parse_jamf_id(policy_id)
        payload = _api_get_json(f"/JSSResource/policies/id/{jamf_id}", config=config)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    scripts_detail: list[dict[str, Any]] = []
    policy = payload.get("policy") if isinstance(payload, dict) else None
    scripts_block = policy.get("scripts") if isinstance(policy, dict) else None
    script_items = []
    if isinstance(scripts_block, dict):
        maybe = scripts_block.get("script")
        if isinstance(maybe, list):
            script_items = maybe
        elif isinstance(maybe, dict):
            script_items = [maybe]
    elif isinstance(scripts_block, list):
        script_items = scripts_block
    for item in script_items[:8]:
        if not isinstance(item, dict):
            continue
        raw_id = item.get("id")
        try:
            script_id = _parse_jamf_id(str(raw_id))
        except JamfProError:
            continue
        try:
            scripts_detail.append(
                _api_get_json(f"/JSSResource/scripts/id/{script_id}", config=config)
            )
        except (JamfProError, requests.RequestException) as exc:
            logger.info("Jamf script %s fetch failed: %s", script_id, exc)
            scripts_detail.append({"error": str(exc), "id": script_id})
    return truncate_text(format_policy_explain(payload, scripts_detail))


def search_computer_groups(query: str, config: AppConfig | None = None) -> str:
    """컴퓨터 그룹 검색 / Search computer groups / Smart Groups."""
    try:
        payload = _api_get_json("/JSSResource/computergroups", config=config)
        records = _filter_by_name(_named_records(payload, "computer_groups"), query)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return format_named_list("computer_groups", records, query=str(query or "").strip())


def get_computer_group(group_id: str | int, config: AppConfig | None = None) -> str:
    """컴퓨터 그룹 상세 / Fetch one computer group / Smart Group."""
    try:
        jamf_id = _parse_jamf_id(group_id)
        payload = _api_get_json(f"/JSSResource/computergroups/id/{jamf_id}", config=config)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return truncate_text(format_group_detail(payload))


def search_scripts(query: str, config: AppConfig | None = None) -> str:
    """스크립트 검색 / Search scripts by name."""
    try:
        payload = _api_get_json("/JSSResource/scripts", config=config)
        records = _filter_by_name(_named_records(payload, "scripts"), query)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return format_named_list("scripts", records, query=str(query or "").strip())


def get_script(script_id: str | int, config: AppConfig | None = None) -> str:
    """스크립트 상세 / Fetch one script (contents truncated)."""
    try:
        jamf_id = _parse_jamf_id(script_id)
        payload = _api_get_json(f"/JSSResource/scripts/id/{jamf_id}", config=config)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return truncate_text(format_script_detail(payload))


def _fetch_inventory_page(
    page: int,
    page_size: int,
    *,
    config: AppConfig,
) -> dict[str, Any]:
    """computers-inventory 한 페이지 / Fetch one Jamf Pro computers-inventory page."""
    payload = _api_get_json(
        "/api/v1/computers-inventory",
        params={
            "section": ["GENERAL", "OPERATING_SYSTEM"],
            "page": page,
            "page-size": page_size,
        },
        config=config,
    )
    if not isinstance(payload, dict):
        raise JamfProError("Jamf Pro inventory response was not an object.")
    return payload


def _scan_classic_computer_os(config: AppConfig, os_filter: str) -> str:
    """
    Classic API 폴백 (구버전 Jamf).
    Fallback OS scan using Classic computer detail endpoints.
    """
    from local_pixel_office.jamf_pro.inventory import (
        aggregate_inventory_records,
        format_os_inventory_summary,
    )

    payload = _api_get_json("/JSSResource/computers", config=config)
    listed = _named_records(payload, "computers")[:JAMF_PRO_CLASSIC_FALLBACK_MAX]
    records: list[dict[str, Any]] = []
    for item in listed:
        raw_id = item.get("id")
        try:
            jamf_id = _parse_jamf_id(str(raw_id))
        except JamfProError:
            continue
        try:
            detail = _api_get_json(f"/JSSResource/computers/id/{jamf_id}", config=config)
        except (JamfProError, requests.RequestException):
            continue
        computer = detail.get("computer") if isinstance(detail, dict) else None
        if not isinstance(computer, dict):
            continue
        general = computer.get("general") if isinstance(computer.get("general"), dict) else {}
        hardware = computer.get("hardware") if isinstance(computer.get("hardware"), dict) else {}
        records.append(
            {
                "id": jamf_id,
                "general": general,
                "hardware": hardware,
                "operatingSystem": {
                    "version": hardware.get("os_version") or hardware.get("osVersion") or "",
                },
            }
        )
    matched, buckets, sample_names = aggregate_inventory_records(records, os_filter=os_filter)
    return format_os_inventory_summary(
        total_managed=len(listed),
        scanned=len(records),
        matched=matched,
        os_filter=os_filter,
        buckets=buckets,
        sample_names=sample_names,
        truncated=len(listed) >= JAMF_PRO_CLASSIC_FALLBACK_MAX,
    )


def count_computers_by_os(os_version: str = "", config: AppConfig | None = None) -> str:
    """
    OS 버전별 Mac 대수 집계.
    Count managed computers by OS version prefix (e.g. 26, 15.2, macOS 26).
    Leave os_version empty for a full fleet OS breakdown.
    """
    cfg = config or AppConfig.load()
    filt = str(os_version or "").strip()
    try:
        return scan_computer_inventory(
            lambda page, size: _fetch_inventory_page(page, size, config=cfg),
            os_filter=filt,
        )
    except JamfProError as exc:
        message = str(exc).lower()
        if "authentication failed" in message:
            return f"Error: {exc}"
        if "not found" not in message and "404" not in message:
            return f"Error: {exc}"
    except requests.RequestException as exc:
        return f"Error: {exc}"
    try:
        return _scan_classic_computer_os(cfg, filt)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"


def summarize_computer_os_versions(config: AppConfig | None = None) -> str:
    """전체 Mac OS 버전 분포 / Summarize OS versions across the managed fleet."""
    return count_computers_by_os("", config=config)
