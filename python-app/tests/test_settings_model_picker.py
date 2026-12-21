"""설정 모델 선택 UI 테스트 / Settings model picker UI tests."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtWidgets import QApplication, QCheckBox

_QT_APP = QApplication.instance() or QApplication(sys.argv)


def _make_dialog(allowed: list[str], default: str = "llama3.2"):
    """프로브 없이 설정 대화상자 생성 / Build SettingsDialog without the live Ollama probe."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.gui.settings_dialog import SettingsDialog

    config = AppConfig()
    config.ollama_model = default
    config.allowed_agent_models = list(allowed)
    manager = AgentManager(config)
    with patch.object(SettingsDialog, "_start_ollama_probe", return_value=None):
        return SettingsDialog(config, manager)


class SettingsModelPickerTests(unittest.TestCase):
    """모델 체크박스·기본 모델 콤보 동작 검증 / Verify model checkboxes and default combo behavior."""

    def test_probe_result_builds_one_checkbox_per_model(self) -> None:
        """프로브 결과마다 체크박스 1개 생성 / One checkbox per probed model."""
        dialog = _make_dialog(allowed=[])
        try:
            dialog._apply_chat_models(["gemma4:latest", "qwen3:8b"])
            self.assertEqual(list(dialog._model_checks), ["gemma4:latest", "qwen3:8b"])
            self.assertEqual(dialog.allowed_models_list.count(), 2)
            for model in dialog._model_checks:
                widget = dialog.allowed_models_list.itemWidget(
                    dialog.allowed_models_list.item(list(dialog._model_checks).index(model))
                )
                self.assertIsInstance(widget, QCheckBox)
                self.assertEqual(widget.text(), model)
        finally:
            dialog.close()
            dialog.deleteLater()

    def test_nothing_configured_auto_checks_default_or_first(self) -> None:
        """설정이 없으면 기본 모델(없으면 첫 모델)이 자동 체크 / Auto-check default, else first model."""
        dialog = _make_dialog(allowed=[], default="llama3.2")
        try:
            dialog._apply_chat_models(["gemma4:latest", "llama3.2"])
            self.assertEqual(dialog._checked_allowed_models(), ["llama3.2"])
            self.assertEqual(dialog.model_combo.currentText(), "llama3.2")
            self.assertTrue(dialog.model_combo.isEnabled())
        finally:
            dialog.close()
            dialog.deleteLater()

        dialog = _make_dialog(allowed=[], default="missing-model")
        try:
            dialog._apply_chat_models(["gemma4:latest"])
            self.assertEqual(dialog._checked_allowed_models(), ["gemma4:latest"])
            self.assertEqual(dialog.model_combo.currentText(), "gemma4:latest")
        finally:
            dialog.close()
            dialog.deleteLater()

    def test_toggling_checkbox_updates_default_combo(self) -> None:
        """체크 변경 시 기본 모델 콤보가 체크된 모델만 보여줌 / Combo lists only checked models."""
        dialog = _make_dialog(allowed=["gemma4:latest"], default="gemma4:latest")
        try:
            dialog._apply_chat_models(["gemma4:latest", "qwen3:8b"])
            dialog._model_checks["qwen3:8b"].setChecked(True)
            combo_items = [dialog.model_combo.itemText(i) for i in range(dialog.model_combo.count())]
            self.assertEqual(combo_items, ["gemma4:latest", "qwen3:8b"])

            dialog._model_checks["gemma4:latest"].setChecked(False)
            self.assertEqual(dialog._checked_allowed_models(), ["qwen3:8b"])
            self.assertEqual(dialog.model_combo.currentText(), "qwen3:8b")
        finally:
            dialog.close()
            dialog.deleteLater()

    def test_nothing_checked_disables_combo_and_hides_unavailable_default(self) -> None:
        """체크가 없으면 콤보 비활성화, 설치되지 않은 기본값을 보여주지 않음 / Disabled combo, no phantom default."""
        dialog = _make_dialog(allowed=[], default="llama3.2")
        try:
            dialog._apply_chat_models(["gemma4:latest"])
            dialog._model_checks["gemma4:latest"].setChecked(False)
            self.assertFalse(dialog.model_combo.isEnabled())
            self.assertNotIn("llama3.2", [dialog.model_combo.itemText(i) for i in range(dialog.model_combo.count())])
            self.assertEqual(dialog._checked_allowed_models(), [])
        finally:
            dialog.close()
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
