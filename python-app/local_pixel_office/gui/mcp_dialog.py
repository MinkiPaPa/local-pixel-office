"""MCP 서버 설정 UI / MCP server settings dialog."""

from __future__ import annotations

import asyncio
import copy
import threading
from dataclasses import replace

import requests
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from local_pixel_office.config import AppConfig
from local_pixel_office.constants import (
    MCP_CHAT_TIMEOUT_MAX_SEC,
    MCP_CHAT_TIMEOUT_MIN_SEC,
    MCP_DIALOG_MIN_WIDTH,
    MCP_JAMF_PRO_SERVER_ID,
    MCP_SERVER_LIST_HEIGHT_PX,
    MCP_STATUS_LOG_MAX_HEIGHT_PX,
    MCP_TERMINAL_SERVER_ID,
    MCP_TOOL_ROUNDS_MAX,
    MCP_TOOL_ROUNDS_MIN,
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
from local_pixel_office.gui.stepper_spin_box import StepperSpinBox
from local_pixel_office.jamf_pro.client import jamf_pro_test_login
from local_pixel_office.jamf_pro.credentials import (
    clear_jamf_pro_password,
    get_jamf_pro_password,
    has_jamf_pro_password,
    set_jamf_pro_password,
)
from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url
from local_pixel_office.mcp.config_store import (
    McpServerConfig,
    enabled_servers,
    load_mcp_servers,
    mcp_servers_file_is_corrupt,
    sanitize_server_warnings,
    save_mcp_servers,
)
from local_pixel_office.mcp.errors import clamp_mcp_chat_timeout_sec, clamp_mcp_max_tool_rounds
from local_pixel_office.mcp.registry import connect_and_list_tools, safe_close_pool


def _format_tool_test_result(tool_names: list[str]) -> str:
    """연결 테스트 결과 포맷 / Format MCP connection test output."""
    if not tool_names:
        return "연결 성공 · tools 0개"
    lines = [f"연결 성공 · tools {len(tool_names)}개"]
    lines.extend(sorted(tool_names))
    return "\n".join(lines)


class _McpTestWorker(QThread):
    """MCP 연결 테스트 워커 / Background MCP connection test."""

    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, servers: list[McpServerConfig]) -> None:
        super().__init__()
        self.servers = servers
        self._cancel = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[str] | None = None

    def request_cancel(self) -> None:
        """연결 테스트 취소 / Cancel the in-flight MCP connection test."""
        self._cancel.set()
        loop = self._loop
        task = self._task
        if loop is None or task is None:
            return

        def _cancel_task() -> None:
            if not task.done():
                task.cancel()

        try:
            loop.call_soon_threadsafe(_cancel_task)
        except RuntimeError:
            pass

    def run(self) -> None:
        """연결 테스트 실행 / Run connection test."""
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:

            async def _runner() -> str:
                self._task = asyncio.current_task()
                return await self._test()

            result = loop.run_until_complete(_runner())
            if not self._cancel.is_set():
                self.finished_ok.emit(result)
        except asyncio.CancelledError:
            return
        except Exception as exc:  # noqa: BLE001
            if not self._cancel.is_set():
                self.failed.emit(str(exc))
        finally:
            self._task = None
            try:
                loop.close()
            except Exception:
                pass
            self._loop = None

    async def _test(self) -> str:
        """서버 연결 및 tool 목록 조회 / Connect and list tools."""
        pool, tools, _routes = await connect_and_list_tools(self.servers)
        try:
            names = [tool["function"]["name"] for tool in tools]
            return _format_tool_test_result(names)
        finally:
            await safe_close_pool(pool)


class _JamfLoginWorker(QThread):
    """Jamf Pro 로그인 테스트 워커 / Background Jamf Pro credential test."""

    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, url: str, username: str, password: str) -> None:
        super().__init__()
        self.url = url
        self.username = username
        self.password = password
        self._cancel = threading.Event()
        self._session = requests.Session()

    def request_cancel(self) -> None:
        """로그인 테스트 HTTP 중단 / Abort the in-flight Jamf login HTTP request."""
        self._cancel.set()
        self._session.close()

    def run(self) -> None:
        """로그인 테스트 실행 / Run Jamf Pro login test."""
        try:
            result = jamf_pro_test_login(
                self.url,
                self.username,
                self.password,
                session=self._session,
            )
            if self._cancel.is_set():
                return
            if result.startswith("Error:"):
                self.failed.emit(result)
                return
            self.finished_ok.emit(result)
        except Exception as exc:  # noqa: BLE001
            if not self._cancel.is_set():
                self.failed.emit(str(exc))
        finally:
            self._session.close()


class McpDialog(QDialog):
    """MCP 설정 / MCP settings dialog."""

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self._servers = load_mcp_servers()
        if mcp_servers_file_is_corrupt():
            QMessageBox.warning(
                self,
                "MCP 설정",
                "MCP 서버 설정 파일이 손상되어 기본값을 표시합니다.\n"
                "확인을 누르면 복구 저장하고, 취소하면 손상 파일을 유지합니다.",
            )
        self._initial_mcp_enabled = config.mcp_enabled
        self._initial_servers = copy.deepcopy(self._servers)
        self._initial_mcp_terminal_risk_ack = bool(config.mcp_terminal_risk_ack)
        self._initial_mcp_terminal_allow_interpreters = bool(
            config.mcp_terminal_allow_interpreters
        )
        self._initial_mcp_terminal_confirm_each = bool(config.mcp_terminal_confirm_each)
        self._initial_mcp_tool_confirm_writes = bool(config.mcp_tool_confirm_writes)
        self._initial_schedule_enabled = bool(config.schedule_enabled)
        self._initial_schedule_interval_sec = int(config.schedule_interval_sec)
        self._initial_schedule_jobs = list(config.schedule_jobs or [])
        self._initial_jamf_pro_ack = bool(config.jamf_pro_ack)
        self._initial_jamf_pro_url = str(config.jamf_pro_url or "")
        self._initial_jamf_pro_username = str(config.jamf_pro_username or "")
        self._initial_mcp_max_tool_rounds = int(config.mcp_max_tool_rounds)
        self._initial_mcp_chat_timeout_sec = float(config.mcp_chat_timeout_sec)
        self._worker: _McpTestWorker | None = None
        self._jamf_worker: _JamfLoginWorker | None = None

        configure_settings_dialog(
            self,
            object_name="mcpDialog",
            min_width=MCP_DIALOG_MIN_WIDTH,
        )
        self.setWindowTitle("MCP 서버")

        root = QVBoxLayout(self)
        apply_dialog_layout_margins(root)
        body, left, right = make_two_column_body()

        general_card, general = make_settings_card("일반")
        self.enabled_check = QCheckBox("채팅 시 MCP 도구 사용")
        self.enabled_check.setChecked(config.mcp_enabled)
        general.addWidget(self.enabled_check)
        general_hint = make_hint_label(
            "로컬 macOS MCP와 허용된 원격 문서 MCP를 채팅에 연결합니다. "
            "Jamf 문서 MCP는 공개 API 검색용이며 기기 관리 API가 아닙니다."
        )
        general_hint.setToolTip(
            "터미널 MCP는 사용자 권한으로 allowlist된 명령을 실행합니다. "
            "Jamf Platform API MCP는 developer.jamf.com 공개 문서 검색용입니다."
        )
        general.addWidget(general_hint)
        left.addWidget(general_card)

        consent_card, consent = make_settings_card("보안 동의")
        self.terminal_risk_check = QCheckBox(
            "터미널 MCP 고위험 기능을 이해했으며 사용에 동의합니다"
        )
        self.terminal_risk_check.setChecked(bool(config.mcp_terminal_risk_ack))
        self.terminal_risk_check.setToolTip(
            "동의 전에는 터미널 도구가 스키마·호출에서 제외됩니다. "
            "동의 후 워크스페이스에서 git·brew·npm·pip가 실행될 수 있습니다. "
            "rm·find, 셸 파이프/리다이렉트, python -c/node -e, 앱 데이터 경로는 차단됩니다. "
            "실행 기록은 ~/.local-pixel-office/mcp/terminal_audit.jsonl 에 남습니다."
        )
        consent.addWidget(self.terminal_risk_check)
        consent.addWidget(
            make_hint_label("동의 전에는 터미널 도구가 숨겨집니다. 신뢰할 로컬 환경에서만 켜세요.")
        )
        self.terminal_confirm_check = QCheckBox(
            "터미널 명령을 실행하기 전에 매번 확인합니다 (권장)"
        )
        self.terminal_confirm_check.setChecked(bool(config.mcp_terminal_confirm_each))
        self.terminal_confirm_check.setToolTip(
            "켜면 run_command / run_in_terminal 호출마다 Yes/No 다이얼로그가 뜹니다."
        )
        consent.addWidget(self.terminal_confirm_check)
        self.tool_confirm_writes_check = QCheckBox(
            "Excel·VS Code 쓰기 도구도 실행 전에 확인합니다 (권장)"
        )
        self.tool_confirm_writes_check.setChecked(bool(config.mcp_tool_confirm_writes))
        self.tool_confirm_writes_check.setToolTip(
            "write_file/edit_file, create_workbook/write_cell/write_rows 호출 전 Confirm."
        )
        consent.addWidget(self.tool_confirm_writes_check)
        self.interpreter_opt_in_check = QCheckBox(
            "python/node/ruby 등 인터프리터 실행을 허용합니다 (별도 고위험)"
        )
        self.interpreter_opt_in_check.setChecked(
            bool(config.mcp_terminal_risk_ack and config.mcp_terminal_allow_interpreters)
        )
        consent.addWidget(self.interpreter_opt_in_check)
        consent.addWidget(
            make_hint_label("기본값은 차단입니다. 워크스페이스 스크립트가 필요할 때만 켜세요.")
        )
        self.terminal_trust_label = make_hint_label("")
        consent.addWidget(self.terminal_trust_label)
        audit_row = QHBoxLayout()
        audit_row.setContentsMargins(0, 4, 0, 0)
        self.audit_preview_btn = QPushButton("감사 로그 보기…")
        self.audit_preview_btn.setAutoDefault(False)
        self.audit_preview_btn.setToolTip("최근 allowed/denied/run/completed 기록을 미리봅니다")
        self.audit_preview_btn.clicked.connect(self._open_terminal_audit_preview)
        audit_row.addWidget(self.audit_preview_btn)
        self.audit_open_btn = QPushButton("파일로 열기")
        self.audit_open_btn.setAutoDefault(False)
        self.audit_open_btn.setToolTip("~/.local-pixel-office/mcp/terminal_audit.jsonl")
        self.audit_open_btn.clicked.connect(self._open_terminal_audit_log)
        audit_row.addWidget(self.audit_open_btn)
        audit_row.addStretch()
        consent.addLayout(audit_row)
        consent.addWidget(
            make_hint_label(
                "감사 로그에는 명령·cwd·종료코드·Confirm 결과만 기록되며 "
                "stdout/stderr는 저장하지 않습니다."
            )
        )
        self._refresh_terminal_trust_label()
        self.terminal_risk_check.toggled.connect(self._refresh_terminal_trust_label)
        self.terminal_confirm_check.toggled.connect(self._refresh_terminal_trust_label)
        self.interpreter_opt_in_check.toggled.connect(self._refresh_terminal_trust_label)
        self.jamf_ack_check = QCheckBox(
            "Jamf Pro 인스턴스에 읽기 전용으로 연결하는 것을 이해했으며 동의합니다"
        )
        self.jamf_ack_check.setChecked(bool(config.jamf_pro_ack))
        consent.addWidget(self.jamf_ack_check)
        consent.addWidget(
            make_hint_label(
                "Classic API GET만 사용합니다. 비밀번호는 Keychain에만 저장됩니다."
            )
        )
        self.terminal_risk_check.toggled.connect(self._sync_interpreter_opt_in)
        self._sync_interpreter_opt_in(self.terminal_risk_check.isChecked())
        left.addWidget(consent_card)

        jamf_card, jamf = make_settings_card("Jamf Pro")
        jamf_form = QFormLayout()
        configure_form_layout(jamf_form)
        self.jamf_url_input = QLineEdit()
        self.jamf_url_input.setPlaceholderText("https://company.jamfcloud.com")
        self.jamf_url_input.setText(str(config.jamf_pro_url or ""))
        jamf_form.addRow(make_form_label("Jamf Pro URL:"), self.jamf_url_input)
        self.jamf_user_input = QLineEdit()
        self.jamf_user_input.setPlaceholderText("API 계정")
        self.jamf_user_input.setText(str(config.jamf_pro_username or ""))
        jamf_form.addRow(make_form_label("사용자 이름:"), self.jamf_user_input)
        self.jamf_password_input = QLineEdit()
        self.jamf_password_input.setEchoMode(QLineEdit.EchoMode.Password)
        # 폼 URL에 바인딩된 비밀만 "유지"로 표시 / Only treat password as saved for this form URL
        initial_jamf_url, _initial_url_error = validate_jamf_pro_url(
            str(config.jamf_pro_url or "")
        )
        if initial_jamf_url and has_jamf_pro_password(for_url=initial_jamf_url):
            self.jamf_password_input.setPlaceholderText("저장된 비밀번호 유지")
        else:
            self.jamf_password_input.setPlaceholderText("Keychain에 저장할 비밀번호")
        jamf_form.addRow(make_form_label("비밀번호:"), self.jamf_password_input)
        jamf.addLayout(jamf_form)
        jamf_btn_row = QHBoxLayout()
        jamf_btn_row.setContentsMargins(0, 4, 0, 0)
        self.jamf_test_btn = QPushButton("Jamf Pro 로그인 테스트")
        self.jamf_test_btn.setAutoDefault(False)
        self.jamf_test_btn.clicked.connect(self._test_jamf_login)
        jamf_btn_row.addWidget(self.jamf_test_btn)
        self.jamf_clear_btn = QPushButton("자격증명 삭제")
        self.jamf_clear_btn.setAutoDefault(False)
        self.jamf_clear_btn.clicked.connect(self._clear_jamf_credentials)
        jamf_btn_row.addWidget(self.jamf_clear_btn)
        jamf_btn_row.addStretch()
        jamf.addLayout(jamf_btn_row)
        self.jamf_status_label = make_status_label()
        jamf.addWidget(self.jamf_status_label)
        # 입력 변화에 연결 상태 갱신 / Refresh readiness when form fields change
        self.jamf_url_input.textChanged.connect(self._refresh_jamf_connection_status)
        self.jamf_user_input.textChanged.connect(self._refresh_jamf_connection_status)
        self.jamf_password_input.textChanged.connect(self._refresh_jamf_connection_status)
        self.jamf_ack_check.toggled.connect(self._refresh_jamf_connection_status)
        self._refresh_jamf_connection_status()
        left.addWidget(jamf_card)

        limits_card, limits = make_settings_card("실행 제한")
        limits_row = QHBoxLayout()
        limits_row.setSpacing(16)
        tool_col = QVBoxLayout()
        tool_col.setSpacing(4)
        tool_col.addWidget(make_form_label("최대 tool 호출:"))
        self.tool_rounds_spin = StepperSpinBox()
        self.tool_rounds_spin.setRange(MCP_TOOL_ROUNDS_MIN, MCP_TOOL_ROUNDS_MAX)
        self.tool_rounds_spin.setValue(int(config.mcp_max_tool_rounds))
        tool_col.addWidget(self.tool_rounds_spin, alignment=Qt.AlignmentFlag.AlignLeft)
        limits_row.addLayout(tool_col)
        timeout_col = QVBoxLayout()
        timeout_col.setSpacing(4)
        timeout_col.addWidget(make_form_label("채팅 시간 (분):"))
        self.chat_timeout_spin = StepperSpinBox()
        min_minutes = max(2, int(MCP_CHAT_TIMEOUT_MIN_SEC // 60))
        max_minutes = max(min_minutes, int(MCP_CHAT_TIMEOUT_MAX_SEC // 60))
        self.chat_timeout_spin.setRange(min_minutes, max_minutes)
        self.chat_timeout_spin.setValue(
            max(min_minutes, int(round(config.mcp_chat_timeout_sec / 60)))
        )
        timeout_col.addWidget(self.chat_timeout_spin, alignment=Qt.AlignmentFlag.AlignLeft)
        limits_row.addLayout(timeout_col)
        limits_row.addStretch()
        limits.addLayout(limits_row)
        limits.addWidget(
            make_hint_label("여러 파일을 고칠 때는 횟수·시간을 늘리세요. 제한 시 이어서 요청하면 됩니다.")
        )
        left.addWidget(limits_card)

        schedule_card, schedule = make_settings_card("스케줄 자동화")
        self.schedule_enabled_check = QCheckBox("예약 작업을 주기적으로 실행합니다")
        self.schedule_enabled_check.setChecked(bool(config.schedule_enabled))
        schedule.addWidget(self.schedule_enabled_check)
        schedule.addWidget(
            make_hint_label(
                "최고 직급 대기 에이전트에게 Jamf OS 요약 / RAG 리포트를 보냅니다."
            )
        )
        interval_row = QHBoxLayout()
        interval_row.addWidget(make_form_label("주기(초):"))
        self.schedule_interval_spin = StepperSpinBox()
        from local_pixel_office.constants import (
            SCHEDULE_INTERVAL_MAX_SEC,
            SCHEDULE_INTERVAL_MIN_SEC,
        )

        self.schedule_interval_spin.setRange(
            SCHEDULE_INTERVAL_MIN_SEC, SCHEDULE_INTERVAL_MAX_SEC
        )
        self.schedule_interval_spin.setSingleStep(300)
        self.schedule_interval_spin.setValue(int(config.schedule_interval_sec))
        interval_row.addWidget(self.schedule_interval_spin)
        interval_row.addStretch()
        schedule.addLayout(interval_row)
        self.schedule_jamf_check = QCheckBox("Jamf OS 요약 (jamf_os_summary)")
        self.schedule_rag_check = QCheckBox("RAG 문서 리포트 (rag_report)")
        jobs = {str(job).strip() for job in (config.schedule_jobs or [])}
        self.schedule_jamf_check.setChecked("jamf_os_summary" in jobs)
        self.schedule_rag_check.setChecked("rag_report" in jobs)
        schedule.addWidget(self.schedule_jamf_check)
        schedule.addWidget(self.schedule_rag_check)
        left.addWidget(schedule_card)
        left.addStretch(1)

        servers_card, servers = make_settings_card("활성 MCP 서버", expanding=True)
        self.server_list = QListWidget()
        self.server_list.setMinimumHeight(MCP_SERVER_LIST_HEIGHT_PX)
        self.server_list.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        servers.addWidget(self.server_list, stretch=1)
        server_btn_row = QHBoxLayout()
        self.test_btn = QPushButton("연결 테스트")
        self.test_btn.setAutoDefault(False)
        self.test_btn.clicked.connect(self._test_connection)
        server_btn_row.addWidget(self.test_btn)
        server_btn_row.addStretch()
        servers.addLayout(server_btn_row)
        right.addWidget(servers_card, stretch=1)

        status_card, status = make_settings_card("상태")
        self.status_log = QPlainTextEdit()
        self.status_log.setObjectName("statusLog")
        self.status_log.setReadOnly(True)
        self.status_log.setMinimumHeight(72)
        self.status_log.setMaximumHeight(MCP_STATUS_LOG_MAX_HEIGHT_PX)
        self.status_log.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        status.addWidget(self.status_log)
        right.addWidget(status_card)

        root.addWidget(body, stretch=1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        localize_dialog_buttons(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._refresh_servers()
        fit_settings_dialog_to_contents(self)

    def _set_status_text(self, text: str) -> None:
        """상태 로그 갱신 / Update status log text."""
        self.status_log.setPlainText(text)

    def _form_jamf_url(self) -> str:
        """폼의 검증된 Jamf URL / Validated Jamf Pro URL from the form."""
        cleaned, error = validate_jamf_pro_url(self.jamf_url_input.text().strip())
        if error or not cleaned:
            return ""
        return cleaned

    def _jamf_password_ready_for_form(self) -> bool:
        """
        폼 기준 비밀번호 준비 여부.
        Whether typed or Keychain password is ready for the form URL.
        """
        if self.jamf_password_input.text().strip():
            return True
        form_url = self._form_jamf_url()
        if not form_url:
            return False
        return has_jamf_pro_password(for_url=form_url)

    def _refresh_jamf_connection_status(self) -> None:
        """Jamf 연결 준비 상태 표시 / Show Jamf Pro connection readiness."""
        if not hasattr(self, "jamf_status_label"):
            return
        form_url = self._form_jamf_url()
        username = self.jamf_user_input.text().strip()
        ack = self.jamf_ack_check.isChecked()
        password_ready = self._jamf_password_ready_for_form()
        if ack and form_url and username and password_ready:
            self.jamf_status_label.setText(
                "연결 준비됨 · URL·계정·Keychain 비밀번호가 일치합니다"
            )
            return
        missing: list[str] = []
        if not ack:
            missing.append("읽기 전용 동의")
        if not form_url:
            missing.append("유효한 URL")
        if not username:
            missing.append("사용자 이름")
        if not password_ready:
            missing.append("비밀번호")
        self.jamf_status_label.setText("연결 미완료 · " + ", ".join(missing) + " 필요")

    def _refresh_servers(self) -> None:
        """서버 목록 갱신 / Refresh server list."""
        self.server_list.clear()
        for server in self._servers:
            suffix = "  · 원격 문서" if server.is_remote() else ""
            item = QListWidgetItem(f"{server.display_name()}  [{server.id}]{suffix}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if server.enabled else Qt.CheckState.Unchecked
            )
            item.setData(Qt.ItemDataRole.UserRole, server.id)
            self.server_list.addItem(item)
        enabled = enabled_servers(self._servers)
        warnings = sanitize_server_warnings(self._servers)
        status = f"등록된 서버 {len(self._servers)}개 · 활성 {len(enabled)}개"
        if warnings:
            status += "\n⚠ " + "; ".join(warnings)
        self._set_status_text(status)

    def _apply_server_enabled_states(self) -> None:
        """체크박스 상태를 설정에 반영 / Apply list check states to config."""
        enabled_ids: set[str] = set()
        for index in range(self.server_list.count()):
            item = self.server_list.item(index)
            if item is None:
                continue
            server_id = str(item.data(Qt.ItemDataRole.UserRole))
            if item.checkState() == Qt.CheckState.Checked:
                enabled_ids.add(server_id)
        for server in self._servers:
            server.enabled = server.id in enabled_ids

    def _collect_form_state(self) -> tuple[bool, list[McpServerConfig]]:
        """폼 상태 수집 (저장 없음) / Read form state without persisting."""
        self._apply_server_enabled_states()
        return self.enabled_check.isChecked(), copy.deepcopy(self._servers)

    def _set_busy(self, busy: bool) -> None:
        """테스트 중 UI 잠금 / Lock UI while testing."""
        self.test_btn.setEnabled(not busy)
        self.server_list.setEnabled(not busy)
        jamf_busy = self._jamf_worker is not None and self._jamf_worker.isRunning()
        self.jamf_test_btn.setEnabled(not busy and not jamf_busy)
        self.jamf_clear_btn.setEnabled(not busy and not jamf_busy)

    def _resolve_jamf_test_password(self) -> str | None:
        """테스트용 비밀번호 (입력 또는 저장분) / Password from field or Keychain."""
        typed = self.jamf_password_input.text()
        if typed:
            return typed
        form_url = self._form_jamf_url()
        if not form_url:
            return None
        # 폼 URL에 바인딩된 Keychain만 사용 / Only reuse password bound to the form URL
        stored = get_jamf_pro_password(for_url=form_url)
        return stored if stored else None

    def _test_jamf_login(self) -> None:
        """Jamf Pro 로그인 테스트 / Test Jamf Pro credentials without saving."""
        cleaned = self._form_jamf_url()
        if not cleaned:
            _, error = validate_jamf_pro_url(self.jamf_url_input.text().strip())
            QMessageBox.warning(self, "Jamf Pro", error or "URL이 올바르지 않습니다.")
            return
        username = self.jamf_user_input.text().strip()
        password = self._resolve_jamf_test_password()
        if not username or not password:
            QMessageBox.warning(
                self,
                "Jamf Pro",
                "사용자 이름과 비밀번호를 입력하세요.\n"
                "이미 저장한 비밀번호가 있으면 비밀번호 칸을 비워 둘 수 있습니다.",
            )
            return
        if self._jamf_worker and self._jamf_worker.isRunning():
            return
        self.jamf_test_btn.setEnabled(False)
        self.jamf_clear_btn.setEnabled(False)
        self._set_status_text("Jamf Pro 로그인 테스트 중...")
        self._jamf_worker = _JamfLoginWorker(cleaned, username, password)
        self._jamf_worker.finished_ok.connect(self._on_jamf_test_ok)
        self._jamf_worker.failed.connect(self._on_jamf_test_failed)
        self._jamf_worker.finished.connect(self._on_jamf_worker_finished)
        self._jamf_worker.start()

    def _on_jamf_worker_finished(self) -> None:
        """Jamf 테스트 스레드 종료 정리 / Dispose Jamf login worker after exit."""
        worker = self.sender()
        if isinstance(worker, _JamfLoginWorker):
            if self._jamf_worker is worker:
                self._jamf_worker = None
            worker.deleteLater()
        self.jamf_test_btn.setEnabled(True)
        self.jamf_clear_btn.setEnabled(True)

    def _sync_jamf_connection_to_config(self, *, cleaned_url: str) -> None:
        """
        로그인 성공 시 URL·계정을 즉시 저장해 Keychain 바인딩과 설정을 맞춤.
        Persist URL/username on login success so Keychain origin matches config.
        """
        username = self.jamf_user_input.text().strip()
        self.config.jamf_pro_url = cleaned_url
        self.config.jamf_pro_username = username
        # 취소 시에도 로그인 성공으로 확정된 연결 정보는 유지
        # Keep connection fields after Cancel once login test succeeded
        self._initial_jamf_pro_url = cleaned_url
        self._initial_jamf_pro_username = username
        self.config.save()

    def _on_jamf_test_ok(self, message: str) -> None:
        """Jamf 로그인 성공 / Handle successful Jamf Pro login test."""
        typed_password = self.jamf_password_input.text().strip()
        cleaned_url = self._form_jamf_url()
        saved = False
        if typed_password and cleaned_url:
            # 로그인 테스트 성공 시 Keychain 저장 / Persist password after successful login test
            saved = set_jamf_pro_password(typed_password, bound_url=cleaned_url)
            if saved:
                self.jamf_password_input.clear()
                self.jamf_password_input.setPlaceholderText("저장된 비밀번호 유지")
        if cleaned_url:
            # URL·계정은 즉시 저장해 재실행/확인 시 연결 상태 유지
            # Save URL/username immediately so readiness survives reopen/OK
            self._sync_jamf_connection_to_config(cleaned_url=cleaned_url)
        if saved or typed_password or cleaned_url:
            from local_pixel_office.mcp.pool_manager import mcp_pool_manager

            mcp_pool_manager.invalidate(wait=False)
        self._refresh_jamf_connection_status()
        self._set_status_text(message)
        saved_note = (
            "\n\n비밀번호를 Keychain에 저장했습니다."
            if saved
            else "\n\n저장된 비밀번호로 인증되었습니다."
        )
        QMessageBox.information(
            self,
            "Jamf Pro",
            "로그인 테스트에 성공했습니다." + saved_note,
        )

    def _on_jamf_test_failed(self, error: str) -> None:
        """Jamf 로그인 실패 / Handle failed Jamf Pro login test."""
        self._set_status_text("Jamf Pro 로그인 실패")
        self._refresh_jamf_connection_status()
        QMessageBox.critical(self, "Jamf Pro", error)

    def _clear_jamf_credentials(self) -> None:
        """저장된 Jamf 비밀번호 삭제 / Clear stored Jamf Pro password."""
        confirm = QMessageBox.question(
            self,
            "Jamf Pro",
            "저장된 Jamf Pro 비밀번호를 삭제할까요?",
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        clear_jamf_pro_password()
        self.jamf_password_input.clear()
        self.jamf_password_input.setPlaceholderText("Keychain에 저장할 비밀번호")
        from local_pixel_office.mcp.pool_manager import mcp_pool_manager

        mcp_pool_manager.invalidate(wait=False)
        self._refresh_jamf_connection_status()
        self._set_status_text("Jamf Pro 비밀번호를 삭제했습니다.")
    def _stop_jamf_worker(self, *, wait_ms: int = WORKER_CANCEL_WAIT_MS) -> bool:
        """Jamf 테스트 워커 안전 종료 / Stop Jamf login worker before dialog destroy."""
        worker = self._jamf_worker
        if worker is None:
            return True
        if not worker.isRunning():
            self._jamf_worker = None
            return True
        worker.request_cancel()
        if not worker.wait(wait_ms):
            return False
        self._jamf_worker = None
        return True

    def _stop_background_workers(self, *, wait_ms: int = WORKER_CANCEL_WAIT_MS) -> bool:
        """대화상자 워커 모두 대기 / Wait for MCP and Jamf test workers."""
        return self._stop_test_worker(wait_ms=wait_ms) and self._stop_jamf_worker(
            wait_ms=wait_ms
        )

    def _test_connection(self) -> None:
        """MCP 연결 테스트 / Test MCP server connections."""
        _enabled, servers = self._collect_form_state()
        test_servers = enabled_servers(servers)
        if not test_servers:
            QMessageBox.information(self, "MCP", "활성화된 MCP 서버가 없습니다.")
            return
        if self._worker and self._worker.isRunning():
            return
        self._set_busy(True)
        self._set_status_text("MCP 서버 연결 테스트 중...")
        self._worker = _McpTestWorker(test_servers)
        self._worker.finished_ok.connect(self._on_test_ok)
        self._worker.failed.connect(self._on_test_failed)
        self._worker.finished.connect(self._on_test_worker_finished)
        self._worker.start()

    def _on_test_worker_finished(self) -> None:
        """테스트 스레드 종료 정리 / Dispose MCP test worker after exit."""
        worker = self.sender()
        if isinstance(worker, _McpTestWorker):
            if self._worker is worker:
                self._worker = None
            worker.deleteLater()

    def _stop_test_worker(self, *, wait_ms: int = WORKER_CANCEL_WAIT_MS) -> bool:
        """테스트 워커 안전 종료 / Stop MCP test worker before dialog destroy."""
        worker = self._worker
        if worker is None:
            return True
        if not worker.isRunning():
            self._worker = None
            return True
        worker.request_cancel()
        # 연결 테스트는 강제 종료보다 대기를 우선 / Prefer wait over kill for connection test
        if not worker.wait(wait_ms):
            return False
        self._worker = None
        return True

    def _on_test_ok(self, message: str) -> None:
        """테스트 성공 / Handle successful MCP test."""
        self._set_busy(False)
        self._set_status_text(message)

    def _on_test_failed(self, error: str) -> None:
        """테스트 실패 / Handle failed MCP test."""
        self._set_busy(False)
        self._set_status_text("연결 실패")
        QMessageBox.critical(self, "MCP 연결 오류", error)

    def _sync_interpreter_opt_in(self, checked: bool) -> None:
        """위험 고지 없이는 인터프리터 옵트인 비활성 / Disable interpreter opt-in without risk ack."""
        self.interpreter_opt_in_check.setEnabled(bool(checked))
        self.terminal_confirm_check.setEnabled(bool(checked))
        if not checked:
            self.interpreter_opt_in_check.setChecked(False)
        self._refresh_terminal_trust_label()

    def _refresh_terminal_trust_label(self, *_args: object) -> None:
        """터미널 신뢰 상태 라벨 / Refresh Terminal MCP trust posture label."""
        from local_pixel_office.mcp.terminal_audit import summarize_terminal_trust

        if not hasattr(self, "terminal_trust_label"):
            return
        self.terminal_trust_label.setText(
            summarize_terminal_trust(
                risk_ack=self.terminal_risk_check.isChecked(),
                confirm_each=self.terminal_confirm_check.isChecked(),
                allow_interpreters=self.interpreter_opt_in_check.isChecked(),
            )
        )

    def _open_terminal_audit_preview(self) -> None:
        """감사 로그 미리보기 대화상자 / Open in-app terminal audit preview."""
        from local_pixel_office.gui.terminal_audit_dialog import TerminalAuditDialog

        TerminalAuditDialog(self).exec()

    def _open_terminal_audit_log(self) -> None:
        """터미널 감사 로그를 Finder/에디터로 열기 / Reveal or open the terminal audit JSONL."""
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        from local_pixel_office.mcp.terminal_audit import terminal_audit_path

        path = terminal_audit_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("", encoding="utf-8")
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.information(
                self,
                "터미널 감사 로그",
                f"로그 경로:\n{path}",
            )

    def _persist_settings(self) -> None:
        """설정 저장 / Persist MCP settings."""
        mcp_enabled, servers = self._collect_form_state()
        terminal_on = any(
            server.enabled and server.id == MCP_TERMINAL_SERVER_ID for server in servers
        )
        risk_ack = self.terminal_risk_check.isChecked()
        if mcp_enabled and terminal_on and not risk_ack:
            QMessageBox.warning(
                self,
                "터미널 MCP 위험 고지",
                "터미널 MCP 서버가 켜져 있으나 위험 고지 확인이 없습니다.\n"
                "확인 전까지 터미널 서버를 비활성화하고 저장합니다.\n"
                "(스키마/호출에서도 터미널 도구는 제외됩니다.)",
            )
            # ack 없으면 터미널 서버 강제 off / Force-disable terminal until risk ack
            servers = [
                replace(server, enabled=False)
                if server.id == MCP_TERMINAL_SERVER_ID
                else server
                for server in servers
            ]
        jamf_ack = self.jamf_ack_check.isChecked()
        jamf_url_raw = self.jamf_url_input.text().strip()
        jamf_url = ""
        if jamf_url_raw:
            cleaned, url_error = validate_jamf_pro_url(jamf_url_raw)
            if url_error or not cleaned:
                QMessageBox.warning(
                    self,
                    "Jamf Pro URL",
                    url_error or "Jamf Pro URL이 올바르지 않습니다.",
                )
                jamf_url = ""
            else:
                jamf_url = cleaned
        jamf_username = self.jamf_user_input.text().strip()
        typed_password = self.jamf_password_input.text()
        previous_url, _prev_error = validate_jamf_pro_url(self._initial_jamf_pro_url)
        if typed_password.strip():
            set_jamf_pro_password(typed_password, bound_url=jamf_url or None)
        elif previous_url and previous_url != (jamf_url or ""):
            clear_jamf_pro_password()
        # 디스크 config가 아직 갱신되기 전이므로 폼 URL 기준으로 검사
        # Check against form URL before config.save() so Keychain binding is not missed
        password_ready = bool(typed_password.strip()) or (
            bool(jamf_url) and has_jamf_pro_password(for_url=jamf_url)
        )
        jamf_on = any(
            server.enabled and server.id == MCP_JAMF_PRO_SERVER_ID for server in servers
        )
        jamf_ready = bool(jamf_ack and jamf_url and jamf_username and password_ready)
        if mcp_enabled and jamf_on and not jamf_ready:
            QMessageBox.warning(
                self,
                "Jamf Pro MCP",
                "Jamf Pro 서버가 켜져 있으나 동의·URL·계정·비밀번호가 완전하지 않습니다.\n"
                "확인 전까지 Jamf Pro 서버를 비활성화하고 저장합니다.",
            )
            servers = [
                replace(server, enabled=False)
                if server.id == MCP_JAMF_PRO_SERVER_ID
                else server
                for server in servers
            ]
        self.config.mcp_enabled = mcp_enabled
        self.config.mcp_terminal_risk_ack = risk_ack
        self.config.mcp_terminal_allow_interpreters = bool(
            risk_ack and self.interpreter_opt_in_check.isChecked()
        )
        self.config.mcp_terminal_confirm_each = bool(
            self.terminal_confirm_check.isChecked()
        )
        self.config.mcp_tool_confirm_writes = bool(
            self.tool_confirm_writes_check.isChecked()
        )
        self.config.schedule_enabled = bool(self.schedule_enabled_check.isChecked())
        from local_pixel_office.config import clamp_schedule_interval_sec

        self.config.schedule_interval_sec = clamp_schedule_interval_sec(
            self.schedule_interval_spin.value()
        )
        schedule_jobs: list[str] = []
        if self.schedule_jamf_check.isChecked():
            schedule_jobs.append("jamf_os_summary")
        if self.schedule_rag_check.isChecked():
            schedule_jobs.append("rag_report")
        self.config.schedule_jobs = schedule_jobs
        self.config.jamf_pro_ack = jamf_ack
        self.config.jamf_pro_url = jamf_url
        self.config.jamf_pro_username = jamf_username
        self.config.mcp_max_tool_rounds = clamp_mcp_max_tool_rounds(
            self.tool_rounds_spin.value()
        )
        self.config.mcp_chat_timeout_sec = clamp_mcp_chat_timeout_sec(
            float(self.chat_timeout_spin.value() * 60)
        )
        self._servers = servers
        save_mcp_servers(self._servers, recover_from_corrupt=True)
        self.config.save()
        from local_pixel_office.mcp.pool_manager import mcp_pool_manager

        mcp_pool_manager.invalidate(wait=False)

    def accept(self) -> None:
        """확인 시에만 저장 / Save only on OK."""
        if not self._stop_background_workers():
            QMessageBox.warning(
                self,
                "MCP",
                "연결 테스트 종료를 기다리는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            return
        self._persist_settings()
        super().accept()

    def reject(self) -> None:
        """취소 시 변경 폐기 / Discard changes on cancel."""
        if not self._stop_background_workers():
            QMessageBox.warning(
                self,
                "MCP",
                "연결 테스트 종료를 기다리는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            return
        self.config.mcp_enabled = self._initial_mcp_enabled
        self.config.mcp_terminal_risk_ack = self._initial_mcp_terminal_risk_ack
        self.config.mcp_terminal_allow_interpreters = (
            self._initial_mcp_terminal_allow_interpreters
        )
        self.config.mcp_terminal_confirm_each = self._initial_mcp_terminal_confirm_each
        self.config.mcp_tool_confirm_writes = self._initial_mcp_tool_confirm_writes
        self.config.schedule_enabled = self._initial_schedule_enabled
        self.config.schedule_interval_sec = self._initial_schedule_interval_sec
        self.config.schedule_jobs = list(self._initial_schedule_jobs)
        self.config.jamf_pro_ack = self._initial_jamf_pro_ack
        self.config.jamf_pro_url = self._initial_jamf_pro_url
        self.config.jamf_pro_username = self._initial_jamf_pro_username
        self.config.mcp_max_tool_rounds = self._initial_mcp_max_tool_rounds
        self.config.mcp_chat_timeout_sec = self._initial_mcp_chat_timeout_sec
        self._servers = copy.deepcopy(self._initial_servers)
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        """닫기 시 테스트 워커 안전 종료 / Stop MCP test worker before destroy."""
        if not self._stop_background_workers():
            QMessageBox.warning(
                self,
                "MCP",
                "연결 테스트 종료를 기다리는 중입니다.\n잠시 후 다시 시도하세요.",
            )
            event.ignore()
            return
        super().closeEvent(event)
