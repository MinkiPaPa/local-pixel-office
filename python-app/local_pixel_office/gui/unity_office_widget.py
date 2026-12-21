"""Unity WebGL 임베드 오피스 위젯 / Embedded Unity WebGL office widget."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from local_pixel_office.office.asset_paths import get_asset_roots
from local_pixel_office.office.office_state import OfficeState
from local_pixel_office.unity_bridge.protocol import (
    build_office_snapshot,
    parse_unity_event,
)
from local_pixel_office.unity_bridge.server import UnityWebGLServer

logger = logging.getLogger(__name__)

# WebEngine 선택적 임포트 (미설치 시 안전하게 폴백)
# Optional WebEngine import so the app degrades cleanly when unavailable
try:
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    _HAS_WEBENGINE = True
except ImportError:
    QWebEngineView = None  # type: ignore[assignment,misc]
    _HAS_WEBENGINE = False


# ---------------------------------------------------------------------------
# 공통 환경 탐색 유틸 / Common environment detection helpers
# ---------------------------------------------------------------------------


def has_webengine() -> bool:
    """PyQt6-WebEngine 설치 여부 / Whether PyQt6-WebEngine is installed."""
    return _HAS_WEBENGINE


def find_unity_webgl_dir() -> Path | None:
    """Unity WebGL 빌드 디렉터리 탐색 / Locate Unity WebGL build folder containing index.html."""
    for root in get_asset_roots():
        candidate = root / "unity_webgl"
        if (candidate / "index.html").is_file():
            return candidate
    return None


def load_qwebchannel_js() -> bytes:
    """Qt 리소스의 qwebchannel.js 읽기 / Read qwebchannel.js from Qt resources."""
    from PyQt6.QtCore import QFile, QIODevice

    res = QFile(":/qtwebchannel/qwebchannel.js")
    if not res.open(QIODevice.OpenModeFlag.ReadOnly):
        return b""
    try:
        return bytes(res.readAll())
    finally:
        res.close()


def is_unity_office_ready() -> bool:
    """Unity WebGL 임베드 실행 가능 여부 / Whether both WebEngine and WebGL build exist."""
    return has_webengine() and find_unity_webgl_dir() is not None


# ---------------------------------------------------------------------------
# QWebChannel 브릿지 객체 / QWebChannel bridge exposed to JavaScript
# ---------------------------------------------------------------------------


class UnityOfficeBridge(QObject):
    """Python <-> Unity WebGL 양방향 QWebChannel 브릿지 / Bidirectional Qt-Unity bridge."""

    # Python -> JS(Unity) 스냅샷 전달 시그널 / Outbound snapshot JSON signal
    state_updated = pyqtSignal(str)
    # JS(Unity) -> Python 이벤트 시그널 / Inbound parsed event signals
    agent_clicked = pyqtSignal(int)
    seat_assigned = pyqtSignal(str)
    zoom_changed = pyqtSignal(int)
    unity_ready = pyqtSignal()

    @pyqtSlot(str)
    def post_event(self, raw_json: str) -> None:
        """Unity JS 플러그인에서 보낸 JSON 이벤트 처리 / Handle JSON event from Unity."""
        event = parse_unity_event(raw_json)
        if event is None:
            logger.debug("Ignored invalid Unity event: %r", raw_json)
            return
        etype = event["type"]
        if etype == "unity_ready":
            self.unity_ready.emit()
        elif etype == "agent_clicked":
            try:
                self.agent_clicked.emit(int(event["agent_id"]))
            except (KeyError, TypeError, ValueError):
                pass
        elif etype == "seat_assigned":
            seat_uid = str(event.get("seat_uid", "")).strip()
            if seat_uid:
                self.seat_assigned.emit(seat_uid)
        elif etype == "zoom_changed":
            try:
                self.zoom_changed.emit(int(event["zoom"]))
            except (KeyError, TypeError, ValueError):
                pass


# ---------------------------------------------------------------------------
# 메인 임베드 위젯 / Main embedded Unity office widget
# ---------------------------------------------------------------------------


class UnityWebOfficeWidget(QWidget):
    """PyQt6 좌측 패널용 Unity WebGL 오피스 뷰어 / Unity WebGL office viewer for PyQt6."""

    agent_clicked = pyqtSignal(int)
    seat_assigned = pyqtSignal(str)
    zoom_changed = pyqtSignal(int)
    fallback_requested = pyqtSignal()

    def __init__(self, office_state: OfficeState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.office = office_state
        self._server: UnityWebGLServer | None = None
        self._web_view = None
        self._channel: QWebChannel | None = None
        self._bridge = UnityOfficeBridge(self)
        self._unity_loaded = False
        self._last_snapshot_json = ""
        self._seat_assign_mode = False

        # 브릿지 시그널을 위젯 시그널로 포워딩 / Forward bridge signals
        self._bridge.agent_clicked.connect(self.agent_clicked.emit)
        self._bridge.seat_assigned.connect(self.seat_assigned.emit)
        self._bridge.zoom_changed.connect(self.zoom_changed.emit)
        self._bridge.unity_ready.connect(self._on_unity_ready)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        # 상태 동기화 타이머 (10Hz) / Periodic state sync timer
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(100)
        self._sync_timer.timeout.connect(self.push_office_state)

        self._init_view()

    def _init_view(self) -> None:
        """WebEngine + WebGL 빌드 유무에 따라 뷰 초기화 / Initialize WebView or setup guide."""
        build_dir = find_unity_webgl_dir()
        if not _HAS_WEBENGINE or build_dir is None:
            self._build_placeholder(build_dir)
            return

        # http 페이지에서 qrc 스크립트가 막힐 수 있어 로컬 서버로 제공
        # Serve qwebchannel.js over http since qrc may be blocked for http origins
        extra: dict[str, tuple[str, bytes]] = {}
        channel_js = load_qwebchannel_js()
        if channel_js:
            extra["/qwebchannel.js"] = ("application/javascript", channel_js)
        self._server = UnityWebGLServer(build_dir, extra_files=extra)
        url = self._server.start()

        web_view = QWebEngineView(self)
        self._web_view = web_view
        self._channel = QWebChannel(web_view.page())
        self._channel.registerObject("pixelOfficeBridge", self._bridge)
        web_view.page().setWebChannel(self._channel)
        web_view.setUrl(QUrl(url))
        self._layout.addWidget(web_view)

    def _build_placeholder(self, build_dir: Path | None) -> None:
        """미설치/미빌드 시 안내 화면 / Render setup guidance when WebEngine or build is missing."""
        missing: list[str] = []
        if not _HAS_WEBENGINE:
            missing.append("- PyQt6-WebEngine 미설치 (pip install PyQt6-WebEngine)")
        if build_dir is None:
            missing.append(
                "- Unity WebGL 빌드 없음 (unity-office/ 프로젝트를 "
                "python-app/assets/unity_webgl/ 로 WebGL 빌드 필요)"
            )

        box = QWidget(self)
        box.setStyleSheet("background-color: #12131a; border-radius: 8px;")
        vbox = QVBoxLayout(box)
        vbox.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vbox.setSpacing(12)

        title = QLabel("Unity 2.5D 오피스 준비 필요")
        title.setStyleSheet("color: #c0caf5; font-size: 16px; font-weight: 700;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vbox.addWidget(title)

        detail = QLabel("\n".join(missing))
        detail.setStyleSheet("color: #a9b1d6; font-size: 12px;")
        detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        detail.setWordWrap(True)
        vbox.addWidget(detail)

        back_btn = QPushButton("기존 2D 픽셀 오피스로 돌아가기")
        back_btn.setObjectName("primaryButton")
        back_btn.setFixedWidth(220)
        back_btn.clicked.connect(self.fallback_requested.emit)
        vbox.addWidget(back_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        self._layout.addWidget(box)

    def _on_unity_ready(self) -> None:
        """Unity 초기화 완료 시 즉시 스냅샷 전송 / Push initial snapshot once Unity is ready."""
        self._unity_loaded = True
        self._last_snapshot_json = ""
        self.push_office_state()
        if not self._sync_timer.isActive():
            self._sync_timer.start()

    def push_office_state(self) -> None:
        """변경된 오피스 상태만 Unity로 전송 / Emit snapshot JSON when state changes."""
        if not self._unity_loaded:
            return
        snapshot = build_office_snapshot(self.office, seat_assign_mode=self._seat_assign_mode)
        payload = json.dumps(snapshot, ensure_ascii=False)
        if payload == self._last_snapshot_json:
            return
        self._last_snapshot_json = payload
        self._bridge.state_updated.emit(payload)

    def start_seat_assign(self, agent_id: int) -> None:
        """좌석 변경 모드 시작 (Unity에서 빈 좌석 클릭 허용) / Enter seat-assign mode in Unity."""
        del agent_id  # 선택 에이전트는 메인 윈도우가 관리 / Selection is owned by the main window
        self._seat_assign_mode = True
        self.push_office_state()

    def clear_seat_assign(self) -> None:
        """좌석 변경 모드 종료 / Exit seat-assign mode in Unity."""
        self._seat_assign_mode = False
        self.push_office_state()

    def set_zoom(self, zoom: int) -> None:
        """줌 변경을 Unity에 반영 / Propagate zoom level to Unity."""
        self.office.zoom = max(1, min(8, int(zoom)))
        self.push_office_state()

    def shutdown(self) -> None:
        """타이머·로컬 HTTP 서버 종료 / Stop sync timer and local HTTP server."""
        self._sync_timer.stop()
        if self._server is not None:
            self._server.stop()
            self._server = None
