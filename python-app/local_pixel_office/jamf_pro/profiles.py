"""Jamf Pro 카테고리·Configuration Profile / Jamf Pro categories and configuration profiles."""

from __future__ import annotations

from typing import Any

import requests

from local_pixel_office.config import AppConfig
from local_pixel_office.constants import (
    JAMF_PRO_CATEGORY_SCAN_MAX,
    JAMF_PRO_MAX_RESULTS,
    JAMF_PRO_PROFILE_LIST_MAX,
)
from local_pixel_office.jamf_pro.errors import JamfProError
from local_pixel_office.jamf_pro.formatters import (
    format_configuration_profile_detail,
    format_named_list,
    truncate_text,
)
from local_pixel_office.jamf_pro.records import (
    _extract_numeric_jamf_id,
    _filter_by_name,
    _named_records,
    _parse_jamf_id,
)


def _api_get_json(*args: Any, **kwargs: Any) -> Any:
    """client._get_json 경유 (패치 호환) / Call via client._get_json for patch compatibility."""
    from local_pixel_office.jamf_pro import client as jamf_client

    return jamf_client._get_json(*args, **kwargs)


def _normalize_category_label(value: str) -> str:
    """카테고리 이름 정규화 / Normalize a Jamf category label for matching."""
    return " ".join(str(value or "").casefold().split())


def _category_name_from_profile_payload(payload: Any, profile_key: str) -> str:
    """프로필 general.category 이름 / Read category name from a profile payload."""
    profile = payload.get(profile_key) if isinstance(payload, dict) else None
    general = profile.get("general") if isinstance(profile, dict) else None
    if not isinstance(general, dict):
        return ""
    category = general.get("category")
    if isinstance(category, dict):
        return str(category.get("name") or "").strip()
    return str(category or "").strip()


def _fetch_categories(config: AppConfig | None = None) -> list[dict[str, Any]]:
    """Jamf Pro 카테고리 목록 / Fetch Jamf Pro categories."""
    payload = _api_get_json("/JSSResource/categories", config=config)
    return _named_records(payload, "categories")


def _resolve_category_name(
    requested: str,
    categories: list[dict[str, Any]],
) -> tuple[str | None, str]:
    """
    사용자 카테고리 문자열을 실제 Jamf 카테고리 이름에 매핑.
    Map a user-supplied category string to a live Jamf category name.
    """
    needle = _normalize_category_label(requested)
    if not needle:
        return None, ""
    names = [
        str(item.get("name") or "").strip()
        for item in categories
        if str(item.get("name") or "").strip()
    ]
    exact = [name for name in names if _normalize_category_label(name) == needle]
    if exact:
        return exact[0], ""
    partial = [name for name in names if needle in _normalize_category_label(name)]
    listed = format_named_list("categories", categories, query=requested.strip())
    if len(partial) == 1:
        return partial[0], ""
    if partial:
        return None, (
            f"Error: category `{requested.strip()}` is ambiguous. "
            f"Matches: {', '.join(partial)}.\n{listed}"
        )
    return None, (
        f"Error: category `{requested.strip()}` was not found in this Jamf Pro instance.\n"
        f"{listed}"
    )


def _load_profile_general(
    list_path: str,
    jamf_id: str | int,
    *,
    config: AppConfig | None = None,
) -> Any:
    """프로필 General subset 조회 / Fetch a configuration profile General subset."""
    subset_path = f"{list_path}/id/{jamf_id}/subset/General"
    try:
        return _api_get_json(subset_path, config=config)
    except JamfProError as exc:
        message = str(exc).lower()
        if "not found" not in message and "404" not in message:
            raise
        return _api_get_json(f"{list_path}/id/{jamf_id}", config=config)


def _filter_profiles_by_category(
    records: list[dict[str, Any]],
    *,
    category_name: str,
    list_path: str,
    profile_key: str,
    config: AppConfig | None = None,
) -> tuple[list[dict[str, Any]], int, bool]:
    """
    카테고리로 프로필 필터 (General subset).
    Filter listed profiles by fetching General.category until scan/result caps.
    """
    wanted = _normalize_category_label(category_name)
    matched: list[dict[str, Any]] = []
    scanned = 0
    scan_capped = False
    for item in records:
        if scanned >= JAMF_PRO_CATEGORY_SCAN_MAX:
            scan_capped = True
            break
        jamf_id = item.get("id")
        if jamf_id is None or str(jamf_id) == "":
            continue
        scanned += 1
        try:
            detail = _load_profile_general(list_path, jamf_id, config=config)
        except (JamfProError, requests.RequestException):
            continue
        actual = _category_name_from_profile_payload(detail, profile_key)
        if _normalize_category_label(actual) != wanted:
            continue
        enriched = dict(item)
        enriched["category"] = actual or category_name
        matched.append(enriched)
        # 카테고리 목록은 프로필 목록 상한까지 / Category lists use the broader profile list cap
        if len(matched) >= JAMF_PRO_PROFILE_LIST_MAX:
            remaining = len(records) - scanned
            if remaining > 0:
                scan_capped = True
            break
    return matched, scanned, scan_capped


def _maybe_promote_query_to_category(
    cleaned_query: str,
    *,
    config: AppConfig | None = None,
) -> tuple[str, str] | None:
    """
    query가 카테고리 이름과 정확히 일치하면 category 필터로 승격.
    If query exactly matches a Jamf category name, treat it as category= that name.
    """
    if not cleaned_query or _extract_numeric_jamf_id(cleaned_query) is not None:
        return None
    categories = _fetch_categories(config=config)
    resolved, error = _resolve_category_name(cleaned_query, categories)
    if error or not resolved:
        return None
    if _normalize_category_label(cleaned_query) != _normalize_category_label(resolved):
        return None
    return "", resolved


def _search_configuration_profiles(
    query: str,
    *,
    category: str = "",
    list_path: str,
    collection_key: str,
    profile_key: str,
    output_name: str,
    config: AppConfig | None = None,
) -> str:
    """이름·카테고리·ID로 Configuration Profile 검색 / Search profiles by name, category, or id."""
    cleaned_query = str(query or "").strip()
    cleaned_category = str(category or "").strip()
    # 숫자 ID면 목록이 아니라 상세 조회로 바로 이동
    # Numeric ID queries fetch full profile detail instead of a name-list hit
    numeric_id = _extract_numeric_jamf_id(cleaned_query)
    if numeric_id is not None and not cleaned_category:
        try:
            payload = _api_get_json(f"{list_path}/id/{numeric_id}", config=config)
        except (JamfProError, requests.RequestException) as exc:
            return f"Error: {exc}"
        return truncate_text(
            format_configuration_profile_detail(payload, profile_key=profile_key)
        )
    try:
        # LLM이 category 대신 query에 카테고리명만 넣은 경우 보정
        # Promote exact category-name queries when category arg was omitted
        if not cleaned_category and cleaned_query:
            promoted = _maybe_promote_query_to_category(cleaned_query, config=config)
            if promoted is not None:
                cleaned_query, cleaned_category = promoted
        if cleaned_category:
            categories = _fetch_categories(config=config)
            resolved, error = _resolve_category_name(cleaned_category, categories)
            if error or not resolved:
                return error or "Error: category could not be resolved."
            payload = _api_get_json(list_path, config=config)
            # 이름 후보를 미리 40개로 자르지 않음 — 스캔 예산은 필터 내부에서 적용
            # Do not pre-truncate candidates; scan budget lives inside the category filter
            candidates = _filter_by_name(
                _named_records(payload, collection_key),
                cleaned_query,
                limit=None,
            )
            records, scanned, scan_capped = _filter_profiles_by_category(
                candidates,
                category_name=resolved,
                list_path=list_path,
                profile_key=profile_key,
                config=config,
            )
            label = cleaned_query or resolved
            text = format_named_list(
                output_name,
                records,
                query=label,
                total_available=None,
            )
            if scan_capped:
                text += (
                    f"\nnote: scanned {scanned} of {len(candidates)} profiles "
                    f"for category `{resolved}`; more matching profiles may exist."
                )
            return truncate_text(text)
        payload = _api_get_json(list_path, config=config)
        all_records = _named_records(payload, collection_key)
        # 빈 query는 전체 목록(높은 상한), 이름 검색은 기본 상한
        # Empty query lists broadly; name search keeps the smaller default cap
        list_limit = JAMF_PRO_PROFILE_LIST_MAX if not cleaned_query else JAMF_PRO_MAX_RESULTS
        records = _filter_by_name(all_records, cleaned_query, limit=list_limit)
        total = len(all_records) if not cleaned_query else None
        if cleaned_query:
            # 이름 필터 전체 매칭 수 / How many name matches exist before the result cap
            matched_total = len(_filter_by_name(all_records, cleaned_query, limit=None))
            total = matched_total if matched_total > len(records) else None
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return truncate_text(
        format_named_list(
            output_name,
            records,
            query=cleaned_query,
            total_available=total,
        )
    )


def list_categories(query: str = "", config: AppConfig | None = None) -> str:
    """Jamf Pro 카테고리 목록 / List Jamf Pro categories (for policies, profiles, scripts)."""
    cleaned = str(query or "").strip()
    try:
        records = _filter_by_name(_fetch_categories(config=config), cleaned)
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return format_named_list("categories", records, query=cleaned)


def search_osx_configuration_profiles(
    query: str,
    config: AppConfig | None = None,
    *,
    category: str = "",
) -> str:
    """macOS Configuration Profile 검색 / Search macOS configuration profiles by name or category."""
    return _search_configuration_profiles(
        query,
        category=category,
        list_path="/JSSResource/osxconfigurationprofiles",
        collection_key="os_x_configuration_profiles",
        profile_key="os_x_configuration_profile",
        output_name="osx_configuration_profiles",
        config=config,
    )


def get_osx_configuration_profile(profile_id: str | int, config: AppConfig | None = None) -> str:
    """macOS Configuration Profile 상세 / Fetch one macOS configuration profile."""
    try:
        jamf_id = _parse_jamf_id(profile_id)
        payload = _api_get_json(
            f"/JSSResource/osxconfigurationprofiles/id/{jamf_id}",
            config=config,
        )
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return truncate_text(
        format_configuration_profile_detail(payload, profile_key="os_x_configuration_profile")
    )


def search_mobile_configuration_profiles(
    query: str,
    config: AppConfig | None = None,
    *,
    category: str = "",
) -> str:
    """모바일 Configuration Profile 검색 / Search mobile device configuration profiles by name or category."""
    return _search_configuration_profiles(
        query,
        category=category,
        list_path="/JSSResource/mobiledeviceconfigurationprofiles",
        collection_key="mobile_device_configuration_profiles",
        profile_key="mobile_device_configuration_profile",
        output_name="mobile_configuration_profiles",
        config=config,
    )


def get_mobile_configuration_profile(profile_id: str | int, config: AppConfig | None = None) -> str:
    """모바일 Configuration Profile 상세 / Fetch one mobile configuration profile."""
    try:
        jamf_id = _parse_jamf_id(profile_id)
        payload = _api_get_json(
            f"/JSSResource/mobiledeviceconfigurationprofiles/id/{jamf_id}",
            config=config,
        )
    except (JamfProError, requests.RequestException) as exc:
        return f"Error: {exc}"
    return truncate_text(
        format_configuration_profile_detail(
            payload,
            profile_key="mobile_device_configuration_profile",
        )
    )
