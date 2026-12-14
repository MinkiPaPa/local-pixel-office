"""VS Code 변경 파일 패널 / VS Code changed-files summary panel."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from local_pixel_office.config import AppConfig
from local_pixel_office.vscode_cli import open_in_editor
from local_pixel_office.vscode_workspace import get_vscode_workspace


class ChatVscodeChangesPanel(QWidget):
    """VS Code MCP로 수정된 파일 목록 / List of files modified via VS Code MCP."""

    paths_changed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._workspace_root: Path | None = None
        self._paths: list[str] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 4)
        root.setSpacing(4)

        self._title = QLabel("VS Code 변경")
        self._title.setStyleSheet("color: #6c7086; font-size: 11px;")
        root.addWidget(self._title)

        self._summary = QLabel("")
        self._summary.setStyleSheet("color: #a6e3a1; font-size: 11px;")
        root.addWidget(self._summary)

        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(4)
        root.addWidget(self._list_host)

        self.setVisible(False)

    def refresh_workspace_root(self, config: AppConfig | None = None) -> None:
        """워크스페이스 루트 최신화 / Refresh workspace root from current config."""
        self._workspace_root = get_vscode_workspace(config or AppConfig.load())

    def set_workspace_root(self, workspace_root: Path | None) -> None:
        """워크스페이스 루트 설정 / Set workspace root for resolving relative paths."""
        self._workspace_root = workspace_root

    def set_changed_paths(self, paths: list[str]) -> None:
        """변경 파일 목록 갱신 / Refresh changed file list."""
        self._paths = list(paths)
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        count = len(self._paths)
        if count == 0:
            self._summary.setText("")
            self.setVisible(False)
            self.paths_changed.emit()
            return

        self._summary.setText(f"{count}개 파일 수정됨")
        for rel_path in self._paths:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)

            label = QLabel(rel_path)
            label.setStyleSheet("color: #cdd6f4;")
            row_layout.addWidget(label, stretch=1)

            open_btn = QPushButton("열기")
            open_btn.setToolTip("VS Code에서 파일 열기")
            open_btn.clicked.connect(
                lambda _checked=False, path=rel_path: self._open_path(path)
            )
            row_layout.addWidget(open_btn)
            self._list_layout.addWidget(row)

        self.setVisible(True)
        self.paths_changed.emit()

    def add_changed_path(self, rel_path: str) -> None:
        """변경 파일 추가 / Append one changed file if new."""
        if rel_path in self._paths:
            return
        self.refresh_workspace_root()
        self.set_changed_paths([*self._paths, rel_path])

    def clear(self) -> None:
        """목록 비우기 / Clear changed file list."""
        self.set_changed_paths([])

    def _resolve_path(self, rel_path: str) -> Path | None:
        """상대 경로 절대화 / Resolve workspace-relative path."""
        path = Path(rel_path)
        if path.is_absolute():
            return path
        if self._workspace_root is None:
            return None
        return self._workspace_root / path

    def _open_path(self, rel_path: str) -> None:
        """VS Code에서 파일 열기 / Open file in VS Code."""
        self.refresh_workspace_root()
        if self._workspace_root is None:
            QMessageBox.warning(
                self,
                "VS Code",
                "VS Code 워크스페이스가 설정되지 않았습니다.\n"
                "설정 → VS Code 워크스페이스에서 폴더를 지정해 주세요.",
            )
            return

        resolved = self._resolve_path(rel_path)
        if resolved is None:
            QMessageBox.warning(
                self,
                "VS Code",
                f"파일 경로를 확인할 수 없습니다:\n{rel_path}",
            )
            return

        result = open_in_editor(resolved)
        if result.startswith("Error:"):
            QMessageBox.warning(self, "VS Code", result)
