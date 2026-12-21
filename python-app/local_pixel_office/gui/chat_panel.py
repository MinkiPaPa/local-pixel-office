"""채팅 패널 / Chat panel for selected agent."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QDragEnterEvent, QDropEvent, QFont, QMouseEvent, QPixmap, QTextCursor
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from local_pixel_office.agent_manager import AgentManager
from local_pixel_office.chat_attachments import (
    ChatAttachment,
    attachment_chip_labels,
    image_attachments,
    load_chat_attachments,
    paths_from_local_urls,
)
from local_pixel_office.constants import (
    CHAT_ATTACHMENT_MAX_FILES,
    CHAT_BUTTON_ROW_SPACING_PX,
    CHAT_CONTINUE_USER_MESSAGE,
    CHAT_INPUT_FONT_FAMILIES,
    CHAT_INPUT_FONT_SIZE_PT,
    CHAT_PANEL_MIN_WIDTH,
)
from local_pixel_office.draft_store import load_draft, save_draft
from local_pixel_office.gui.artifact_panel import ArtifactPanel
from local_pixel_office.gui.chat_attachment_bar import ChatAttachmentBar
from local_pixel_office.gui.chat_input_edit import ChatInputEdit
from local_pixel_office.gui.chat_layout import (
    apply_chat_action_button_widths,
    minimum_chat_action_row_width,
)
from local_pixel_office.gui.chat_mcp_tool_bar import ChatMcpToolBar
from local_pixel_office.gui.chat_vscode_panel import ChatVscodeChangesPanel
from local_pixel_office.gui.ollama_probe import (
    OllamaProbeWorker,
    finish_probe_worker,
    stop_probe_worker,
)
from local_pixel_office.gui.prompt_inspector_dialog import PromptInspectorDialog
from local_pixel_office.gui.styles import STATUS_COLORS
from local_pixel_office.mcp.tool_activity import (
    MCP_PROGRESS_TOOL_DONE,
    TOOL_CHIP_DONE,
    TOOL_CHIP_ERROR,
    format_mcp_progress_status,
    format_tool_chip,
    vscode_changed_path,
)
from local_pixel_office.models import Agent, AgentStatus
from local_pixel_office.ollama_vision import image_attachment_validation_error
from local_pixel_office.vscode_workspace import get_vscode_workspace


class _ClickableAvatarLabel(QLabel):
    """클릭 시 에이전트 전환 메뉴를 여는 아바타 라벨 / Clickable avatar label for agent switching."""

    clicked = pyqtSignal()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt API
        """좌클릭 시 clicked 시그널 발생 / Emit clicked on left mouse button press."""
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class ChatPanel(QWidget):
    """선택된 에이전트 채팅 UI / Chat UI for selected agent."""

    message_sent = pyqtSignal(int, str, object)
    agent_switch_requested = pyqtSignal(int)

    def __init__(self, agent_manager: AgentManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.agent_manager = agent_manager
        self._current_agent_id: int | None = None
        self._streaming_buffer = ""
        self._streaming_block_active = False
        self._pending_continue = False
        self._attachments: list[ChatAttachment] = []
        self._model_probe_worker: OllamaProbeWorker | None = None
        self._model_probe_generation = 0

        self.setObjectName("chatPanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        # 에이전트 헤더 (아바타·이름·활성·모델) / Agent header row matching mock
        header = QHBoxLayout()
        header.setSpacing(10)
        self.avatar_label = _ClickableAvatarLabel()
        self.avatar_label.setObjectName("agentAvatarBtn")
        self.avatar_label.setFixedSize(40, 40)
        self.avatar_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.avatar_label.setToolTip("클릭하여 에이전트 전환")
        self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar_label.clicked.connect(self._show_agent_switcher_menu)
        header.addWidget(self.avatar_label)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        self.title_label = QLabel("에이전트를 선택하세요")
        self.title_label.setObjectName("titleLabel")
        name_row.addWidget(self.title_label)
        self.active_badge = QLabel("")
        self.active_badge.setObjectName("agentBadge")
        self.active_badge.setVisible(False)
        name_row.addWidget(self.active_badge)
        name_row.addStretch(1)
        title_col.addLayout(name_row)
        self.status_label = QLabel("")
        title_col.addWidget(self.status_label)
        header.addLayout(title_col, stretch=1)

        self.model_combo = QComboBox()
        self.model_combo.setEnabled(False)
        self.model_combo.setMinimumWidth(120)
        self.model_combo.setToolTip("이 에이전트가 사용할 Ollama 모델")
        self.model_combo.currentTextChanged.connect(self._on_model_changed)
        header.addWidget(self.model_combo)
        layout.addLayout(header)

        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        self.history.setPlaceholderText("대화 기록이 여기에 표시됩니다.")
        history_font = QFont()
        history_font.setFamilies(CHAT_INPUT_FONT_FAMILIES)
        history_font.setPointSize(CHAT_INPUT_FONT_SIZE_PT)
        self.history.setFont(history_font)
        # 대화 출력이 우측 패널의 주 영역(50% 이상)이 되도록 stretch 강화
        # Give chat history dominant vertical stretch (50%+)
        self.history.setMinimumHeight(260)
        layout.addWidget(self.history, stretch=5)

        self.mcp_tool_bar = ChatMcpToolBar()
        layout.addWidget(self.mcp_tool_bar)

        self.artifact_panel = ArtifactPanel()
        layout.addWidget(self.artifact_panel)

        self.vscode_panel = ChatVscodeChangesPanel()
        self.vscode_panel.set_workspace_root(get_vscode_workspace(self.agent_manager.config))
        layout.addWidget(self.vscode_panel)

        self.attachment_bar = ChatAttachmentBar()
        self.attachment_bar.remove_requested.connect(self._remove_attachment)
        layout.addWidget(self.attachment_bar)

        self.input_box = ChatInputEdit()
        self.input_box.setPlaceholderText(
            "메시지를 입력하세요... (Cmd+Enter 전송, 파일·이미지 드래그 첨부)"
        )
        self.input_box.setFixedHeight(64)
        self.input_box.setEnabled(False)
        self.input_box.send_requested.connect(self._on_send)
        self.input_box.textChanged.connect(self._schedule_draft_save)
        layout.addWidget(self.input_box)

        # 초안 자동 저장 디바운스 / Debounced draft persistence
        self._draft_timer = QTimer(self)
        self._draft_timer.setSingleShot(True)
        self._draft_timer.setInterval(800)
        self._draft_timer.timeout.connect(self._flush_draft)
        self._loading_draft = False

        # 하단 액션 버튼 행: 전용 컨테이너로 컴팩트 스타일 적용
        # Bottom action row: dedicated container for compact button styling
        action_bar = QWidget()
        action_bar.setObjectName("chatActionBar")
        btn_row = QHBoxLayout(action_bar)
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(CHAT_BUTTON_ROW_SPACING_PX)
        self.send_btn = QPushButton("전송")
        self.send_btn.setObjectName("primaryButton")
        self.send_btn.setEnabled(False)
        self.send_btn.clicked.connect(self._on_send)
        btn_row.addWidget(self.send_btn)

        self.speech_btn = QPushButton("음성")
        self.speech_btn.setObjectName("ghostButton")
        self.speech_btn.setEnabled(False)
        self.speech_btn.setToolTip("macOS 받아쓰기 안내 (Fn 두 번)")
        self.speech_btn.clicked.connect(self._on_speech_input)
        btn_row.addWidget(self.speech_btn)

        self.cancel_btn = QPushButton("취소")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setToolTip("진행 중인 응답 취소")
        self.cancel_btn.clicked.connect(self._on_cancel)
        btn_row.addWidget(self.cancel_btn)

        self.clear_waiting_btn = QPushButton("확인")
        self.clear_waiting_btn.setEnabled(False)
        self.clear_waiting_btn.setToolTip("응답 완료 알림 닫기")
        self.clear_waiting_btn.clicked.connect(self._on_clear_waiting)
        btn_row.addWidget(self.clear_waiting_btn)

        self.continue_btn = QPushButton("이어서 진행")
        self.continue_btn.setEnabled(False)
        self.continue_btn.setToolTip("MCP 도구 한도에 도달한 작업을 이어서 진행")
        self.continue_btn.clicked.connect(self._on_continue)
        btn_row.addWidget(self.continue_btn)

        # 드물게 쓰는 액션은 오버플로 메뉴 / Less-used actions in overflow menu
        self.more_btn = QToolButton()
        self.more_btn.setText("더보기")
        self.more_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_btn.setEnabled(False)
        more_menu = QMenu(self.more_btn)
        self.prompt_action = QAction("모델 프롬프트 보기", self)
        self.prompt_action.setToolTip(
            "이 에이전트에 마지막으로 모델 API에 보낸 전체 요청 보기"
        )
        self.prompt_action.triggered.connect(self._on_show_prompt)
        more_menu.addAction(self.prompt_action)
        self.clear_history_action = QAction("히스토리 초기화", self)
        self.clear_history_action.setToolTip("에이전트는 유지하고 대화 기록만 삭제")
        self.clear_history_action.triggered.connect(self._on_clear_history)
        more_menu.addAction(self.clear_history_action)
        self.remember_action = QAction("장기 메모리에 저장…", self)
        self.remember_action.setToolTip("이 에이전트의 장기 메모리 노트를 추가합니다")
        self.remember_action.triggered.connect(self._on_remember_note)
        more_menu.addAction(self.remember_action)
        self.handoff_action = QAction("다른 에이전트에게 위임…", self)
        self.handoff_action.setToolTip("대기 중인 다른 에이전트에게 작업을 넘깁니다")
        self.handoff_action.triggered.connect(self._on_handoff)
        more_menu.addAction(self.handoff_action)
        more_menu.addSeparator()
        self.remove_action = QAction("에이전트 제거", self)
        self.remove_action.triggered.connect(self._on_remove)
        more_menu.addAction(self.remove_action)
        self.more_btn.setMenu(more_menu)
        # 더보기는 우측 끝으로 분리 / Push overflow menu to the far right
        btn_row.addStretch(1)
        btn_row.addWidget(self.more_btn)
        layout.addWidget(action_bar)

        apply_chat_action_button_widths(
            [
                self.send_btn,
                self.speech_btn,
                self.cancel_btn,
                self.clear_waiting_btn,
                self.continue_btn,
            ]
        )
        # 버튼은 내용 크기로 고정 / Keep action buttons at content size
        for button in (
            self.send_btn,
            self.speech_btn,
            self.cancel_btn,
            self.clear_waiting_btn,
            self.continue_btn,
            self.more_btn,
        ):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        # 라벨 기준 최소 폭(더보기 포함) / Min width from all action labels incl. overflow
        self.setMinimumWidth(
            max(CHAT_PANEL_MIN_WIDTH, minimum_chat_action_row_width())
        )

        self._install_drop_targets()
        self.agent_manager.model_prompt_captured.connect(self._on_model_prompt_captured)

    def _show_agent_switcher_menu(self) -> None:
        """아바타 클릭 시 에이전트 전환 메뉴 표시 / Show agent switcher popup menu below avatar."""
        menu = self._build_agent_switcher_menu()
        anchor = self.avatar_label.mapToGlobal(self.avatar_label.rect().bottomLeft())
        menu.exec(anchor)

    def _build_agent_switcher_menu(self) -> QMenu:
        """등록된 에이전트 목록 메뉴 구성 / Build popup menu listing all registered agents."""
        menu = QMenu(self)
        agents = sorted(self.agent_manager.agents.values(), key=lambda agent: agent.id)
        if not agents:
            empty_action = QAction("등록된 에이전트가 없습니다", menu)
            empty_action.setEnabled(False)
            menu.addAction(empty_action)
            return menu
        for agent in agents:
            label = f"{agent.name} ({agent.model})" if agent.model else agent.name
            action = QAction(label, menu)
            action.setCheckable(True)
            action.setChecked(agent.id == self._current_agent_id)
            action.triggered.connect(
                lambda _checked=False, agent_id=agent.id: self._request_agent_switch(agent_id)
            )
            menu.addAction(action)
        return menu

    def _request_agent_switch(self, agent_id: int) -> None:
        """에이전트 전환 시그널 전달 / Emit request to switch active agent."""
        if agent_id != self._current_agent_id:
            self.agent_switch_requested.emit(agent_id)

    def _install_drop_targets(self) -> None:
        """드래그앤드롭 대상 등록 / Register widgets that accept file drops."""
        self.setAcceptDrops(True)
        for widget in (self.history, self.input_box):
            widget.setAcceptDrops(True)
            widget.installEventFilter(self)

    def _can_accept_drop(self, mime_data) -> bool:  # noqa: ANN001 - Qt API
        """드롭 가능 여부 / Whether dropped mime data contains local files."""
        if not mime_data.hasUrls():
            return False
        return any(url.isLocalFile() for url in mime_data.urls())

    def eventFilter(self, obj, event) -> bool:  # noqa: ANN001, N802 - Qt API
        """히스토리/입력창 드롭 처리 / Handle drag-and-drop on child widgets."""
        if event.type() == QEvent.Type.DragEnter:
            drag = event
            if isinstance(drag, QDragEnterEvent) and self._can_accept_drop(drag.mimeData()):
                drag.acceptProposedAction()
                return True
        if event.type() == QEvent.Type.Drop:
            drop = event
            if isinstance(drop, QDropEvent):
                self._handle_dropped_paths(paths_from_local_urls(drop.mimeData().urls()))
                drop.acceptProposedAction()
                return True
        return super().eventFilter(obj, event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        """패널 드래그 진입 / Accept file drag on chat panel."""
        if self._can_accept_drop(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        """패널 드롭 처리 / Handle file drop on chat panel."""
        self._handle_dropped_paths(paths_from_local_urls(event.mimeData().urls()))
        event.acceptProposedAction()

    def _handle_dropped_paths(self, paths: list[Path]) -> None:
        """드롭된 파일 첨부 / Attach dropped files."""
        if self._current_agent_id is None or not paths:
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if not agent or agent.is_streaming:
            return
        if len(self._attachments) >= CHAT_ATTACHMENT_MAX_FILES:
            QMessageBox.warning(
                self,
                "첨부 제한",
                f"첨부는 최대 {CHAT_ATTACHMENT_MAX_FILES}개까지 가능합니다.",
            )
            return
        loaded, errors = load_chat_attachments(paths)
        if loaded:
            existing = {str(item.path) for item in self._attachments}
            for item in loaded:
                key = str(item.path)
                if key in existing:
                    continue
                if len(self._attachments) >= CHAT_ATTACHMENT_MAX_FILES:
                    errors.append(f"첨부는 최대 {CHAT_ATTACHMENT_MAX_FILES}개까지 가능합니다.")
                    break
                self._attachments.append(item)
                existing.add(key)
            self._refresh_attachment_bar()
        if errors:
            QMessageBox.warning(self, "첨부 오류", "\n".join(errors))

    def _refresh_attachment_bar(self) -> None:
        """첨부 바 UI 갱신 / Refresh attachment chip bar."""
        self.attachment_bar.set_attachment_labels(attachment_chip_labels(self._attachments))

    def _clear_attachments(self) -> None:
        """첨부 목록 비우기 / Clear pending attachments."""
        self._attachments.clear()
        self._refresh_attachment_bar()

    def _remove_attachment(self, index: int) -> None:
        """첨부 제거 / Remove one pending attachment."""
        if 0 <= index < len(self._attachments):
            del self._attachments[index]
            self._refresh_attachment_bar()

    def set_agent(self, agent_id: int | None) -> None:
        """에이전트 선택 / Select agent to chat with."""
        # 이전 에이전트 초안 저장 / Flush draft for previous agent
        self._flush_draft()
        self._current_agent_id = agent_id
        self._reset_streaming_state()
        self._clear_turn_ui()
        self._clear_attachments()
        self.vscode_panel.set_workspace_root(get_vscode_workspace(self.agent_manager.config))
        self.artifact_panel.refresh()
        if agent_id is None:
            self.title_label.setText("에이전트를 선택하세요")
            self.status_label.setText("")
            self.active_badge.setVisible(False)
            self.avatar_label.clear()
            self.history.clear()
            self._loading_draft = True
            self.input_box.clear()
            self._loading_draft = False
            self._set_enabled(False)
            return

        agent = self.agent_manager.get_agent(agent_id)
        if not agent:
            return

        self.title_label.setText(agent.name)
        self.active_badge.setText("활성")
        self.active_badge.setVisible(True)
        self._refresh_agent_avatar(agent)
        self._refresh_status(agent)
        # 복구용 초안 로드 / Restore crash-recovery draft
        self._loading_draft = True
        self.input_box.setPlainText(load_draft(agent_id))
        self._loading_draft = False
        self._refresh_history(agent)
        self._refresh_models(agent)
        self._set_enabled(True)
        self.more_btn.setEnabled(True)
        self.remove_action.setEnabled(True)
        self._refresh_prompt_button()

    def refresh_allowed_models(self) -> None:
        """설정 변경 후 모델 목록 갱신 / Refresh model list after settings change."""
        if self._current_agent_id is None:
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if not agent:
            return
        self.title_label.setText(f"{agent.name}  ·  {agent.model}")
        self._stop_model_probe(wait_ms=0)
        self._refresh_models(agent)

    def _on_model_changed(self, model: str) -> None:
        """모델 변경 즉시 저장 / Persist model change immediately."""
        if self._current_agent_id is None or not model.strip():
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if not agent or agent.is_streaming:
            return
        self.agent_manager.update_agent_model(self._current_agent_id, model.strip())
        self.title_label.setText(f"{agent.name}  ·  {model.strip()}")

    def _set_enabled(self, enabled: bool) -> None:
        self.input_box.setEnabled(enabled)
        self.send_btn.setEnabled(enabled)
        self.cancel_btn.setEnabled(False)
        self.clear_history_action.setEnabled(enabled)
        self.more_btn.setEnabled(enabled)
        self.remove_action.setEnabled(enabled)
        self._refresh_prompt_button()
        if not enabled:
            self.model_combo.setEnabled(False)

    def _refresh_models(self, agent: Agent) -> None:
        """모델 콤보박스 갱신 / Refresh model combo box without blocking HTTP."""
        self._stop_model_probe(wait_ms=0)
        self._apply_model_combo([agent.model], agent.model)
        self._start_model_probe()

    def _apply_model_combo(self, models: list[str], selected: str) -> None:
        """콤보 항목 반영 (HTTP 없음) / Apply combo items without a network call."""
        items = list(models) if models else [selected]
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(items)
        idx = self.model_combo.findText(selected)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        else:
            self.model_combo.insertItem(0, selected)
            self.model_combo.setCurrentIndex(0)
        self.model_combo.blockSignals(False)

    def _start_model_probe(self) -> None:
        """채팅 모델 목록 백그라운드 조회 / Load chat models on a worker thread."""
        if self._model_probe_worker is not None and self._model_probe_worker.isRunning():
            return
        config = self.agent_manager.config
        self._model_probe_generation += 1
        generation = self._model_probe_generation
        worker = OllamaProbeWorker(
            config.ollama_host,
            allow_remote=config.ollama_allow_remote,
            parent=None,
        )
        worker._generation = generation  # type: ignore[attr-defined]
        self._model_probe_worker = worker
        worker.finished_ok.connect(self._on_model_probe_ok)
        worker.failed.connect(self._on_model_probe_failed)
        worker.finished.connect(self._on_model_probe_finished)
        worker.start()

    def _on_model_probe_ok(self, available: bool, models: object) -> None:
        """모델 probe 결과 / Apply background chat model list for the current agent."""
        worker = self.sender()
        if getattr(worker, "_generation", None) != self._model_probe_generation:
            return
        if self._current_agent_id is None:
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if not agent:
            return
        raw = [str(item) for item in models] if available and isinstance(models, list) else []
        filtered = self.agent_manager.filter_chat_models(
            raw,
            ensure_model=agent.model,
            only_configured=True,
        )
        self._apply_model_combo(filtered, agent.model)

    def _on_model_probe_failed(self, _error: str) -> None:
        """모델 probe 실패 / Keep the current agent model when the probe fails."""
        worker = self.sender()
        if getattr(worker, "_generation", None) != self._model_probe_generation:
            return
        if self._current_agent_id is None:
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if agent:
            self._apply_model_combo([agent.model], agent.model)

    def _on_model_probe_finished(self) -> None:
        """모델 probe 스레드 정리 / Dispose model probe worker."""
        worker = self.sender()
        if isinstance(worker, OllamaProbeWorker):
            if self._model_probe_worker is worker:
                self._model_probe_worker = None
            finish_probe_worker(worker)

    def _stop_model_probe(self, *, wait_ms: int = 3_000) -> None:
        """패널 종료·에이전트 전환 시 probe 중단 / Cancel the model probe."""
        worker = self._model_probe_worker
        self._model_probe_worker = None
        self._model_probe_generation += 1
        if worker is None:
            return
        try:
            worker.finished_ok.disconnect(self._on_model_probe_ok)
            worker.failed.disconnect(self._on_model_probe_failed)
            worker.finished.disconnect(self._on_model_probe_finished)
        except TypeError:
            pass
        # wait_ms=0 이어도 살아 있으면 retain (버튼 클릭 중 GC abort 방지)
        # Even with wait_ms=0, retain a live thread so a click cannot GC-abort
        stop_probe_worker(worker, wait_ms=wait_ms)

    def _reset_streaming_state(self) -> None:
        """스트리밍 상태 초기화 / Reset incremental streaming state."""
        self._streaming_buffer = ""
        self._streaming_block_active = False

    def _clear_turn_ui(self) -> None:
        """턴 UI 초기화 / Clear per-turn MCP and VS Code UI."""
        self.mcp_tool_bar.clear()
        self.vscode_panel.clear()
        self._pending_continue = False
        self._refresh_continue_button()

    def _refresh_continue_button(self) -> None:
        """이어서 진행 버튼 / Refresh continue-task button state."""
        busy = False
        if self._current_agent_id is not None:
            agent = self.agent_manager.get_agent(self._current_agent_id)
            busy = bool(agent and agent.is_streaming)
        self.continue_btn.setEnabled(
            self._pending_continue and self._current_agent_id is not None and not busy
        )

    def _scroll_history_to_end(self) -> None:
        """히스토리 스크롤 하단 / Scroll chat history to bottom."""
        scrollbar = self.history.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _begin_streaming_block(self) -> None:
        """스트리밍 블록 시작 / Start incremental assistant streaming block."""
        if self._streaming_block_active:
            return
        cursor = self.history.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if self.history.toPlainText():
            cursor.insertText("\n")
        cursor.insertText("[Agent]\n")
        self._streaming_block_active = True

    def _append_stream_token(self, token: str) -> None:
        """토큰만 추가 / Append one streamed token without rebuilding history."""
        if not token:
            return
        self._begin_streaming_block()
        cursor = self.history.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(token)
        self._scroll_history_to_end()

    def _set_streaming_progress(self, message: str) -> None:
        """작업 중 진행 상태 표시 / Show in-flight progress in the MCP status bar."""
        self.mcp_tool_bar.set_progress_message(message)

    def _refresh_agent_avatar(self, agent: Agent) -> None:
        """에이전트 아바타 스프라이트 / Show character sprite in chat header."""
        from local_pixel_office.office.asset_loader import asset_store

        asset_store.ensure_loaded()
        frame = asset_store.get_character_frame(int(agent.palette), 1, 0)
        if frame is None or frame.isNull():
            self.avatar_label.clear()
            self.avatar_label.setText("AI")
            return
        img = asset_store.get_character_draw_image(frame, 2, False)
        pix = QPixmap.fromImage(img)
        scaled = pix.scaled(
            36,
            36,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        self.avatar_label.setPixmap(scaled)
        self.avatar_label.setText("")

    def _refresh_status(self, agent: Agent) -> None:
        """상태 라벨 갱신 / Refresh idle, waiting, and error status label."""
        if agent.is_streaming:
            phase = agent.status.value
            if phase == AgentStatus.THINKING.value:
                self.status_label.setText(
                    '<span style="color:#e0af68">● 생각 중...</span>'
                )
            elif phase == AgentStatus.RESPONDING.value:
                self.status_label.setText(
                    '<span style="color:#7aa2f7">● 응답 중...</span>'
                )
            else:
                self.status_label.setText(
                    '<span style="color:#7c6cff">● 작업 중...</span>'
                )
        else:
            color = STATUS_COLORS.get(agent.status.value, "#a9b1d6")
            text = {
                AgentStatus.IDLE: "대기 중",
                AgentStatus.WAITING: "응답 완료 — 확인 필요",
                AgentStatus.ERROR: f"오류: {agent.error_message or 'unknown'}",
            }.get(agent.status, "")
            if text:
                self.status_label.setText(f'<span style="color:{color}">● {text}</span>')
            else:
                self.status_label.setText("")
        self.clear_waiting_btn.setEnabled(agent.status == AgentStatus.WAITING)
        busy = agent.is_streaming
        self.cancel_btn.setEnabled(busy and self._current_agent_id is not None)
        self.send_btn.setEnabled(not busy and self._current_agent_id is not None)
        self.speech_btn.setEnabled(not busy and self._current_agent_id is not None)
        self.input_box.setEnabled(not busy and self._current_agent_id is not None)
        self.model_combo.setEnabled(self._current_agent_id is not None and not busy)
        self.clear_history_action.setEnabled(self._current_agent_id is not None and not busy)
        self.more_btn.setEnabled(self._current_agent_id is not None)
        self.remove_action.setEnabled(self._current_agent_id is not None and not busy)
        self._refresh_prompt_button()
        self._refresh_continue_button()

    def _refresh_prompt_button(self) -> None:
        """프롬프트 검사 버튼 활성 / Enable prompt inspector when snapshot exists."""
        agent_id = self._current_agent_id
        has_snapshot = (
            agent_id is not None
            and self.agent_manager.get_last_model_prompt(agent_id) is not None
        )
        self.prompt_action.setEnabled(bool(has_snapshot))

    def _on_model_prompt_captured(self, agent_id: int) -> None:
        """스냅샷 갱신 시 버튼 활성 / Enable inspector when new snapshot arrives."""
        if agent_id == self._current_agent_id:
            self._refresh_prompt_button()

    def _refresh_history(self, agent: Agent, *, force_full: bool = False) -> None:
        """대화 기록 갱신 / Refresh chat history."""
        if self._streaming_block_active and not force_full:
            return
        lines: list[str] = []
        for msg in agent.messages:
            prefix = "You" if msg.role == "user" else "Agent"
            lines.append(f"[{prefix}]\n{msg.content}\n")
        if self._streaming_buffer and not force_full:
            lines.append(f"[Agent]\n{self._streaming_buffer}\n")
        self.history.setPlainText("\n".join(lines))
        self._scroll_history_to_end()

    def on_status_changed(self, agent_id: int, _status: str) -> None:
        """상태 변경 핸들러 / Handle status change."""
        if agent_id != self._current_agent_id:
            return
        agent = self.agent_manager.get_agent(agent_id)
        if agent:
            self._refresh_status(agent)
            self._sync_streaming_progress(agent)

    def _sync_streaming_progress(self, agent: Agent) -> None:
        """작업 중 상태를 MCP 바에만 표시 / Mirror in-flight status only in MCP bar."""
        if not agent.is_streaming:
            return
        if self.mcp_tool_bar.progress_text().strip():
            return
        if agent.status == AgentStatus.RESPONDING:
            self._set_streaming_progress("응답 중...")
        elif agent.status == AgentStatus.THINKING:
            self._set_streaming_progress("생각 중...")

    def on_mcp_progress(self, agent_id: int, phase: str, payload: dict | None = None) -> None:
        """MCP 라운드 진행 표시 / Show MCP round-by-round progress."""
        if phase == MCP_PROGRESS_TOOL_DONE:
            self.artifact_panel.refresh()
        if agent_id != self._current_agent_id:
            return
        data = payload if isinstance(payload, dict) else {}
        message = format_mcp_progress_status(phase, data)
        self.mcp_tool_bar.set_progress_message(message)
        if phase == MCP_PROGRESS_TOOL_DONE:
            state = TOOL_CHIP_DONE if data.get("success", True) else TOOL_CHIP_ERROR
            self.mcp_tool_bar.mark_last_running_chip(state)

    def on_tool_started(
        self,
        agent_id: int,
        tool_name: str,
        arguments: dict | None = None,
    ) -> None:
        """MCP tool 실행 표시 / Show MCP tool execution chips and status."""
        if agent_id != self._current_agent_id:
            return
        args = arguments if isinstance(arguments, dict) else {}
        chip = format_tool_chip(tool_name, args)
        self.mcp_tool_bar.add_running_chip(chip)
        changed_path = vscode_changed_path(tool_name, args)
        if changed_path:
            self.vscode_panel.add_changed_path(changed_path)

    def on_continue_available(self, agent_id: int) -> None:
        """이어서 진행 가능 / Enable one-click continue after MCP round limit."""
        if agent_id != self._current_agent_id:
            return
        self._pending_continue = True
        self._refresh_continue_button()

    def on_token(self, agent_id: int, token: str) -> None:
        """스트리밍 토큰 / Handle streaming token."""
        if agent_id != self._current_agent_id:
            return
        self._streaming_buffer += token
        self._append_stream_token(token)
        agent = self.agent_manager.get_agent(agent_id)
        if agent:
            self._sync_streaming_progress(agent)

    def on_response_finished(self, agent_id: int, _full_text: str) -> None:
        """응답 완료 / Handle response finished."""
        if agent_id != self._current_agent_id:
            return
        self._reset_streaming_state()
        self.mcp_tool_bar.set_progress_message("")
        agent = self.agent_manager.get_agent(agent_id)
        if agent:
            self._refresh_status(agent)
            self._refresh_history(agent, force_full=True)

    def on_notice_posted(self, agent_id: int) -> None:
        """감시 로그 등 안내 메시지 표시 / Show non-streaming agent notice."""
        if agent_id != self._current_agent_id:
            return
        agent = self.agent_manager.get_agent(agent_id)
        if agent:
            self._refresh_status(agent)
            self._refresh_history(agent, force_full=True)

    def on_error(self, agent_id: int, error: str) -> None:
        """오류 표시 / Show error."""
        if agent_id != self._current_agent_id:
            return
        self._reset_streaming_state()
        self.mcp_tool_bar.set_progress_message("")
        agent = self.agent_manager.get_agent(agent_id)
        if agent:
            self._refresh_status(agent)
        self.history.appendPlainText(f"\n[Error]\n{error}\n")

    def _schedule_draft_save(self) -> None:
        """초안 저장 예약 / Debounce draft persistence."""
        if self._loading_draft or self._current_agent_id is None:
            return
        self._draft_timer.start()

    def _flush_draft(self) -> None:
        """초안 디스크 저장 / Persist current input as draft."""
        if self._current_agent_id is None:
            return
        save_draft(self._current_agent_id, self.input_box.toPlainText())

    def _on_speech_input(self) -> None:
        """음성 입력 안내 / Guide user to macOS dictation."""
        from local_pixel_office.speech_input import start_system_dictation

        ok, message = start_system_dictation()
        self.input_box.setFocus()
        if ok:
            QMessageBox.information(self, "음성 입력", message)
        else:
            QMessageBox.warning(self, "음성 입력", message)

    def _on_send(self) -> None:
        """메시지 전송 / Send message."""
        if self._current_agent_id is None:
            return
        text = self.input_box.toPlainText().strip()
        if not text and not self._attachments:
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if agent:
            selected_model = self.model_combo.currentText()
            if selected_model:
                self.agent_manager.update_agent_model(self._current_agent_id, selected_model)
        vision_error = image_attachment_validation_error(
            self.agent_manager.client,
            self.model_combo.currentText(),
            bool(image_attachments(self._attachments)),
        )
        if vision_error:
            QMessageBox.warning(self, "이미지 미지원", vision_error)
            return
        attachments = list(self._attachments)
        self.input_box.clear()
        save_draft(self._current_agent_id, "")
        self._clear_attachments()
        self._reset_streaming_state()
        self._clear_turn_ui()
        self.message_sent.emit(self._current_agent_id, text, attachments)

    def _on_continue(self) -> None:
        """MCP 한도 후 작업 이어하기 / Continue task after MCP round limit."""
        if self._current_agent_id is None or not self._pending_continue:
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if not agent or agent.is_streaming:
            return
        self._pending_continue = False
        self._refresh_continue_button()
        self._reset_streaming_state()
        self._clear_turn_ui()
        self.message_sent.emit(self._current_agent_id, CHAT_CONTINUE_USER_MESSAGE, [])

    def _on_clear_waiting(self) -> None:
        """대기 상태 해제 / Clear waiting status."""
        if self._current_agent_id is not None:
            self.agent_manager.clear_waiting(self._current_agent_id)

    def _on_cancel(self) -> None:
        """응답 취소 / Cancel in-flight response."""
        if self._current_agent_id is None:
            return
        self._reset_streaming_state()
        self.agent_manager.cancel_message(self._current_agent_id)
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if agent:
            self._refresh_status(agent)
            self._refresh_history(agent, force_full=True)

    def _on_remove(self) -> None:
        """에이전트 제거 / Remove current agent."""
        if self._current_agent_id is None:
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if agent and agent.messages:
            reply = QMessageBox.question(
                self,
                "에이전트 제거",
                f"「{agent.name}」을(를) 제거할까요?\n"
                f"대화 {len(agent.messages)}건이 삭제됩니다.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self.agent_manager.remove_agent(self._current_agent_id)

    def _on_show_prompt(self) -> None:
        """모델에 보낸 프롬프트 검사 / Open last outbound model prompt inspector."""
        if self._current_agent_id is None:
            return
        snapshot = self.agent_manager.get_last_model_prompt(self._current_agent_id)
        if snapshot is None:
            QMessageBox.information(
                self,
                "프롬프트",
                "아직 이 에이전트에 대해 모델로 보낸 요청이 없습니다.\n"
                "메시지를 한 번 전송한 뒤 다시 열어보세요.",
            )
            return
        dialog = PromptInspectorDialog(snapshot, self)
        dialog.exec()

    def _on_clear_history(self) -> None:
        """대화 히스토리 초기화 / Clear chat history for current agent."""
        if self._current_agent_id is None:
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if not agent:
            return
        if agent.messages:
            reply = QMessageBox.question(
                self,
                "히스토리 초기화",
                f"「{agent.name}」의 대화 기록 {len(agent.messages)}건을 삭제할까요?\n"
                "에이전트와 좌석 설정은 유지됩니다.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self._reset_streaming_state()
        self._clear_attachments()
        self._clear_turn_ui()
        self.input_box.clear()
        self.agent_manager.clear_agent_history(self._current_agent_id)
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if agent:
            self._refresh_status(agent)
            self._refresh_history(agent, force_full=True)
            self._refresh_prompt_button()

    def _on_remember_note(self) -> None:
        """장기 메모리 노트 추가 / Prompt and append a long-term memory note."""
        if self._current_agent_id is None:
            return
        agent = self.agent_manager.get_agent(self._current_agent_id)
        if not agent:
            return
        # 기본값: 마지막 assistant 메시지 요약 / Prefill from last assistant message
        default = ""
        for message in reversed(agent.messages):
            if message.role == "assistant" and message.content.strip():
                default = message.content.strip()[:300]
                break
        text, ok = QInputDialog.getMultiLineText(
            self,
            "장기 메모리",
            f"「{agent.name}」이(가) 기억할 내용을 입력하세요:",
            default,
        )
        if not ok:
            return
        if self.agent_manager.remember(self._current_agent_id, text):
            QMessageBox.information(self, "장기 메모리", "노트를 저장했습니다.")
        else:
            QMessageBox.warning(self, "장기 메모리", "빈 내용은 저장할 수 없습니다.")

    def _on_handoff(self) -> None:
        """다른 에이전트에게 위임 / Hand off work to another idle agent."""
        if self._current_agent_id is None:
            return
        source = self.agent_manager.get_agent(self._current_agent_id)
        if not source:
            return
        candidates = [
            agent
            for agent in self.agent_manager.agents.values()
            if agent.id != source.id and not agent.is_streaming
        ]
        if not candidates:
            QMessageBox.information(
                self,
                "위임",
                "위임할 수 있는 대기 에이전트가 없습니다.",
            )
            return
        labels = [f"{agent.name} (#{agent.id})" for agent in candidates]
        choice, ok = QInputDialog.getItem(
            self,
            "위임 대상",
            "작업을 넘길 에이전트:",
            labels,
            0,
            False,
        )
        if not ok or not choice:
            return
        try:
            index = labels.index(choice)
        except ValueError:
            return
        target = candidates[index]
        default = ""
        for message in reversed(source.messages):
            if message.role == "user" and message.content.strip():
                default = message.content.strip()[:500]
                break
        text, ok = QInputDialog.getMultiLineText(
            self,
            "위임 내용",
            f"「{source.name}」→「{target.name}」에게 전달할 요청:",
            default,
        )
        if not ok or not str(text).strip():
            return
        if self.agent_manager.handoff(
            source.id,
            target.id,
            str(text).strip(),
            mode="chat",
            allow_mcp=True,
        ):
            QMessageBox.information(
                self,
                "위임",
                f"{target.name}에게 작업을 넘겼습니다.",
            )
        else:
            QMessageBox.warning(self, "위임", "핸드오프에 실패했습니다.")
