"""스케줄 QTimer 와처 / Interval scheduler for agent automations."""

from __future__ import annotations

import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from local_pixel_office.config import AppConfig, clamp_schedule_interval_sec
from local_pixel_office.constants import DEFAULT_SCHEDULE_INTERVAL_SEC
from local_pixel_office.schedule.state import get_last_run, mark_job_run
from local_pixel_office.schedule.templates import SCHEDULE_JOB_IDS


class ScheduleWatcher(QObject):
    """
    설정에 켜진 작업을 interval마다 점검해 due 시그널 발행.
    Emit job_due when an enabled schedule job's interval has elapsed.
    """

    job_due = pyqtSignal(str)  # job_id
    status_changed = pyqtSignal(str)

    def __init__(self, config: AppConfig, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._timer = QTimer(self)
        self._timer.setSingleShot(False)
        self._timer.timeout.connect(self._on_tick)
        self._tick_busy = False

    def set_config(self, config: AppConfig) -> None:
        """설정 참조 갱신 / Update config reference."""
        self._config = config

    def apply_from_config(self) -> None:
        """설정에 따라 타이머 시작/중지 / Start or stop timer from config."""
        enabled = bool(getattr(self._config, "schedule_enabled", False))
        interval = clamp_schedule_interval_sec(
            getattr(self._config, "schedule_interval_sec", DEFAULT_SCHEDULE_INTERVAL_SEC)
        )
        if not enabled:
            self._timer.stop()
            self.status_changed.emit("스케줄 자동화: 꺼짐")
            return
        # UI 반응성: 최소 30초 틱으로 due 판정 / Tick often; due uses per-job last-run
        tick_ms = max(30_000, min(interval, 300) * 1000)
        self._timer.start(tick_ms)
        jobs = self._enabled_jobs()
        label = ", ".join(jobs) if jobs else "(작업 없음)"
        self.status_changed.emit(f"스케줄 자동화: {interval}s · {label}")

    def shutdown(self) -> None:
        """타이머 정지 / Stop the schedule timer."""
        self._timer.stop()

    def _enabled_jobs(self) -> list[str]:
        """활성화된 작업 ID 목록 / Enabled job ids from config."""
        raw = getattr(self._config, "schedule_jobs", None)
        if not isinstance(raw, list):
            return []
        allowed = set(SCHEDULE_JOB_IDS)
        return [str(item).strip() for item in raw if str(item).strip() in allowed]

    def _on_tick(self) -> None:
        """주기 점검 / Periodic due check."""
        if self._tick_busy:
            return
        if not bool(getattr(self._config, "schedule_enabled", False)):
            return
        self._tick_busy = True
        try:
            interval = clamp_schedule_interval_sec(
                getattr(
                    self._config,
                    "schedule_interval_sec",
                    DEFAULT_SCHEDULE_INTERVAL_SEC,
                )
            )
            now = time.time()
            for job_id in self._enabled_jobs():
                last = get_last_run(job_id)
                if last > 0 and (now - last) < interval:
                    continue
                mark_job_run(job_id, when=now)
                self.job_due.emit(job_id)
        finally:
            self._tick_busy = False
