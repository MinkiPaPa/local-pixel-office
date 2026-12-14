"""GUI smoke tests / PyQt6 dialog construction smoke tests."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
  sys.path.insert(0, str(ROOT))

from PyQt6.QtWidgets import QApplication, QScrollArea, QWidget

_QT_APP = QApplication.instance() or QApplication(sys.argv)


def _widget_rect_in_dialog(dialog, widget):
    """다이얼로그 좌표의 위젯 사각형 / Widget rectangle in dialog coordinates."""
    origin = widget.mapTo(dialog, widget.rect().topLeft())
    return widget.rect().translated(origin)


class GuiSmokeTests(unittest.TestCase):
  """설정·메일 감시 UI 스모크 / Settings and mail-watch GUI smoke tests."""

  def test_settings_dialog_constructs(self) -> None:
    """SettingsDialog 생성 / Construct SettingsDialog without network."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.gui.settings_dialog import SettingsDialog

    config = AppConfig()
    manager = AgentManager(config)
    with patch.object(SettingsDialog, "_start_ollama_probe", return_value=None):
      dialog = SettingsDialog(config, manager)
      try:
        self.assertEqual(dialog.windowTitle(), "설정")
        self.assertTrue(hasattr(dialog, "outlook_client_id_input"))
        self.assertTrue(hasattr(dialog, "mail_watch_check"))
      finally:
        dialog.close()
        dialog.deleteLater()

  def test_settings_dialog_reject_refuses_live_ollama_probe(self) -> None:
    """취소 시 살아있는 probe면 닫지 않음 / reject() keeps the dialog if the probe is still running."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.gui.settings_dialog import SettingsDialog
    from PyQt6.QtWidgets import QDialog, QMessageBox

    config = AppConfig()
    manager = AgentManager(config)
    with patch.object(SettingsDialog, "_start_ollama_probe", return_value=None):
      dialog = SettingsDialog(config, manager)
    try:
      with patch.object(dialog, "_stop_outlook_login_worker", return_value=True):
        with patch.object(dialog, "_stop_ollama_probe_worker", return_value=False):
          with patch.object(QMessageBox, "warning", return_value=None):
            with patch.object(QDialog, "reject") as super_reject:
              dialog.reject()
      super_reject.assert_not_called()
    finally:
      dialog.close()
      dialog.deleteLater()

  def test_settings_dialog_close_event_refuses_live_ollama_probe(self) -> None:
    """닫기 시 살아있는 probe면 ignore / closeEvent ignores close while the probe runs."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.gui.settings_dialog import SettingsDialog
    from PyQt6.QtGui import QCloseEvent
    from PyQt6.QtWidgets import QMessageBox

    config = AppConfig()
    manager = AgentManager(config)
    with patch.object(SettingsDialog, "_start_ollama_probe", return_value=None):
      dialog = SettingsDialog(config, manager)
    try:
      event = QCloseEvent()
      with patch.object(dialog, "_stop_outlook_login_worker", return_value=True):
        with patch.object(dialog, "_stop_ollama_probe_worker", return_value=False):
          with patch.object(QMessageBox, "warning", return_value=None):
            dialog.closeEvent(event)
      self.assertFalse(event.isAccepted())
    finally:
      dialog.deleteLater()

  def test_mail_inbox_watcher_constructs(self) -> None:
    """MailInboxWatcher 생성 / Construct mail inbox watcher."""
    from local_pixel_office.config import AppConfig
    from local_pixel_office.mail import MailInboxWatcher

    watcher = MailInboxWatcher(AppConfig())
    try:
      self.assertFalse(watcher.is_busy())
      watcher.apply_from_config()
      self.assertFalse(bool(watcher.config.mail_watch_enabled))
    finally:
      watcher.shutdown()

  def test_mail_poll_worker_object_name(self) -> None:
    """MailPollWorker QThread 이름 / MailPollWorker has stable objectName."""
    from local_pixel_office.mail import MailPollWorker

    worker = MailPollWorker("outlook")
    try:
      self.assertEqual(worker.objectName(), "MailPollWorker")
      self.assertEqual(worker.client, "outlook")
    finally:
      if worker.isRunning():
        worker.wait(1000)
      worker.deleteLater()

  def test_settings_import_result_shape(self) -> None:
    """SettingsImportResult 형태 / Import result exposes config + warnings."""
    import json
    import tempfile

    from local_pixel_office.config import AppConfig
    from local_pixel_office.settings_bundle import (
      SettingsImportResult,
      import_settings_bundle,
    )

    bundle = {"bundle_version": 1, "config": {"ollama_model": "llama3.2"}}
    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / "b.json"
      path.write_text(json.dumps(bundle), encoding="utf-8")
      with patch(
        "local_pixel_office.settings_bundle.read_layout",
        return_value={"version": 1, "cols": 20, "rows": 11, "tiles": [1] * 220, "furniture": []},
      ):
        with patch.object(AppConfig, "save", return_value=None):
          result = import_settings_bundle(path, AppConfig())
    self.assertIsInstance(result, SettingsImportResult)
    self.assertEqual(result.config.ollama_model, "llama3.2")
    self.assertIsInstance(result.warnings, list)

  def test_settings_dialog_uses_two_columns(self) -> None:
    """설정 대화상자 2열 / Settings dialog has two columns."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.gui.settings_dialog import SettingsDialog

    config = AppConfig()
    manager = AgentManager(config)
    with patch.object(SettingsDialog, "_start_ollama_probe", return_value=None):
      dialog = SettingsDialog(config, manager)
    try:
      self.assertIsNotNone(dialog.findChild(QWidget, "settingsLeftColumn"))
      self.assertIsNotNone(dialog.findChild(QWidget, "settingsRightColumn"))
      self.assertIsNone(dialog.findChild(QScrollArea, "settingsScroll"))
      dialog.show()
      _QT_APP.processEvents()
      needed = dialog.sizeHint().height()
      screen = dialog.screen()
      if screen is None or needed <= screen.availableGeometry().height() - 48:
        self.assertGreaterEqual(dialog.height(), needed - 8)
    finally:
      dialog.close()
      dialog.deleteLater()

  def test_mcp_dialog_two_column_layout_does_not_overlap(self) -> None:
    """MCP 2열에서 버튼이 입력·목록과 겹치지 않음 / MCP buttons do not overlap fields."""
    from local_pixel_office.config import AppConfig
    from local_pixel_office.gui.mcp_dialog import McpDialog

    config = AppConfig()
    with patch(
        "local_pixel_office.gui.mcp_dialog.load_mcp_servers",
        return_value=[],
    ), patch(
        "local_pixel_office.gui.mcp_dialog.mcp_servers_file_is_corrupt",
        return_value=False,
    ):
      dialog = McpDialog(config)
    try:
      self.assertIsNotNone(dialog.findChild(QWidget, "settingsLeftColumn"))
      self.assertIsNotNone(dialog.findChild(QWidget, "settingsRightColumn"))
      self.assertIsNone(dialog.findChild(QScrollArea, "settingsScroll"))
      dialog.show()
      _QT_APP.processEvents()
      needed = dialog.sizeHint().height()
      screen = dialog.screen()
      if screen is None or needed <= screen.availableGeometry().height() - 48:
        self.assertGreaterEqual(dialog.height(), needed - 8)
      jamf_url = _widget_rect_in_dialog(dialog, dialog.jamf_url_input)
      jamf_test = _widget_rect_in_dialog(dialog, dialog.jamf_test_btn)
      servers = _widget_rect_in_dialog(dialog, dialog.server_list)
      test_btn = _widget_rect_in_dialog(dialog, dialog.test_btn)
      self.assertFalse(jamf_url.intersects(jamf_test))
      self.assertFalse(servers.intersects(test_btn))
      self.assertGreater(dialog.jamf_test_btn.y(), dialog.jamf_url_input.y())
      self.assertGreater(dialog.test_btn.y(), dialog.server_list.y())
      self.assertTrue(hasattr(dialog, "jamf_status_label"))
      self.assertIn("연결", dialog.jamf_status_label.text())
    finally:
      dialog.close()
      dialog.deleteLater()

  def test_rag_dialog_uses_two_columns(self) -> None:
    """RAG 대화상자 2열 / RAG dialog has two columns."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.gui.rag_dialog import RagDialog

    config = AppConfig()
    manager = AgentManager(config)
    with patch.object(RagDialog, "_start_embed_probe", return_value=None):
      dialog = RagDialog(config, manager)
    try:
      self.assertIsNotNone(dialog.findChild(QWidget, "settingsLeftColumn"))
      self.assertIsNotNone(dialog.findChild(QWidget, "settingsRightColumn"))
      self.assertTrue(hasattr(dialog, "source_list"))
      self.assertTrue(hasattr(dialog, "add_files_btn"))
      self.assertIsNone(dialog.findChild(QScrollArea, "settingsScroll"))
    finally:
      dialog.close()
      dialog.deleteLater()


if __name__ == "__main__":
  unittest.main()
