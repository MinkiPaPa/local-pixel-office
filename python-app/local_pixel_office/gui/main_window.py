"""메인 윈도우 / Main application window."""

from __future__ import annotations

import logging
import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from local_pixel_office.agent_manager import AgentManager
from local_pixel_office.config import AppConfig
from local_pixel_office.constants import (
    CHAT_PANEL_MIN_WIDTH,
    MAX_AGENTS,
    OFFICE_PANEL_MIN_WIDTH,
    WINDOW_DEFAULT_CHAT_PANEL_WIDTH,
    WINDOW_DEFAULT_OFFICE_PANEL_WIDTH,
    WINDOW_MIN_HEIGHT,
    WINDOW_MIN_WIDTH,
    WINDOW_SPLITTER_HANDLE_PX,
    ZOOM_DEFAULT,
)
from local_pixel_office.gui.chat_panel import ChatPanel
from local_pixel_office.gui.layout_toolbar import LayoutToolbar
from local_pixel_office.gui.main_window_layout import MainWindowLayoutMixin
from local_pixel_office.gui.main_window_agents import MainWindowAgentsMixin
from local_pixel_office.gui.main_window_dialogs import MainWindowDialogsMixin
from local_pixel_office.gui.main_window_ollama import MainWindowOllamaMixin
from local_pixel_office.gui.main_window_watchers import MainWindowWatchersMixin
from local_pixel_office.gui.office_widget import OfficeWidget
from local_pixel_office.gui.unity_office_widget import (
    UnityWebOfficeWidget,
    is_unity_office_ready,
)
from local_pixel_office.gui.ollama_logs_dialog import OllamaLogsDialog
from local_pixel_office.gui.ollama_probe import OllamaProbeWorker
from local_pixel_office.gui.styles import APP_STYLESHEET
from local_pixel_office.gui.window_geometry import compute_default_window_size
from local_pixel_office.layout_store import read_layout
from local_pixel_office.mail import (
    MailInboxWatcher,
    MailPollWorker,
    set_outlook_graph_client_id,
)
from local_pixel_office.office.asset_loader import asset_store
from local_pixel_office.office.editor import LayoutEditor
from local_pixel_office.office.office_state import OfficeState
from local_pixel_office.rag.folder_watcher import RagFolderWatcher
from local_pixel_office.schedule import ScheduleWatcher
from local_pixel_office.version import APP_NAME, APP_VERSION

logger = logging.getLogger(__name__)


class MainWindow(
    MainWindowWatchersMixin,
    MainWindowDialogsMixin,
    MainWindowAgentsMixin,
    MainWindowOllamaMixin,
    MainWindowLayoutMixin,
    QMainWindow,
):
    """Local Pixel Office 메인 윈도우 / Local Pixel Office main window."""

    def __init__(self) -> None:
        super().__init__()
        self.config, config_warning = AppConfig.load_with_status()
        # Graph client_id를 런타임에 반영 / Apply persisted Graph client id
        set_outlook_graph_client_id(self.config.outlook_graph_client_id or None)
        self.agent_manager = AgentManager(self.config)
        self.layout_editor = LayoutEditor()
        self.office_state = OfficeState()
        target_zoom = max(1, min(8, int(self.config.zoom or ZOOM_DEFAULT)))
        self.office_state.zoom = target_zoom
        self.config.zoom = target_zoom
        initial_layout = read_layout()
        self.office_state.load_layout(initial_layout)
        self.layout_editor.load(initial_layout)
        self._selected_agent_id: int | None = None
        self._ollama_logs_dialog: OllamaLogsDialog | None = None
        self._config_load_warning = config_warning
        self._last_watch_auto_analyze_at = 0.0
        self.rag_folder_watcher = RagFolderWatcher(
            self.config,
            self.agent_manager,
            parent=self,
        )
        self.mail_inbox_watcher = MailInboxWatcher(self.config, parent=self)
        self.schedule_watcher = ScheduleWatcher(self.config, parent=self)
        self._manual_mail_worker: MailPollWorker | None = None
        self._ollama_available: bool | None = None
        self._ollama_probe_worker: OllamaProbeWorker | None = None
        self._open_add_agent_after_probe = False

        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.setMinimumSize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
        self.setStyleSheet(APP_STYLESHEET)

        self._build_ui()
        self._build_menu()
        self._connect_signals()
        self._restore_window_geometry()
        self.agent_manager.restore_from_config()
        self._sync_office()
        self._update_ollama_status()
        self._update_editor_buttons()
        self.rag_folder_watcher.status_changed.connect(self._on_rag_watch_status)
        self.rag_folder_watcher.apply_from_config()
        self.mail_inbox_watcher.status_changed.connect(self._on_mail_watch_status)
        self.mail_inbox_watcher.new_mail.connect(self._on_watched_mail_arrived)
        self.mail_inbox_watcher.apply_from_config()
        self.schedule_watcher.status_changed.connect(self._on_schedule_status)
        self.schedule_watcher.job_due.connect(self._on_schedule_job_due)
        self.schedule_watcher.apply_from_config()
        from local_pixel_office.gui.command_palette import install_command_palette_shortcut

        self._palette_shortcut = install_command_palette_shortcut(
            self, self._palette_commands
        )
        if self._config_load_warning:
            QTimer.singleShot(0, self._show_config_load_warning)
        # 스플리터 레이아웃 확정 후 오피스 자동 맞춤 / Fit office to panel after layout settles
        QTimer.singleShot(300, self._apply_initial_office_view)

    def _build_ui(self) -> None:
        """UI 구성 / Build UI layout."""
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)

        toolbar_host = QWidget()
        toolbar_host.setObjectName("topToolbar")
        toolbar = QHBoxLayout(toolbar_host)
        toolbar.setContentsMargins(12, 6, 12, 6)
        toolbar.setSpacing(6)

        # 브랜드 타이틀 (레퍼런스: 좌측) / Brand title on the left like the mock
        self.brand_label = QLabel(APP_NAME)
        self.brand_label.setObjectName("brandLabel")
        toolbar.addWidget(self.brand_label)

        toolbar.addStretch()

        # 상단 메뉴 순서: 에이전트, 레이아웃, 좌석변경, RAG, MCP, MAIL, 환경설정, 로그
        # Top menu order: Agent, Layout, Seat, RAG, MCP, MAIL, Settings, Logs
        self.add_agent_btn = QPushButton("에이전트")
        self.add_agent_btn.setObjectName("primaryButton")
        self.add_agent_btn.setToolTip(f"새 Ollama 에이전트 추가 (최대 {MAX_AGENTS}명)")
        toolbar.addWidget(self.add_agent_btn)

        self.layout_btn = QPushButton("레이아웃")
        self.layout_btn.setObjectName("ghostButton")
        self.layout_btn.setCheckable(True)
        self.layout_btn.setToolTip("오피스 레이아웃 편집 모드")
        toolbar.addWidget(self.layout_btn)

        self.seat_btn = QPushButton("좌석변경")
        self.seat_btn.setObjectName("ghostButton")
        self.seat_btn.setEnabled(False)
        self.seat_btn.setToolTip("선택한 에이전트의 좌석을 변경합니다")
        toolbar.addWidget(self.seat_btn)

        self.rag_btn = QPushButton("RAG")
        self.rag_btn.setObjectName("ghostButton")
        self.rag_btn.setToolTip("로컬 지식 베이스 관리")
        toolbar.addWidget(self.rag_btn)

        self.mcp_btn = QPushButton("MCP")
        self.mcp_btn.setObjectName("ghostButton")
        self.mcp_btn.setToolTip("로컬 MCP 서버 설정")
        toolbar.addWidget(self.mcp_btn)

        self.mail_inbox_btn = QPushButton("MAIL")
        self.mail_inbox_btn.setObjectName("ghostButton")
        self.mail_inbox_btn.setToolTip("Mail 받은편지함 최신 메일 확인")
        toolbar.addWidget(self.mail_inbox_btn)

        self.settings_btn = QPushButton("환경설정")
        self.settings_btn.setObjectName("ghostButton")
        self.settings_btn.setToolTip("앱 환경설정")
        toolbar.addWidget(self.settings_btn)

        self.logs_btn = QPushButton("로그")
        self.logs_btn.setObjectName("ghostButton")
        self.logs_btn.setToolTip("Ollama 서버 로그 보기 (~/.ollama/logs)")
        toolbar.addWidget(self.logs_btn)

        self.asset_label = QLabel("")
        self.asset_label.setStyleSheet("color: #565f89;")
        self.asset_label.setVisible(False)
        toolbar.addWidget(self.asset_label)

        # 내부 줌 상태용 (푸터에 퍼센트 표시) / Hidden zoom state; footer shows percent
        self.zoom_label = QLabel(f"Zoom: {self.office_state.zoom}x")
        self.zoom_label.setVisible(False)

        root.addWidget(toolbar_host)

        self.layout_toolbar = LayoutToolbar()
        self.layout_toolbar.setVisible(False)
        root.addWidget(self.layout_toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter = splitter
        office_wrap = QWidget()
        office_wrap.setObjectName("officePanel")
        office_layout = QVBoxLayout(office_wrap)
        office_layout.setContentsMargins(8, 8, 8, 8)
        office_layout.setSpacing(6)
        self.office_widget = OfficeWidget(self.office_state, self.layout_editor)
        self.office_widget.setMinimumWidth(OFFICE_PANEL_MIN_WIDTH)
        self.unity_office_widget = UnityWebOfficeWidget(self.office_state, self)
        self.unity_office_widget.setMinimumWidth(OFFICE_PANEL_MIN_WIDTH)

        # 2D 픽셀 오피스 / Unity WebGL 전환 스택 / Switchable 2D and Unity WebGL stack
        self.office_stack = QStackedWidget()
        self.office_stack.addWidget(self.office_widget)
        self.office_stack.addWidget(self.unity_office_widget)
        self.office_stack.setCurrentIndex(1 if is_unity_office_ready() else 0)
        office_layout.addWidget(self.office_stack, stretch=1)

        office_footer = QHBoxLayout()
        self.office_status_label = QLabel("상태: ● 확인 중")
        self.office_status_label.setObjectName("statusChip")
        office_footer.addWidget(self.office_status_label)
        office_footer.addStretch(1)
        self.unity_mode_btn = QPushButton("Unity")
        self.unity_mode_btn.setObjectName("ghostButton")
        self.unity_mode_btn.setCheckable(True)
        self.unity_mode_btn.setChecked(is_unity_office_ready())
        self.unity_mode_btn.setToolTip("2D 픽셀 오피스 / Unity 2.5D WebGL 뷰 전환")
        self.unity_mode_btn.toggled.connect(self._toggle_unity_office)
        office_footer.addWidget(self.unity_mode_btn)
        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setObjectName("ghostButton")
        self.zoom_out_btn.setFixedWidth(36)
        self.zoom_out_btn.clicked.connect(lambda: self._nudge_zoom(-1))
        office_footer.addWidget(self.zoom_out_btn)
        # 레퍼런스: 100% 표기 / Percent zoom readout like the mock
        self.zoom_percent_label = QLabel(f"{self.office_state.zoom * 100}%")
        self.zoom_percent_label.setStyleSheet("color: #a9b1d6; min-width: 48px;")
        self.zoom_percent_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        office_footer.addWidget(self.zoom_percent_label)
        self.zoom_reset_btn = QPushButton("Reset")
        self.zoom_reset_btn.setObjectName("ghostButton")
        self.zoom_reset_btn.clicked.connect(self._reset_office_zoom)
        office_footer.addWidget(self.zoom_reset_btn)
        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setObjectName("ghostButton")
        self.zoom_in_btn.setFixedWidth(36)
        self.zoom_in_btn.clicked.connect(lambda: self._nudge_zoom(1))
        office_footer.addWidget(self.zoom_in_btn)
        office_layout.addLayout(office_footer)
        splitter.addWidget(office_wrap)

        self.chat_panel = ChatPanel(self.agent_manager)
        self.chat_panel.setMinimumWidth(CHAT_PANEL_MIN_WIDTH)
        splitter.addWidget(self.chat_panel)
        # 오피스:채팅 기본 비율 / Default splitter ratio office:chat
        splitter.setStretchFactor(0, WINDOW_DEFAULT_OFFICE_PANEL_WIDTH)
        splitter.setStretchFactor(1, WINDOW_DEFAULT_CHAT_PANEL_WIDTH)
        root.addWidget(splitter, stretch=1)

        self.status_bar = QStatusBar()
        self._status_ollama = QLabel("Ollama: ● 확인 중")
        self._status_model = QLabel("")
        self._status_context = QLabel("")
        self._status_version = QLabel(f"{APP_NAME} {APP_VERSION} ● 실행 중")
        self.status_bar.addWidget(self._status_ollama)
        self.status_bar.addWidget(self._status_model)
        self.status_bar.addWidget(self._status_context)
        self.status_bar.addPermanentWidget(self._status_version)
        self.setStatusBar(self.status_bar)

        asset_store.ensure_loaded()
        if asset_store.has_assets():
            self.asset_label.setText("에셋: 로드됨")
        else:
            self.asset_label.setText("에셋: 기본 (PNG 없음)")

    def _build_menu(self) -> None:
        """메뉴 구성 / Build menu bar."""
        menu = self.menuBar()
        file_menu = menu.addMenu("파일")

        export_action = QAction("레이아웃보내기...", self)
        export_action.triggered.connect(self._export_layout)
        file_menu.addAction(export_action)

        import_action = QAction("레이아웃 가져오기...", self)
        import_action.triggered.connect(self._import_layout)
        file_menu.addAction(import_action)

        export_settings_action = QAction("설정보내기...", self)
        export_settings_action.triggered.connect(self._export_settings_bundle)
        file_menu.addAction(export_settings_action)

        import_settings_action = QAction("설정 가져오기...", self)
        import_settings_action.triggered.connect(self._import_settings_bundle)
        file_menu.addAction(import_settings_action)

        reset_action = QAction("레이아웃 초기화", self)
        reset_action.triggered.connect(self._reset_layout)
        file_menu.addAction(reset_action)

        file_menu.addSeparator()

        rag_action = QAction("지식 베이스 (RAG)...", self)
        rag_action.triggered.connect(self._open_rag_dialog)
        file_menu.addAction(rag_action)

        mcp_action = QAction("MCP 서버...", self)
        mcp_action.triggered.connect(self._open_mcp_dialog)
        file_menu.addAction(mcp_action)

        logs_action = QAction("Ollama Logs...", self)
        logs_action.triggered.connect(self._open_ollama_logs)
        file_menu.addAction(logs_action)

        mail_inbox_action = QAction("수신함 최신 메일 확인", self)
        mail_inbox_action.triggered.connect(self._check_latest_inbox_mail)
        file_menu.addAction(mail_inbox_action)
        self.mail_inbox_action = mail_inbox_action

        file_menu.addSeparator()
        quit_action = QAction("종료", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        edit_menu = menu.addMenu("편집")
        undo_action = QAction("실행 취소", self)
        undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        undo_action.triggered.connect(self._editor_undo)
        edit_menu.addAction(undo_action)

        redo_action = QAction("다시 실행", self)
        redo_action.setShortcut(QKeySequence.StandardKey.Redo)
        redo_action.triggered.connect(self._editor_redo)
        edit_menu.addAction(redo_action)

        help_menu = menu.addMenu("도움말")
        about_action = QAction(f"{APP_NAME} 정보...", self)
        about_action.triggered.connect(self._open_about)
        help_menu.addAction(about_action)
        app_logs_action = QAction("앱 로그 폴더 열기", self)
        app_logs_action.triggered.connect(self._open_app_logs)
        help_menu.addAction(app_logs_action)
        diagnostics_action = QAction("진단 번들 만들기...", self)
        diagnostics_action.triggered.connect(self._export_diagnostics_bundle)
        help_menu.addAction(diagnostics_action)
        # ⌘K는 QShortcut으로 등록 (중복 방지) / ⌘K via QShortcut only (avoid double-fire)
        palette_action = QAction("명령 팔레트… (⌘K)", self)
        palette_action.triggered.connect(self._open_command_palette)
        help_menu.addAction(palette_action)

    def _connect_signals(self) -> None:
        """시그널 연결 / Connect signals."""
        self.add_agent_btn.clicked.connect(self._on_add_agent)
        self.layout_btn.toggled.connect(self._toggle_layout_editor)
        self.seat_btn.clicked.connect(self._on_seat_assign)
        self.settings_btn.clicked.connect(self._open_settings)
        self.rag_btn.clicked.connect(self._open_rag_dialog)
        self.mcp_btn.clicked.connect(self._open_mcp_dialog)
        self.logs_btn.clicked.connect(self._open_ollama_logs)
        self.mail_inbox_btn.clicked.connect(self._check_latest_inbox_mail)

        self.layout_toolbar.tool_changed.connect(self._on_tool_changed)
        self.layout_toolbar.undo_clicked.connect(self._editor_undo)
        self.layout_toolbar.redo_clicked.connect(self._editor_redo)
        self.layout_toolbar.save_clicked.connect(self._editor_save)
        self.layout_toolbar.close_clicked.connect(lambda: self.layout_btn.setChecked(False))

        self.office_widget.agent_clicked.connect(self._on_agent_selected)
        self.office_widget.seat_clicked.connect(self._on_seat_clicked)
        self.office_widget.zoom_changed.connect(self._on_zoom_changed)
        self.office_widget.layout_edited.connect(self._on_layout_edited)

        self.unity_office_widget.agent_clicked.connect(self._on_unity_agent_selected)
        self.unity_office_widget.seat_assigned.connect(self._on_seat_clicked)
        self.unity_office_widget.zoom_changed.connect(self._on_zoom_changed)
        self.unity_office_widget.fallback_requested.connect(
            lambda: self.unity_mode_btn.setChecked(False)
        )

        self.chat_panel.message_sent.connect(self._on_message_sent)
        self.chat_panel.agent_switch_requested.connect(self._on_unity_agent_selected)

        self.agent_manager.agent_created.connect(self._on_agent_created)
        self.agent_manager.agent_removed.connect(self._on_agent_removed)
        self.agent_manager.agent_status_changed.connect(self._on_status_changed)
        self.agent_manager.agent_tool_started.connect(self._on_tool_started)
        self.agent_manager.agent_tool_started.connect(self.chat_panel.on_tool_started)
        self.agent_manager.agent_mcp_progress.connect(self.chat_panel.on_mcp_progress)
        self.agent_manager.agent_mcp_progress.connect(self._on_mcp_progress)
        self.agent_manager.agent_continue_available.connect(self.chat_panel.on_continue_available)
        self.agent_manager.agent_token_received.connect(self.chat_panel.on_token)
        self.agent_manager.agent_response_finished.connect(self._on_response_finished)
        self.agent_manager.agent_error.connect(self.chat_panel.on_error)
        self.agent_manager.agent_notice_posted.connect(self._on_agent_notice_posted)
        self.agent_manager.agents_restored.connect(self._on_agents_restored)
        self.rag_folder_watcher.watch_files_indexed.connect(self._on_watch_files_indexed)

    def keyPressEvent(self, event) -> None:
        """편집 단축키 / Editor keyboard shortcuts."""
        if self.layout_editor.active:
            if event.key() == Qt.Key.Key_Z and event.modifiers() & Qt.KeyboardModifier.MetaModifier:
                self._editor_undo()
                return
            if event.key() == Qt.Key.Key_Y and event.modifiers() & Qt.KeyboardModifier.MetaModifier:
                self._editor_redo()
                return
        super().keyPressEvent(event)

    def _restore_window_geometry(self) -> None:
        """윈도우 크기 복원 / Restore window geometry."""
        geo = self.config.window_geometry
        if geo:
            self.resize(geo.get("width", WINDOW_MIN_WIDTH), geo.get("height", WINDOW_MIN_HEIGHT))
            if "x" in geo and "y" in geo:
                self.move(geo["x"], geo["y"])
            return
        width, height = compute_default_window_size(
            self.office_state.layout,
            zoom=self.office_state.zoom,
        )
        self.resize(width, height)

    def _apply_default_splitter_sizes(self) -> None:
        """기본 스플리터 비율 적용 / Apply reference office:chat panel ratio."""
        if self.config.window_geometry:
            return
        office_w = WINDOW_DEFAULT_OFFICE_PANEL_WIDTH
        chat_w = max(
            CHAT_PANEL_MIN_WIDTH,
            WINDOW_DEFAULT_CHAT_PANEL_WIDTH,
            self.width() - office_w - WINDOW_SPLITTER_HANDLE_PX,
        )
        self._splitter.setSizes([office_w, chat_w])

    def _save_window_geometry(self) -> None:
        """윈도우 크기 저장 / Save window geometry."""
        self.config.window_geometry = {
            "x": self.x(),
            "y": self.y(),
            "width": self.width(),
            "height": self.height(),
        }
        self.config.zoom = self.office_state.zoom
        self.agent_manager.persist_all()
        self.config.save()

    def _toggle_unity_office(self, enabled: bool) -> None:
        """2D 픽셀 오피스 <-> Unity WebGL 전환 / Switch between 2D and Unity WebGL view."""
        self.office_stack.setCurrentIndex(1 if enabled else 0)
        if enabled:
            self.unity_office_widget.push_office_state()

    def closeEvent(self, event) -> None:
        """종료 시 저장 / Save on close."""
        if hasattr(self, "unity_office_widget"):
            self.unity_office_widget.shutdown()
        if self.layout_editor.dirty:
            reply = QMessageBox.question(
                self,
                "저장되지 않은 변경",
                "레이아웃 변경사항을 저장하시겠습니까?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if reply == QMessageBox.StandardButton.Save:
                self._editor_save()
            elif reply == QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
        self._save_window_geometry()
        if self._ollama_logs_dialog is not None:
            self._ollama_logs_dialog.close()
        self._stop_ollama_status_probe()
        self.chat_panel._stop_model_probe()
        self.rag_folder_watcher.shutdown()
        self.mail_inbox_watcher.shutdown()
        self.schedule_watcher.shutdown()
        self._shutdown_manual_mail_worker()
        self.agent_manager.stop_all_workers()
        self.agent_manager.drain_retained_workers()
        self.agent_manager.persist_all()
        try:
            from local_pixel_office.mcp.pool_manager import mcp_pool_manager

            mcp_pool_manager.shutdown()
        except Exception:
            logger.exception("MCP pool shutdown failed during window close")
        super().closeEvent(event)

    def _sync_office(self) -> None:
        """오피스 상태 동기화 / Sync office with agents."""
        seat_changes = self.office_state.sync_agents(self.agent_manager.agents)
        if seat_changes:
            self.agent_manager.persist_seat_assignments(seat_changes)
        self.office_widget.update()


def run_app() -> None:
    """앱 실행 / Run the application."""
    from local_pixel_office.instance_lock import try_acquire_app_lock
    from local_pixel_office.persistence import harden_app_data_permissions

    harden_app_data_permissions()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_NAME)
    app.setStyleSheet(APP_STYLESHEET)
    if not try_acquire_app_lock():
        QMessageBox.warning(
            None,
            "이미 실행 중",
            f"{APP_NAME}가 이미 실행 중입니다.\n"
            "동시에 두 개를 띄우면 RAG 인덱스가 손상될 수 있어 종료합니다.",
        )
        sys.exit(1)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
