"""커맨드 팔레트 (⌘K) / Quick command palette dialog."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True)
class PaletteCommand:
    """팔레트 명령 / One palette command entry."""

    id: str
    title: str
    keywords: str
    callback: Callable[[], None]


class CommandPaletteDialog(QDialog):
    """필터 가능한 명령 목록 / Filterable command list dialog."""

    def __init__(
        self,
        commands: list[PaletteCommand],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("명령 팔레트")
        self.setModal(True)
        self.resize(480, 360)
        self._commands = list(commands)
        self._filtered: list[PaletteCommand] = list(commands)

        root = QVBoxLayout(self)
        root.addWidget(QLabel("명령 검색 (Enter 실행, Esc 닫기)"))
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("예: MCP, RAG, 설정, 에이전트…")
        self.filter_edit.textChanged.connect(self._apply_filter)
        root.addWidget(self.filter_edit)

        self.list_widget = QListWidget()
        self.list_widget.itemActivated.connect(self._run_current)
        root.addWidget(self.list_widget, stretch=1)

        hint_row = QHBoxLayout()
        hint_row.addWidget(QLabel("⌘K · 빠른 실행"))
        hint_row.addStretch()
        root.addLayout(hint_row)

        self._apply_filter("")
        self.filter_edit.setFocus()

    def _apply_filter(self, text: str) -> None:
        """검색어로 목록 필터 / Filter commands by query."""
        query = str(text or "").strip().lower()
        self.list_widget.clear()
        self._filtered = []
        for command in self._commands:
            hay = f"{command.title} {command.keywords} {command.id}".lower()
            if query and query not in hay:
                continue
            self._filtered.append(command)
            self.list_widget.addItem(QListWidgetItem(command.title))
        if self._filtered:
            self.list_widget.setCurrentRow(0)

    def _run_current(self) -> None:
        """선택 명령 실행 / Run the selected command."""
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._filtered):
            return
        command = self._filtered[row]
        self.accept()
        command.callback()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """Enter/↑↓ 처리 / Handle Enter and list navigation."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._run_current()
            return
        if event.key() == Qt.Key.Key_Down:
            row = min(self.list_widget.currentRow() + 1, self.list_widget.count() - 1)
            self.list_widget.setCurrentRow(max(0, row))
            return
        if event.key() == Qt.Key.Key_Up:
            row = max(self.list_widget.currentRow() - 1, 0)
            self.list_widget.setCurrentRow(row)
            return
        super().keyPressEvent(event)


def install_command_palette_shortcut(
    window: QWidget,
    commands_factory: Callable[[], list[PaletteCommand]],
) -> QShortcut:
    """⌘K 단축키 설치 / Install Meta+K palette shortcut on a window."""
    shortcut = QShortcut(QKeySequence("Meta+K"), window)

    def _open() -> None:
        dialog = CommandPaletteDialog(commands_factory(), parent=window)
        dialog.exec()

    shortcut.activated.connect(_open)
    return shortcut
