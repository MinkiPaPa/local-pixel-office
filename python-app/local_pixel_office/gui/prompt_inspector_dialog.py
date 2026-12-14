"""모델 전송 프롬프트 검사기 / Dialog to inspect last model-bound prompt."""

from __future__ import annotations

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from local_pixel_office.gui.dialog_utils import (
    apply_dialog_layout_margins,
    configure_settings_dialog,
    make_hint_label,
)
from local_pixel_office.prompt_snapshot import (
    ModelPromptSnapshot,
    format_prompt_snapshot_json,
    format_prompt_snapshot_text,
)


class PromptInspectorDialog(QDialog):
    """마지막 모델 요청 내용 확인 / Inspect last outbound model messages."""

    def __init__(
        self,
        snapshot: ModelPromptSnapshot,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._snapshot = snapshot
        configure_settings_dialog(
            self,
            object_name="promptInspectorDialog",
            min_width=720,
            min_height=520,
        )
        self.setWindowTitle(f"모델 프롬프트 — agent #{snapshot.agent_id}")

        layout = QVBoxLayout(self)
        apply_dialog_layout_margins(layout)

        meta = QLabel(
            f"모델: {snapshot.model}  ·  MCP: {'ON' if snapshot.mcp_enabled else 'OFF'}  ·  "
            f"메시지 {len(snapshot.messages)}개"
        )
        layout.addWidget(meta)
        layout.addWidget(
            make_hint_label(
                "채팅에 보이는 내용과 달리, RAG/MCP/첨부 등 실제로 모델 API에 넣은 "
                "요청(system+history)입니다. 세션 메모리에만 보관되며 파일로 저장되지 않습니다."
            )
        )

        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFont(QFont("Menlo", 12))
        self.view.setPlainText(format_prompt_snapshot_text(snapshot))
        layout.addWidget(self.view, stretch=1)

        actions = QHBoxLayout()
        copy_text_btn = QPushButton("텍스트 복사")
        copy_text_btn.clicked.connect(self._copy_text)
        actions.addWidget(copy_text_btn)
        copy_json_btn = QPushButton("JSON 복사")
        copy_json_btn.clicked.connect(self._copy_json)
        actions.addWidget(copy_json_btn)
        show_json_btn = QPushButton("JSON으로 보기")
        show_json_btn.clicked.connect(self._show_json)
        actions.addWidget(show_json_btn)
        show_text_btn = QPushButton("텍스트로 보기")
        show_text_btn.clicked.connect(self._show_text)
        actions.addWidget(show_text_btn)
        actions.addStretch()
        layout.addLayout(actions)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        close_btn = buttons.button(QDialogButtonBox.StandardButton.Close)
        if close_btn is not None:
            close_btn.clicked.connect(self.reject)
        layout.addWidget(buttons)

    def _copy_text(self) -> None:
        """텍스트 클립보드 복사 / Copy human-readable dump."""
        QApplication.clipboard().setText(format_prompt_snapshot_text(self._snapshot))
        QMessageBox.information(self, "복사됨", "텍스트 형식 프롬프트를 클립보드에 복사했습니다.")

    def _copy_json(self) -> None:
        """JSON 클립보드 복사 / Copy JSON dump."""
        QApplication.clipboard().setText(format_prompt_snapshot_json(self._snapshot))
        QMessageBox.information(self, "복사됨", "JSON 형식 프롬프트를 클립보드에 복사했습니다.")

    def _show_json(self) -> None:
        """JSON 표시 / Show JSON view."""
        self.view.setPlainText(format_prompt_snapshot_json(self._snapshot))

    def _show_text(self) -> None:
        """텍스트 표시 / Show text view."""
        self.view.setPlainText(format_prompt_snapshot_text(self._snapshot))
