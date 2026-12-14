"""메일 수신함 자동 감시 / Poll inbox for new mail like the RAG folder watcher."""

from __future__ import annotations

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal

from local_pixel_office.config import AppConfig, clamp_mail_watch_interval_sec
from local_pixel_office.constants import (
    DEFAULT_MAIL_WATCH_INTERVAL_SEC,
    MAIL_WATCH_FETCH_TOP,
    MAIL_WATCH_INTERVAL_MAX_SEC,
)
from local_pixel_office.mail.inbox import (
    InboxMessage,
    fetch_latest_inbox_message,
    fetch_recent_inbox_messages,
)

# evaluate_new_mails는 MailWatchPollWorker.run에서 호출 / Called inside worker.run

MAIL_WATCH_ENRICH_MAX_WORKERS = 3


def _enrich_inbox_messages(messages: list[InboxMessage]) -> list[InboxMessage]:
    """신규 메일 body 보강 (병렬 상한) / Enrich new messages with bounded parallelism."""
    if not messages:
        return []
    from concurrent.futures import ThreadPoolExecutor

    from local_pixel_office.mail.inbox import enrich_inbox_message_body

    workers = min(MAIL_WATCH_ENRICH_MAX_WORKERS, len(messages))
    if workers <= 1:
        return [enrich_inbox_message_body(message) for message in messages]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(enrich_inbox_message_body, messages))


class MailPollWorker(QThread):
    """수신함 폴링 워커 / Background inbox fetch worker (manual + watch)."""

    finished_ok = pyqtSignal(object, object)  # InboxMessage | None, error | None
    failed = pyqtSignal(str)

    def __init__(self, client: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MailPollWorker")
        self.client = client

    def run(self) -> None:
        """최신 메일 조회 / Fetch newest inbox message."""
        try:
            message, error = fetch_latest_inbox_message(self.client)
            self.finished_ok.emit(message, error)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class MailWatchPollWorker(QThread):
    """감시용 최근 N통 조회 + 신규 full body 보강 / Watch poll with body enrich."""

    # notify_list, status, error
    finished_ok = pyqtSignal(object, str, object)
    failed = pyqtSignal(str)

    def __init__(
        self,
        client: str,
        *,
        top: int = MAIL_WATCH_FETCH_TOP,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MailWatchPollWorker")
        self.client = client
        self.top = top

    def run(self) -> None:
        """최근 메일 → 신규 판정 → full body 보강 / Fetch, evaluate, enrich."""
        try:
            from local_pixel_office.mail.watch_state import evaluate_new_mails

            messages, error = fetch_recent_inbox_messages(self.client, top=self.top)
            if error and not messages:
                self.finished_ok.emit([], "", error)
                return
            typed = [m for m in (messages or []) if isinstance(m, InboxMessage)]
            notify_list, status = evaluate_new_mails(self.client, typed)
            # 신규만 Graph full body 보강 (preview 폴링 유지) / Enrich only new mails
            enriched = _enrich_inbox_messages(notify_list)
            self.finished_ok.emit(enriched, status, None)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class MailInboxWatcher(QObject):
    """
    주기적으로 수신함을 폴링해 새 메일을 알림.
    Poll the configured inbox and emit new-mail signals.
    """

    status_changed = pyqtSignal(str)
    new_mail = pyqtSignal(object)  # InboxMessage

    def __init__(
        self,
        config: AppConfig,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self._worker: MailWatchPollWorker | None = None
        self._retained_worker: MailWatchPollWorker | None = None
        self._pending_poll = False
        self._shutting_down = False
        self._poll_failures = 0
        self._base_interval_sec = DEFAULT_MAIL_WATCH_INTERVAL_SEC
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_timer)

    def set_config(self, config: AppConfig) -> None:
        """설정 참조 갱신 / Refresh config reference."""
        self.config = config

    def _base_poll_interval_sec(self) -> int:
        """설정 기준 폴링 주기(초) / Base poll interval from config."""
        return clamp_mail_watch_interval_sec(
            getattr(self.config, "mail_watch_interval_sec", DEFAULT_MAIL_WATCH_INTERVAL_SEC)
        )

    def _apply_poll_timer_interval(self, *, failed: bool) -> None:
        """
        실패 시 exponential backoff, 성공 시 base 복원.
        Exponential backoff on failures; restore base interval on success.
        """
        base_sec = self._base_poll_interval_sec()
        self._base_interval_sec = base_sec
        if failed:
            self._poll_failures = min(self._poll_failures + 1, 6)
            backoff_sec = min(
                base_sec * (2**self._poll_failures),
                MAIL_WATCH_INTERVAL_MAX_SEC,
            )
            self._timer.setInterval(backoff_sec * 1000)
            return
        self._poll_failures = 0
        self._timer.setInterval(base_sec * 1000)

    def is_busy(self) -> bool:
        """폴링 진행 여부 / Whether a poll worker is running."""
        return bool(self._worker is not None and self._worker.isRunning())

    def apply_from_config(self) -> None:
        """config 기준으로 감시 시작/중지 / Start or stop polling from AppConfig."""
        enabled = bool(self.config.mail_watch_enabled)
        interval = self._base_poll_interval_sec()
        self._poll_failures = 0
        self._timer.setInterval(interval * 1000)
        if enabled:
            if not self._timer.isActive():
                self._timer.start()
                self.status_changed.emit(
                    f"메일 수신함 감시 시작 ({interval}초 주기)"
                )
            else:
                self._timer.setInterval(interval * 1000)
            # 켜자마자 한 번 폴링( seed 또는 신규 확인 ) / Immediate poll on enable
            self.schedule_poll()
        else:
            self._timer.stop()
            self.status_changed.emit("메일 수신함 감시 중지")

    def schedule_poll(self) -> None:
        """즉시 폴링 요청 / Request an inbox poll soon."""
        if self._shutting_down:
            return
        if self._worker is not None and self._worker.isRunning():
            self._pending_poll = True
            return
        self._start_poll()

    def shutdown(self) -> None:
        """종료 시 정리 / Stop timer and wait for in-flight worker."""
        self._shutting_down = True
        self._timer.stop()
        self._pending_poll = False
        worker = self._worker
        self._worker = None
        if worker is None:
            return
        # 스레드가 끝날 때까지 대기 / Wait for native thread exit
        if worker.isRunning():
            worker.wait(5_000)
        # 아직 실행 중이면 destroy 금지 (부모에서 분리만) / Never destroy a live QThread
        if worker.isRunning():
            self._retained_worker = worker
            worker.setParent(None)
            return
        worker.deleteLater()

    def _on_timer(self) -> None:
        """주기 타이머 / Periodic poll tick."""
        if self._shutting_down or not self.config.mail_watch_enabled:
            self._timer.stop()
            return
        self.schedule_poll()

    def _start_poll(self) -> None:
        """백그라운드 조회 시작 / Start background recent-inbox fetch."""
        if self._shutting_down:
            return
        # 이전 워커가 아직 GC 전이면 대기 / Avoid overlapping workers
        if self._worker is not None:
            if self._worker.isRunning():
                self._pending_poll = True
                return
            self._worker.deleteLater()
            self._worker = None

        client = str(self.config.mail_client or "")
        worker = MailWatchPollWorker(client, top=MAIL_WATCH_FETCH_TOP, parent=self)
        self._worker = worker
        worker.finished_ok.connect(self._on_poll_finished)
        worker.failed.connect(self._on_poll_failed)
        # QThread.finished 이후에만 참조 해제 / Clear only after native thread exits
        worker.finished.connect(self._on_worker_thread_finished)
        worker.start()

    def _on_worker_thread_finished(self) -> None:
        """네이티브 스레드 종료 후 정리 / Dispose worker after QThread fully stops."""
        worker = self.sender()
        if not isinstance(worker, MailWatchPollWorker):
            return
        if self._worker is worker:
            self._worker = None
        worker.deleteLater()
        if self._shutting_down:
            return
        if self._pending_poll:
            self._pending_poll = False
            # finished 슬롯 안에서 바로 재시작하면 안전 / Restart after cleanup
            QTimer.singleShot(0, self.schedule_poll)

    def _on_poll_finished(
        self,
        notify_list: object,
        status: str,
        error: object,
    ) -> None:
        """폴링 성공 처리 / Handle successful poll result (do not destroy worker here)."""
        if self._shutting_down:
            return
        if error:
            text = str(error).strip()
            # 빈 편지함은 성공으로 간주하고 backoff 복구 / Empty inbox is success; restore poll interval
            is_empty = (not text) or ("비어" in text) or text == "EMPTY"
            if is_empty:
                self._apply_poll_timer_interval(failed=False)
                return
            self._apply_poll_timer_interval(failed=True)
            self.status_changed.emit(f"메일 감시: {text}")
            return
        self._apply_poll_timer_interval(failed=False)
        if status:
            self.status_changed.emit(status)
        if not isinstance(notify_list, list):
            return
        for notify in notify_list:
            if isinstance(notify, InboxMessage):
                self.new_mail.emit(notify)

    def _on_poll_failed(self, error: str) -> None:
        """폴링 예외 / Handle poll worker exception (do not destroy worker here)."""
        if self._shutting_down:
            return
        if error.strip():
            self._apply_poll_timer_interval(failed=True)
            self.status_changed.emit(f"메일 감시 오류: {error}")
