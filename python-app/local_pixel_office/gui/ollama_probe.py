"""Ollama 연결 백그라운드 조회 / Background Ollama connectivity probe."""

from __future__ import annotations

import threading

from PyQt6.QtCore import QObject, Qt, QThread, QTimer, pyqtSignal

from local_pixel_office.constants import WORKER_CANCEL_WAIT_MS
from local_pixel_office.ollama_client import OllamaClient


class OllamaProbeWorker(QThread):
    """Ollama 연결·모델 목록 백그라운드 조회 / Background Ollama probe worker."""

    finished_ok = pyqtSignal(bool, object)  # available, list[str] | None
    failed = pyqtSignal(str)

    def __init__(
        self,
        host: str,
        *,
        allow_remote: bool,
        list_embed: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("OllamaProbeWorker")
        self.host = host
        self.allow_remote = allow_remote
        self.list_embed = list_embed
        self._client: OllamaClient | None = None
        self._client_lock = threading.Lock()
        self._lpo_retained = False

    def request_cancel(self) -> None:
        """진행 중 HTTP를 끊고 스레드 중단 요청 / Abort inflight HTTP and request interruption."""
        # GUI 종료 시 좀비 스레드를 줄이기 위해 소켓을 먼저 닫는다
        # Close the socket first so a hung probe does not outlive the window
        self.requestInterruption()
        with self._client_lock:
            client = self._client
        if client is not None:
            client.cancel_inflight()

    def run(self) -> None:
        """연결 가능 여부 + 모델 목록 / Probe availability and model names."""
        try:
            probe = OllamaClient(self.host, allow_remote=self.allow_remote)
            with self._client_lock:
                self._client = probe
            if self.isInterruptionRequested():
                return
            if not probe.is_available():
                if not self.isInterruptionRequested():
                    self.finished_ok.emit(False, None)
                return
            if self.isInterruptionRequested():
                return
            models = (
                list(probe.list_embed_models())
                if self.list_embed
                else list(probe.list_chat_models())
            )
            if self.isInterruptionRequested():
                return
            self.finished_ok.emit(True, models)
        except Exception as exc:  # noqa: BLE001
            if not self.isInterruptionRequested():
                self.failed.emit(str(exc))
        finally:
            with self._client_lock:
                self._client = None

    def _on_retained_finished(self) -> None:
        """retained probe finished 콜백 / Release retained probe after native exit."""
        # finished 슬롯에서 wait() 금지 — PyQt GIL 데드락/abort 유발
        # Never wait() inside finished; that can GIL-deadlock with the worker
        finish_probe_worker(self, allow_wait=False)


# 아직 살아있는 probe를 GC로부터 보호 / Retain live probes so Python GC cannot ~QThread
_retained_probe_workers: set[OllamaProbeWorker] = set()


def retain_running_probe(worker: OllamaProbeWorker) -> None:
    """
    살아있는 QThread 참조 유지 (GC abort 방지).
    Keep a live QThread referenced until it finishes — never let Python GC destroy it.
    """
    worker.setParent(None)
    _retained_probe_workers.add(worker)
    if worker._lpo_retained:
        return
    worker._lpo_retained = True
    worker.finished.connect(
        worker._on_retained_finished,
        Qt.ConnectionType.UniqueConnection,
    )


def finish_probe_worker(
    worker: OllamaProbeWorker | None,
    *,
    allow_wait: bool = True,
) -> None:
    """finished 슬롯에서 probe 정리 / Dispose a probe from its finished slot."""
    if worker is None:
        return
    if worker.isRunning() and allow_wait:
        worker.wait(1_000)
    if worker.isRunning():
        retain_running_probe(worker)
        if not allow_wait:
            # finished 직후 아직 running이면 다음 틱에 재시도 (wait 없이)
            # Retry next event-loop tick without blocking wait
            QTimer.singleShot(50, lambda w=worker: finish_probe_worker(w, allow_wait=False))
        return
    _retained_probe_workers.discard(worker)
    worker._lpo_retained = False
    try:
        worker.finished.disconnect(worker._on_retained_finished)
    except TypeError:
        pass
    worker.deleteLater()


def stop_probe_worker(
    worker: OllamaProbeWorker | None,
    *,
    wait_ms: int = WORKER_CANCEL_WAIT_MS,
) -> bool:
    """
    probe 취소·대기. 완전히 종료되면 True.
    Cancel and wait for a probe. Returns True when the native thread has stopped.
    Still-running workers are retained (not GC-destroyed).
    """
    if worker is None:
        return True
    if worker.isRunning():
        worker.request_cancel()
        if wait_ms > 0:
            worker.wait(wait_ms)
    if worker.isRunning():
        retain_running_probe(worker)
        return False
    _retained_probe_workers.discard(worker)
    worker._lpo_retained = False
    worker.deleteLater()
    return True
