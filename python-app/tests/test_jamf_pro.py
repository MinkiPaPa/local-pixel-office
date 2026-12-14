"""Jamf Pro read-only MCP regression tests / Jamf Pro 읽기 전용 MCP 회귀 테스트."""

from __future__ import annotations

import os
import re
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from local_pixel_office.config import AppConfig
from local_pixel_office.constants import JAMF_PRO_MAX_RESULTS, MCP_JAMF_PRO_SERVER_ID
from local_pixel_office.jamf_pro.client import (
    count_computers_by_os,
    get_osx_configuration_profile,
    jamf_pro_connection_info,
    jamf_pro_is_ready,
    jamf_pro_test_login,
    list_categories,
    reset_token_cache,
    search_computers,
    search_mobile_configuration_profiles,
    search_osx_configuration_profiles,
    search_policies,
)
from local_pixel_office.jamf_pro.formatters import (
    format_configuration_profile_detail,
    format_named_list,
    format_policy_explain,
)
from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url
from local_pixel_office.mcp.config_store import (
    McpServerConfig,
    default_servers,
    validate_server_config,
)


class _FakeResponse:
    """requests 응답 스텁 / Minimal requests.Response stand-in."""

    def __init__(
        self,
        status_code: int,
        payload: object,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self.url = url
        self.ok = 200 <= status_code < 300
        self.raw = None
        self.headers = headers or {}

    def json(self) -> object:
        return self._payload

    def close(self) -> None:
        return None


@contextmanager
def _jamf_http_context(get_response: _FakeResponse):
    """Jamf HTTP mock 컨텍스트 / Context manager patching Jamf auth + GET."""
    token = _FakeResponse(
        200,
        {"token": "abc", "expires": "2099-01-01T00:00:00Z"},
        "https://company.jamfcloud.com/api/v1/auth/token",
    )
    with patch(
        "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
        return_value=True,
    ), patch(
        "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
        return_value="secret",
    ), patch(
        "local_pixel_office.jamf_pro.client.requests.post",
        return_value=token,
    ), patch(
        "local_pixel_office.jamf_pro.client.requests.get",
        return_value=get_response,
    ):
        yield


class JamfProTests(unittest.TestCase):
    """Jamf Pro assistant unit tests."""

    def _ready_config(self) -> AppConfig:
        """테스트용 Jamf 설정 / Jamf config with ack and credentials."""
        return AppConfig(
            jamf_pro_ack=True,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api",
        )

    def setUp(self) -> None:
        reset_token_cache()
        peer_patch = patch(
            "local_pixel_office.jamf_pro.client.extract_response_peer_ip",
            return_value="1.2.3.4",
        )
        peer_patch.start()
        self.addCleanup(peer_patch.stop)
        dns_patch = patch(
            "local_pixel_office.jamf_pro.client.hostname_has_blocked_onprem_ip",
            return_value=False,
        )
        dns_patch.start()
        self.addCleanup(dns_patch.stop)

    def test_missing_peer_ip_is_allowed_after_dns(self) -> None:
        """peer를 못 읽어도 HTTPS+DNS가 통과하면 허용.
        Missing sock IP is an urllib3 instrumentation gap, not a login failure.
        """
        from local_pixel_office.jamf_pro.client import JamfProError, _assert_same_origin

        response = _FakeResponse(
            200,
            {},
            "https://company.jamfcloud.com/JSSResource/computers",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.extract_response_peer_ip",
            return_value=None,
        ):
            _assert_same_origin("https://company.jamfcloud.com", response)

        with patch(
            "local_pixel_office.jamf_pro.client.extract_response_peer_ip",
            return_value="169.254.169.254",
        ):
            with self.assertRaises(JamfProError) as ctx:
                _assert_same_origin("https://company.jamfcloud.com", response)
        self.assertIn("blocked", str(ctx.exception).lower())

    def test_http_client_mounts_peer_capture_adapter(self) -> None:
        """로그인 세션에 peer 캡처 어댑터 장착 / Stamp peer IPs on GUI login sessions."""
        import requests
        from local_pixel_office.jamf_pro.client import _http_client
        from local_pixel_office.url_safety import PeerCaptureHTTPAdapter

        session = requests.Session()
        client = _http_client(session)
        self.assertIs(client, session)
        self.assertIsInstance(session.get_adapter("https://"), PeerCaptureHTTPAdapter)
        self.assertIs(_http_client(None), requests)

    def test_validate_jamf_pro_url_accepts_jamfcloud_and_onprem(self) -> None:
        """Jamf Pro URL 허용 / Allow jamfcloud and on-prem https origins."""
        cloud, error = validate_jamf_pro_url("https://company.jamfcloud.com")
        self.assertIsNone(error)
        self.assertEqual(cloud, "https://company.jamfcloud.com")

        onprem, onprem_error = validate_jamf_pro_url("https://jamf.internal.example:8443")
        self.assertIsNone(onprem_error)
        self.assertEqual(onprem, "https://jamf.internal.example:8443")

        lan, lan_error = validate_jamf_pro_url("https://10.1.2.3:8443")
        self.assertIsNone(lan_error)
        self.assertEqual(lan, "https://10.1.2.3:8443")

    def test_validate_jamf_pro_url_rejects_unsafe(self) -> None:
        """위험한 Jamf Pro URL 거부 / Reject http, credentials, localhost, path."""
        _, http_error = validate_jamf_pro_url("http://company.jamfcloud.com")
        self.assertIsNotNone(http_error)

        _, cred_error = validate_jamf_pro_url("https://user:pass@company.jamfcloud.com")
        self.assertIsNotNone(cred_error)

        _, local_error = validate_jamf_pro_url("https://127.0.0.1")
        self.assertIsNotNone(local_error)

        _, meta_error = validate_jamf_pro_url("https://169.254.169.254")
        self.assertIsNotNone(meta_error)

        _, path_error = validate_jamf_pro_url("https://company.jamfcloud.com/JSSResource")
        self.assertIsNotNone(path_error)

        _, query_error = validate_jamf_pro_url("https://company.jamfcloud.com/?x=1")
        self.assertIsNotNone(query_error)

    def test_jamf_pro_is_ready_requires_ack_and_credentials(self) -> None:
        """ack·URL·계정 없으면 차단 / Require ack, URL, username, and password."""
        config = AppConfig(
            jamf_pro_ack=False,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api",
        )
        ready, message = jamf_pro_is_ready(config)
        self.assertFalse(ready)
        self.assertIn("acknowledge", message)

        config.jamf_pro_ack = True
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=False,
        ):
            ready, message = jamf_pro_is_ready(config)
        self.assertFalse(ready)
        self.assertIn("password", message.lower())

        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ):
            ready, url = jamf_pro_is_ready(config)
        self.assertTrue(ready)
        self.assertEqual(url, "https://company.jamfcloud.com")

    def test_format_policy_explain_includes_scope_and_scripts(self) -> None:
        """정책 설명 포맷 / Explain policy lists scope and script names."""
        payload = {
            "policy": {
                "general": {
                    "id": 12,
                    "name": "Install Chrome",
                    "enabled": True,
                    "frequency": "Once per computer",
                    "trigger": "checkin",
                },
                "scope": {
                    "all_computers": False,
                    "computer_groups": {
                        "computer_group": [{"id": 3, "name": "Mac Lab"}],
                    },
                    "exclusions": {"computers": {"computer": []}},
                },
                "package_configuration": {
                    "packages": {"package": [{"name": "GoogleChrome.pkg"}]},
                },
            }
        }
        scripts = [
            {
                "script": {
                    "id": 9,
                    "name": "postinstall",
                    "info": "sets defaults",
                    "script_contents": "#!/bin/bash\necho hi\n",
                }
            }
        ]
        text = format_policy_explain(payload, scripts)
        self.assertIn("Install Chrome", text)
        self.assertIn("Mac Lab", text)
        self.assertIn("GoogleChrome.pkg", text)
        self.assertIn("postinstall", text)
        self.assertIn("read_only_note", text)

    def test_format_named_list_empty(self) -> None:
        """빈 검색 결과 / Empty list formatter."""
        text = format_named_list("policies", [], query="vpn")
        self.assertIn("no matches", text)
        self.assertIn("vpn", text)

    def test_format_named_list_includes_category(self) -> None:
        """카테고리 필드 출력 / Named list shows Jamf category when present."""
        text = format_named_list(
            "osx_configuration_profiles",
            [{"id": 10, "name": "MDM Enrollment", "category": "Management"}],
        )
        self.assertIn("category=Management", text)
        self.assertIn("MDM Enrollment", text)

    def test_search_computers_uses_match_endpoint(self) -> None:
        """컴퓨터 검색은 match API / search_computers calls Classic match."""
        config = AppConfig(
            jamf_pro_ack=True,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api",
        )
        token = _FakeResponse(
            200,
            {"token": "abc", "expires": "2099-01-01T00:00:00Z"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        computers = _FakeResponse(
            200,
            {"computers": [{"id": 1, "name": "lab-mac-01"}]},
            "https://company.jamfcloud.com/JSSResource/computers/match/lab",
        )

        def fake_post(url, **kwargs):
            self.assertIn("/api/v1/auth/token", url)
            return token

        def fake_get(url, **kwargs):
            self.assertIn("/JSSResource/computers/match/lab", url)
            self.assertNotIn("PUT", url)
            return computers

        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch("local_pixel_office.jamf_pro.client.requests.post", side_effect=fake_post), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            text = search_computers("lab", config=config)
        self.assertIn("lab-mac-01", text)
        self.assertIn("id=1", text)

    def test_search_policies_filters_by_name(self) -> None:
        """정책 이름 필터 / search_policies filters locally by name."""
        config = AppConfig(
            jamf_pro_ack=True,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api",
        )
        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        policies = _FakeResponse(
            200,
            {
                "policies": [
                    {"id": 1, "name": "Install Chrome"},
                    {"id": 2, "name": "VPN On"},
                ]
            },
            "https://company.jamfcloud.com/JSSResource/policies",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            return_value=policies,
        ):
            text = search_policies("vpn", config=config)
        self.assertIn("VPN On", text)
        self.assertNotIn("Install Chrome", text)

    def test_search_osx_configuration_profiles_filters_by_name(self) -> None:
        """macOS Configuration Profile 검색 / search_osx_configuration_profiles filters by name."""
        config = AppConfig(
            jamf_pro_ack=True,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api",
        )
        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        profiles = _FakeResponse(
            200,
            {
                "os_x_configuration_profiles": [
                    {"id": 10, "name": "Wi-Fi Corp"},
                    {"id": 11, "name": "VPN Always On"},
                ]
            },
            "https://company.jamfcloud.com/JSSResource/osxconfigurationprofiles",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            return_value=profiles,
        ):
            text = search_osx_configuration_profiles("corp", config=config)
        self.assertIn("Wi-Fi Corp", text)
        self.assertNotIn("VPN Always On", text)

    def test_format_configuration_profile_detail_includes_scope(self) -> None:
        """Configuration Profile 포맷 / Profile detail includes scope and payloads."""
        payload = {
            "os_x_configuration_profile": {
                "general": {
                    "id": 10,
                    "name": "Wi-Fi Corp",
                    "description": "Corporate Wi-Fi",
                    "category": {"name": "Network"},
                    "distribution_method": "Install Automatically",
                    "level": "System",
                    "user_removable": False,
                },
                "scope": {"all_computers": True},
                "payloads": {
                    "payload": [
                        {"name": "WiFi", "identifier": "com.example.wifi"},
                    ]
                },
            }
        }
        text = format_configuration_profile_detail(
            payload,
            profile_key="os_x_configuration_profile",
        )
        self.assertIn("Wi-Fi Corp", text)
        self.assertIn("scope_all_computers: True", text)
        self.assertIn("com.example.wifi", text)
        self.assertIn("payload_settings:", text)
        self.assertIn("read_only_note", text)

    def test_format_configuration_profile_detail_parses_plist_payloads(self) -> None:
        """general.payloads plist 설정 요약 / Parse Classic mobileconfig plist settings."""
        plist_xml = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>PayloadContent</key>
  <array>
    <dict>
      <key>PayloadType</key>
      <string>com.apple.wifi.managed</string>
      <key>PayloadDisplayName</key>
      <string>Corp WiFi</string>
      <key>PayloadIdentifier</key>
      <string>com.example.wifi</string>
      <key>SSID_STR</key>
      <string>CorpNet</string>
      <key>AutoJoin</key>
      <true/>
      <key>Password</key>
      <string>super-secret</string>
      <key>EncryptionType</key>
      <string>WPA2</string>
    </dict>
  </array>
</dict>
</plist>
"""
        payload = {
            "os_x_configuration_profile": {
                "general": {
                    "id": 42,
                    "name": "Wi-Fi Corp",
                    "category": {"name": "Network"},
                    "payloads": plist_xml,
                },
                "scope": {"all_computers": False},
            }
        }
        text = format_configuration_profile_detail(
            payload,
            profile_key="os_x_configuration_profile",
        )
        self.assertIn("Corp WiFi", text)
        self.assertIn("com.apple.wifi.managed", text)
        self.assertIn("SSID_STR: CorpNet", text)
        self.assertIn("AutoJoin: true", text)
        self.assertIn("EncryptionType: WPA2", text)
        self.assertIn("Password: (redacted)", text)
        self.assertNotIn("super-secret", text)

    def test_format_configuration_profile_expands_custom_settings_xml(self) -> None:
        """
        Custom Settings(MCX) preference XML 펼침.
        Expand ManagedClient.preferences Forced/mcx_preference_settings values.
        """
        plist_xml = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>PayloadContent</key>
  <array>
    <dict>
      <key>PayloadType</key>
      <string>com.apple.ManagedClient.preferences</string>
      <key>PayloadDisplayName</key>
      <string>Custom Settings</string>
      <key>PayloadUUID</key>
      <string>6522E682-FC89-47FF-A767-85CC4B7784DD</string>
      <key>PayloadContent</key>
      <dict>
        <key>com.apple.AAD.AccountManagement</key>
        <dict>
          <key>Forced</key>
          <array>
            <dict>
              <key>mcx_preference_settings</key>
              <dict>
                <key>DisablePrefill</key>
                <true/>
                <key>SomeSecretPassword</key>
                <string>should-hide</string>
              </dict>
            </dict>
          </array>
        </dict>
      </dict>
    </dict>
  </array>
</dict>
</plist>
"""
        payload = {
            "os_x_configuration_profile": {
                "general": {
                    "id": 133,
                    "name": "Jamf AAD Pre-fill Authentication Disable",
                    "category": {"name": "Jamf"},
                    "payloads": plist_xml,
                },
                "scope": {"all_computers": False},
            }
        }
        text = format_configuration_profile_detail(
            payload,
            profile_key="os_x_configuration_profile",
        )
        self.assertIn("com.apple.ManagedClient.preferences", text)
        self.assertIn("custom_settings:", text)
        self.assertIn(
            "com.apple.AAD.AccountManagement.DisablePrefill: true",
            text,
        )
        self.assertIn("SomeSecretPassword: (redacted)", text)
        self.assertNotIn("should-hide", text)
        self.assertNotIn("<object len=", text)
        self.assertIn("assistant_instruction:", text)

    def test_payload_plist_handles_html_entities(self) -> None:
        """HTML 엔티티로 인코딩된 plist / Unescape entity-encoded payloads."""
        from local_pixel_office.jamf_pro.payload_plist import parse_payload_content_items

        encoded = (
            "&lt;?xml version=&quot;1.0&quot; encoding=&quot;UTF-8&quot;?&gt;"
            "&lt;plist version=&quot;1.0&quot;&gt;&lt;dict&gt;"
            "&lt;key&gt;PayloadContent&lt;/key&gt;&lt;array&gt;&lt;dict&gt;"
            "&lt;key&gt;PayloadType&lt;/key&gt;&lt;string&gt;com.apple.applicationaccess&lt;/string&gt;"
            "&lt;key&gt;PayloadDisplayName&lt;/key&gt;&lt;string&gt;Restrictions&lt;/string&gt;"
            "&lt;key&gt;allowCamera&lt;/key&gt;&lt;false/&gt;"
            "&lt;/dict&gt;&lt;/array&gt;&lt;/dict&gt;&lt;/plist&gt;"
        )
        items = parse_payload_content_items(encoded)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].get("PayloadType"), "com.apple.applicationaccess")
        self.assertEqual(items[0].get("allowCamera"), False)

    def test_search_osx_configuration_profiles_lists_all_without_query(self) -> None:
        """빈 query면 전체 목록 / Empty query lists configuration profiles."""
        profiles = _FakeResponse(
            200,
            {
                "os_x_configuration_profiles": [
                    {"id": 1, "name": "Baseline Security"},
                    {"id": 2, "name": "FileVault"},
                    {"id": 3, "name": "Wi-Fi Corp"},
                ]
            },
            "https://company.jamfcloud.com/JSSResource/osxconfigurationprofiles",
        )
        with _jamf_http_context(profiles):
            text = search_osx_configuration_profiles("", config=self._ready_config())
        self.assertIn("osx_configuration_profiles: 3", text)
        self.assertIn("id=1  Baseline Security", text)
        self.assertIn("id=2  FileVault", text)
        self.assertIn("id=3  Wi-Fi Corp", text)
        self.assertNotIn("(query:", text)

    def test_list_categories_returns_jamf_categories(self) -> None:
        """Jamf 카테고리 목록 / list_categories returns live category names."""
        categories = _FakeResponse(
            200,
            {
                "categories": [
                    {"id": 1, "name": "Management"},
                    {"id": 2, "name": "Network"},
                    {"id": 3, "name": "Security"},
                ]
            },
            "https://company.jamfcloud.com/JSSResource/categories",
        )
        with _jamf_http_context(categories):
            text = list_categories("", config=self._ready_config())
        self.assertIn("categories: 3", text)
        self.assertIn("Management", text)
        self.assertIn("Network", text)

    def test_search_osx_configuration_profiles_filters_by_category(self) -> None:
        """카테고리로 macOS 프로필 필터 / Filter macOS profiles by Jamf category."""
        config = self._ready_config()

        def fake_get(url: str, **kwargs):  # noqa: ANN003
            if "/JSSResource/categories" in url and "/id/" not in url:
                return _FakeResponse(
                    200,
                    {
                        "categories": [
                            {"id": 8, "name": "Management"},
                            {"id": 9, "name": "Network"},
                        ]
                    },
                    url,
                )
            if url.endswith("/JSSResource/osxconfigurationprofiles"):
                return _FakeResponse(
                    200,
                    {
                        "os_x_configuration_profiles": [
                            {"id": 10, "name": "MDM Enrollment"},
                            {"id": 11, "name": "Corp Wi-Fi"},
                        ]
                    },
                    url,
                )
            if "/osxconfigurationprofiles/id/10" in url:
                return _FakeResponse(
                    200,
                    {
                        "os_x_configuration_profile": {
                            "general": {
                                "id": 10,
                                "name": "MDM Enrollment",
                                "category": {"id": 8, "name": "Management"},
                            }
                        }
                    },
                    url,
                )
            if "/osxconfigurationprofiles/id/11" in url:
                return _FakeResponse(
                    200,
                    {
                        "os_x_configuration_profile": {
                            "general": {
                                "id": 11,
                                "name": "Corp Wi-Fi",
                                "category": {"id": 9, "name": "Network"},
                            }
                        }
                    },
                    url,
                )
            return _FakeResponse(404, {}, url)

        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            text = search_osx_configuration_profiles(
                "",
                config=config,
                category="management",
            )
        self.assertIn("MDM Enrollment", text)
        self.assertIn("category=Management", text)
        self.assertNotIn("Corp Wi-Fi", text)

    def test_search_osx_configuration_profiles_category_scans_beyond_early_ids(
        self,
    ) -> None:
        """카테고리 필터는 앞쪽 id만 보지 않음 / Category filter scans past early list ids."""
        config = self._ready_config()
        # 앞 45개는 다른 카테고리, 46번만 Management / Only id 46 is Management
        list_items = [{"id": index, "name": f"Profile {index}"} for index in range(1, 47)]

        def fake_get(url: str, **kwargs):  # noqa: ANN003
            if "/JSSResource/categories" in url and "/id/" not in url:
                return _FakeResponse(
                    200,
                    {"categories": [{"id": 8, "name": "Management"}]},
                    url,
                )
            if url.endswith("/JSSResource/osxconfigurationprofiles"):
                return _FakeResponse(
                    200,
                    {"os_x_configuration_profiles": list_items},
                    url,
                )
            match = re.search(r"/osxconfigurationprofiles/id/(\d+)", url)
            if match:
                jamf_id = int(match.group(1))
                category_name = "Management" if jamf_id == 46 else "Network"
                return _FakeResponse(
                    200,
                    {
                        "os_x_configuration_profile": {
                            "general": {
                                "id": jamf_id,
                                "name": f"Profile {jamf_id}",
                                "category": {"name": category_name},
                            }
                        }
                    },
                    url,
                )
            return _FakeResponse(404, {}, url)

        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            text = search_osx_configuration_profiles(
                "",
                config=config,
                category="Management",
            )
        self.assertIn("Profile 46", text)
        self.assertIn("category=Management", text)

    def test_search_osx_promotes_exact_category_name_query(self) -> None:
        """query=카테고리명 이면 category 필터로 승격 / Exact category query promotes to category filter."""
        config = self._ready_config()

        def fake_get(url: str, **kwargs):  # noqa: ANN003
            if "/JSSResource/categories" in url and "/id/" not in url:
                return _FakeResponse(
                    200,
                    {"categories": [{"id": 9, "name": "Network"}]},
                    url,
                )
            if url.endswith("/JSSResource/osxconfigurationprofiles"):
                return _FakeResponse(
                    200,
                    {
                        "os_x_configuration_profiles": [
                            {"id": 1, "name": "Other"},
                            {"id": 2, "name": "Wi-Fi"},
                        ]
                    },
                    url,
                )
            if "/osxconfigurationprofiles/id/1" in url:
                return _FakeResponse(
                    200,
                    {
                        "os_x_configuration_profile": {
                            "general": {
                                "id": 1,
                                "name": "Other",
                                "category": {"name": "Management"},
                            }
                        }
                    },
                    url,
                )
            if "/osxconfigurationprofiles/id/2" in url:
                return _FakeResponse(
                    200,
                    {
                        "os_x_configuration_profile": {
                            "general": {
                                "id": 2,
                                "name": "Wi-Fi",
                                "category": {"name": "Network"},
                            }
                        }
                    },
                    url,
                )
            return _FakeResponse(404, {}, url)

        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            # category 인자 없이 query만 "Network" / query-only category name
            text = search_osx_configuration_profiles("Network", config=config)
        self.assertIn("Wi-Fi", text)
        self.assertIn("category=Network", text)
        self.assertNotIn("Other", text)

    def test_search_osx_configuration_profiles_unknown_category_lists_options(self) -> None:
        """없는 카테고리면 실제 목록 반환 / Unknown category returns live category names."""
        categories = _FakeResponse(
            200,
            {
                "categories": [
                    {"id": 8, "name": "Management"},
                    {"id": 9, "name": "Network"},
                ]
            },
            "https://company.jamfcloud.com/JSSResource/categories",
        )
        with _jamf_http_context(categories):
            text = search_osx_configuration_profiles(
                "",
                config=self._ready_config(),
                category="Finance",
            )
        self.assertIn("was not found", text)
        self.assertIn("Management", text)
        self.assertIn("Network", text)

    def test_search_osx_configuration_profiles_calls_classic_list_endpoint(self) -> None:
        """Classic API 목록 엔드포인트 호출 / List call uses osxconfigurationprofiles."""
        profiles = _FakeResponse(
            200,
            {"os_x_configuration_profiles": []},
            "https://company.jamfcloud.com/JSSResource/osxconfigurationprofiles",
        )
        seen_urls: list[str] = []

        def fake_get(url, **kwargs):
            seen_urls.append(url)
            return profiles

        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            search_osx_configuration_profiles("", config=self._ready_config())
        self.assertTrue(
            any("/JSSResource/osxconfigurationprofiles" in url for url in seen_urls)
        )

    def test_search_osx_configuration_profiles_respects_max_results(self) -> None:
        """빈 목록은 PROFILE_LIST_MAX까지 / Empty-query list uses JAMF_PRO_PROFILE_LIST_MAX."""
        from local_pixel_office.constants import JAMF_PRO_PROFILE_LIST_MAX

        many = [
            {"id": index, "name": f"Profile {index:02d}"}
            for index in range(1, JAMF_PRO_PROFILE_LIST_MAX + 10)
        ]
        profiles = _FakeResponse(
            200,
            {"os_x_configuration_profiles": many},
            "https://company.jamfcloud.com/JSSResource/osxconfigurationprofiles",
        )
        with _jamf_http_context(profiles):
            text = search_osx_configuration_profiles("", config=self._ready_config())
        self.assertIn(
            f"osx_configuration_profiles: {JAMF_PRO_PROFILE_LIST_MAX} of {JAMF_PRO_PROFILE_LIST_MAX + 9}",
            text,
        )
        self.assertIn("Profile 01", text)
        self.assertIn(f"Profile {JAMF_PRO_PROFILE_LIST_MAX:02d}", text)
        self.assertNotIn(f"Profile {JAMF_PRO_PROFILE_LIST_MAX + 1:02d}", text)
        self.assertIn("truncated", text.lower())

    def test_search_osx_configuration_profiles_name_query_keeps_small_cap(self) -> None:
        """이름 검색은 기존 상한 / Name search still uses JAMF_PRO_MAX_RESULTS."""
        many = [
            {"id": index, "name": f"VPN Profile {index:02d}"}
            for index in range(1, JAMF_PRO_MAX_RESULTS + 10)
        ]
        profiles = _FakeResponse(
            200,
            {"os_x_configuration_profiles": many},
            "https://company.jamfcloud.com/JSSResource/osxconfigurationprofiles",
        )
        with _jamf_http_context(profiles):
            text = search_osx_configuration_profiles("VPN", config=self._ready_config())
        self.assertIn(
            f"osx_configuration_profiles: {JAMF_PRO_MAX_RESULTS} of {JAMF_PRO_MAX_RESULTS + 9}",
            text,
        )
        self.assertIn("(query: VPN)", text)
        self.assertIn("truncated", text.lower())
        self.assertNotIn(f"VPN Profile {JAMF_PRO_MAX_RESULTS + 1:02d}", text)

    def test_search_osx_configuration_profiles_handles_empty_api_response(self) -> None:
        """빈 Jamf 응답 / Empty API payload returns no matches."""
        profiles = _FakeResponse(
            200,
            {"os_x_configuration_profiles": []},
            "https://company.jamfcloud.com/JSSResource/osxconfigurationprofiles",
        )
        with _jamf_http_context(profiles):
            text = search_osx_configuration_profiles("vpn", config=self._ready_config())
        self.assertIn("osx_configuration_profiles: 0", text)
        self.assertIn("(no matches)", text)

    def test_search_mobile_configuration_profiles_lists_profiles(self) -> None:
        """모바일 Configuration Profile 목록 / Mobile profile list formatter."""
        profiles = _FakeResponse(
            200,
            {
                "mobile_device_configuration_profiles": [
                    {"id": 21, "name": "iOS Wi-Fi"},
                    {"id": 22, "name": "iOS VPN"},
                ]
            },
            "https://company.jamfcloud.com/JSSResource/mobiledeviceconfigurationprofiles",
        )
        with _jamf_http_context(profiles):
            text = search_mobile_configuration_profiles("", config=self._ready_config())
        self.assertIn("mobile_configuration_profiles: 2", text)
        self.assertIn("id=21  iOS Wi-Fi", text)
        self.assertIn("id=22  iOS VPN", text)

    def test_get_osx_configuration_profile_fetches_detail(self) -> None:
        """Configuration Profile 상세 조회 / get_osx_configuration_profile detail fetch."""
        plist_xml = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>PayloadContent</key>
  <array><dict>
    <key>PayloadType</key><string>com.apple.wifi.managed</string>
    <key>PayloadDisplayName</key><string>WiFi</string>
    <key>SSID_STR</key><string>Office</string>
  </dict></array>
</dict></plist>"""
        detail = _FakeResponse(
            200,
            {
                "os_x_configuration_profile": {
                    "general": {
                        "id": 10,
                        "name": "Wi-Fi Corp",
                        "description": "Corporate Wi-Fi",
                        "category": {"name": "Network"},
                        "distribution_method": "Install Automatically",
                        "level": "System",
                        "user_removable": False,
                        "payloads": plist_xml,
                    },
                    "scope": {"all_computers": False},
                }
            },
            "https://company.jamfcloud.com/JSSResource/osxconfigurationprofiles/id/10",
        )
        seen_urls: list[str] = []

        def fake_get(url, **kwargs):
            seen_urls.append(url)
            return detail

        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            text = get_osx_configuration_profile("10", config=self._ready_config())
        self.assertTrue(
            any("/JSSResource/osxconfigurationprofiles/id/10" in url for url in seen_urls)
        )
        self.assertIn("name: Wi-Fi Corp", text)
        self.assertIn("category: Network", text)
        self.assertIn("SSID_STR: Office", text)
        self.assertIn("com.apple.wifi.managed", text)

    def test_search_osx_configuration_profiles_numeric_id_returns_detail(self) -> None:
        """숫자 ID 검색은 상세 반환 / Numeric ID query returns full profile detail."""
        plist_xml = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>PayloadContent</key>
  <array><dict>
    <key>PayloadType</key><string>com.apple.wifi.managed</string>
    <key>SSID_STR</key><string>Office</string>
  </dict></array>
</dict></plist>"""
        detail = _FakeResponse(
            200,
            {
                "os_x_configuration_profile": {
                    "general": {
                        "id": 10,
                        "name": "Wi-Fi Corp",
                        "category": {"name": "Network"},
                        "payloads": plist_xml,
                    },
                    "scope": {},
                }
            },
            "https://company.jamfcloud.com/JSSResource/osxconfigurationprofiles/id/10",
        )
        seen_urls: list[str] = []

        def fake_get(url, **kwargs):
            seen_urls.append(url)
            return detail

        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            text = search_osx_configuration_profiles("10", config=self._ready_config())
        self.assertTrue(
            any("/JSSResource/osxconfigurationprofiles/id/10" in url for url in seen_urls)
        )
        self.assertFalse(any(url.rstrip("/").endswith("/osxconfigurationprofiles") for url in seen_urls))
        self.assertIn("name: Wi-Fi Corp", text)
        self.assertIn("SSID_STR: Office", text)
        self.assertNotIn("osx_configuration_profiles:", text)

    def test_search_osx_configuration_profiles_id_prefix_returns_detail(self) -> None:
        """id:N 형식도 상세 조회 / id:N query also returns profile detail."""
        detail = _FakeResponse(
            200,
            {
                "os_x_configuration_profile": {
                    "general": {"id": 42, "name": "Restrict USB", "payloads": ""},
                    "scope": {},
                }
            },
            "https://company.jamfcloud.com/JSSResource/osxconfigurationprofiles/id/42",
        )
        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            return_value=detail,
        ):
            text = search_osx_configuration_profiles("id:42", config=self._ready_config())
        self.assertIn("name: Restrict USB", text)
        self.assertIn("id: 42", text)

    def test_extract_numeric_jamf_id_forms(self) -> None:
        """ID 추출 형식 / Accept bare digits, id:, and # prefixes."""
        from local_pixel_office.jamf_pro.client import _extract_numeric_jamf_id

        self.assertEqual(_extract_numeric_jamf_id("10"), 10)
        self.assertEqual(_extract_numeric_jamf_id("id:42"), 42)
        self.assertEqual(_extract_numeric_jamf_id("ID=7"), 7)
        self.assertEqual(_extract_numeric_jamf_id("#99"), 99)
        self.assertIsNone(_extract_numeric_jamf_id("WiFi"))
        self.assertIsNone(_extract_numeric_jamf_id("profile 10"))

    def test_invoke_get_osx_configuration_profile_accepts_query_id(self) -> None:
        """get 도구가 query/id 인자도 수용 / get_* accepts query or id as profile_id."""
        from local_pixel_office.jamf_pro.tool_dispatch import invoke_jamf_pro_tool

        with patch(
            "local_pixel_office.jamf_pro.tool_dispatch.get_osx_configuration_profile",
            return_value="name: Demo",
        ) as mocked:
            text = invoke_jamf_pro_tool(
                "get_osx_configuration_profile",
                {"query": "id:10"},
            )
        mocked.assert_called_once_with("10")
        self.assertIn("Demo", text)

    def test_configuration_profile_query_triggers_mcp_routing(self) -> None:
        """구성 프로필 질문 MCP 라우팅 / Configuration profile questions use MCP."""
        from local_pixel_office.rag.query_classifier import QueryIntent, classify_query
        from local_pixel_office.rag.query_router import should_use_mcp_tools

        query = "Configuration Profile 목록 보여줘"
        classification = classify_query(query)
        self.assertEqual(classification.primary, QueryIntent.MCP_JAMF)
        self.assertTrue(should_use_mcp_tools(query))

    def test_korean_profile_id_query_triggers_mcp_routing(self) -> None:
        """한국어 프로필 ID는 Jamf MCP / Korean profile-id asks enable Jamf MCP tools."""
        from local_pixel_office.rag.query_classifier import (
            QueryIntent,
            classify_query,
            looks_like_jamf_profile_id_query,
        )
        from local_pixel_office.rag.query_router import (
            looks_like_jamf_query,
            should_use_mcp_tools,
        )

        samples = (
            "프로필 ID 48의 상세 정보를 확인해줘.",
            "프로필 42 상세",
            "profile id 48",
            "구성 프로필 10",
        )
        for query in samples:
            with self.subTest(query=query):
                self.assertTrue(looks_like_jamf_profile_id_query(query), query)
                self.assertTrue(looks_like_jamf_query(query), query)
                self.assertTrue(should_use_mcp_tools(query), query)
                classification = classify_query(query)
                self.assertEqual(classification.primary, QueryIntent.MCP_JAMF, query)

    def test_korean_category_profile_query_triggers_mcp_routing(self) -> None:
        """카테고리 프로필 질의는 Jamf MCP / Category+profile asks enable Jamf MCP."""
        from local_pixel_office.rag.query_classifier import (
            QueryIntent,
            classify_query,
            looks_like_jamf_category_query,
        )
        from local_pixel_office.rag.query_router import (
            looks_like_jamf_query,
            should_use_mcp_tools,
        )

        samples = (
            "카테고리의 프로파일 목록을 보여줘",
            "카테고리별 프로필 목록",
            "Management 카테고리 프로필 목록",
            "카테고리 목록 보여줘",
        )
        for query in samples:
            with self.subTest(query=query):
                self.assertTrue(looks_like_jamf_category_query(query), query)
                self.assertTrue(looks_like_jamf_query(query), query)
                self.assertTrue(should_use_mcp_tools(query), query)
                classification = classify_query(query)
                self.assertEqual(classification.primary, QueryIntent.MCP_JAMF, query)

    def test_build_jamf_pro_subprocess_env_injects_credentials(self) -> None:
        """MCP 자식 env 주입 / Parent builds Jamf subprocess env from stored creds."""
        from local_pixel_office.constants import (
            JAMF_PRO_ENV_PASSWORD,
            JAMF_PRO_ENV_URL,
            JAMF_PRO_ENV_USERNAME,
        )
        from local_pixel_office.jamf_pro.credentials import build_jamf_pro_subprocess_env

        config = AppConfig(
            jamf_pro_ack=True,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api",
        )
        with patch(
            "local_pixel_office.jamf_pro.credentials.get_jamf_pro_password",
            return_value="secret-token",
        ), patch(
            "local_pixel_office.config.AppConfig.load",
            return_value=config,
        ):
            env = build_jamf_pro_subprocess_env()
        self.assertIsNotNone(env)
        assert env is not None
        self.assertEqual(env[JAMF_PRO_ENV_URL], "https://company.jamfcloud.com")
        self.assertEqual(env[JAMF_PRO_ENV_USERNAME], "api")
        self.assertNotIn(JAMF_PRO_ENV_PASSWORD, env)

    def test_get_jamf_pro_password_prefers_injected_env(self) -> None:
        """env 주입 비밀번호는 일치 URL일 때만 / Injected env password requires a matching URL."""
        from local_pixel_office.constants import JAMF_PRO_ENV_PASSWORD, JAMF_PRO_ENV_URL
        from local_pixel_office.jamf_pro.credentials import get_jamf_pro_password

        url = "https://company.jamfcloud.com"
        with patch(
            "local_pixel_office.jamf_pro.credentials._current_jamf_url",
            return_value=url,
        ):
            with patch.dict(
                os.environ,
                {JAMF_PRO_ENV_PASSWORD: "from-subprocess", JAMF_PRO_ENV_URL: url},
            ):
                self.assertEqual(get_jamf_pro_password(), "from-subprocess")

    def test_invoke_jamf_pro_tool_routes_configuration_profiles(self) -> None:
        """in-process Jamf 도구 라우팅 / invoke_jamf_pro_tool routes profile list."""
        from local_pixel_office.jamf_pro.tool_dispatch import invoke_jamf_pro_tool

        with patch(
            "local_pixel_office.jamf_pro.tool_dispatch.search_osx_configuration_profiles",
            return_value="osx_configuration_profiles: 2\n- id=1  Wi-Fi",
        ) as mocked:
            text = invoke_jamf_pro_tool("search_osx_configuration_profiles", {"query": ""})
        mocked.assert_called_once_with("", category="")
        self.assertIn("Wi-Fi", text)

    def test_invoke_jamf_pro_tool_passes_category(self) -> None:
        """카테고리 인자 전달 / invoke forwards category to profile search."""
        from local_pixel_office.jamf_pro.tool_dispatch import invoke_jamf_pro_tool

        with patch(
            "local_pixel_office.jamf_pro.tool_dispatch.search_osx_configuration_profiles",
            return_value="osx_configuration_profiles: 1",
        ) as mocked:
            invoke_jamf_pro_tool(
                "search_osx_configuration_profiles",
                {"query": "", "category": "Management"},
            )
        mocked.assert_called_once_with("", category="Management")

    def test_invoke_jamf_pro_tool_routes_list_categories(self) -> None:
        """카테고리 목록 라우팅 / invoke_jamf_pro_tool routes list_categories."""
        from local_pixel_office.jamf_pro.tool_dispatch import invoke_jamf_pro_tool

        with patch(
            "local_pixel_office.jamf_pro.tool_dispatch.list_categories",
            return_value="categories: 2\n- id=8  Management",
        ) as mocked:
            text = invoke_jamf_pro_tool("list_categories", {"query": ""})
        mocked.assert_called_once_with("")
        self.assertIn("Management", text)

    def test_invoke_jamf_pro_tool_routes_count_computers_by_os(self) -> None:
        """count_computers_by_os 디스패치 인자 / invoke passes os_version from args."""
        from local_pixel_office.jamf_pro.tool_dispatch import invoke_jamf_pro_tool

        with patch(
            "local_pixel_office.jamf_pro.tool_dispatch.count_computers_by_os",
            return_value="matching_computers: 2",
        ) as mocked:
            text = invoke_jamf_pro_tool("count_computers_by_os", {"os_version": "26"})
        mocked.assert_called_once_with("26")
        self.assertIn("matching_computers: 2", text)

    def test_jamf_pro_test_login_rejects_empty_password(self) -> None:
        """로그인 테스트는 비밀번호 필요 / Login test requires password."""
        result = jamf_pro_test_login(
            "https://company.jamfcloud.com",
            "api",
            "",
        )
        self.assertTrue(result.startswith("Error:"))

    def test_default_servers_include_disabled_jamf_pro(self) -> None:
        """기본 목록에 Jamf Pro MCP / Default servers include disabled jamf_pro."""
        jamf_pro = next(
            server for server in default_servers() if server.id == MCP_JAMF_PRO_SERVER_ID
        )
        self.assertFalse(jamf_pro.enabled)
        self.assertTrue(validate_server_config(jamf_pro))
        self.assertEqual(
            jamf_pro.args,
            ["-m", "local_pixel_office.mcp.servers.jamf_pro_server"],
        )

    def test_validate_server_config_accepts_jamf_pro_module(self) -> None:
        """jamf_pro 모듈 허용 / Allow jamf_pro MCP stdio module."""
        server = McpServerConfig(
            id=MCP_JAMF_PRO_SERVER_ID,
            command=sys.executable,
            args=["-m", "local_pixel_office.mcp.servers.jamf_pro_server"],
            cwd=str(ROOT),
        )
        self.assertTrue(validate_server_config(server))

    def test_jamf_pro_connection_info_reads_local_settings(self) -> None:
        """URL 질문용 로컬 설정 / connection info reads config without API."""
        config = AppConfig(
            jamf_pro_ack=True,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api-user",
        )
        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ):
            text = jamf_pro_connection_info(config)
        self.assertIn("jamf_pro_url: https://company.jamfcloud.com", text)
        self.assertIn("username: api-user", text)
        self.assertIn("password_stored: True", text)
        self.assertIn("reads Local Pixel Office settings only", text)

    def test_get_json_falls_back_to_basic_auth_when_bearer_rejected(self) -> None:
        """Bearer 거부 시 Basic Auth / Retry Classic basic auth after bearer 401."""
        from local_pixel_office.jamf_pro.client import _get_json, reset_token_cache

        config = AppConfig(
            jamf_pro_ack=True,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api",
        )
        reset_token_cache()
        calls: list[tuple[str, bool]] = []

        class _Resp:
            def __init__(self, code: int, url: str) -> None:
                self.status_code = code
                self.url = url
                self.ok = 200 <= code < 300
                self.raw = None

            def json(self) -> dict[str, object]:
                return {"computers": [{"id": 1, "name": "mac-1"}]}

        def fake_get(url, **kwargs):
            auth = kwargs.get("auth")
            calls.append((url, auth is not None))
            if len(calls) == 1:
                return _Resp(401, url)
            return _Resp(200, url)

        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=_FakeResponse(
                200,
                {"token": "abc"},
                "https://company.jamfcloud.com/api/v1/auth/token",
            ),
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            payload = _get_json("/JSSResource/computers", config=config)
        self.assertEqual(len(calls), 2)
        self.assertFalse(calls[0][1])
        self.assertTrue(calls[1][1])
        self.assertIn("computers", payload)

    def test_get_json_falls_back_to_basic_auth_when_token_request_fails(self) -> None:
        """토큰 401 시 Basic Auth / Use basic auth when bearer token issuance returns 401."""
        from local_pixel_office.jamf_pro.client import _get_json, reset_token_cache

        config = AppConfig(
            jamf_pro_ack=True,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api",
        )
        reset_token_cache()
        calls: list[tuple[str, bool]] = []

        class _Resp:
            def __init__(self, code: int, url: str) -> None:
                self.status_code = code
                self.url = url
                self.ok = 200 <= code < 300
                self.raw = None

            def json(self) -> dict[str, object]:
                return {
                    "os_x_configuration_profiles": [
                        {"id": 10, "name": "Wi-Fi Corp"},
                    ]
                }

        def fake_post(url, **kwargs):
            return _FakeResponse(401, {}, url)

        def fake_get(url, **kwargs):
            auth = kwargs.get("auth")
            calls.append((url, auth is not None))
            return _Resp(200, url)

        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            side_effect=fake_post,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            payload = _get_json(
                "/JSSResource/osxconfigurationprofiles",
                config=config,
            )
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][1])
        self.assertIn("os_x_configuration_profiles", payload)

    def test_jamf_profile_prompt_is_read_only(self) -> None:
        """Jamf 프로필은 read-only / Jamf agent profile stays read-only."""
        from local_pixel_office.agent_profiles import (
            AGENT_PROFILE_JAMF,
            build_profile_mcp_prompt,
        )

        prompt = build_profile_mcp_prompt(
            AppConfig(jamf_pro_url="https://company.jamfcloud.com"),
            AGENT_PROFILE_JAMF,
        )
        self.assertIn("READ-ONLY", prompt)
        self.assertIn("explain_policy", prompt)
        self.assertIn("count_computers_by_os", prompt)
        self.assertIn("search_osx_configuration_profiles", prompt)
        self.assertIn("list_categories", prompt)
        self.assertIn("Named category + profiles", prompt)
        self.assertIn("Do NOT call list_categories first", prompt)
        self.assertIn("get_jamf_pro_connection_info", prompt)
        self.assertIn("company.jamfcloud.com", prompt)

    def test_general_profile_gets_jamf_prompt_for_jamf_query(self) -> None:
        """일반 프로필 Jamf 질문 시 jamf_pro 안내 / General profile gets jamf_pro hints."""
        from unittest.mock import patch

        from local_pixel_office.agent_profiles import (
            AGENT_PROFILE_GENERAL,
            build_profile_mcp_prompt,
        )
        from local_pixel_office.constants import MCP_JAMF_PRO_SERVER_ID
        from local_pixel_office.mcp.config_store import McpServerConfig

        jamf_server = McpServerConfig(id=MCP_JAMF_PRO_SERVER_ID, enabled=True)
        with patch(
            "local_pixel_office.mcp.config_store.enabled_servers",
            return_value=[jamf_server],
        ), patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ):
            prompt = build_profile_mcp_prompt(
                AppConfig(
                    jamf_pro_ack=True,
                    jamf_pro_url="https://company.jamfcloud.com",
                    jamf_pro_username="api-user",
                ),
                AGENT_PROFILE_GENERAL,
                user_query="현재 연결된 Jamf Pro URL 알려줘",
            )

        self.assertIn("get_jamf_pro_connection_info", prompt)
        self.assertIn("jamf_pro_url: https://company.jamfcloud.com", prompt)

    def test_os_version_filter_normalization(self) -> None:
        """OS 필터 정규화 / Normalize macOS version filters."""
        from local_pixel_office.jamf_pro.inventory import (
            normalize_os_version_filter,
            os_version_matches,
        )

        self.assertEqual(normalize_os_version_filter("macOS 26"), "26")
        self.assertTrue(os_version_matches("26.0.1", "macOS 26"))
        self.assertTrue(os_version_matches("15.2.0", "15.2"))
        self.assertFalse(os_version_matches("15.2.0", "26"))

    def test_count_computers_by_os_uses_inventory_api(self) -> None:
        """inventory API로 OS 대수 집계 / count_computers_by_os scans inventory pages."""
        config = AppConfig(
            jamf_pro_ack=True,
            jamf_pro_url="https://company.jamfcloud.com",
            jamf_pro_username="api",
        )
        page_zero = {
            "totalCount": 3,
            "results": [
                {
                    "general": {"name": "mac-a"},
                    "operatingSystem": {"version": "26.0.1"},
                },
                {
                    "general": {"name": "mac-b"},
                    "operatingSystem": {"version": "26.1.0"},
                },
                {
                    "general": {"name": "mac-c"},
                    "operatingSystem": {"version": "15.2.0"},
                },
            ],
        }
        token = _FakeResponse(
            200,
            {"token": "abc"},
            "https://company.jamfcloud.com/api/v1/auth/token",
        )

        def fake_get(url, **kwargs):
            self.assertIn("/api/v1/computers-inventory", url)
            params = kwargs.get("params") or {}
            self.assertIn("OPERATING_SYSTEM", params.get("section", []))
            return _FakeResponse(200, page_zero, url)

        with patch(
            "local_pixel_office.jamf_pro.client.has_jamf_pro_password",
            return_value=True,
        ), patch(
            "local_pixel_office.jamf_pro.client.get_jamf_pro_password",
            return_value="secret",
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.post",
            return_value=token,
        ), patch(
            "local_pixel_office.jamf_pro.client.requests.get",
            side_effect=fake_get,
        ):
            text = count_computers_by_os("macOS 26", config=config)
        self.assertIn("matching_computers: 2", text)
        self.assertIn("26.0: 1", text)
        self.assertIn("26.1: 1", text)
        self.assertIn("mac-a", text)

    def test_cross_origin_redirect_hop_is_blocked(self) -> None:
        """중간 리다이렉트 hop 차단 / Block a 302 hop to a different origin."""
        from local_pixel_office.jamf_pro.client import JamfProError, _perform_authenticated_get

        redirect = _FakeResponse(
            302,
            {},
            "https://company.jamfcloud.com/JSSResource/computers",
            headers={"Location": "https://evil.example/steal"},
        )

        class _Http:
            def __init__(self) -> None:
                self.calls = 0
                self.last_kwargs: dict = {}

            def get(self, url: str, **kwargs):  # noqa: ANN001
                self.calls += 1
                self.last_kwargs = kwargs
                return redirect

        http = _Http()
        with patch(
            "local_pixel_office.jamf_pro.client._auth_headers",
            return_value={"Accept": "application/json"},
        ), patch(
            "local_pixel_office.jamf_pro.client._http_client",
            return_value=http,
        ), patch(
            "local_pixel_office.jamf_pro.client.assert_jamf_pro_runtime_host",
            return_value=None,
        ):
            with self.assertRaises(JamfProError) as ctx:
                _perform_authenticated_get(
                    "https://company.jamfcloud.com/JSSResource/computers",
                    base_url="https://company.jamfcloud.com",
                    username="u",
                    password="p",
                )
        self.assertIn("host", str(ctx.exception).lower())
        self.assertEqual(http.calls, 1)
        self.assertFalse(http.last_kwargs.get("allow_redirects", True))


if __name__ == "__main__":
    unittest.main()
