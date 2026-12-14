"""레이아웃 편집 툴바 / Layout editor toolbar."""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from local_pixel_office.office.editor import EditTool


class LayoutToolbar(QWidget):
    """편집 모드 툴바 / Edit mode toolbar."""

    tool_changed = pyqtSignal(str)
    undo_clicked = pyqtSignal()
    redo_clicked = pyqtSignal()
    save_clicked = pyqtSignal()
    close_clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        layout.addWidget(QLabel("도구:"))

        self.floor_btn = QPushButton("바닥")
        self.floor_btn.setCheckable(True)
        self.floor_btn.clicked.connect(lambda: self._select_tool(EditTool.FLOOR))
        layout.addWidget(self.floor_btn)

        self.wall_btn = QPushButton("벽")
        self.wall_btn.setCheckable(True)
        self.wall_btn.clicked.connect(lambda: self._select_tool(EditTool.WALL))
        layout.addWidget(self.wall_btn)

        self.erase_btn = QPushButton("지우기")
        self.erase_btn.setCheckable(True)
        self.erase_btn.clicked.connect(lambda: self._select_tool(EditTool.ERASE))
        layout.addWidget(self.erase_btn)

        layout.addSpacing(12)
        self.undo_btn = QPushButton("Undo")
        self.undo_btn.clicked.connect(self.undo_clicked.emit)
        layout.addWidget(self.undo_btn)

        self.redo_btn = QPushButton("Redo")
        self.redo_btn.clicked.connect(self.redo_clicked.emit)
        layout.addWidget(self.redo_btn)

        self.save_btn = QPushButton("저장")
        self.save_btn.clicked.connect(self.save_clicked.emit)
        layout.addWidget(self.save_btn)

        self.close_btn = QPushButton("닫기")
        self.close_btn.clicked.connect(self.close_clicked.emit)
        layout.addWidget(self.close_btn)

        self._buttons = [self.floor_btn, self.wall_btn, self.erase_btn]
        self._select_tool(EditTool.FLOOR)

    def _select_tool(self, tool: EditTool) -> None:
        """도구 선택 / Select edit tool."""
        mapping = {
            EditTool.FLOOR: self.floor_btn,
            EditTool.WALL: self.wall_btn,
            EditTool.ERASE: self.erase_btn,
        }
        for btn in self._buttons:
            btn.setChecked(False)
        mapping[tool].setChecked(True)
        self.tool_changed.emit(tool.value)

    def set_undo_enabled(self, enabled: bool) -> None:
        self.undo_btn.setEnabled(enabled)

    def set_redo_enabled(self, enabled: bool) -> None:
        self.redo_btn.setEnabled(enabled)

    def set_save_enabled(self, enabled: bool) -> None:
        self.save_btn.setEnabled(enabled)
