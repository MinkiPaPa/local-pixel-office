"""설정 대화상자 / Settings dialog."""

from __future__ import annotations

import threading
import webbrowser
from pathlib import Path

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from local_pixel_office.agent_manager import AgentManager
from local_pixel_office.config import AppConfig
from local_pixel_office.constants import (
    DEFAULT_MAIL_CLIENT,
    DEFAULT_MAIL_WATCH_ENABLED,
    DEFAULT_MAIL_WATCH_INTERVAL_SEC,
    DEFAULT_OLLAMA_HOST,
    DEFAULT_OUTLOOK_GRAPH_CLIENT_ID,
    MAIL_CLIENT_LABELS,
    MAIL_CLIENT_MAIL_APP,
    MAIL_CLIENT_OUTLOOK,
    MAIL_WATCH_INTERVAL_MAX_SEC,
    MAIL_WATCH_INTERVAL_MIN_SEC,
    SETTINGS_DIALOG_MIN_WIDTH,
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
    make_status_label,
    make_two_column_body,
)
from local_pixel_office.gui.ollama_probe import (
    OllamaProbeWorker,
    finish_probe_worker,
    stop_probe_worker,
)
from local_pixel_office.gui.stepper_spin_box import StepperSpinBox
from local_pixel_office.mail.outlook_graph import (
    DeviceCodePrompt,
    clear_outlook_graph_token,
    get_outlook_graph_client_id,
    has_outlook_graph_token,
    is_outlook_graph_connected,
    poll_device_code_login,
    set_outlook_graph_client_id,
    start_device_code_login,
)
from local_pixel_office.ollama_client import OllamaClient
from local_pixel_office.ollama_host import validate_ollama_host


class _OutlookGraphLoginWorker(QThread):
    """Microsoft 디바이스 코드 로그인 워커 / Device-code OAuth worker."""

    prompt_ready = pyqtSignal(object)
    finished_ok = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("OutlookGraphLoginWorker")
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        """로그인 폴링 취소 / Request cooperative cancel of device-code poll."""
        self._cancel.set()

    def run(self) -> None:
        """디바이스 코드 발급 후 폴링 / Start device code then poll for token."""
        try:
            prompt = start_device_code_login()
            if self._cancel.is_set():
                raise RuntimeError("Microsoft 계정 로그인이 취소되었습니다.")
            self.prompt_ready.emit(prompt)
            poll_device_code_login(prompt, should_cancel=self._cancel.is_set)
            if self._cancel.is_set():
                raise RuntimeError("Microsoft 계정 로그인이 취소되었습니다.")
            self.finished_ok.emit()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class SettingsDialog(QDialog):
    """Ollama 및 앱 설정 / Ollama and app settings."""

    def __init__(
        self,
        config: AppConfig,
        agent_manager: AgentManager,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.agent_manager = agent_manager
        self._chat_models: list[str] = []
        # 모델명 → 체크박스 매핑 (행 전체 클릭 지원) / Model name -> checkbox map (full-row click support)
        self._model_checks: dict[str, QCheckBox] = {}
        self._initial_host = config.ollama_host or DEFAULT_OLLAMA_HOST
        self._initial_model = config.ollama_model
        self._initial_allowed_models = list(config.allowed_agent_models)
        self._initial_sound = config.sound_enabled
        self._initial_allow_remote = config.ollama_allow_remote
        self._initial_vscode_workspace = config.vscode_workspace
        self._initial_vscode_open_after_write = config.vscode_open_after_write
        self._initial_mail_client = config.mail_client or DEFAULT_MAIL_CLIENT
        self._initial_mail_watch_enabled = bool(config.mail_watch_enabled)
        self._initial_mail_watch_interval_sec = int(
            config.mail_watch_interval_sec or DEFAULT_MAIL_WATCH_INTERVAL_SEC
        )
        self._initial_outlook_graph_client_id = str(
            getattr(config, "outlook_graph_client_id", "") or ""
        )
        self._outlook_login_worker: _OutlookGraphLoginWorker | None = None
        self._ollama_probe_worker: OllamaProbeWorker | None = None
        configure_settings_dialog(
            self,
            object_name="settingsDialog",
            min_width=SETTINGS_DIALOG_MIN_WIDTH,
        )
        self.setWindowTitle("설정")

        root = QVBoxLayout(self)
        apply_dialog_layout_margins(root)
        body, left, right = make_two_column_body()

        ollama_card, ollama = make_settings_card("Ollama")
        ollama_form = QFormLayout()
        configure_form_layout(ollama_form)
        self.host_input = QLineEdit(config.ollama_host or DEFAULT_OLLAMA_HOST)
        ollama_form.addRow(make_form_label("Ollama 호스트:"), self.host_input)
        self.allow_remote_check = QCheckBox("원격 Ollama 호스트 허용 (LAN 등)")
        self.allow_remote_check.setChecked(config.ollama_allow_remote)
        self.allow_remote_check.setToolTip(
            "기본은 127.0.0.1 / localhost 만 허용합니다."
        )
        ollama_form.addRow("", self.allow_remote_check)
        test_row = QHBoxLayout()
        self.test_btn = QPushButton("연결 테스트")
        self.test_btn.clicked.connect(self._test_connection)
        test_row.addWidget(self.test_btn)
        self.conn_status = make_status_label("")
        test_row.addWidget(self.conn_status, stretch=1)
        ollama_form.addRow("", test_row)
        self.allowed_models_list = QListWidget()
        self.allowed_models_list.setMinimumHeight(120)
        self.allowed_models_list.setToolTip(
            "에이전트가 사용할 Ollama 채팅 모델을 선택합니다."
        )
        # 행 선택 하이라이트는 끄고, 체크박스 위젯으로만 상태를 표시 / Disable row selection; checkbox widgets show state
        self.allowed_models_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        ollama_form.addRow(make_form_label("에이전트 사용 모델:"), self.allowed_models_list)
        self.model_combo = QComboBox()
        self.model_combo.setToolTip("새 에이전트와 기본값으로 사용할 모델")
        self._apply_chat_models([])
        ollama_form.addRow(make_form_label("기본 모델:"), self.model_combo)
        QTimer.singleShot(0, self._start_ollama_probe)
        self.sound_check = QCheckBox("완료 알림음")
        self.sound_check.setChecked(config.sound_enabled)
        ollama_form.addRow("", self.sound_check)
        ollama.addLayout(ollama_form)
        left.addWidget(ollama_card)
        left.addStretch(1)

        vscode_card, vscode = make_settings_card("VS Code")
        vscode_form = QFormLayout()
        configure_form_layout(vscode_form)
        workspace_row = QHBoxLayout()
        self.vscode_workspace_input = QLineEdit(config.vscode_workspace or "")
        self.vscode_workspace_input.setPlaceholderText(
            "/Users/you/projects/my-app  (VS Code에서 연 폴더)"
        )
        workspace_row.addWidget(self.vscode_workspace_input, stretch=1)
        browse_btn = QPushButton("찾아보기")
        browse_btn.clicked.connect(self._browse_vscode_workspace)
        workspace_row.addWidget(browse_btn)
        vscode_form.addRow(make_form_label("워크스페이스:"), workspace_row)
        self.vscode_open_check = QCheckBox("코드 저장 후 VS Code에서 파일 열기")
        self.vscode_open_check.setChecked(config.vscode_open_after_write)
        vscode_form.addRow("", self.vscode_open_check)
        vscode.addLayout(vscode_form)
        right.addWidget(vscode_card)

        mail_card, mail = make_settings_card("메일")
        mail_form = QFormLayout()
        configure_form_layout(mail_form)
        self.mail_client_combo = QComboBox()
        self.mail_client_combo.addItem(
            MAIL_CLIENT_LABELS[MAIL_CLIENT_MAIL_APP],
            MAIL_CLIENT_MAIL_APP,
        )
        self.mail_client_combo.addItem(
            MAIL_CLIENT_LABELS[MAIL_CLIENT_OUTLOOK],
            MAIL_CLIENT_OUTLOOK,
        )
        mail_index = self.mail_client_combo.findData(
            config.mail_client or DEFAULT_MAIL_CLIENT
        )
        if mail_index >= 0:
            self.mail_client_combo.setCurrentIndex(mail_index)
        self.mail_client_combo.setToolTip(
            "MAIL 버튼·수신함 확인 시 사용할 메일 앱을 선택합니다."
        )
        self.mail_client_combo.currentIndexChanged.connect(
            self._sync_outlook_graph_controls
        )
        mail_form.addRow(make_form_label("메일 앱 (수신함):"), self.mail_client_combo)
        outlook_row = QHBoxLayout()
        self.outlook_graph_status = make_status_label("")
        outlook_row.addWidget(self.outlook_graph_status, stretch=1)
        self.outlook_connect_btn = QPushButton("Microsoft 계정 연결")
        self.outlook_connect_btn.clicked.connect(self._connect_outlook_graph)
        outlook_row.addWidget(self.outlook_connect_btn)
        self.outlook_disconnect_btn = QPushButton("연결 해제")
        self.outlook_disconnect_btn.clicked.connect(self._disconnect_outlook_graph)
        outlook_row.addWidget(self.outlook_disconnect_btn)
        mail_form.addRow(make_form_label("New Outlook:"), outlook_row)
        self.outlook_client_id_input = QLineEdit(
            str(getattr(config, "outlook_graph_client_id", "") or "")
        )
        self.outlook_client_id_input.setPlaceholderText(
            f"비우면 기본값 ({DEFAULT_OUTLOOK_GRAPH_CLIENT_ID[:8]}…)"
        )
        self.outlook_client_id_input.setToolTip(
            "자체 Entra(Azure AD) 앱의 Application (client) ID. "
            "비우면 기본 공개 클라이언트를 사용합니다. "
            "환경변수 OUTLOOK_GRAPH_CLIENT_ID 보다 설정값이 우선합니다."
        )
        mail_form.addRow(
            make_form_label("Graph Client ID:"),
            self.outlook_client_id_input,
        )
        self.mail_watch_check = QCheckBox("수신함 새 메일 자동 감시 (폴더 감시와 동일)")
        self.mail_watch_check.setChecked(
            bool(getattr(config, "mail_watch_enabled", DEFAULT_MAIL_WATCH_ENABLED))
        )
        self.mail_watch_check.setToolTip(
            "주기적으로 받은편지함을 확인해 새 메일이 오면 채팅창에 자동으로 안내합니다."
        )
        mail_form.addRow("", self.mail_watch_check)
        self.mail_watch_interval_spin = StepperSpinBox()
        self.mail_watch_interval_spin.setRange(
            MAIL_WATCH_INTERVAL_MIN_SEC,
            MAIL_WATCH_INTERVAL_MAX_SEC,
        )
        self.mail_watch_interval_spin.setValue(
            int(
                getattr(
                    config,
                    "mail_watch_interval_sec",
                    DEFAULT_MAIL_WATCH_INTERVAL_SEC,
                )
                or DEFAULT_MAIL_WATCH_INTERVAL_SEC
            )
        )
        mail_form.addRow(
            make_form_label("메일 감시 주기(초):"),
            self.mail_watch_interval_spin,
        )
        mail_form.addRow(
            "",
            make_hint_label(
                "Apple Mail·클래식 Outlook은 자동화로 읽고, New Outlook은 Microsoft 계정 연결이 필요합니다. "
                "시스템 설정 > 개인정보 보호 > 자동화에서 Mail/Outlook 제어를 허용하세요."
            ),
        )
        mail.addLayout(mail_form)
        right.addWidget(mail_card)
        right.addStretch(1)
        self._sync_outlook_graph_controls()

        root.addWidget(body, stretch=1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        localize_dialog_buttons(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        fit_settings_dialog_to_contents(self)

    def _selected_mail_client(self) -> str:
        """현재 선택 메일 앱 / Currently selected mail client id."""
        return str(self.mail_client_combo.currentData() or DEFAULT_MAIL_CLIENT)

    def _sync_outlook_graph_controls(self) -> None:
        """Outlook Graph 연결 UI 동기화 / Sync New Outlook Graph connect controls."""
        is_outlook = self._selected_mail_client() == MAIL_CLIENT_OUTLOOK
        self.outlook_graph_status.setVisible(is_outlook)
        self.outlook_connect_btn.setVisible(is_outlook)
        self.outlook_disconnect_btn.setVisible(is_outlook)
        if not is_outlook:
            return
        # 로그인 전에 입력값 반영 / Apply draft client id before connect/probe
        draft_id = self.outlook_client_id_input.text().strip()
        set_outlook_graph_client_id(draft_id or None)
        if not has_outlook_graph_token():
            self.outlook_graph_status.setText(
                '<span style="color:#FFB020">미연결 — New Outlook 메일 읽기에 필요</span>'
            )
            self.outlook_connect_btn.setEnabled(True)
            self.outlook_disconnect_btn.setEnabled(False)
            return
        # 토큰 유효성 probe (refresh 포함) / Validate token usability
        if is_outlook_graph_connected(validate=True):
            self.outlook_graph_status.setText(
                '<span style="color:#15E4BF">Microsoft 계정 연결됨 (New Outlook)</span>'
            )
            self.outlook_connect_btn.setEnabled(False)
            self.outlook_disconnect_btn.setEnabled(True)
        else:
            self.outlook_graph_status.setText(
                '<span style="color:#FFB020">재연결 필요 — 토큰이 만료되었거나 갱신에 실패했습니다</span>'
            )
            self.outlook_connect_btn.setEnabled(True)
            self.outlook_disconnect_btn.setEnabled(True)

    def _connect_outlook_graph(self) -> None:
        """Microsoft 디바이스 코드 로그인 시작 / Start Microsoft device-code login."""
        if self._outlook_login_worker and self._outlook_login_worker.isRunning():
            return
        # 연결 전 client_id 반영 / Apply client id before device-code flow
        set_outlook_graph_client_id(self.outlook_client_id_input.text().strip() or None)
        self.outlook_connect_btn.setEnabled(False)
        self.outlook_graph_status.setText(
            '<span style="color:#FFB020">로그인 코드 발급 중… '
            f"(client: {get_outlook_graph_client_id()[:8]}…)</span>"
        )
        # parent=None: 다이얼로그 destroy와 스레드 수명 분리 / Detach from dialog lifetime
        worker = _OutlookGraphLoginWorker(None)
        self._outlook_login_worker = worker
        worker.prompt_ready.connect(self._on_outlook_graph_prompt)
        worker.finished_ok.connect(self._on_outlook_graph_login_ok)
        worker.failed.connect(self._on_outlook_graph_login_failed)
        worker.finished.connect(self._on_outlook_graph_worker_finished)
        worker.start()

    def _stop_outlook_login_worker(self, *, wait_ms: int = 5_000) -> bool:
        """
        로그인 워커 취소·대기. 종료 가능하면 True.
        Cancel and wait for Outlook login worker; True if safe to close.
        """
        worker = self._outlook_login_worker
        if worker is None:
            return True
        if not worker.isRunning():
            self._outlook_login_worker = None
            worker.deleteLater()
            return True
        worker.request_cancel()
        if worker.wait(wait_ms):
            self._outlook_login_worker = None
            worker.deleteLater()
            return True
        # 아직 실행 중이면 참조 유지 (destroy 금지) / Keep ref; never destroy live QThread
        return False

    def _on_outlook_graph_prompt(self, prompt: object) -> None:
        """디바이스 코드 안내 / Show device-code instructions and open browser."""
        if not isinstance(prompt, DeviceCodePrompt):
            return
        try:
            webbrowser.open(prompt.verification_uri)
        except Exception:
            pass
        message = (
            "브라우저에서 Microsoft 계정으로 로그인한 뒤 아래 코드를 입력하세요.\n\n"
            f"코드: {prompt.user_code}\n"
            f"주소: {prompt.verification_uri}\n\n"
            "이 창을 닫지 말고 브라우저에서 승인을 완료하세요."
        )
        if prompt.message:
            message = f"{prompt.message}\n\n{message}"
        self.outlook_graph_status.setText(
            f'<span style="color:#FFB020">코드 입력 대기: {prompt.user_code}</span>'
        )
        QMessageBox.information(self, "Microsoft 계정 연결", message)

    def _on_outlook_graph_worker_finished(self) -> None:
        """로그인 워커 스레드 종료 후 정리 / Dispose Outlook login worker safely."""
        worker = self.sender()
        if isinstance(worker, _OutlookGraphLoginWorker):
            if self._outlook_login_worker is worker:
                self._outlook_login_worker = None
            if not worker.isRunning():
                worker.deleteLater()

    def _on_outlook_graph_login_ok(self) -> None:
        """로그인 성공 / Microsoft Graph login succeeded."""
        self._sync_outlook_graph_controls()
        QMessageBox.information(
            self,
            "Microsoft 계정 연결",
            "Microsoft 계정이 연결되었습니다.\n"
            "MAIL 버튼으로 New Outlook 받은편지함 최신 메일을 읽을 수 있습니다.",
        )

    def _on_outlook_graph_login_failed(self, error: str) -> None:
        """로그인 실패 / Microsoft Graph login failed."""
        self._sync_outlook_graph_controls()
        # 사용자 취소는 경고 대신 상태만 / Soft status for user cancel
        if "취소" in error:
            self.outlook_graph_status.setText(
                '<span style="color:#FFB020">로그인 취소됨</span>'
            )
            return
        QMessageBox.warning(
            self,
            "Microsoft 계정 연결",
            f"연결에 실패했습니다.\n{error}",
        )

    def _disconnect_outlook_graph(self) -> None:
        """Microsoft Graph 연결 해제 / Clear stored Graph token."""
        reply = QMessageBox.question(
            self,
            "연결 해제",
            "Microsoft 계정 연결을 해제할까요?\n"
            "New Outlook 메일 읽기가 중단됩니다.",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        clear_outlook_graph_token()
        self._sync_outlook_graph_controls()

    def _effective_allowed_models(self) -> set[str]:
        """현재 허용 모델 집합 / Allowed models from config or legacy fallback."""
        configured = {
            model.strip()
            for model in self.config.allowed_agent_models
            if model.strip()
        }
        if configured:
            return configured
        models = {self.config.ollama_model.strip()}
        for agent in self.agent_manager.agents.values():
            model = agent.model.strip()
            if model:
                models.add(model)
        return {model for model in models if model}

    def _checked_allowed_models(self) -> list[str]:
        """체크된 사용 모델 (목록 순서) / Checked models in list order."""
        return [model for model, box in self._model_checks.items() if box.isChecked()]

    def _refresh_default_model_combo(self) -> None:
        """기본 모델 콤보 갱신 / Refresh default model combo from checked models."""
        checked = self._checked_allowed_models()
        preferred = self.config.ollama_model
        current = self.model_combo.currentText().strip()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        if not checked:
            # 체크된 모델이 없으면 설치되지 않은 기본값을 보여주지 않고 안내만 표시
            # With nothing checked, show a hint instead of an unavailable default
            self.model_combo.addItem("사용 모델을 체크하세요")
            self.model_combo.setEnabled(False)
        else:
            self.model_combo.setEnabled(True)
            self.model_combo.addItems(checked)
            if current in checked:
                target = current
            elif preferred in checked:
                target = preferred
            else:
                target = checked[0]
            self.model_combo.setCurrentIndex(self.model_combo.findText(target))
        self.model_combo.blockSignals(False)

    def _refresh_models(self, client: OllamaClient | None = None) -> None:
        """하위 호환: 동기 새로고침 대신 워커 시작 / Compat shim → background probe."""
        del client  # unused; probe reads host from dialog fields
        self._start_ollama_probe()

    def _apply_chat_models(self, chat_models: list[str]) -> None:
        """모델 목록을 UI에 반영 (HTTP 없음) / Apply chat models to UI without network."""
        self._chat_models = list(chat_models)
        allowed = self._effective_allowed_models()
        # 목록이 비었으면 기본 모델 한 줄만 표시 / Show only the default model when the probe returned nothing
        names = list(chat_models) if chat_models else [self.config.ollama_model]

        # 기존 행·체크박스 정리 후 재구성 / Rebuild rows and checkboxes
        self._model_checks.clear()
        self.allowed_models_list.clear()
        for model in names:
            row = QListWidgetItem()
            box = QCheckBox(model)
            box.setChecked(model in allowed)
            self.allowed_models_list.addItem(row)
            self.allowed_models_list.setItemWidget(row, box)
            self._model_checks[model] = box

        # 체크된 모델이 하나도 없으면 기본 모델(없으면 첫 모델)을 자동 체크
        # Auto-check the default model (or the first one) when nothing is checked
        if names and not any(box.isChecked() for box in self._model_checks.values()):
            auto = self.config.ollama_model if self.config.ollama_model in self._model_checks else names[0]
            self._model_checks[auto].setChecked(True)

        # 신호는 모든 행 생성 후 연결 (중간 갱신 방지) / Connect signals after all rows exist
        for box in self._model_checks.values():
            box.toggled.connect(self._on_allowed_model_changed)
        self._refresh_default_model_combo()

    def _start_ollama_probe(self) -> None:
        """Ollama 연결·모델 목록 백그라운드 조회 / Start background Ollama probe."""
        if self._ollama_probe_worker is not None and self._ollama_probe_worker.isRunning():
            return
        try:
            host, error = validate_ollama_host(
                self.host_input.text(),
                allow_remote=self.allow_remote_check.isChecked(),
            )
        except Exception as exc:  # noqa: BLE001 - Qt slot must not raise
            self.conn_status.setText(
                f'<span style="color:#FF5353">호스트 검증 오류: {exc}</span>'
            )
            self._apply_chat_models([])
            return
        if error:
            self.conn_status.setText(f'<span style="color:#FF5353">{error}</span>')
            self._apply_chat_models([])
            return
        self.test_btn.setEnabled(False)
        self.conn_status.setText('<span style="color:#FFB020">연결 확인 중…</span>')
        worker = OllamaProbeWorker(
            host or DEFAULT_OLLAMA_HOST,
            allow_remote=self.allow_remote_check.isChecked(),
            parent=None,
        )
        self._ollama_probe_worker = worker
        worker.finished_ok.connect(self._on_ollama_probe_ok)
        worker.failed.connect(self._on_ollama_probe_failed)
        worker.finished.connect(self._on_ollama_probe_finished)
        worker.start()

    def _on_ollama_probe_ok(self, available: bool, models: object) -> None:
        """Ollama probe 성공 / Handle Ollama probe result."""
        self.test_btn.setEnabled(True)
        if available:
            self.conn_status.setText('<span style="color:#15E4BF">연결됨</span>')
            chat_models = models if isinstance(models, list) else []
            self._apply_chat_models([str(m) for m in chat_models])
        else:
            self.conn_status.setText('<span style="color:#FF5353">연결 실패</span>')

    def _on_ollama_probe_failed(self, error: str) -> None:
        """Ollama probe 예외 / Handle Ollama probe exception."""
        self.test_btn.setEnabled(True)
        self.conn_status.setText(
            f'<span style="color:#FF5353">연결 실패: {error}</span>'
        )

    def _on_ollama_probe_finished(self) -> None:
        """Ollama probe 스레드 종료 / Dispose Ollama probe worker."""
        worker = self.sender()
        if isinstance(worker, OllamaProbeWorker):
            if self._ollama_probe_worker is worker:
                self._ollama_probe_worker = None
            finish_probe_worker(worker)

    def _stop_ollama_probe_worker(self, *, wait_ms: int = WORKER_CANCEL_WAIT_MS) -> bool:
        """Ollama probe 대기 / Wait for Ollama probe worker to finish."""
        worker = self._ollama_probe_worker
        if worker is None:
            return True
        # 대화상자가 연 워커만 소유 — 종료 실패 시 참조 유지해 재시도 가능하게
        # Keep ownership on timeout so Accept/Reject can retry
        if worker.isRunning():
            worker.request_cancel()
            if wait_ms > 0:
                worker.wait(wait_ms)
        if worker.isRunning():
            return False
        self._ollama_probe_worker = None
        return stop_probe_worker(worker, wait_ms=0)

    def _on_allowed_model_changed(self, _checked: bool = False) -> None:
        """사용 모델 체크 변경 / Update default model choices when allowed set changes."""
        self._refresh_default_model_combo()

    def _test_connection(self) -> None:
        """Ollama 연결 테스트 (저장 없음) / Test Ollama without saving."""
        self._start_ollama_probe()

    def _browse_vscode_workspace(self) -> None:
        """VS Code 워크스페이스 폴더 선택 / Pick VS Code workspace folder."""
        start = self.vscode_workspace_input.text().strip() or str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "VS Code 워크스페이스 선택", start)
        if folder:
            self.vscode_workspace_input.setText(folder)

    def apply_settings(self) -> bool:
        """설정 적용 / Apply settings to config."""
        host, error = validate_ollama_host(
            self.host_input.text(),
            allow_remote=self.allow_remote_check.isChecked(),
        )
        if error:
            QMessageBox.warning(self, "Ollama 호스트", error)
            return False

        allowed_models = self._checked_allowed_models()
        if not allowed_models:
            QMessageBox.warning(
                self,
                "에이전트 사용 모델",
                "에이전트가 사용할 모델을 하나 이상 선택하세요.\n"
                "Ollama 연결 후 「연결 테스트」로 목록을 불러올 수 있습니다.",
            )
            return False

        default_model = self.model_combo.currentText().strip()
        if default_model not in allowed_models:
            QMessageBox.warning(
                self,
                "기본 모델",
                "기본 모델은 에이전트 사용 모델 목록에서 선택해야 합니다.",
            )
            return False

        self.config.ollama_host = host or DEFAULT_OLLAMA_HOST
        self.config.allowed_agent_models = allowed_models
        self.config.ollama_model = default_model
        self.config.sound_enabled = self.sound_check.isChecked()
        self.config.ollama_allow_remote = self.allow_remote_check.isChecked()
        workspace = self.vscode_workspace_input.text().strip()
        if workspace:
            workspace_path = Path(workspace).expanduser()
            if not workspace_path.is_dir():
                QMessageBox.warning(
                    self,
                    "VS Code 워크스페이스",
                    f"폴더를 찾을 수 없습니다:\n{workspace_path}",
                )
                return False
            self.config.vscode_workspace = str(workspace_path.resolve())
        else:
            self.config.vscode_workspace = ""
        self.config.vscode_open_after_write = self.vscode_open_check.isChecked()
        self.config.mail_client = str(
            self.mail_client_combo.currentData() or DEFAULT_MAIL_CLIENT
        )
        self.config.mail_watch_enabled = self.mail_watch_check.isChecked()
        self.config.mail_watch_interval_sec = int(self.mail_watch_interval_spin.value())
        self.config.outlook_graph_client_id = self.outlook_client_id_input.text().strip()
        set_outlook_graph_client_id(self.config.outlook_graph_client_id or None)
        self.agent_manager.update_ollama_host(self.config.ollama_host)
        self.agent_manager.update_allowed_agent_models(allowed_models)
        self.agent_manager.update_default_model(default_model)
        self.config.save()
        return True

    def accept(self) -> None:
        if not self._stop_outlook_login_worker():
            QMessageBox.warning(
                self,
                "Microsoft 계정 연결",
                "Microsoft 로그인 종료를 기다리는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            return
        if not self._stop_ollama_probe_worker():
            QMessageBox.warning(
                self,
                "Ollama 연결",
                "Ollama 연결 확인이 진행 중입니다.\n잠시 후 다시 시도하세요.",
            )
            return
        if self.apply_settings():
            super().accept()

    def reject(self) -> None:
        """취소 시 변경 폐기 / Discard unsaved settings."""
        if not self._stop_outlook_login_worker():
            QMessageBox.warning(
                self,
                "Microsoft 계정 연결",
                "Microsoft 로그인 종료를 기다리는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            return
        if not self._stop_ollama_probe_worker():
            QMessageBox.warning(
                self,
                "Ollama 연결",
                "Ollama 연결 확인이 진행 중입니다.\n잠시 후 다시 시도하세요.",
            )
            return
        self.config.ollama_host = self._initial_host
        self.config.ollama_model = self._initial_model
        self.config.allowed_agent_models = list(self._initial_allowed_models)
        self.config.sound_enabled = self._initial_sound
        self.config.ollama_allow_remote = self._initial_allow_remote
        self.config.vscode_workspace = self._initial_vscode_workspace
        self.config.vscode_open_after_write = self._initial_vscode_open_after_write
        self.config.mail_client = self._initial_mail_client
        self.config.mail_watch_enabled = self._initial_mail_watch_enabled
        self.config.mail_watch_interval_sec = self._initial_mail_watch_interval_sec
        self.config.outlook_graph_client_id = self._initial_outlook_graph_client_id
        set_outlook_graph_client_id(self._initial_outlook_graph_client_id or None)
        self.agent_manager.client = OllamaClient(
            self._initial_host,
            allow_remote=self._initial_allow_remote,
        )
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        """닫기 시 로그인 워커 안전 종료 / Stop Outlook login worker before destroy."""
        if not self._stop_outlook_login_worker():
            QMessageBox.warning(
                self,
                "Microsoft 계정 연결",
                "Microsoft 로그인 종료를 기다리는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            event.ignore()
            return
        if not self._stop_ollama_probe_worker():
            QMessageBox.warning(
                self,
                "Ollama 연결",
                "Ollama 연결 확인이 진행 중입니다.\n잠시 후 다시 시도하세요.",
            )
            event.ignore()
            return
        super().closeEvent(event)
