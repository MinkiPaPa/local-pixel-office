"""Jamf Pro Classic API 읽기 전용 클라이언트 / Read-only Jamf Pro Classic API client.

파사드 모듈: 구현은 errors/http/auth/records/profiles/resources 로 분리.
Facade: implementations live in sibling modules; this module re-exports symbols
so unittest.mock.patch paths like local_pixel_office.jamf_pro.client.requests
and public imports from tool_dispatch / jamf_pro_server keep working.
"""

from __future__ import annotations

import requests

from local_pixel_office.jamf_pro.auth import (
    _auth_headers,
    _get_json,
    _parse_token_expiry,
    _perform_authenticated_get,
    _request_token,
    get_jamf_pro_connection_info,
    jamf_pro_connection_info,
    jamf_pro_health,
    jamf_pro_is_ready,
    jamf_pro_test_login,
    reset_token_cache,
)
from local_pixel_office.jamf_pro.credentials import get_jamf_pro_password, has_jamf_pro_password
from local_pixel_office.jamf_pro.errors import JamfProError
from local_pixel_office.jamf_pro.http import (
    _assert_jamf_request_url,
    _assert_same_origin,
    _follow_jamf_http,
    _http_client,
    _is_http_redirect,
    _origin_host_port,
)
from local_pixel_office.jamf_pro.profiles import (
    _category_name_from_profile_payload,
    _fetch_categories,
    _filter_profiles_by_category,
    _load_profile_general,
    _maybe_promote_query_to_category,
    _normalize_category_label,
    _resolve_category_name,
    _search_configuration_profiles,
    get_mobile_configuration_profile,
    get_osx_configuration_profile,
    list_categories,
    search_mobile_configuration_profiles,
    search_osx_configuration_profiles,
)
from local_pixel_office.jamf_pro.records import (
    _extract_numeric_jamf_id,
    _filter_by_name,
    _named_records,
    _parse_jamf_id,
    _safe_match_query,
)
from local_pixel_office.jamf_pro.resources import (
    _fetch_inventory_page,
    _scan_classic_computer_os,
    count_computers_by_os,
    explain_policy,
    get_computer,
    get_computer_group,
    get_mobile_device,
    get_script,
    search_computer_groups,
    search_computers,
    search_mobile_devices,
    search_policies,
    search_scripts,
    summarize_computer_os_versions,
)
from local_pixel_office.jamf_pro.urls import assert_jamf_pro_runtime_host, validate_jamf_pro_url
from local_pixel_office.url_safety import (
    BLOCKED_IPS,
    ensure_peer_capture_adapter,
    extract_response_peer_ip,
    hostname_has_blocked_onprem_ip,
    ip_is_blocked_for_onprem,
)

__all__ = [
    "BLOCKED_IPS",
    "JamfProError",
    "_assert_jamf_request_url",
    "_assert_same_origin",
    "_auth_headers",
    "_category_name_from_profile_payload",
    "_extract_numeric_jamf_id",
    "_fetch_categories",
    "_fetch_inventory_page",
    "_filter_by_name",
    "_filter_profiles_by_category",
    "_follow_jamf_http",
    "_get_json",
    "_http_client",
    "_is_http_redirect",
    "_load_profile_general",
    "_maybe_promote_query_to_category",
    "_named_records",
    "_normalize_category_label",
    "_origin_host_port",
    "_parse_jamf_id",
    "_parse_token_expiry",
    "_perform_authenticated_get",
    "_request_token",
    "_resolve_category_name",
    "_safe_match_query",
    "_scan_classic_computer_os",
    "_search_configuration_profiles",
    "assert_jamf_pro_runtime_host",
    "count_computers_by_os",
    "ensure_peer_capture_adapter",
    "explain_policy",
    "extract_response_peer_ip",
    "get_computer",
    "get_computer_group",
    "get_jamf_pro_connection_info",
    "get_jamf_pro_password",
    "get_mobile_configuration_profile",
    "get_mobile_device",
    "get_osx_configuration_profile",
    "get_script",
    "has_jamf_pro_password",
    "hostname_has_blocked_onprem_ip",
    "ip_is_blocked_for_onprem",
    "jamf_pro_connection_info",
    "jamf_pro_health",
    "jamf_pro_is_ready",
    "jamf_pro_test_login",
    "list_categories",
    "requests",
    "reset_token_cache",
    "search_computer_groups",
    "search_computers",
    "search_mobile_configuration_profiles",
    "search_mobile_devices",
    "search_osx_configuration_profiles",
    "search_policies",
    "search_scripts",
    "summarize_computer_os_versions",
    "validate_jamf_pro_url",
]
