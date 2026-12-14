"""에이전트 생성 대화상자 / Add agent dialog with character picker."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from local_pixel_office.agent_manager import AgentManager
from local_pixel_office.agent_profiles import (
    AGENT_PROFILE_IDS,
    AGENT_PROFILE_LABELS,
    PALETTE_DEFAULT_PROFILES,
    normalize_agent_profile,
)
from local_pixel_office.constants import ADD_AGENT_DIALOG_MIN_WIDTH
from local_pixel_office.gui.dialog_utils import (
    apply_dialog_layout_margins,
    configure_settings_dialog,
    make_form_label,
    make_hint_label,
)
from local_pixel_office.gui.ollama_probe import (
    OllamaProbeWorker,
    finish_probe_worker,
    stop_probe_worker,
)
from local_pixel_office.office.asset_loader import asset_store
from local_pixel_office.office.constants import (
    ADD_AGENT_CHARACTER_PREVIEW_ZOOM,
    ADD_AGENT_PICKER_HEIGHT_PX,
    ADD_AGENT_PICKER_LABEL_Y_PX,
    ADD_AGENT_PICKER_SPRITE_BOTTOM_Y_PX,
    ADD_AGENT_PICKER_SUBTITLE_Y_PX,
    ADD_AGENT_PICKER_WIDTH_PX,
    CHAR_ROW_HEIGHT_PX,
    CHARACTER_COLORS,
    CHARACTER_PALETTE_COUNT,
    CHARACTER_ROLE_NAMES,
    TILE_SIZE,
)


class CharacterPickerCard(QWidget):
    """캐릭터 선택 카드 / Clickable character preview card (not QPushButton)."""

    clicked = pyqtSignal()

    def __init__(
        self,
        palette: int | None,
        label: str,
        subtitle: str = "",
        in_use: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.palette = palette
        self._label = label
        self._subtitle = subtitle
        self._in_use = in_use
        self._selected = False
        self._hovered = False
        self._pixmap = _character_preview_pixmap(palette)
        self.setFixedSize(ADD_AGENT_PICKER_WIDTH_PX, ADD_AGENT_PICKER_HEIGHT_PX)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

    def set_selected(self, selected: bool) -> None:
        """선택 상태 / Update selection highlight."""
        self._selected = selected
        self.update()

    def enterEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        """카드 전체 직접 그리기 / Paint card without nested QLabel widgets."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        width = self.width()
        height = self.height()
        if self._selected:
            border_color = QColor("#15E4BF")
            bg_color = QColor("#313244")
        elif self._hovered:
            border_color = QColor("#6758FF")
            bg_color = QColor("#181825")
        else:
            border_color = QColor("#45475a")
            bg_color = QColor("#181825")

        painter.fillRect(0, 0, width, height, bg_color)
        painter.setPen(QPen(border_color, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(1, 1, width - 3, height - 3)

        if self._pixmap is not None and not self._pixmap.isNull():
            px = (width - self._pixmap.width()) // 2
            py = ADD_AGENT_PICKER_SPRITE_BOTTOM_Y_PX - self._pixmap.height()
            painter.drawPixmap(px, max(6, py), self._pixmap)

        painter.setPen(QColor("#cdd6f4"))
        painter.drawText(
            0,
            ADD_AGENT_PICKER_LABEL_Y_PX,
            width,
            16,
            Qt.AlignmentFlag.AlignHCenter,
            self._label,
        )

        subtitle = "사용 중" if self._in_use else self._subtitle
        if subtitle:
            painter.setPen(QColor("#FFB347") if self._in_use else QColor("#a6adc8"))
            painter.drawText(
                0,
                ADD_AGENT_PICKER_SUBTITLE_Y_PX,
                width,
                14,
                Qt.AlignmentFlag.AlignHCenter,
                subtitle,
            )
        painter.end()


def _character_preview_pixmap(palette: int | None) -> QPixmap | None:
    """캐릭터 미리보기 / Build character preview pixmap."""
    zoom = ADD_AGENT_CHARACTER_PREVIEW_ZOOM
    asset_store.ensure_loaded()
    if palette is None:
        image = _auto_preview_image(zoom)
    else:
        frame = asset_store.get_character_frame(palette, 1, 0)
        if frame is None:
            image = _fallback_preview_image(palette, zoom)
        else:
            image = asset_store.get_character_draw_image(frame, zoom, False)
    return QPixmap.fromImage(image)


def _fallback_preview_image(palette: int, zoom: int) -> QImage:
    """스프라이트 없을 때 색상 블록 / Colored block when sprite is missing."""
    width = TILE_SIZE * zoom
    height = CHAR_ROW_HEIGHT_PX * zoom
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor(CHARACTER_COLORS[palette % len(CHARACTER_COLORS)]))
    return image


def _auto_preview_image(zoom: int) -> QImage:
    """자동 선택 미리보기 / Preview image for auto palette option."""
    width = TILE_SIZE * zoom
    height = CHAR_ROW_HEIGHT_PX * zoom
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor("#313244"))
    painter = QPainter(image)
    painter.setPen(QColor("#15E4BF"))
    font = painter.font()
    font.setPointSize(14)
    painter.setFont(font)
    painter.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, "?")
    painter.end()
    return image


class AddAgentDialog(QDialog):
    """에이전트 생성 + 캐릭터 선택 / Create agent with character selection."""

    def __init__(self, agent_manager: AgentManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.agent_manager = agent_manager
        self.selected_palette: int | None = None
        self._cards: list[CharacterPickerCard] = []
        self._model_probe_worker: OllamaProbeWorker | None = None
        configure_settings_dialog(
            self,
            object_name="addAgentDialog",
            min_width=ADD_AGENT_DIALOG_MIN_WIDTH,
        )
        self.setWindowTitle("새 에이전트")

        layout = QVBoxLayout(self)
        apply_dialog_layout_margins(layout)
        title = QLabel("캐릭터를 선택하세요")
        title.setObjectName("titleLabel")
        layout.addWidget(title)

        hint = make_hint_label("「자동 추천」은 아직 적게 쓰인 캐릭터를 골라 줍니다.")
        layout.addWidget(hint)

        model_row = QHBoxLayout()
        model_row.addWidget(make_form_label("모델:"))
        self.model_combo = QComboBox()
        default_model = self.agent_manager.config.ollama_model
        self._apply_model_combo([default_model], default_model)
        self._start_model_probe()
        model_row.addWidget(self.model_combo, stretch=1)
        layout.addLayout(model_row)

        profile_row = QHBoxLayout()
        profile_row.addWidget(make_form_label("역할:"))
        self.profile_combo = QComboBox()
        for profile_id in AGENT_PROFILE_IDS:
            self.profile_combo.addItem(AGENT_PROFILE_LABELS[profile_id], profile_id)
        profile_row.addWidget(self.profile_combo, stretch=1)
        layout.addLayout(profile_row)

        used = {
            agent.palette
            for agent in agent_manager.agents.values()
            if 0 <= agent.palette < CHARACTER_PALETTE_COUNT
        }

        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        auto_card = CharacterPickerCard(None, "자동", "추천")
        auto_card.clicked.connect(lambda: self._select_card(auto_card))
        self._cards.append(auto_card)
        grid.addWidget(auto_card, 0, 0)

        for palette in range(CHARACTER_PALETTE_COUNT):
            label = CHARACTER_ROLE_NAMES[palette]
            card = CharacterPickerCard(
                palette,
                label,
                in_use=palette in used,
            )
            card.clicked.connect(lambda checked=False, c=card: self._select_card(c))
            self._cards.append(card)
            row = (palette + 1) // 3
            col = (palette + 1) % 3
            grid.addWidget(card, row, col)

        self._select_card(auto_card)
        layout.addWidget(grid_host, alignment=Qt.AlignmentFlag.AlignHCenter)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("추가")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _apply_model_combo(self, models: list[str], selected: str) -> None:
        """콤보 항목 반영 (HTTP 없음) / Apply combo items without a network call."""
        items = list(models) if models else [selected]
        current = self.model_combo.currentText().strip() or selected
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(items)
        target = current if current in items else selected
        idx = self.model_combo.findText(target)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        self.model_combo.blockSignals(False)

    def _start_model_probe(self) -> None:
        """채팅 모델 목록 백그라운드 조회 / Load chat models on a worker thread."""
        if self._model_probe_worker is not None and self._model_probe_worker.isRunning():
            return
        config = self.agent_manager.config
        worker = OllamaProbeWorker(
            config.ollama_host,
            allow_remote=config.ollama_allow_remote,
            parent=None,
        )
        self._model_probe_worker = worker
        worker.finished_ok.connect(self._on_model_probe_ok)
        worker.failed.connect(self._on_model_probe_failed)
        worker.finished.connect(self._on_model_probe_finished)
        worker.start()

    def _on_model_probe_ok(self, available: bool, models: object) -> None:
        """모델 probe 결과 / Apply background chat model list."""
        default_model = self.agent_manager.config.ollama_model
        raw = [str(item) for item in models] if available and isinstance(models, list) else []
        filtered = self.agent_manager.filter_chat_models(
            raw,
            ensure_model=default_model,
            only_configured=True,
        )
        self._apply_model_combo(filtered, default_model)

    def _on_model_probe_failed(self, _error: str) -> None:
        """모델 probe 실패 / Keep the default model when the probe fails."""
        default_model = self.agent_manager.config.ollama_model
        self._apply_model_combo([default_model], default_model)

    def _on_model_probe_finished(self) -> None:
        """모델 probe 스레드 정리 / Dispose model probe worker."""
        worker = self.sender()
        if isinstance(worker, OllamaProbeWorker):
            if self._model_probe_worker is worker:
                self._model_probe_worker = None
            finish_probe_worker(worker)

    def _stop_model_probe(self) -> None:
        """대화상자 종료 시 probe 중단 / Cancel the model probe before destroy."""
        worker = self._model_probe_worker
        self._model_probe_worker = None
        if worker is None:
            return
        try:
            worker.finished_ok.disconnect(self._on_model_probe_ok)
            worker.failed.disconnect(self._on_model_probe_failed)
            worker.finished.disconnect(self._on_model_probe_finished)
        except TypeError:
            pass
        stop_probe_worker(worker, wait_ms=3_000)

    def done(self, result: int) -> None:
        """닫힐 때 probe 정리 / Stop the model probe when the dialog finishes."""
        self._stop_model_probe()
        super().done(result)

    def _select_card(self, card: CharacterPickerCard) -> None:
        """단일 선택 / Exclusive card selection."""
        self.selected_palette = card.palette
        for item in self._cards:
            item.set_selected(item is card)
        if card.palette is not None and 0 <= card.palette < len(PALETTE_DEFAULT_PROFILES):
            default_profile = PALETTE_DEFAULT_PROFILES[card.palette]
            index = self.profile_combo.findData(default_profile)
            if index >= 0:
                self.profile_combo.setCurrentIndex(index)

    def get_selected_palette(self) -> int | None:
        """선택된 팔레트 (None=자동) / Selected palette, or None for auto."""
        return self.selected_palette

    def get_selected_model(self) -> str:
        """선택된 Ollama 모델 / Selected Ollama chat model."""
        selected = self.model_combo.currentText().strip()
        if selected:
            return selected
        return self.agent_manager.config.ollama_model

    def get_selected_profile(self) -> str:
        """선택된 역할 프로필 / Selected agent role profile."""
        profile = self.profile_combo.currentData()
        palette = self.selected_palette if self.selected_palette is not None else 0
        return normalize_agent_profile(str(profile or ""), palette)
