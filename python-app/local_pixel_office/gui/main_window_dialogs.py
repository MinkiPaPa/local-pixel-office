"""메인 윈도우 대화상자 믹스인 / Main window dialogs and command palette mixin."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from local_pixel_office.gui.about_dialog import AboutDialog
from local_pixel_office.gui.mcp_dialog import McpDialog
from local_pixel_office.gui.rag_dialog import RagDialog
from local_pixel_office.gui.settings_dialog import SettingsDialog
from local_pixel_office.layout_store import read_layout
from local_pixel_office.mail import set_outlook_graph_client_id
from local_pixel_office.settings_bundle import export_settings_bundle, import_settings_bundle
from local_pixel_office.version import APP_NAME


class MainWindowDialogsMixin:
    """설정·RAG·MCP·진단·팔레트 / Settings, RAG, MCP, diagnostics, palette."""

    def _open_settings(self) -> None:
        """설정 열기 / Open settings dialog."""
        dialog = SettingsDialog(self.config, self.agent_manager, self)
        if dialog.exec():
            set_outlook_graph_client_id(self.config.outlook_graph_client_id or None)
            self.chat_panel.vscode_panel.refresh_workspace_root(self.config)
            self.chat_panel.refresh_allowed_models()
            self.mail_inbox_watcher.set_config(self.config)
            self.mail_inbox_watcher.apply_from_config()
            self.schedule_watcher.set_config(self.config)
            self.schedule_watcher.apply_from_config()
            self._update_ollama_status()

    def _open_rag_dialog(self) -> None:
        """RAG 지식 베이스 관리 / Open RAG knowledge base dialog."""
        dialog = RagDialog(self.config, self.agent_manager, self)
        dialog.watch_folder_changed.connect(self._on_rag_watch_folder_changed)
        self.rag_folder_watcher.index_changed.connect(dialog._refresh_sources)
        self.rag_folder_watcher.status_changed.connect(dialog._on_watch_status)
        # 다이얼로그 열 때 감시 동기화 재요청 / Re-trigger watch sync when dialog opens
        if self.config.rag_watch_folder.strip():
            self.rag_folder_watcher.set_config(self.config)
            self.rag_folder_watcher.schedule_sync()
        try:
            dialog.exec()
        finally:
            self.rag_folder_watcher.index_changed.disconnect(dialog._refresh_sources)
            self.rag_folder_watcher.status_changed.disconnect(dialog._on_watch_status)

    def _on_rag_watch_folder_changed(self, folder: str) -> None:
        """감시 폴더 변경 반영 / Apply updated RAG watch folder."""
        self.rag_folder_watcher.set_config(self.config)
        self.rag_folder_watcher.set_watch_folder(folder)

    def _open_mcp_dialog(self) -> None:
        """MCP 서버 설정 / Open MCP server settings dialog."""
        dialog = McpDialog(self.config, self)
        if dialog.exec():
            # 스케줄·Confirm 설정 반영 / Refresh schedule watcher after MCP OK
            self.schedule_watcher.set_config(self.config)
            self.schedule_watcher.apply_from_config()

    def _open_about(self) -> None:
        """앱 정보 / Show About dialog."""
        AboutDialog(self).exec()

    def _palette_commands(self):
        """명령 팔레트 항목 / Build command palette entries."""
        from local_pixel_office.gui.command_palette import PaletteCommand

        return [
            PaletteCommand("settings", "설정 열기", "settings 환경설정", self._open_settings),
            PaletteCommand("rag", "지식 베이스 (RAG)", "rag 문서 인덱스", self._open_rag_dialog),
            PaletteCommand("mcp", "MCP 서버", "mcp jamf terminal", self._open_mcp_dialog),
            PaletteCommand("logs", "Ollama Logs", "ollama log", self._open_ollama_logs),
            PaletteCommand("mail", "수신함 최신 메일", "mail inbox", self._check_latest_inbox_mail),
            PaletteCommand("add-agent", "에이전트 추가", "agent add", self._on_add_agent),
            PaletteCommand(
                "diagnostics",
                "진단 번들 만들기",
                "support zip log",
                self._export_diagnostics_bundle,
            ),
            PaletteCommand("about", f"{APP_NAME} 정보", "about version", self._open_about),
            PaletteCommand("app-logs", "앱 로그 폴더", "app log", self._open_app_logs),
        ]

    def _open_command_palette(self) -> None:
        """명령 팔레트 열기 / Open the command palette."""
        from local_pixel_office.gui.command_palette import CommandPaletteDialog

        CommandPaletteDialog(self._palette_commands(), parent=self).exec()

    def _export_diagnostics_bundle(self) -> None:
        """진단 zip 저장 / Export redacted diagnostics zip."""
        from local_pixel_office.diagnostics import build_diagnostics_zip

        path, _ = QFileDialog.getSaveFileName(
            self,
            "진단 번들 저장",
            f"local-pixel-office-diagnostics.zip",
            "ZIP (*.zip)",
        )
        if not path:
            return
        try:
            out = build_diagnostics_zip(Path(path), self.config)
            self.status_bar.showMessage(f"진단 번들 저장: {out}", 5000)
            QMessageBox.information(
                self,
                "진단 번들",
                f"저장했습니다.\n{out}\n\n비밀번호·토큰은 포함되지 않습니다.",
            )
        except OSError as exc:
            QMessageBox.warning(self, "진단 번들", str(exc))

    def _open_app_logs(self) -> None:
        """앱 로그 폴더 열기 / Open the application log directory."""
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        from local_pixel_office.app_logging import open_app_log_dir

        path = open_app_log_dir()
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.information(self, "앱 로그", f"로그 경로:\n{path}")

    def _export_settings_bundle(self) -> None:
        """설정보내기 / Export config, MCP servers, and layout."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            "설정보내기",
            "",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            export_settings_bundle(Path(path), self.config)
            self.status_bar.showMessage("설정을보냈습니다.", 3000)
        except OSError as exc:
            QMessageBox.warning(self, "보내기 실패", str(exc))

    def _import_settings_bundle(self) -> None:
        """설정 가져오기 / Import config, MCP servers, and layout."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "설정 가져오기",
            "",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            result = import_settings_bundle(Path(path), self.config)
            self.config = result.config
            set_outlook_graph_client_id(self.config.outlook_graph_client_id or None)
            self.agent_manager.config = self.config
            self.agent_manager.update_ollama_host(self.config.ollama_host)
            self.rag_folder_watcher.set_config(self.config)
            self.rag_folder_watcher.apply_from_config()
            self.mail_inbox_watcher.set_config(self.config)
            self.mail_inbox_watcher.apply_from_config()
            self.schedule_watcher.set_config(self.config)
            self.schedule_watcher.apply_from_config()
            layout = read_layout()
            self.layout_editor.load(layout)
            self.office_state.load_layout(layout)
            self.office_state.zoom = max(1, min(8, int(self.config.zoom)))
            self.zoom_label.setText(f"Zoom: {self.office_state.zoom}x")
            self.agent_manager.restore_from_config()
            self.chat_panel.vscode_panel.refresh_workspace_root(self.config)
            self.chat_panel.refresh_allowed_models()
            self._sync_office()
            self._update_ollama_status()
            QTimer.singleShot(50, self.office_widget.fit_to_content)
            if result.warnings:
                preview = "; ".join(result.warnings[:2])
                extra = f" (+{len(result.warnings) - 2}건)" if len(result.warnings) > 2 else ""
                self.status_bar.showMessage(
                    f"설정을 가져왔습니다. 경고: {preview}{extra}",
                    8000,
                )
            else:
                self.status_bar.showMessage("설정을 가져왔습니다.", 3000)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "가져오기 실패", str(exc))

