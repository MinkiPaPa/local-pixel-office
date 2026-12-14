"""터미널 감사 로그 미리보기 / Terminal audit log preview dialog."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from local_pixel_office.mcp.terminal_audit import (
    clear_terminal_audit,
    format_terminal_audit_lines,
    read_terminal_audit_tail,
    terminal_audit_path,
)


class TerminalAuditDialog(QDialog):
    """최근 터미널 MCP 감사 항목 표시 / Show recent Terminal MCP audit rows."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("터미널 감사 로그")
        self.resize(640, 420)

        root = QVBoxLayout(self)
        self.path_label = QLabel(f"경로: {terminal_audit_path()}")
        self.path_label.setWordWrap(True)
        root.addWidget(self.path_label)

        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        root.addWidget(self.body, stretch=1)

        row = QHBoxLayout()
        refresh_btn = QPushButton("새로고침")
        refresh_btn.clicked.connect(self.refresh)
        row.addWidget(refresh_btn)
        clear_btn = QPushButton("로그 비우기…")
        clear_btn.clicked.connect(self._on_clear)
        row.addWidget(clear_btn)
        row.addStretch()
        root.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        close_btn = buttons.button(QDialogButtonBox.StandardButton.Close)
        if close_btn is not None:
            close_btn.clicked.connect(self.accept)
        root.addWidget(buttons)

        self.refresh()

    def refresh(self) -> None:
        """최근 항목 다시 읽기 / Reload recent audit rows."""
        records = read_terminal_audit_tail(80)
        text = format_terminal_audit_lines(records)
        self.body.setPlainText(text or "(기록 없음)")
        self.body.moveCursor(self.body.textCursor().MoveOperation.End)

    def _on_clear(self) -> None:
        """감사 로그 삭제 확인 / Confirm and clear audit file."""
        reply = QMessageBox.question(
            self,
            "감사 로그 비우기",
            "터미널 감사 로그를 모두 삭제할까요?\n(실행 기록은 복구할 수 없습니다.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            clear_terminal_audit()
        except OSError as exc:
            QMessageBox.warning(self, "감사 로그", str(exc))
            return
        self.refresh()
