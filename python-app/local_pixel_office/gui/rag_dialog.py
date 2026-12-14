"""로컬 RAG 지식 베이스 관리 / Local RAG knowledge base dialog."""

from __future__ import annotations

import threading
from dataclasses import replace
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from local_pixel_office.agent_manager import AgentManager
from local_pixel_office.config import AppConfig
from local_pixel_office.constants import (
    DEFAULT_RAG_EMBED_MODEL,
    RAG_DIALOG_MIN_WIDTH,
    RAG_FILE_DIALOG_FILTER,
    WEB_SEARCH_MODE_ALWAYS,
    WEB_SEARCH_MODE_AUTO,
    WEB_SEARCH_MODE_MCP_ONLY,
    WORKER_CANCEL_WAIT_MS,
)
from local_pixel_office.gui.dialog_utils import (
    apply_dialog_layout_margins,
    configure_form_layout,
    configure_settings_dialog,
    fit_settings_dialog_to_contents,
    localize_dialog_buttons,
    make_form_label,
    make_hint_label,
    make_settings_card,
    make_stats_label,
    make_status_label,
    make_two_column_body,
)
from local_pixel_office.gui.ollama_probe import (
    OllamaProbeWorker,
    finish_probe_worker,
    stop_probe_worker,
)
from local_pixel_office.gui.stepper_spin_box import StepperSpinBox
from local_pixel_office.rag.ingest import IngestResult
from local_pixel_office.rag.service import rag_service
from local_pixel_office.rag.watch_sync import normalize_watch_folder


class _IngestWorker(QThread):
    """백그라운드 문서 인덱싱 / Background document ingestion."""

    progress = pyqtSignal(int, int, str)
    finished_result = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(
        self,
        paths: list[Path],
        config: AppConfig,
        agent_manager: AgentManager,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("IngestWorker")
        self.paths = paths
        self.config = config
        self.agent_manager = agent_manager
        # 공유 client 대신 전용 인스턴스 / Dedicated client for ingest cancel isolation
        self._client = agent_manager.make_ollama_client()
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        """인덱싱 취소 요청 / Request cooperative ingest cancellation."""
        self._cancel_event.set()
        self._client.cancel_inflight()

    def run(self) -> None:
        """인덱싱 실행 / Run ingestion."""
        try:
            result = rag_service.ingest(
                self._client,
                self.paths,
                self.config,
                on_progress=lambda cur, total, path: self.progress.emit(cur, total, path),
                should_cancel=self._cancel_event.is_set,
            )
            self.finished_result.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class RagDialog(QDialog):
    """RAG 설정 및 문서 관리 / RAG settings and document management."""

    watch_folder_changed = pyqtSignal(str)

    def __init__(
        self,
        config: AppConfig,
        agent_manager: AgentManager,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.agent_manager = agent_manager
        self._worker: _IngestWorker | None = None
        self._embed_probe_worker: OllamaProbeWorker | None = None
        self._ollama_available: bool | None = None
        self._session_index_snapshot = rag_service.export_index_snapshot()
        self._batch_index_snapshot: dict[str, object] | None = None
        self._index_modified_in_session = False
        self._initial_rag_enabled = config.rag_enabled
        self._initial_embed_model = config.rag_embed_model
        self._initial_top_k = int(config.rag_top_k)
        self._initial_watch_folder = config.rag_watch_folder
        self._initial_auto_analyze = bool(config.rag_watch_auto_analyze)
        self._initial_auto_analyze_cooldown = int(
            config.rag_watch_auto_analyze_cooldown_sec
        )
        self._initial_web_search_enabled = config.web_search_enabled
        self._initial_web_search_max_results = int(config.web_search_max_results)
        self._initial_web_search_mode = config.web_search_mode
        configure_settings_dialog(
            self,
            object_name="ragDialog",
            min_width=RAG_DIALOG_MIN_WIDTH,
        )
        self.setWindowTitle("로컬 지식 베이스 (RAG)")

        root = QVBoxLayout(self)
        apply_dialog_layout_margins(root)
        body, left, right = make_two_column_body()

        options_card, options = make_settings_card("검색 옵션")
        form = QFormLayout()
        configure_form_layout(form)

        self.enabled_check = QCheckBox("채팅 시 로컬 문서 검색 사용")
        self.enabled_check.setChecked(config.rag_enabled)
        form.addRow("", self.enabled_check)

        self.embed_combo = QComboBox()
        fallback = config.rag_embed_model or DEFAULT_RAG_EMBED_MODEL
        self.embed_combo.addItem(fallback)
        self._start_embed_probe()
        idx = self.embed_combo.findText(config.rag_embed_model)
        if idx >= 0:
            self.embed_combo.setCurrentIndex(idx)
        form.addRow(make_form_label("임베딩 모델:"), self.embed_combo)

        self.top_k_spin = StepperSpinBox()
        self.top_k_spin.setRange(1, 12)
        self.top_k_spin.setValue(int(config.rag_top_k))
        form.addRow(make_form_label("검색 청크 수 (Top-K):"), self.top_k_spin)

        watch_row = QHBoxLayout()
        self.watch_folder_edit = QLineEdit(config.rag_watch_folder)
        self.watch_folder_edit.setPlaceholderText("자동 인덱싱할 폴더 경로 (비우면 감시 중지)")
        self.watch_folder_edit.setClearButtonEnabled(True)
        watch_row.addWidget(self.watch_folder_edit, stretch=1)
        self.watch_browse_btn = QPushButton("선택")
        self.watch_browse_btn.clicked.connect(self._browse_watch_folder)
        watch_row.addWidget(self.watch_browse_btn)
        self.watch_clear_btn = QPushButton("해제")
        self.watch_clear_btn.clicked.connect(self._clear_watch_folder)
        watch_row.addWidget(self.watch_clear_btn)
        form.addRow(make_form_label("감시 폴더:"), watch_row)
        form.addRow(
            "",
            make_hint_label(
                "지정한 폴더에 파일이 추가되면 자동 인덱싱하고, "
                "삭제되면 RAG 인덱스에서도 제거합니다. "
                "하위 폴더까지 재귀적으로 감시합니다. "
                "지원 형식: txt/md/코드/pdf/office/log 등 · 파일당 최대 30MB. "
                "경로 저장 후 [확인]을 눌러야 감시가 시작됩니다."
            ),
        )

        self.auto_analyze_check = QCheckBox(
            "신규 인덱싱 후 최하위 직급 에이전트에게 자동 분석 요청"
        )
        self.auto_analyze_check.setChecked(bool(config.rag_watch_auto_analyze))
        form.addRow("", self.auto_analyze_check)
        self.auto_analyze_cooldown_spin = StepperSpinBox()
        self.auto_analyze_cooldown_spin.setRange(0, 600)
        self.auto_analyze_cooldown_spin.setValue(
            int(config.rag_watch_auto_analyze_cooldown_sec)
        )
        form.addRow(
            make_form_label("자동 분석 쿨다운(초):"),
            self.auto_analyze_cooldown_spin,
        )
        form.addRow(
            "",
            make_hint_label(
                "0이면 쿨다운 없음. 파일 폭주 시 LLM 호출을 줄이려면 30~120초를 권장합니다."
            ),
        )

        self.web_search_check = QCheckBox("채팅 시 무료 웹 검색 사용 (DuckDuckGo)")
        self.web_search_check.setChecked(config.web_search_enabled)
        form.addRow("", self.web_search_check)

        self.web_search_mode_combo = QComboBox()
        self.web_search_mode_combo.addItem(
            "자동 (최신 정보·뉴스 질문만)",
            WEB_SEARCH_MODE_AUTO,
        )
        self.web_search_mode_combo.addItem("항상 (모든 메시지)", WEB_SEARCH_MODE_ALWAYS)
        self.web_search_mode_combo.addItem("MCP 도구만", WEB_SEARCH_MODE_MCP_ONLY)
        mode_index = self.web_search_mode_combo.findData(config.web_search_mode)
        if mode_index >= 0:
            self.web_search_mode_combo.setCurrentIndex(mode_index)
        form.addRow(make_form_label("웹 검색 방식:"), self.web_search_mode_combo)

        privacy_label = make_hint_label(
            "자동 모드에서는 인사·코드 리뷰 등에는 웹 검색을 건너뜁니다. "
            "질문은 DuckDuckGo로 전송될 수 있습니다."
        )
        form.addRow("", privacy_label)

        self.web_results_spin = StepperSpinBox()
        self.web_results_spin.setRange(1, 10)
        self.web_results_spin.setValue(int(config.web_search_max_results))
        form.addRow(make_form_label("웹 검색 결과 수:"), self.web_results_spin)
        options.addLayout(form)
        left.addWidget(options_card)
        left.addStretch(1)

        sources_card, sources = make_settings_card("인덱스 문서", expanding=True)
        self.stats_label = make_stats_label("")
        sources.addWidget(self.stats_label)
        self.source_list = QListWidget()
        self.source_list.setMinimumHeight(160)
        self.source_list.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        sources.addWidget(self.source_list, stretch=1)

        btn_row = QHBoxLayout()
        self.add_files_btn = QPushButton("파일 추가")
        self.add_files_btn.clicked.connect(self._add_files)
        btn_row.addWidget(self.add_files_btn)

        self.add_folder_btn = QPushButton("폴더 추가")
        self.add_folder_btn.clicked.connect(self._add_folder)
        btn_row.addWidget(self.add_folder_btn)

        self.remove_btn = QPushButton("선택 제거")
        self.remove_btn.clicked.connect(self._remove_selected)
        btn_row.addWidget(self.remove_btn)

        self.clear_btn = QPushButton("전체 삭제")
        self.clear_btn.clicked.connect(self._clear_index)
        btn_row.addWidget(self.clear_btn)

        self.cancel_ingest_btn = QPushButton("인덱싱 취소")
        self.cancel_ingest_btn.setEnabled(False)
        self.cancel_ingest_btn.clicked.connect(self._cancel_ingest)
        btn_row.addWidget(self.cancel_ingest_btn)
        sources.addLayout(btn_row)

        self.progress_label = make_status_label("")
        sources.addWidget(self.progress_label)
        right.addWidget(sources_card, stretch=1)

        root.addWidget(body, stretch=1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        localize_dialog_buttons(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._refresh_sources()
        fit_settings_dialog_to_contents(self)

    def _start_embed_probe(self) -> None:
        """임베딩 모델 목록 백그라운드 조회 / Load embedding models on a worker thread."""
        if self._embed_probe_worker is not None and self._embed_probe_worker.isRunning():
            return
        config = self.agent_manager.config
        worker = OllamaProbeWorker(
            config.ollama_host,
            allow_remote=config.ollama_allow_remote,
            list_embed=True,
            parent=None,
        )
        self._embed_probe_worker = worker
        worker.finished_ok.connect(self._on_embed_probe_ok)
        worker.failed.connect(self._on_embed_probe_failed)
        worker.finished.connect(self._on_embed_probe_finished)
        worker.start()

    def _on_embed_probe_ok(self, available: bool, models: object) -> None:
        """임베딩 모델 probe 결과 / Apply background embedding model list."""
        self._ollama_available = bool(available)
        fallback = self.config.rag_embed_model or DEFAULT_RAG_EMBED_MODEL
        current = self.embed_combo.currentText().strip() or fallback
        items = [str(item) for item in models] if available and isinstance(models, list) else []
        if fallback and fallback not in items:
            items = [fallback, *items]
        if not items:
            items = [fallback]
        self.embed_combo.blockSignals(True)
        self.embed_combo.clear()
        self.embed_combo.addItems(items)
        idx = self.embed_combo.findText(current)
        if idx >= 0:
            self.embed_combo.setCurrentIndex(idx)
        self.embed_combo.blockSignals(False)

    def _on_embed_probe_failed(self, _error: str) -> None:
        """임베딩 probe 실패 / Mark Ollama unavailable and keep the current model."""
        self._ollama_available = False

    def _on_embed_probe_finished(self) -> None:
        """임베딩 probe 스레드 정리 / Dispose embedding probe worker."""
        worker = self.sender()
        if isinstance(worker, OllamaProbeWorker):
            if self._embed_probe_worker is worker:
                self._embed_probe_worker = None
            finish_probe_worker(worker)

    def _stop_embed_probe(self) -> None:
        """대화상자 종료 시 embed probe 중단 / Cancel the embedding probe before destroy."""
        worker = self._embed_probe_worker
        self._embed_probe_worker = None
        if worker is None:
            return
        try:
            worker.finished_ok.disconnect(self._on_embed_probe_ok)
            worker.failed.disconnect(self._on_embed_probe_failed)
            worker.finished.disconnect(self._on_embed_probe_finished)
        except TypeError:
            pass
        stop_probe_worker(worker, wait_ms=3_000)

    def _refresh_sources(self) -> None:
        """소스 목록 갱신 / Refresh indexed source list."""
        rag_service.store.load()
        stats = rag_service.stats()
        self.stats_label.setText(
            f"문서 {stats['sources']}개 · 청크 {stats['chunks']}개 · "
            f"임베딩: {stats['embed_model'] or '(없음)'}"
        )
        self.source_list.clear()
        for source, count in rag_service.list_sources():
            self.source_list.addItem(f"{source}  ({count} chunks)")

    def _on_watch_status(self, message: str) -> None:
        """감시 인덱싱 상태 표시 / Show watch-folder ingest status in dialog."""
        if message.strip():
            self.progress_label.setText(message)

    def _set_busy(self, busy: bool) -> None:
        """인덱싱 중 UI 잠금 / Lock UI while ingesting."""
        self.add_files_btn.setEnabled(not busy)
        self.add_folder_btn.setEnabled(not busy)
        self.remove_btn.setEnabled(not busy)
        self.clear_btn.setEnabled(not busy)
        self.cancel_ingest_btn.setEnabled(busy)

    def _config_for_ingest(self) -> AppConfig:
        """인덱싱용 설정 스냅샷 / Snapshot config for ingestion without persisting."""
        return replace(
            self.config,
            rag_embed_model=self.embed_combo.currentText(),
            rag_top_k=int(self.top_k_spin.value()),
        )

    def _form_differs_from_saved(self) -> bool:
        """폼·저장 설정 불일치 여부 / Whether form values differ from saved config."""
        return (
            self.enabled_check.isChecked() != self.config.rag_enabled
            or self.embed_combo.currentText() != self.config.rag_embed_model
            or int(self.top_k_spin.value()) != int(self.config.rag_top_k)
            or self.watch_folder_edit.text().strip() != self.config.rag_watch_folder
            or self.auto_analyze_check.isChecked() != self.config.rag_watch_auto_analyze
            or int(self.auto_analyze_cooldown_spin.value())
            != int(self.config.rag_watch_auto_analyze_cooldown_sec)
            or self.web_search_check.isChecked() != self.config.web_search_enabled
            or int(self.web_results_spin.value()) != int(self.config.web_search_max_results)
            or str(self.web_search_mode_combo.currentData() or WEB_SEARCH_MODE_AUTO)
            != self.config.web_search_mode
        )

    def _start_ingest(self, paths: list[Path]) -> None:
        """인덱싱 시작 / Start background ingestion."""
        if self._worker and self._worker.isRunning():
            return
        if self._ollama_available is False:
            QMessageBox.warning(self, "Ollama", "Ollama 서버에 연결할 수 없습니다.")
            return
        if self._ollama_available is None:
            QMessageBox.information(
                self,
                "Ollama",
                "Ollama 연결을 확인하는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            return
        if self._form_differs_from_saved():
            reply = QMessageBox.question(
                self,
                "인덱싱 설정",
                "폼의 임베딩 모델·Top-K로 인덱싱합니다.\n"
                "설정을 디스크에 반영하려면 완료 후 [확인]을 누르세요.\n\n"
                "계속할까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        ingest_config = self._config_for_ingest()
        stats = rag_service.stats()
        index_model = str(stats.get("embed_model") or "")
        if stats.get("chunks") and index_model and ingest_config.rag_embed_model != index_model:
            reply = QMessageBox.question(
                self,
                "임베딩 모델 변경",
                f"현재 인덱스: `{index_model}`\n"
                f"선택한 모델: `{ingest_config.rag_embed_model}`\n\n"
                "다른 임베딩 모델과 혼합하면 검색이 실패합니다.\n"
                "기존 인덱스를 삭제하고 계속할까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
            rag_service.clear_index()
            self._index_modified_in_session = True
        self._batch_index_snapshot = rag_service.export_index_snapshot()
        self._set_busy(True)
        self.progress_label.setText("인덱싱 준비 중...")
        # parent=None: 다이얼로그 destroy와 스레드 수명 분리 / Detach from dialog lifetime
        worker = _IngestWorker(paths, ingest_config, self.agent_manager, parent=None)
        self._worker = worker
        worker.progress.connect(self._on_progress)
        worker.finished_result.connect(self._on_ingest_result)
        worker.failed.connect(self._on_ingest_failed)
        worker.finished.connect(self._on_ingest_worker_finished)
        worker.start()

    def _stop_ingest_worker(self, *, wait_ms: int = WORKER_CANCEL_WAIT_MS) -> bool:
        """
        인덱싱 워커 취소·대기. 종료 가능하면 True.
        Cancel and wait for ingest worker; True if safe to close.
        """
        worker = self._worker
        if worker is None:
            return True
        if not worker.isRunning():
            self._worker = None
            worker.deleteLater()
            return True
        worker.request_cancel()
        if worker.wait(wait_ms):
            self._worker = None
            worker.deleteLater()
            return True
        return False

    def _on_ingest_worker_finished(self) -> None:
        """인덱싱 워커 스레드 종료 후 정리 / Dispose ingest worker safely."""
        worker = self.sender()
        if isinstance(worker, _IngestWorker):
            if self._worker is worker:
                self._worker = None
            if not worker.isRunning():
                worker.deleteLater()

    def _cancel_ingest(self) -> None:
        """진행 중 인덱싱 취소 / Cancel in-flight ingestion."""
        if self._worker and self._worker.isRunning():
            self._worker.request_cancel()

    def _restore_batch_snapshot(self) -> None:
        """배치 시작 시점 인덱스 복원 / Restore index snapshot from batch start."""
        if self._batch_index_snapshot is not None:
            rag_service.restore_index_snapshot(self._batch_index_snapshot)
        self._batch_index_snapshot = None

    def _on_progress(self, current: int, total: int, path: str) -> None:
        """진행률 표시 / Show ingestion progress."""
        name = Path(path).name
        self.progress_label.setText(f"인덱싱 중 ({current}/{total}): {name}")

    def _on_ingest_result(self, result: object) -> None:
        """인덱싱 완료/취소 / Handle ingestion completion or cancellation."""
        ingest_result = result if isinstance(result, IngestResult) else IngestResult()
        self._set_busy(False)
        if ingest_result.cancelled:
            self._restore_batch_snapshot()
            self.progress_label.setText("인덱싱이 취소되어 이전 상태로 되돌렸습니다.")
            self._refresh_sources()
            return
        self._batch_index_snapshot = None
        self._index_modified_in_session = True
        summary = f"완료: {ingest_result.files_ok}개 파일, {ingest_result.chunks_added}개 청크 추가됨"
        if ingest_result.failures:
            preview = "\n".join(ingest_result.failures[:5])
            if len(ingest_result.failures) > 5:
                preview += f"\n... 외 {len(ingest_result.failures) - 5}건"
            summary += f"\n실패 {len(ingest_result.failures)}건:\n{preview}"
        self.progress_label.setText(summary)
        self._read_form_into_config()
        self.progress_label.setText(f"{summary}\n설정을 저장하려면 [확인]을 누르세요.")
        self._refresh_sources()

    def _on_ingest_failed(self, error: str) -> None:
        """인덱싱 실패 / Handle ingestion failure."""
        self._set_busy(False)
        self._restore_batch_snapshot()
        self.progress_label.setText("인덱싱 실패")
        QMessageBox.critical(
            self,
            "RAG 인덱싱 오류",
            f"{error}\n\n임베딩 모델이 설치되어 있는지 확인하세요:\n"
            f"  ollama pull {self.config.rag_embed_model}",
        )

    def _browse_watch_folder(self) -> None:
        """감시 폴더 선택 / Choose watch folder path."""
        folder = QFileDialog.getExistingDirectory(
            self,
            "RAG 감시 폴더 선택",
            self.watch_folder_edit.text().strip() or str(Path.home()),
        )
        if folder:
            self.watch_folder_edit.setText(folder)

    def _clear_watch_folder(self) -> None:
        """감시 폴더 해제 / Clear watch folder field."""
        self.watch_folder_edit.clear()

    def _resolved_watch_folder_text(self) -> str:
        """감시 폴더 문자열 정규화 / Normalize watch folder path for config."""
        raw = self.watch_folder_edit.text().strip()
        if not raw:
            return ""
        resolved = normalize_watch_folder(raw)
        if resolved is None:
            raise ValueError(
                "감시 폴더 경로가 유효한 디렉터리가 아닙니다.\n"
                "존재하는 폴더를 선택하거나 비워 주세요."
            )
        return str(resolved)

    def _add_files(self) -> None:
        """파일 선택 인덱싱 / Ingest selected files."""
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "RAG 문서 추가",
            str(Path.home()),
            RAG_FILE_DIALOG_FILTER,
        )
        if paths:
            self._start_ingest([Path(p) for p in paths])

    def _add_folder(self) -> None:
        """폴더 인덱싱 / Ingest folder recursively."""
        folder = QFileDialog.getExistingDirectory(self, "RAG 폴더 추가", str(Path.home()))
        if folder:
            self._start_ingest([Path(folder)])

    def _remove_selected(self) -> None:
        """선택 소스 제거 / Remove selected source from index."""
        item = self.source_list.currentItem()
        if not item:
            return
        source = item.text().split("  (")[0]
        rag_service.remove_source(source)
        self._index_modified_in_session = True
        self._refresh_sources()

    def _clear_index(self) -> None:
        """인덱스 전체 삭제 / Clear entire index."""
        answer = QMessageBox.question(
            self,
            "인덱스 삭제",
            "모든 로컬 지식 베이스를 삭제할까요?",
        )
        if answer == QMessageBox.StandardButton.Yes:
            rag_service.clear_index()
            self._index_modified_in_session = True
            self._refresh_sources()

    def _read_form_into_config(self, *, validate_watch_folder: bool = False) -> None:
        """폼 값을 메모리 config에 반영 (저장 없음) / Apply form to in-memory config."""
        self.config.rag_enabled = self.enabled_check.isChecked()
        self.config.rag_embed_model = self.embed_combo.currentText()
        self.config.rag_top_k = int(self.top_k_spin.value())
        raw_watch = self.watch_folder_edit.text().strip()
        if not raw_watch:
            self.config.rag_watch_folder = ""
        elif validate_watch_folder:
            self.config.rag_watch_folder = self._resolved_watch_folder_text()
            self.watch_folder_edit.setText(self.config.rag_watch_folder)
        else:
            resolved = normalize_watch_folder(raw_watch)
            self.config.rag_watch_folder = str(resolved) if resolved else raw_watch
        self.config.rag_watch_auto_analyze = self.auto_analyze_check.isChecked()
        self.config.rag_watch_auto_analyze_cooldown_sec = int(
            self.auto_analyze_cooldown_spin.value()
        )
        self.config.web_search_enabled = self.web_search_check.isChecked()
        self.config.web_search_max_results = int(self.web_results_spin.value())
        self.config.web_search_mode = str(
            self.web_search_mode_combo.currentData() or WEB_SEARCH_MODE_AUTO
        )

    def _persist_settings(self) -> None:
        """RAG 설정 저장 / Persist RAG settings."""
        self._read_form_into_config(validate_watch_folder=True)
        self.config.save()

    def accept(self) -> None:
        """확인 시에만 저장 / Save only on OK."""
        if not self._stop_ingest_worker():
            QMessageBox.warning(
                self,
                "RAG",
                "인덱싱 종료를 기다리는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            return
        self._stop_embed_probe()
        if self._worker and self._worker.isRunning():
            QMessageBox.information(self, "RAG", "인덱싱이 진행 중입니다. 완료 후 다시 시도하세요.")
            return
        try:
            self._persist_settings()
        except ValueError as exc:
            QMessageBox.warning(self, "감시 폴더", str(exc))
            return
        self.watch_folder_changed.emit(self.config.rag_watch_folder)
        super().accept()

    def reject(self) -> None:
        """취소 시 변경 폐기 / Discard unsaved RAG settings."""
        if not self._stop_ingest_worker():
            QMessageBox.warning(
                self,
                "RAG",
                "인덱싱 종료를 기다리는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            return
        self._stop_embed_probe()
        if self._index_modified_in_session:
            rag_service.restore_index_snapshot(self._session_index_snapshot)
        self.config.rag_enabled = self._initial_rag_enabled
        self.config.rag_embed_model = self._initial_embed_model
        self.config.rag_top_k = self._initial_top_k
        self.config.rag_watch_folder = self._initial_watch_folder
        self.config.rag_watch_auto_analyze = self._initial_auto_analyze
        self.config.rag_watch_auto_analyze_cooldown_sec = (
            self._initial_auto_analyze_cooldown
        )
        self.config.web_search_enabled = self._initial_web_search_enabled
        self.config.web_search_max_results = self._initial_web_search_max_results
        self.config.web_search_mode = self._initial_web_search_mode
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        """닫기 시 인덱싱 워커 안전 종료 / Stop ingest worker before destroy."""
        if not self._stop_ingest_worker():
            QMessageBox.warning(
                self,
                "RAG",
                "인덱싱 종료를 기다리는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            event.ignore()
            return
        self._stop_embed_probe()
        super().closeEvent(event)
