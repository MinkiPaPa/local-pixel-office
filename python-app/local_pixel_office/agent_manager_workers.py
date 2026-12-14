"""채팅 워커 수명주기 믹스인 / Chat worker lifecycle mixin."""

from __future__ import annotations

import logging
import time

from local_pixel_office.chat_worker import _ChatWorker
from local_pixel_office.constants import WORKER_CANCEL_WAIT_MS, WORKER_SHUTDOWN_DRAIN_MS
from local_pixel_office.models import AgentStatus

logger = logging.getLogger(__name__)


class AgentManagerWorkersMixin:
    """QThread 워커 시작·취소·폐기 / Start, cancel, and dispose chat workers."""

    def _release_worker(self, agent_id: int) -> None:
        """
        스트리밍 종료 시 cancel 이벤트만 해제.
        Clear cancel-event only; keep QThread ref until finished (avoids GC abort).
        """
        self._cancel_events.pop(agent_id, None)

    def _dispose_chat_worker(self, worker: _ChatWorker) -> None:
        """네이티브 스레드 종료 후 QThread 폐기 / Dispose ChatWorker after native exit."""
        if self._workers.get(worker.agent_id) is worker:
            self._workers.pop(worker.agent_id, None)
        self._retained_workers.discard(worker)
        self._cancel_events.pop(worker.agent_id, None)
        if worker.isRunning():
            # 아직 살아 있으면 참조만 유지 / Keep ref; never destroy a live QThread
            self._retained_workers.add(worker)
            return
        self._disconnect_worker(worker)
        try:
            worker.finished.disconnect()
        except TypeError:
            pass
        worker.deleteLater()

    def stop_all_workers(self) -> None:
        """모든 채팅 워커 종료 / Stop all in-flight chat workers."""
        for agent_id in list(self._workers.keys()):
            self._stop_worker(agent_id)

    def drain_retained_workers(self, timeout_ms: int | None = None) -> bool:
        """
        종료 전 retained QThread 대기.
        Wait for retained chat workers before process teardown. Returns True if all stopped.
        """
        limit_ms = WORKER_SHUTDOWN_DRAIN_MS if timeout_ms is None else max(0, int(timeout_ms))
        deadline = time.monotonic() + (limit_ms / 1000.0)
        while self._retained_workers:
            remaining_ms = int((deadline - time.monotonic()) * 1000)
            if remaining_ms <= 0:
                logger.warning(
                    "Chat workers still running at shutdown: %d retained",
                    len(self._retained_workers),
                )
                return False
            worker = next(iter(self._retained_workers))
            slice_ms = max(1, min(250, remaining_ms))
            if worker.isRunning():
                worker.wait(slice_ms)
            if not worker.isRunning():
                self._dispose_chat_worker(worker)
        return True

    def _disconnect_worker(self, worker: _ChatWorker) -> None:
        """워커 데이터 시그널 해제 (finished는 유지) / Disconnect data signals; keep finished."""
        for signal in (
            worker.token_received,
            worker.tool_started,
            worker.mcp_progress,
            worker.prompt_captured,
            worker.finished_ok,
            worker.failed,
        ):
            try:
                signal.disconnect()
            except TypeError:
                pass

    def _stop_worker(self, agent_id: int) -> None:
        """워커 협력적 종료 / Cooperatively stop a chat worker."""
        worker = self._workers.pop(agent_id, None)
        cancel_event = self._cancel_events.pop(agent_id, None)
        if cancel_event:
            cancel_event.set()
        if worker is None:
            return
        worker.client.cancel_inflight()
        self._disconnect_worker(worker)
        if worker.isRunning():
            worker.wait(WORKER_CANCEL_WAIT_MS)
        # 실행 중이면 finished까지 참조 유지 / Retain until finished if still running
        if worker.isRunning():
            self._retained_workers.add(worker)
            return
        self._dispose_chat_worker(worker)

    def cancel_message(self, agent_id: int) -> None:
        """진행 중 응답 취소 / Cancel in-flight chat response."""
        agent = self.agents.get(agent_id)
        if not agent or not agent.is_streaming:
            return
        self._stop_worker(agent_id)
        agent = self.agents.get(agent_id)
        if not agent:
            return
        agent.is_streaming = False
        agent.error_message = None
        self._set_status(agent_id, AgentStatus.IDLE)
        self._flush_persist()

    def _on_chat_worker_thread_finished(self) -> None:
        """QThread 종료 후 워커 정리 / Dispose chat worker after native thread exits."""
        worker = self.sender()
        if not isinstance(worker, _ChatWorker):
            return
        self._dispose_chat_worker(worker)

    def _is_stale_worker(self, agent_id: int, generation: int) -> bool:
        """이전 워커 콜백 무시 / Ignore callbacks from superseded workers."""
        return self._worker_generation.get(agent_id) != generation
