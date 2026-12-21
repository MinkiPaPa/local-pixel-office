"""아티팩트 패널 / Pinned tool/handoff results beside chat."""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from local_pixel_office.artifact_store import ArtifactStore, artifact_store


class ArtifactPanel(QWidget):
    """아티팩트 목록 + 본문 / Artifact list with body preview."""

    cleared = pyqtSignal()

    def __init__(
        self,
        store: ArtifactStore | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._store = store or artifact_store
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(QLabel("아티팩트"))
        header.addStretch()
        # 아티팩트 비우기 버튼은 라벨 높이에 맞춰 최소 크기로 배치 / Keep clear button minimal on header row
        self.clear_btn = QPushButton("비우기")
        self.clear_btn.setObjectName("artifactClearBtn")
        self.clear_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.clear_btn.clicked.connect(self._on_clear)
        header.addWidget(self.clear_btn)
        root.addLayout(header)

        # 아티팩트 목록·본문은 각각 약 2줄 높이로 고정해 대화 영역 확보
        # Keep artifact list & body ~2 lines tall so chat history stays primary
        self.list_widget = QListWidget()
        self.list_widget.setFixedHeight(46)
        self.list_widget.currentRowChanged.connect(self._on_row_changed)
        root.addWidget(self.list_widget)

        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        self.body.setPlaceholderText("도구 결과·핸드오프 요약이 여기에 고정됩니다.")
        self.body.setFixedHeight(46)
        root.addWidget(self.body)

        self.refresh()

    def refresh(self) -> None:
        """목록 새로고침 / Reload list from store."""
        self.list_widget.clear()
        for item in self._store.items():
            label = f"[{item.kind}] {item.title}"
            self.list_widget.addItem(QListWidgetItem(label))
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)
        else:
            self.body.clear()

    def _on_row_changed(self, row: int) -> None:
        """선택 본문 표시 / Show selected artifact body."""
        item = self._store.get(row)
        if item is None:
            self.body.clear()
            return
        self.body.setPlainText(item.body)

    def _on_clear(self) -> None:
        """전체 비우기 / Clear store and UI."""
        self._store.clear()
        self.refresh()
        self.cleared.emit()
