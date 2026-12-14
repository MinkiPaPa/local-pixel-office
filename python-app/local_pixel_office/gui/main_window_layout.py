"""레이아웃 편집·가져오기/보내기 믹스인 / Layout editor and import/export mixin."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from local_pixel_office.layout_store import (
    export_layout,
    import_layout,
    read_layout,
    reset_to_bundled,
    write_layout,
)
from local_pixel_office.office.editor import EditTool


class MainWindowLayoutMixin:
    """레이아웃 편집기 및 import/export / Layout editor and import/export."""

    def _apply_initial_office_view(self) -> None:
        """초기 오피스 뷰 자동 맞춤 / Fit office view to the panel on startup."""
        self._apply_default_splitter_sizes()
        self.office_widget.fit_to_content()
        self.zoom_label.setText(f"Zoom: {self.office_state.zoom}x")

    def _update_editor_buttons(self) -> None:
        """편집 버튼 상태 / Update editor button states."""
        self.layout_toolbar.set_undo_enabled(self.layout_editor.can_undo())
        self.layout_toolbar.set_redo_enabled(self.layout_editor.can_redo())
        self.layout_toolbar.set_save_enabled(self.layout_editor.dirty)

    def _toggle_layout_editor(self, enabled: bool) -> None:
        """레이아웃 편집 모드 토글 / Toggle layout edit mode."""
        if not enabled and self.layout_editor.dirty:
            reply = QMessageBox.question(
                self,
                "저장되지 않은 변경",
                "레이아웃 변경사항을 저장하시겠습니까?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if reply == QMessageBox.StandardButton.Save:
                self._editor_save()
            elif reply == QMessageBox.StandardButton.Cancel:
                self.layout_btn.blockSignals(True)
                self.layout_btn.setChecked(True)
                self.layout_btn.blockSignals(False)
                return
            else:
                self.layout_editor.load(read_layout())
                self.office_state.load_layout(self.layout_editor.layout)

        self.layout_editor.active = enabled
        self.layout_toolbar.setVisible(enabled)
        self.add_agent_btn.setEnabled(not enabled)
        self.seat_btn.setEnabled(not enabled and self._selected_agent_id is not None)
        self.office_widget.update()

    def _on_tool_changed(self, tool_name: str) -> None:
        """편집 도구 변경 / Change edit tool."""
        self.layout_editor.tool = EditTool(tool_name)

    def _on_layout_edited(self) -> None:
        """레이아웃 편집 후 동기화 / Sync after layout edit."""
        self._update_editor_buttons()

    def _editor_undo(self) -> None:
        """실행 취소 / Undo layout edit."""
        if self.layout_editor.undo():
            self.office_state.load_layout(self.layout_editor.layout)
            self.office_widget.update()
            self._update_editor_buttons()

    def _editor_redo(self) -> None:
        """다시 실행 / Redo layout edit."""
        if self.layout_editor.redo():
            self.office_state.load_layout(self.layout_editor.layout)
            self.office_widget.update()
            self._update_editor_buttons()

    def _editor_save(self) -> None:
        """레이아웃 저장 / Save layout to disk."""
        write_layout(self.layout_editor.layout)
        self.layout_editor.reset_dirty()
        self._update_editor_buttons()
        self.status_bar.showMessage("레이아웃이 저장되었습니다.", 3000)

    def _export_layout(self) -> None:
        """레이아웃보내기 / Export layout."""
        path, _ = QFileDialog.getSaveFileName(self, "레이아웃보내기", "", "JSON (*.json)")
        if path:
            export_layout(Path(path), self.layout_editor.layout)

    def _import_layout(self) -> None:
        """레이아웃 가져오기 / Import layout."""
        path, _ = QFileDialog.getOpenFileName(self, "레이아웃 가져오기", "", "JSON (*.json)")
        if path:
            try:
                layout = import_layout(Path(path))
                self.layout_editor.load(layout)
                self.office_state.load_layout(layout)
                self._sync_office()
                QTimer.singleShot(50, self.office_widget.fit_to_content)
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, "가져오기 실패", str(exc))

    def _reset_layout(self) -> None:
        """레이아웃 초기화 / Reset layout."""
        layout = reset_to_bundled()
        self.layout_editor.load(layout)
        self.office_state.load_layout(layout)
        self._sync_office()
        QTimer.singleShot(50, self.office_widget.fit_to_content)
