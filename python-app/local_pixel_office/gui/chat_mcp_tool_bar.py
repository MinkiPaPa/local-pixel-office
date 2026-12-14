"""MCP tool 실행 칩 바 / MCP tool execution chip bar."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import (
    QHBoxLayout,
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
        "background-color: #3b4261; border: 1px solid #e0af68; color: #e0af68;"
        "border-radius: 999px;"
    ),
    TOOL_CHIP_DONE: (
        "background-color: #7c6cff; border: 1px solid #7c6cff; color: #ffffff;"
        "border-radius: 999px;"
    ),
    TOOL_CHIP_ERROR: (
        "background-color: #3b4261; border: 1px solid #f7768e; color: #f7768e;"
        "border-radius: 999px;"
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

        self._progress = QLabel("")
        self._progress.setStyleSheet("color: #7aa2f7; font-size: 11px;")
        self._progress.setWordWrap(True)
        root.addWidget(self._progress)

        # 가로 칩 나열 (레퍼런스 purple pill) / Horizontal purple pills like the mock
        self._list_host = QWidget()
        self._list_layout = QHBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(6)
        self._list_layout.addStretch(1)
        root.addWidget(self._list_host)

        self.setVisible(False)

    def set_progress_message(self, message: str) -> None:
        """진행 상태 문구 갱신 / Refresh MCP progress status line."""
        self._progress.setText(message.strip())
        self.setVisible(bool(message.strip()) or bool(self._chip_rows))

    def progress_text(self) -> str:
        """진행 상태 문구 / Current progress line text."""
        return self._progress.text()

    def _clear_chip_widgets(self) -> None:
        """칩 위젯만 제거 (stretch 유지) / Remove chip widgets; keep trailing stretch."""
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._chip_rows = []
        self._list_layout.addStretch(1)

    def set_tool_chips(self, chips: list[tuple[str, str]]) -> None:
        """칩 목록 갱신 / Refresh tool chips with visual state."""
        self._clear_chip_widgets()
        for label, state in chips:
            row = _ToolChipRow(label, state=state)
            self._chip_rows.append(row)
            # stretch 앞에 삽입 / Insert before trailing stretch
            self._list_layout.insertWidget(self._list_layout.count() - 1, row)
        self.setVisible(bool(self._progress.text().strip()) or bool(self._chip_rows))

    def add_running_chip(self, label: str) -> None:
        """실행 중 칩 추가 / Append one running tool chip."""
        row = _ToolChipRow(label, state=TOOL_CHIP_RUNNING)
        self._chip_rows.append(row)
        self._list_layout.insertWidget(max(0, self._list_layout.count() - 1), row)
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
