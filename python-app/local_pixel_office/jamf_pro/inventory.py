"""Jamf Pro 인벤토리 집계 / Jamf Pro computer inventory aggregation."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from local_pixel_office.constants import (
    JAMF_PRO_INVENTORY_MAX_PAGES,
    JAMF_PRO_INVENTORY_PAGE_SIZE,
    JAMF_PRO_INVENTORY_SAMPLE_NAMES,
    JAMF_PRO_MAX_TEXT_CHARS,
)

# macOS / OS X 버전 필터 정규화 / Normalize user OS version filters
_OS_FILTER_NOISE = re.compile(r"(?i)\b(macos|mac\s*os\s*x|os\s*x|version|ver\.?)\b")


def normalize_os_version_filter(raw: str) -> str:
    """사용자 OS 필터 정규화 / Normalize 'macOS 26' -> '26'."""
    cleaned = _OS_FILTER_NOISE.sub(" ", str(raw or ""))
    return " ".join(cleaned.split()).strip()


def os_version_matches(version: str, filter_text: str) -> bool:
    """OS 버전 부분 일치 / Match inventory version against user filter."""
    filt = normalize_os_version_filter(filter_text)
    if not filt:
        return True
    version_text = str(version or "").strip().lower()
    filt_lower = filt.lower()
    if version_text.startswith(filt_lower):
        return True
    # "26" in "26.0.1" or build strings
    return filt_lower in version_text


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def extract_inventory_name(record: dict[str, Any]) -> str:
    """인벤토리 레코드 이름 / Computer display name from inventory record."""
    general = _as_dict(record.get("general"))
    name = str(general.get("name") or general.get("computerName") or "").strip()
    if name:
        return name
    return str(record.get("id") or record.get("computerId") or "?")


def extract_inventory_os_version(record: dict[str, Any]) -> str:
    """인벤토리 OS 버전 / OS version string from inventory record."""
    os_block = _as_dict(record.get("operatingSystem"))
    if not os_block:
        os_block = _as_dict(record.get("operating_system"))
    version = str(os_block.get("version") or os_block.get("name") or "").strip()
    if version:
        return version
    hardware = _as_dict(record.get("hardware"))
    return str(hardware.get("os_version") or hardware.get("osVersion") or "unknown").strip()


def extract_inventory_os_label(record: dict[str, Any]) -> str:
    """집계용 OS 라벨 / Bucket key for OS version summaries."""
    version = extract_inventory_os_version(record)
    if not version or version.lower() == "unknown":
        return "unknown"
    # major.minor when possible / e.g. 15.2.0 -> 15.2
    parts = version.split(".")
    if len(parts) >= 2 and parts[0].isdigit():
        return f"{parts[0]}.{parts[1]}"
    return version


def aggregate_inventory_records(
    records: list[dict[str, Any]],
    *,
    os_filter: str = "",
) -> tuple[int, Counter[str], list[str]]:
    """
    인벤토리 레코드 집계.
    Aggregate inventory records; return match count, version buckets, sample names.
    """
    buckets: Counter[str] = Counter()
    matched_names: list[str] = []
    matched = 0
    for record in records:
        version = extract_inventory_os_version(record)
        if os_filter and not os_version_matches(version, os_filter):
            continue
        matched += 1
        buckets[extract_inventory_os_label(record)] += 1
        if len(matched_names) < JAMF_PRO_INVENTORY_SAMPLE_NAMES:
            matched_names.append(extract_inventory_name(record))
    return matched, buckets, matched_names


def format_os_inventory_summary(
    *,
    total_managed: int,
    scanned: int,
    matched: int,
    os_filter: str,
    buckets: Counter[str],
    sample_names: list[str],
    truncated: bool,
) -> str:
    """OS 집계 결과 텍스트 / Format OS inventory summary for the LLM."""
    lines = [
        f"total_managed_computers: {total_managed}",
        f"records_scanned: {scanned}",
    ]
    if os_filter:
        lines.append(f"os_filter: {normalize_os_version_filter(os_filter)}")
        lines.append(f"matching_computers: {matched}")
    else:
        lines.append(f"managed_computers_scanned: {matched}")
    if truncated:
        lines.append(
            f"note: inventory scan stopped after {JAMF_PRO_INVENTORY_MAX_PAGES} pages; "
            "counts may be incomplete on very large fleets."
        )
    lines.append("os_version_breakdown:")
    if not buckets:
        lines.append("- (no matches)")
    else:
        for version, count in buckets.most_common(30):
            lines.append(f"- {version}: {count}")
    if sample_names:
        lines.append("sample_names:")
        for name in sample_names:
            lines.append(f"- {name}")
    text = "\n".join(lines)
    if len(text) > JAMF_PRO_MAX_TEXT_CHARS:
        return text[: JAMF_PRO_MAX_TEXT_CHARS - 20].rstrip() + "\n... (truncated)"
    return text


def scan_computer_inventory(
    fetch_page: Callable[[int, int], dict[str, Any]],
    *,
    os_filter: str = "",
) -> str:
    """
    computers-inventory 페이지 순회·집계.
    Paginate Jamf Pro computers-inventory and aggregate OS versions.
    """
    all_records: list[dict[str, Any]] = []
    total_managed = 0
    truncated = False
    page = 0
    while page < JAMF_PRO_INVENTORY_MAX_PAGES:
        payload = fetch_page(page, JAMF_PRO_INVENTORY_PAGE_SIZE)
        if page == 0:
            try:
                total_managed = int(payload.get("totalCount") or 0)
            except (TypeError, ValueError):
                total_managed = 0
        batch = payload.get("results")
        if not isinstance(batch, list) or not batch:
            break
        for item in batch:
            if isinstance(item, dict):
                all_records.append(item)
        if len(batch) < JAMF_PRO_INVENTORY_PAGE_SIZE:
            break
        page += 1
    else:
        truncated = True

    matched, buckets, sample_names = aggregate_inventory_records(
        all_records,
        os_filter=os_filter,
    )
    if total_managed <= 0:
        total_managed = len(all_records)
    return format_os_inventory_summary(
        total_managed=total_managed,
        scanned=len(all_records),
        matched=matched,
        os_filter=os_filter,
        buckets=buckets,
        sample_names=sample_names,
        truncated=truncated,
    )
