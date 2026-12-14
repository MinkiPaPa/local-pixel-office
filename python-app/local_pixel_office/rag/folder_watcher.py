"""RAG 폴더 감시 / Watch a folder and keep the RAG index in sync."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal

from local_pixel_office.agent_manager import AgentManager
from local_pixel_office.config import AppConfig
from local_pixel_office.constants import RAG_WATCH_DEBOUNCE_MS
from local_pixel_office.rag.ingest import IngestResult
from local_pixel_office.rag.service import rag_service
from local_pixel_office.rag.watch_sync import (
    collect_watch_directories,
    list_skipped_watch_files,
    normalize_watch_folder,
    watch_folder_sync_plan,
)

logger = logging.getLogger(__name__)


class _WatchIngestWorker(QThread):
    """감시 폴더 백그라운드 인덱싱 / Background ingest for watch-folder sync."""

    finished_result = pyqtSignal(object)
    failed = pyqtSignal(str)
    progress = pyqtSignal(str)
    flushed = pyqtSignal()

    def __init__(
        self,
        paths: list[Path],
        config: AppConfig,
        agent_manager: AgentManager,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("WatchIngestWorker")
        self.paths = paths
        self.config = config
        self.agent_manager = agent_manager
        # 채팅/probe와 HTTP cancel 슬롯 분리 / Dedicated client avoids shared inflight cancel
        self._client = agent_manager.make_ollama_client()
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        """인덱싱 취소 / Request cooperative cancel."""
        self._cancel_event.set()
        self._client.cancel_inflight()

    def run(self) -> None:
        """인덱싱 실행 / Run ingestion for watched files."""
        try:
            if not self._client.is_available():
                self.failed.emit("ollama_unavailable")
                return
            result = rag_service.ingest(
                self._client,
                self.paths,
                self.config,
                on_progress=lambda cur, total, path: self.progress.emit(
                    f"RAG watch: file {cur}/{total} — {Path(path).name}"
                ),
                on_chunk_progress=lambda cur, total, name: self.progress.emit(
                    f"RAG watch: {name} chunk {cur}/{total}"
                ),
                on_flush=lambda: self.flushed.emit(),
                should_cancel=self._cancel_event.is_set,
            )
            self.finished_result.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class RagFolderWatcher(QObject):
    """감시 폴더 → RAG 인덱스 동기화 / Sync RAG index from a watched folder."""

    status_changed = pyqtSignal(str)
    index_changed = pyqtSignal()
    # 신규 파일(전 확장자) 인덱싱 완료 경로 / Newly indexed watch-folder files
    watch_files_indexed = pyqtSignal(list)

    def __init__(
        self,
        config: AppConfig,
        agent_manager: AgentManager,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.agent_manager = agent_manager
        self._root: Path | None = None
        self._worker: _WatchIngestWorker | None = None
        self._retained_worker: _WatchIngestWorker | None = None
        self._pending_rescan = False
        self._pending_new_files: list[Path] = []
        self._ollama_retry = QTimer(self)
        self._ollama_retry.setInterval(15_000)
        self._ollama_retry.timeout.connect(self._retry_if_deferred)

        from PyQt6.QtCore import QFileSystemWatcher

        self._fs_watcher = QFileSystemWatcher(self)
        self._fs_watcher.directoryChanged.connect(self._on_fs_event)
        self._fs_watcher.fileChanged.connect(self._on_fs_event)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(RAG_WATCH_DEBOUNCE_MS)
        self._debounce.timeout.connect(self._run_sync)

    def set_config(self, config: AppConfig) -> None:
        """설정 참조 갱신 / Refresh config reference."""
        self.config = config

    def apply_from_config(self) -> None:
        """config 기준으로 watcher 재설정 / Reconfigure watcher from AppConfig."""
        self.set_watch_folder(self.config.rag_watch_folder)

    def is_indexing(self) -> bool:
        """인덱싱 진행 여부 / Whether watch ingest is running."""
        return bool(self._worker and self._worker.isRunning())

    def set_watch_folder(self, folder: str | Path | None) -> None:
        """감시 폴더 설정 / Start or stop watching a folder."""
        root = normalize_watch_folder(folder)
        self._clear_watched_paths()
        self._root = root
        self._ollama_retry.stop()
        if root is None:
            self.status_changed.emit("RAG watch folder disabled.")
            return
        dirs = collect_watch_directories(root)
        if dirs:
            self._fs_watcher.addPaths(dirs)
        self.status_changed.emit(f"RAG watching: {root}")
        self.schedule_sync()

    def _clear_watched_paths(self) -> None:
        """감시 경로 해제 / Remove all watched paths."""
        existing = self._fs_watcher.directories() + self._fs_watcher.files()
        if existing:
            self._fs_watcher.removePaths(existing)

    def _on_fs_event(self, _path: str) -> None:
        """파일시스템 이벤트 / Debounce filesystem change events."""
        self.schedule_sync()

    def schedule_sync(self) -> None:
        """동기화 예약 / Schedule a debounced folder sync."""
        if self._root is None:
            return
        self._debounce.start()

    def _retry_if_deferred(self) -> None:
        """Ollama 대기 후 재시도 / Retry sync after Ollama was previously unavailable."""
        if self._root is None or self.is_indexing():
            return
        self.schedule_sync()

    def _run_sync(self) -> None:
        """추가·삭제 동기화 / Apply add/remove plan for the watch folder."""
        if self._root is None:
            return
        if self._worker and self._worker.isRunning():
            self._pending_rescan = True
            return

        # 하위 디렉터리 추가 반영 / Refresh watched directories for new subfolders
        dirs = collect_watch_directories(self._root)
        current = set(self._fs_watcher.directories())
        missing = [path for path in dirs if path not in current]
        if missing:
            self._fs_watcher.addPaths(missing)

        to_ingest, to_remove, newly_added = watch_folder_sync_plan(
            rag_service.store, self._root
        )
        for source in to_remove:
            rag_service.remove_source(source)
        if to_remove:
            self.index_changed.emit()
            if not to_ingest:
                self.status_changed.emit(
                    f"RAG watch: removed {len(to_remove)} source(s) from index."
                )
        if not to_ingest:
            self._pending_new_files = []
            skipped = list_skipped_watch_files(self._root)
            if skipped and not to_remove:
                path, reason = skipped[0]
                more = f" (+{len(skipped) - 1} more)" if len(skipped) > 1 else ""
                self.status_changed.emit(
                    f"RAG watch skipped: {path.name} — {reason}{more}"
                )
            elif not to_remove:
                indexed_now = {
                    source
                    for source, _ in rag_service.list_sources()
                    if source.startswith(str(self._root))
                }
                if not indexed_now:
                    self.status_changed.emit(
                        "RAG watch: no supported documents found in folder "
                        "(txt/md/code/pdf/office/log, max 30MB)."
                    )
            return
        self._ollama_retry.stop()
        # 브랜드-뉴 파일만 알림·분석 대상 / Queue brand-new paths for agent handoff
        self._pending_new_files = list(newly_added)
        self.status_changed.emit(
            f"RAG watch: indexing {len(to_ingest)} file(s)..."
        )
        self._worker = _WatchIngestWorker(
            to_ingest,
            self.config,
            self.agent_manager,
            parent=self,
        )
        self._worker.finished_result.connect(self._on_ingest_finished)
        self._worker.failed.connect(self._on_ingest_failed)
        self._worker.progress.connect(self.status_changed.emit)
        self._worker.flushed.connect(self.index_changed.emit)
        self._worker.finished.connect(self._on_ingest_thread_finished)
        self._worker.start()

    def _on_ingest_thread_finished(self) -> None:
        """인덱싱 스레드 종료 후 정리 / Dispose ingest worker after QThread stops."""
        worker = self.sender()
        if not isinstance(worker, _WatchIngestWorker):
            return
        if self._worker is worker:
            self._worker = None
        worker.deleteLater()
        if self._pending_rescan:
            self._pending_rescan = False
            self.schedule_sync()

    def _on_ingest_finished(self, result: object) -> None:
        """인덱싱 완료 / Handle watch ingest completion."""
        ingest = result if isinstance(result, IngestResult) else IngestResult()
        if ingest.cancelled:
            self.status_changed.emit("RAG watch: indexing cancelled.")
        else:
            message = (
                f"RAG watch: indexed {ingest.files_ok} file(s), "
                f"{ingest.chunks_added} chunk(s)."
            )
            if ingest.failures:
                message += f" Failures: {ingest.failures[0]}"
            self.status_changed.emit(message)
            if ingest.files_ok or ingest.chunks_added or ingest.failures:
                self.index_changed.emit()
            ok_sources = {str(Path(source).resolve()) for source in ingest.sources_ok}
            notified = [
                str(path.resolve())
                for path in self._pending_new_files
                if str(path.resolve()) in ok_sources
            ]
            if notified:
                self.watch_files_indexed.emit(notified)
        self._pending_new_files = []

    def _on_ingest_failed(self, error: str) -> None:
        """인덱싱 실패 / Handle watch ingest failure."""
        if error == "ollama_unavailable":
            self.status_changed.emit(
                "RAG watch: Ollama unavailable; will retry when connected."
            )
            self._ollama_retry.start()
            return
        self.status_changed.emit(f"RAG watch indexing failed: {error}")
        self._pending_new_files = []

    def shutdown(self) -> None:
        """종료 시 정리 / Stop timers and cancel background work."""
        self._debounce.stop()
        self._ollama_retry.stop()
        worker = self._worker
        self._worker = None
        if worker is not None:
            if worker.isRunning():
                worker.request_cancel()
                worker.wait(5_000)
            if worker.isRunning():
                logger.warning("RAG watch ingest still running at shutdown; retaining QThread")
                self._retained_worker = worker
                worker.setParent(None)
            else:
                worker.deleteLater()
        self._clear_watched_paths()
