"""Ollama 로그 뷰어 / Ollama log viewer dialog."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from local_pixel_office.constants import (
    OLLAMA_LOG_DIALOG_MIN_HEIGHT,
    OLLAMA_LOG_DIALOG_MIN_WIDTH,
    OLLAMA_LOG_DIR,
    OLLAMA_LOG_REFRESH_MS,
)
from local_pixel_office.gui.dialog_utils import (
    apply_dialog_layout_margins,
    configure_settings_dialog,
    make_form_label,
    make_hint_label,
    make_status_label,
)
from local_pixel_office.ollama_logs import (
    format_log_files_label,
    list_log_files,
    read_log_tail,
)


class OllamaLogsDialog(QDialog):
    """Ollama 로그 출력 창 / Ollama log output window."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        configure_settings_dialog(
            self,
            object_name="ollamaLogsDialog",
            min_width=OLLAMA_LOG_DIALOG_MIN_WIDTH,
            min_height=OLLAMA_LOG_DIALOG_MIN_HEIGHT,
        )
        self.setWindowTitle("Ollama Logs")
        self.setModal(False)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(OLLAMA_LOG_REFRESH_MS)
        self._refresh_timer.timeout.connect(self._refresh_logs)

        layout = QVBoxLayout(self)
        apply_dialog_layout_margins(layout)

        header = make_hint_label(f"Log directory: {OLLAMA_LOG_DIR}")
        layout.addWidget(header)

        selector_row = QHBoxLayout()
        selector_row.addWidget(make_form_label("파일:"))
        self.file_combo = QComboBox()
        self.file_combo.currentIndexChanged.connect(self._on_file_changed)
        selector_row.addWidget(self.file_combo, stretch=1)
        layout.addLayout(selector_row)

        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("logView")
        self.log_view.setReadOnly(True)
        self.log_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.log_view.setFont(QFont("Menlo", 12))
        layout.addWidget(self.log_view, stretch=1)

        self.status_label = make_status_label("")
        layout.addWidget(self.status_label)

        btn_row = QHBoxLayout()
        self.refresh_btn = QPushButton("새로고침")
        self.refresh_btn.clicked.connect(self._refresh_logs)
        btn_row.addWidget(self.refresh_btn)

        self.auto_refresh_check = QCheckBox(
            f"자동 새로고침 ({OLLAMA_LOG_REFRESH_MS // 1000}초)"
        )
        self.auto_refresh_check.toggled.connect(self._on_auto_refresh_toggled)
        btn_row.addWidget(self.auto_refresh_check)

        self.scroll_bottom_btn = QPushButton("맨 아래")
        self.scroll_bottom_btn.clicked.connect(self._scroll_to_bottom)
        btn_row.addWidget(self.scroll_bottom_btn)

        btn_row.addStretch()

        self.close_btn = QPushButton("닫기")
        self.close_btn.clicked.connect(self.close)
        btn_row.addWidget(self.close_btn)
        layout.addLayout(btn_row)

        self._populate_files()
        self._refresh_logs()

    def _populate_files(self) -> None:
        """로그 파일 콤보 채우기 / Fill log file selector."""
        self.file_combo.blockSignals(True)
        self.file_combo.clear()
        files = list_log_files()
        if not files:
            self.file_combo.addItem("(no log files)", None)
        else:
            for path in files:
                self.file_combo.addItem(path.name, str(path))
        self.file_combo.blockSignals(False)

    def _selected_log_path(self) -> Path | None:
        """선택된 로그 경로 / Currently selected log path."""
        data = self.file_combo.currentData()
        if not data:
            return None
        return Path(str(data))

    def _on_file_changed(self, _index: int) -> None:
        """파일 변경 시 갱신 / Refresh when log file selection changes."""
        self._refresh_logs()

    def _on_auto_refresh_toggled(self, enabled: bool) -> None:
        """자동 새로고침 토글 / Toggle periodic log refresh."""
        if enabled:
            self._refresh_timer.start()
        else:
            self._refresh_timer.stop()

    def _scroll_to_bottom(self) -> None:
        """로그 맨 아래로 스크롤 / Scroll log view to bottom."""
        scrollbar = self.log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _refresh_logs(self) -> None:
        """로그 내용 갱신 / Reload selected log tail."""
        path = self._selected_log_path()
        files = list_log_files()
        if not files:
            self.log_view.setPlainText(
                f"Ollama log directory not found or empty:\n{OLLAMA_LOG_DIR}\n\n"
                "Ollama 앱이 실행 중인지 확인하세요."
            )
            self.status_label.setText(format_log_files_label(files))
            return
        if path is None or not path.is_file():
            self._populate_files()
            path = self._selected_log_path()
            if path is None:
                return

        at_bottom = self.log_view.verticalScrollBar().value() >= (
            self.log_view.verticalScrollBar().maximum() - 8
        )
        content = read_log_tail(path)
        self.log_view.setPlainText(content)
        if at_bottom or self.auto_refresh_check.isChecked():
            self._scroll_to_bottom()

        try:
            size_kb = path.stat().st_size / 1024
            self.status_label.setText(f"{path.name} — {size_kb:.1f} KB")
        except OSError:
            self.status_label.setText(str(path))

    def closeEvent(self, event) -> None:
        """닫을 때 타이머 정지 / Stop refresh timer on close."""
        self._refresh_timer.stop()
        super().closeEvent(event)
