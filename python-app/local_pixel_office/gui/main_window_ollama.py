"""Ollama 상태·로그 창 믹스인 / Ollama status and logs mixin."""

from __future__ import annotations

from PyQt6.QtWidgets import QMessageBox

from local_pixel_office.constants import WORKER_CANCEL_WAIT_MS
from local_pixel_office.gui.ollama_logs_dialog import OllamaLogsDialog
from local_pixel_office.gui.ollama_probe import (
    OllamaProbeWorker,
    finish_probe_worker,
    stop_probe_worker,
)


class MainWindowOllamaMixin:
    """Ollama 연결 상태 프로브 및 로그 창 / Ollama status probe and log dialog."""

    def _update_ollama_status(self) -> None:
        """Ollama 상태 표시 / Show Ollama connection status without blocking the UI."""
        self._paint_ollama_status()
        self._start_ollama_status_probe()

    def _paint_ollama_status(self) -> None:
        """캐시된 Ollama 상태를 상태줄에 반영 / Paint cached Ollama status on the status bar."""
        model = str(self.config.ollama_model or "").strip() or "—"
        if self._ollama_available is True:
            text = "Ollama: ● 연결됨"
            office = "상태: ● Ollama 연결됨"
            color = "#9ece6a"
        elif self._ollama_available is False:
            text = "Ollama: ● 연결 안 됨"
            office = "상태: ● Ollama 연결 안 됨"
            color = "#f7768e"
            self.status_bar.showMessage(
                "ollama serve 실행 후 설정에서 연결을 확인하세요",
                5000,
            )
        else:
            text = "Ollama: ● 확인 중"
            office = "상태: ● 확인 중"
            color = "#e0af68"
        if hasattr(self, "_status_ollama"):
            self._status_ollama.setText(text)
            self._status_ollama.setStyleSheet(f"color: {color};")
        if hasattr(self, "_status_model"):
            self._status_model.setText(f"모델: {model}")
        if hasattr(self, "_status_context"):
            # 활성 채팅 대략 토큰 수 / Approximate context tokens for active chat
            approx = self._approx_context_tokens()
            if approx > 0:
                self._status_context.setText(f"컨텍스트: {approx:,} 토큰")
            else:
                self._status_context.setText("컨텍스트: —")
        if hasattr(self, "office_status_label"):
            self.office_status_label.setText(office)
            self.office_status_label.setStyleSheet(f"color: {color};")

    def _approx_context_tokens(self) -> int:
        """활성 에이전트 메시지 대략 토큰 / Rough token estimate for selected agent."""
        agent_id = getattr(self, "_selected_agent_id", None)
        if agent_id is None:
            return 0
        agent = self.agent_manager.get_agent(agent_id)
        if agent is None:
            return 0
        chars = 0
        for msg in getattr(agent, "messages", []) or []:
            content = getattr(msg, "content", None)
            if content is None and isinstance(msg, dict):
                content = msg.get("content", "")
            chars += len(str(content or ""))
        # 한글·영문 혼합 대략치 / Rough mixed-language estimate
        return max(0, chars // 2)

    def _start_ollama_status_probe(self) -> None:
        """백그라운드 Ollama 연결 확인 / Probe Ollama on a worker thread."""
        if self._ollama_probe_worker is not None and self._ollama_probe_worker.isRunning():
            return
        worker = OllamaProbeWorker(
            self.config.ollama_host,
            allow_remote=self.config.ollama_allow_remote,
            parent=None,
        )
        self._ollama_probe_worker = worker
        worker.finished_ok.connect(self._on_ollama_status_probed)
        worker.failed.connect(self._on_ollama_status_probe_failed)
        worker.finished.connect(self._on_ollama_status_probe_finished)
        worker.start()

    def _on_ollama_status_probed(self, available: bool, _models: object) -> None:
        """Ollama probe 결과 / Apply background Ollama probe result."""
        self._ollama_available = bool(available)
        self._paint_ollama_status()
        if self._open_add_agent_after_probe:
            self._open_add_agent_after_probe = False
            if available:
                self._open_add_agent_dialog()
            else:
                QMessageBox.warning(
                    self,
                    "Ollama 연결 필요",
                    "Ollama 서버에 연결할 수 없습니다.\n\n"
                    "터미널에서 'ollama serve'를 실행한 후 다시 시도하세요.",
                )

    def _on_ollama_status_probe_failed(self, _error: str) -> None:
        """Ollama probe 예외 / Treat probe exceptions as unavailable."""
        self._on_ollama_status_probed(False, None)

    def _on_ollama_status_probe_finished(self) -> None:
        """Ollama probe 스레드 정리 / Dispose status probe worker."""
        worker = self.sender()
        if isinstance(worker, OllamaProbeWorker):
            if self._ollama_probe_worker is worker:
                self._ollama_probe_worker = None
            finish_probe_worker(worker)

    def _stop_ollama_status_probe(self) -> None:
        """종료 시 probe 대기 / Wait for status probe before teardown."""
        worker = self._ollama_probe_worker
        self._ollama_probe_worker = None
        self._open_add_agent_after_probe = False
        # 살아 있으면 retain — GC로 ~QThread abort 방지
        # Retain if still alive so Python GC cannot abort on ~QThread
        stop_probe_worker(worker, wait_ms=WORKER_CANCEL_WAIT_MS)

    def _open_ollama_logs(self) -> None:
        """Ollama 로그 창 / Open Ollama log viewer window."""
        if self._ollama_logs_dialog is None:
            self._ollama_logs_dialog = OllamaLogsDialog(self)
            self._ollama_logs_dialog.finished.connect(self._on_ollama_logs_closed)
        self._ollama_logs_dialog.show()
        self._ollama_logs_dialog.raise_()
        self._ollama_logs_dialog.activateWindow()

    def _on_ollama_logs_closed(self) -> None:
        """로그 창 닫힘 / Clear log dialog reference after close."""
        self._ollama_logs_dialog = None
