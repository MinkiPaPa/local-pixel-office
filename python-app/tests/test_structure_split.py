"""구조 부채 분해 회귀 / Regression for MainWindow/AgentManager/Jamf facade splits."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class AgentManagerSplitTests(unittest.TestCase):
    """AgentManager 믹스인 구성 / AgentManager mixin composition."""

    def test_mixin_methods_present(self) -> None:
        from local_pixel_office.agent_manager import AgentManager
        from local_pixel_office.agent_manager_chat import AgentManagerChatMixin
        from local_pixel_office.agent_manager_persist import AgentManagerPersistMixin
        from local_pixel_office.agent_manager_workers import AgentManagerWorkersMixin

        self.assertTrue(issubclass(AgentManager, AgentManagerChatMixin))
        self.assertTrue(issubclass(AgentManager, AgentManagerWorkersMixin))
        self.assertTrue(issubclass(AgentManager, AgentManagerPersistMixin))
        for name in (
            "restore_from_config",
            "send_message",
            "cancel_message",
            "handoff",
            "remember",
            "drain_retained_workers",
        ):
            self.assertTrue(callable(getattr(AgentManager, name)))


class MainWindowSplitTests(unittest.TestCase):
    """MainWindow 믹스인 구성 / MainWindow mixin composition."""

    def test_mixin_methods_present(self) -> None:
        from local_pixel_office.gui.main_window import MainWindow
        from local_pixel_office.gui.main_window_agents import MainWindowAgentsMixin
        from local_pixel_office.gui.main_window_dialogs import MainWindowDialogsMixin

        self.assertTrue(issubclass(MainWindow, MainWindowAgentsMixin))
        self.assertTrue(issubclass(MainWindow, MainWindowDialogsMixin))
        for name in (
            "_on_add_agent",
            "_open_settings",
            "_export_diagnostics_bundle",
            "_open_command_palette",
        ):
            self.assertTrue(callable(getattr(MainWindow, name)))


class JamfClientFacadeTests(unittest.TestCase):
    """Jamf client 파사드 재수출 / Facade keeps patchable requests + public API."""

    def test_requests_and_core_exports(self) -> None:
        import requests

        from local_pixel_office.jamf_pro import client as jamf_client

        self.assertIs(jamf_client.requests, requests)
        for name in (
            "jamf_pro_is_ready",
            "jamf_pro_health",
            "search_computers",
            "get_osx_configuration_profile",
            "_http_client",
            "JamfProError",
        ):
            self.assertTrue(hasattr(jamf_client, name), name)
        # session=None 이면 파사드 requests 반환 / Patch path for tests
        self.assertIs(jamf_client._http_client(None), jamf_client.requests)


if __name__ == "__main__":
    unittest.main()
