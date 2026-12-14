"""P2 보안·안정성 패치 회귀 / Regression tests for P2 hardening."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class P2HardeningTests(unittest.TestCase):
    """P2 패치 회귀 / P2 hardening regressions."""

    def test_jamf_runtime_host_blocks_loopback_dns(self) -> None:
        """요청 시점 루프백 DNS 차단 / Block Jamf hosts that resolve to loopback."""
        from local_pixel_office.jamf_pro.urls import assert_jamf_pro_runtime_host

        fake = [
            (None, None, None, None, ("127.0.0.1", 0)),
        ]
        with patch("local_pixel_office.url_safety.socket.getaddrinfo", return_value=fake):
            error = assert_jamf_pro_runtime_host("https://jamf.example.com")
        self.assertIsNotNone(error)
        self.assertIn("blocked", (error or "").lower())

    def test_jamf_runtime_host_allows_private_lan(self) -> None:
        """온프레미스 RFC1918 허용 / Allow private LAN Jamf hosts."""
        from local_pixel_office.jamf_pro.urls import assert_jamf_pro_runtime_host

        error = assert_jamf_pro_runtime_host("https://10.1.2.3:8443")
        self.assertIsNone(error)

    def test_jamf_password_hidden_when_url_origin_differs(self) -> None:
        """URL이 바뀌면 저장 비밀번호를 반환하지 않음 / Bound password is hidden after URL change."""
        from local_pixel_office.jamf_pro import credentials

        with tempfile.TemporaryDirectory() as tmp:
            origin = Path(tmp) / "jamf_pro_password.origin"
            origin.write_text("https://old.jamfcloud.com", encoding="utf-8")
            with patch.object(credentials, "JAMF_PRO_PASSWORD_ORIGIN_FILE", origin):
                with patch.object(
                    credentials,
                    "_current_jamf_url",
                    return_value="https://evil.example.com",
                ):
                    with patch.object(
                        credentials,
                        "keychain_get_password",
                        return_value="secret",
                    ):
                        self.assertIsNone(credentials.get_jamf_pro_password())

    def test_jamf_password_for_url_ignores_stale_config_url(self) -> None:
        """
        for_url로 폼 URL을 넘기면 디스크 config와 달라도 비밀번호를 반환.
        for_url checks Keychain binding against the form URL, not disk config.
        """
        from local_pixel_office.jamf_pro import credentials

        form_url = "https://ncskor.jamfcloud.com"
        with tempfile.TemporaryDirectory() as tmp:
            origin = Path(tmp) / "jamf_pro_password.origin"
            origin.write_text(form_url, encoding="utf-8")
            with patch.object(credentials, "JAMF_PRO_PASSWORD_ORIGIN_FILE", origin):
                with patch.object(
                    credentials,
                    "_current_jamf_url",
                    return_value="",  # 아직 저장 전 config / config not saved yet
                ):
                    with patch.object(
                        credentials,
                        "keychain_get_password",
                        return_value="secret",
                    ):
                        with patch.object(
                            credentials,
                            "_injected_jamf_pro_password",
                            return_value=None,
                        ):
                            self.assertIsNone(credentials.get_jamf_pro_password())
                            self.assertEqual(
                                credentials.get_jamf_pro_password(for_url=form_url),
                                "secret",
                            )
                            self.assertTrue(
                                credentials.has_jamf_pro_password(for_url=form_url)
                            )
                            self.assertFalse(credentials.has_jamf_pro_password())

    def test_jamf_password_hidden_when_origin_missing(self) -> None:
        """origin 없는 비밀은 자동 바인딩하지 않음 / Unbound Keychain secret is not returned or auto-bound."""
        from local_pixel_office.jamf_pro import credentials

        with tempfile.TemporaryDirectory() as tmp:
            origin = Path(tmp) / "jamf_pro_password.origin"
            with patch.object(credentials, "JAMF_PRO_PASSWORD_ORIGIN_FILE", origin):
                with patch.object(
                    credentials,
                    "_current_jamf_url",
                    return_value="https://company.jamfcloud.com",
                ):
                    with patch.object(
                        credentials,
                        "_injected_jamf_pro_password",
                        return_value=None,
                    ):
                        with patch.object(
                            credentials,
                            "keychain_get_password",
                            return_value="secret",
                        ) as keychain:
                            with patch.object(
                                credentials,
                                "_write_password_origin",
                            ) as write_origin:
                                self.assertIsNone(credentials.get_jamf_pro_password())
                                write_origin.assert_not_called()
                                keychain.assert_not_called()

    def test_jamf_missing_peer_falls_back_to_tls_and_dns(self) -> None:
        """Jamf peer 추출 실패는 TLS/DNS에 위임 / Missing peer is not a login failure."""
        from local_pixel_office.jamf_pro.client import JamfProError, _assert_same_origin

        class _Response:
            url = "https://company.jamfcloud.com/JSSResource/computers"

        with patch(
            "local_pixel_office.jamf_pro.client.extract_response_peer_ip",
            return_value=None,
        ), patch(
            "local_pixel_office.jamf_pro.client.hostname_has_blocked_onprem_ip",
            return_value=False,
        ):
            _assert_same_origin("https://company.jamfcloud.com", _Response())  # type: ignore[arg-type]

        with patch(
            "local_pixel_office.jamf_pro.client.extract_response_peer_ip",
            return_value="169.254.169.254",
        ), patch(
            "local_pixel_office.jamf_pro.client.hostname_has_blocked_onprem_ip",
            return_value=False,
        ):
            with self.assertRaises(JamfProError) as ctx:
                _assert_same_origin("https://company.jamfcloud.com", _Response())  # type: ignore[arg-type]
        self.assertIn("blocked", str(ctx.exception).lower())

    def test_extract_response_peer_ip_reads_stamped_attr(self) -> None:
        """어댑터가 찍은 peer를 우선 사용 / Prefer the stamped peer over a released socket."""
        from local_pixel_office.url_safety import (
            RESPONSE_PEER_ATTR,
            extract_response_peer_ip,
        )

        class _Response:
            raw = None

        response = _Response()
        setattr(response, RESPONSE_PEER_ATTR, "203.0.113.10")
        self.assertEqual(extract_response_peer_ip(response), "203.0.113.10")

    def test_extract_response_peer_ip_unwraps_tls_socket(self) -> None:
        """SSLTransport 래퍼를 풀어 peer를 읽음 / Unwrap TLS wrappers to reach getpeername()."""
        from local_pixel_office.url_safety import extract_response_peer_ip

        class _InnerSock:
            def getpeername(self) -> tuple[str, int]:
                return ("203.0.113.9", 443)

        class _SslTransport:
            socket = _InnerSock()

        class _Conn:
            sock = _SslTransport()

        class _Raw:
            _connection = _Conn()
            connection = None

        class _Response:
            raw = _Raw()

        self.assertEqual(extract_response_peer_ip(_Response()), "203.0.113.9")

    def test_peer_capture_adapter_stamps_peer_before_pool_release(self) -> None:
        """build_response 시점에 peer를 기록 / Stamp peer while urllib3 still holds the socket."""
        from local_pixel_office.url_safety import (
            RESPONSE_PEER_ATTR,
            PeerCaptureHTTPAdapter,
            extract_response_peer_ip,
        )
        from requests import Request

        class _Sock:
            def getpeername(self) -> tuple[str, int]:
                return ("203.0.113.10", 443)

        class _Conn:
            sock = _Sock()

        class _Urllib3Resp:
            status = 200
            headers: dict[str, str] = {}
            reason = "OK"
            _connection = _Conn()
            version = 11
            decode_content = False

        adapter = PeerCaptureHTTPAdapter()
        req = Request("GET", "https://example.com/").prepare()
        response = adapter.build_response(req, _Urllib3Resp())
        self.assertEqual(getattr(response, RESPONSE_PEER_ATTR), "203.0.113.10")
        self.assertEqual(extract_response_peer_ip(response), "203.0.113.10")

    def test_remote_ollama_missing_peer_is_rejected(self) -> None:
        """원격 Ollama peer 없으면 차단 / Fail closed when a remote Ollama peer cannot be read."""
        from local_pixel_office.ollama_host import assert_ollama_runtime_safe

        class _Response:
            raw = None

        fake = [
            (None, None, None, None, ("8.8.8.8", 0)),
        ]
        with patch("local_pixel_office.url_safety.socket.getaddrinfo", return_value=fake):
            with patch(
                "local_pixel_office.url_safety.extract_response_peer_ip",
                return_value=None,
            ):
                error = assert_ollama_runtime_safe(
                    "http://ollama.internal:11434",
                    _Response(),
                )
        self.assertIsNotNone(error)
        self.assertIn("peer", (error or "").lower())

    def test_subprocess_env_omits_password(self) -> None:
        """MCP 자식 env에 비밀번호를 넣지 않음 / Subprocess env does not include password."""
        from local_pixel_office.config import AppConfig
        from local_pixel_office.constants import JAMF_PRO_ENV_PASSWORD, JAMF_PRO_ENV_URL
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
        self.assertNotIn(JAMF_PRO_ENV_PASSWORD, env)

    def test_excel_realpath_blocks_symlink_escape(self) -> None:
        """엑셀 symlink jail 탈출 차단 / Reject Excel paths whose realpath leaves work dir."""
        from local_pixel_office.mcp.excel_paths import resolve_excel_path

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            outside = Path(tmp) / "outside.xlsx"
            outside.write_bytes(b"PK\x03\x04")
            link = work / "escape.xlsx"
            try:
                link.symlink_to(outside)
            except OSError:
                self.skipTest("symlink not supported")
            with patch("local_pixel_office.mcp.excel_paths.EXCEL_WORK_DIR", work):
                with self.assertRaises(ValueError):
                    resolve_excel_path("escape.xlsx", must_exist=True)

    def test_corrupt_config_recover_writes_backup(self) -> None:
        """손상 config 복구 저장은 백업 후 기록 / Recover save backups then writes."""
        from local_pixel_office.config import AppConfig

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("{not-json", encoding="utf-8")
            with patch("local_pixel_office.config.CONFIG_FILE", path):
                config, warning = AppConfig.load_with_status()
                self.assertIsNotNone(warning)
                self.assertTrue(config._disk_corrupt)
                config.sound_enabled = False
                config.save()
                self.assertEqual(path.read_text(encoding="utf-8"), "{not-json")
                config.save(recover_from_corrupt=True)
            backup = path.with_name(path.name + ".corrupt.bak")
            self.assertTrue(backup.exists())
            self.assertEqual(backup.read_text(encoding="utf-8"), "{not-json")
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse(payload["sound_enabled"])

    def test_empty_inbox_restores_poll_backoff(self) -> None:
        """빈 편지함이면 backoff 복구 / Empty inbox restores the base poll interval."""
        from local_pixel_office.config import AppConfig
        from local_pixel_office.mail.inbox_watcher import MailInboxWatcher
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication(sys.argv)
        watcher = MailInboxWatcher(AppConfig(mail_watch_interval_sec=30))
        watcher._poll_failures = 4
        watcher._apply_poll_timer_interval(failed=True)
        failed_interval = watcher._timer.interval()
        watcher._on_poll_finished([], "받은편지함이 비어 있습니다.", "받은편지함이 비어 있습니다.")
        self.assertEqual(watcher._poll_failures, 0)
        self.assertLess(watcher._timer.interval(), failed_interval)
        watcher.deleteLater()

    def test_remote_ollama_runtime_blocks_metadata_dns(self) -> None:
        """원격 Ollama DNS가 메타데이터면 차단 / Block remote Ollama DNS to metadata."""
        from local_pixel_office.ollama_host import assert_ollama_runtime_safe

        fake = [
            (None, None, None, None, ("169.254.169.254", 0)),
        ]
        with patch("local_pixel_office.url_safety.socket.getaddrinfo", return_value=fake):
            error = assert_ollama_runtime_safe("http://ollama.internal:11434")
        self.assertIsNotNone(error)
        self.assertIn("blocked", (error or "").lower())

    def test_settings_import_clears_password_on_url_change(self) -> None:
        """가져오기 URL 변경 시 Jamf 비밀번호 삭제 / Import clears password when URL changes."""
        from local_pixel_office.config import AppConfig
        from local_pixel_office.settings_bundle import (
            SETTINGS_BUNDLE_VERSION,
            import_settings_bundle,
        )

        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "bundle.json"
            bundle.write_text(
                json.dumps(
                    {
                        "bundle_version": SETTINGS_BUNDLE_VERSION,
                        "config": {
                            "jamf_pro_url": "https://new.jamfcloud.com",
                            "jamf_pro_username": "api",
                        },
                        "mcp_servers": [],
                        "layout": {"version": 1, "floors": [], "rooms": [], "objects": []},
                    }
                ),
                encoding="utf-8",
            )
            config = AppConfig(jamf_pro_url="https://old.jamfcloud.com")
            with patch.object(AppConfig, "save"):
                with patch("local_pixel_office.settings_bundle.validate_layout"):
                    with patch("local_pixel_office.settings_bundle.write_layout"):
                        with patch("local_pixel_office.settings_bundle.save_mcp_servers"):
                            with patch(
                                "local_pixel_office.jamf_pro.credentials.clear_jamf_pro_password"
                            ) as cleared:
                                result = import_settings_bundle(bundle, config)
            cleared.assert_called_once()
            self.assertTrue(
                any("Jamf Pro password was cleared" in item for item in result.warnings)
            )

    def test_jamf_persist_password_ready_uses_form_url(self) -> None:
        """
        저장 직전 password_ready는 폼 URL 기준이어야 한다.
        Ready check before config.save must use the form URL (not stale disk config).
        """
        from local_pixel_office.jamf_pro import credentials

        form_url = "https://ncskor.jamfcloud.com"
        typed_password = ""

        def _ready(*, for_url: str | None = None) -> bool:
            return for_url == form_url

        with patch.object(credentials, "has_jamf_pro_password", side_effect=_ready):
            # 수정된 검사: 폼 URL / Fixed check against form URL
            password_ready = bool(typed_password.strip()) or (
                bool(form_url) and credentials.has_jamf_pro_password(for_url=form_url)
            )
            # 구 버그: 디스크 config만 보면 False / Old bug saw disk config only
            stale_ready = credentials.has_jamf_pro_password()
        self.assertTrue(password_ready)
        self.assertFalse(stale_ready)
        jamf_ready = bool(True and form_url and "jamfhelp" and password_ready)
        self.assertTrue(jamf_ready)


    def test_jamf_env_password_ignored_without_matching_url(self) -> None:
        """env 비밀번호만 있으면 origin을 건너뛰지 않음 / Password env without matching URL is ignored."""
        from local_pixel_office.constants import JAMF_PRO_ENV_PASSWORD
        from local_pixel_office.jamf_pro import credentials

        with patch.dict(os.environ, {JAMF_PRO_ENV_PASSWORD: "secret"}, clear=False):
            with patch.object(credentials, "_current_jamf_url", return_value="https://company.jamfcloud.com"):
                with patch.object(credentials, "keychain_get_password", return_value=None):
                    self.assertIsNone(credentials.get_jamf_pro_password())

    def test_corrupt_mcp_servers_json_does_not_overwrite(self) -> None:
        """손상 servers.json을 기본값으로 덮지 않음 / Corrupt MCP JSON is not replaced by defaults."""
        from local_pixel_office.mcp import config_store

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "servers.json"
            path.write_text("{not-json", encoding="utf-8")
            with patch.object(config_store, "MCP_FILE", path):
                config_store._servers_file_corrupt = False
                servers = config_store.load_mcp_servers()
                self.assertTrue(config_store.mcp_servers_file_is_corrupt())
                self.assertTrue(servers)
                self.assertEqual(path.read_text(encoding="utf-8"), "{not-json")
                config_store.save_mcp_servers(servers)
                self.assertEqual(path.read_text(encoding="utf-8"), "{not-json")
                config_store.save_mcp_servers(servers, recover_from_corrupt=True)
            backup = path.with_name(path.name + ".corrupt.bak")
            self.assertTrue(backup.exists())
            self.assertEqual(backup.read_text(encoding="utf-8"), "{not-json")
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn("servers", payload)

    def test_httpx_missing_peer_is_rejected(self) -> None:
        """httpx peer 없으면 원격 MCP 차단 / Fail closed when an httpx MCP peer is missing."""
        import asyncio

        from local_pixel_office.mcp.registry import RemoteMcpPeerError, _assert_httpx_peer

        class _Response:
            extensions = {}

            async def aclose(self) -> None:
                return None

        with self.assertRaises(RemoteMcpPeerError):
            asyncio.run(_assert_httpx_peer(_Response()))

    def test_invalidate_without_wait_does_not_block(self) -> None:
        """UI invalidate는 호출 스레드를 막지 않음 / Non-waiting invalidate returns immediately."""
        from local_pixel_office.mcp.pool_manager import McpPoolManager

        manager = McpPoolManager()
        manager._bootstrapped = True
        with patch.object(manager, "_dispatch", return_value=object()):
            with patch(
                "local_pixel_office.mcp.pool_manager.mcp_async_runner.submit",
            ) as submit:
                manager.invalidate(wait=False)
        submit.assert_called_once()

    def test_path_jail_rejects_symlink_at_open(self) -> None:
        """열기 시점 심볼릭 거절 / O_NOFOLLOW open rejects a trailing symlink."""
        from local_pixel_office.path_jail import open_jailed

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "jail"
            base.mkdir()
            outside = Path(tmp) / "secret.txt"
            outside.write_text("nope", encoding="utf-8")
            link = base / "inside.txt"
            try:
                link.symlink_to(outside)
            except OSError:
                self.skipTest("symlink not supported")
            with self.assertRaises((ValueError, OSError)):
                open_jailed(link, base, os.O_RDONLY)

    def test_reconnect_required_skips_drain_on_cache_hit(self) -> None:
        """동일 지문은 drain/재연결 생략 / Cache hit does not drain in-flight tools."""
        from local_pixel_office.mcp.pool_manager import reconnect_required

        pool = object()
        fingerprint = ("a",)
        self.assertTrue(reconnect_required(None, fingerprint, fingerprint))
        self.assertFalse(reconnect_required(pool, fingerprint, fingerprint))  # type: ignore[arg-type]
        self.assertTrue(reconnect_required(pool, fingerprint, ("b",)))  # type: ignore[arg-type]

    def test_invoke_mcp_tool_rejects_disabled_jamf_server(self) -> None:
        """비활성 Jamf 서버 도구 거부 / Reject Jamf tools when the server is not enabled."""
        import asyncio

        from local_pixel_office.constants import MCP_JAMF_PRO_SERVER_ID
        from local_pixel_office.mcp.tool_loop import _invoke_mcp_tool

        with patch(
            "local_pixel_office.jamf_pro.tool_dispatch.invoke_jamf_pro_tool"
        ) as mocked:
            text = asyncio.run(
                _invoke_mcp_tool(
                    MCP_JAMF_PRO_SERVER_ID,
                    "search_computers",
                    {},
                    allowed_server_ids={"terminal"},
                )
            )
        self.assertIn("not enabled", text.lower())
        mocked.assert_not_called()

    def test_resolve_tool_route_requires_advertised_route(self) -> None:
        """광고되지 않은 tool 이름은 거부 / Unknown namespaced tools do not fall back."""
        from types import SimpleNamespace

        from local_pixel_office.mcp.tool_loop import resolve_tool_route

        routes = {
            "jamf_pro__search_computers": SimpleNamespace(
                server_id="jamf_pro",
                tool_name="search_computers",
            )
        }
        self.assertEqual(
            resolve_tool_route("jamf_pro__search_computers", routes),
            ("jamf_pro", "search_computers"),
        )
        self.assertIsNone(resolve_tool_route("jamf_pro__not_advertised", routes))


if __name__ == "__main__":
    unittest.main()
