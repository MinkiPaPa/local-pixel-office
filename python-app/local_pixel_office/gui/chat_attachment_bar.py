"""채팅 첨부 파일 표시 바 / Attachment list for chat panel."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class _AttachmentRow(QWidget):
    """첨부 파일 한 줄 / Single attachment row."""

    remove_clicked = pyqtSignal()

    def __init__(self, icon: str, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = f"{icon} {name}"
        self.setStyleSheet(
            "background-color: #313244; border: 2px solid #45475a; color: #cdd6f4;"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 6, 4)
        layout.setSpacing(8)

        self._label = QLabel(self._full_text)
        self._label.setToolTip(name)
        self._label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self._label, stretch=1)

        self._remove_btn = QPushButton("×")
        self._remove_btn.setObjectName("attachmentRemoveBtn")
        self._remove_btn.setFixedSize(24, 24)
        self._remove_btn.setToolTip("첨부 제거")
        self._remove_btn.clicked.connect(self.remove_clicked.emit)
        layout.addWidget(self._remove_btn, stretch=0)

    def resizeEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        """긴 파일명 말줄임 / Elide long attachment names."""
        super().resizeEvent(event)
        metrics = QFontMetrics(self._label.font())
        available = max(
            40,
            self.width()
            - self._remove_btn.width()
            - self.layout().contentsMargins().left()
            - self.layout().contentsMargins().right()
            - self.layout().spacing(),
        )
        self._label.setText(
            metrics.elidedText(self._full_text, Qt.TextElideMode.ElideMiddle, available)
        )


class ChatAttachmentBar(QWidget):
    """첨부 파일 세로 목록 / Vertical attachment list."""

    remove_requested = pyqtSignal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 4)
        root.setSpacing(4)

        self._hint = QLabel("파일·이미지를 드래그하여 첨부")
        self._hint.setStyleSheet("color: #6c7086; font-size: 11px;")
        root.addWidget(self._hint)

        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(4)
        root.addWidget(self._list_host)

        self._rows: list[_AttachmentRow] = []
        self.hide()

    def set_attachment_labels(self, labels: list[tuple[str, str]]) -> None:
        """첨부 목록 갱신 / Refresh attachment list."""
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows.clear()

        if not labels:
            self._hint.show()
            self._list_host.hide()
            self.hide()
            return

        self.show()
        self._hint.hide()
        self._list_host.show()
        for index, (icon, name) in enumerate(labels):
            row = _AttachmentRow(icon, name, self._list_host)
            row.remove_clicked.connect(
                lambda idx=index: self.remove_requested.emit(idx)
            )
            self._list_layout.addWidget(row)
            self._rows.append(row)
