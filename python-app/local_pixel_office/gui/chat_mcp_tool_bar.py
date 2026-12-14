"""MCP tool 실행 칩 바 / MCP tool execution chip bar."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import (
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from local_pixel_office.mcp.tool_activity import (
    TOOL_CHIP_DONE,
    TOOL_CHIP_ERROR,
    TOOL_CHIP_RUNNING,
)

_CHIP_STYLES = {
    TOOL_CHIP_RUNNING: (
        "background-color: #2a2a3d; border: 2px solid #FFB347; color: #f9e2af;"
    ),
    TOOL_CHIP_DONE: (
        "background-color: #1e2a24; border: 2px solid #a6e3a1; color: #cdd6f4;"
    ),
    TOOL_CHIP_ERROR: (
        "background-color: #2a1e24; border: 2px solid #f38ba8; color: #f5c2e7;"
    ),
}


class _ToolChipRow(QWidget):
    """MCP tool 칩 한 줄 / Single MCP tool chip row."""

    def __init__(self, label: str, state: str = TOOL_CHIP_RUNNING, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = label
        self._state = state
        self.setStyleSheet(_CHIP_STYLES.get(state, _CHIP_STYLES[TOOL_CHIP_RUNNING]))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(0)

        self._label = QLabel(self._full_text)
        self._label.setToolTip(label)
        self._label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self._label)

    def set_state(self, state: str) -> None:
        """칩 상태 갱신 / Update chip visual state."""
        self._state = state
        self.setStyleSheet(_CHIP_STYLES.get(state, _CHIP_STYLES[TOOL_CHIP_RUNNING]))

    def resizeEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        """긴 라벨 말줄임 / Elide long tool labels."""
        super().resizeEvent(event)
        metrics = QFontMetrics(self._label.font())
        available = max(
            40,
            self.width()
            - self.layout().contentsMargins().left()
            - self.layout().contentsMargins().right(),
        )
        self._label.setText(
            metrics.elidedText(self._full_text, Qt.TextElideMode.ElideMiddle, available)
        )


class ChatMcpToolBar(QWidget):
    """MCP tool 실행 칩 목록 / Vertical list of MCP tool chips."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._chip_rows: list[_ToolChipRow] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 4)
        root.setSpacing(4)

        self._title = QLabel("MCP 도구")
        self._title.setStyleSheet("color: #6c7086; font-size: 11px;")
        root.addWidget(self._title)

        self._progress = QLabel("")
        self._progress.setStyleSheet("color: #89b4fa; font-size: 11px;")
        self._progress.setWordWrap(True)
        root.addWidget(self._progress)

        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(4)
        root.addWidget(self._list_host)

        self.setVisible(False)

    def set_progress_message(self, message: str) -> None:
        """진행 상태 문구 갱신 / Refresh MCP progress status line."""
        self._progress.setText(message.strip())
        self.setVisible(bool(message.strip()) or bool(self._chip_rows))

    def progress_text(self) -> str:
        """진행 상태 문구 / Current progress line text."""
        return self._progress.text()

    def set_tool_chips(self, chips: list[tuple[str, str]]) -> None:
        """칩 목록 갱신 / Refresh tool chips with visual state."""
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._chip_rows = []
        for label, state in chips:
            row = _ToolChipRow(label, state=state)
            self._chip_rows.append(row)
            self._list_layout.addWidget(row)
        self.setVisible(bool(self._progress.text().strip()) or bool(self._chip_rows))

    def add_running_chip(self, label: str) -> None:
        """실행 중 칩 추가 / Append one running tool chip."""
        row = _ToolChipRow(label, state=TOOL_CHIP_RUNNING)
        self._chip_rows.append(row)
        self._list_layout.addWidget(row)
        self.setVisible(True)

    def mark_last_running_chip(self, state: str) -> None:
        """마지막 실행 중 칩 상태 변경 / Update the latest running chip state."""
        for row in reversed(self._chip_rows):
            if row._state == TOOL_CHIP_RUNNING:
                row.set_state(state)
                return

    def clear(self) -> None:
        """칩·진행 문구 비우기 / Clear progress line and tool chips."""
        self._progress.setText("")
        self.set_tool_chips([])
