"""[-] 숫자 [+] 스텝퍼 / Plus-minus stepper for numeric settings."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from local_pixel_office.constants import SETTINGS_STEPPER_MAX_WIDTH_PX


class StepperSpinBox(QWidget):
    """가시성 높은 +/- 스텝퍼 / Visible plus-minus numeric stepper."""

    valueChanged = pyqtSignal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("stepperSpinBox")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setMaximumWidth(SETTINGS_STEPPER_MAX_WIDTH_PX)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._minus_btn = QPushButton("−")
        self._minus_btn.setObjectName("stepperMinusBtn")
        self._minus_btn.setToolTip("값 줄이기")
        self._minus_btn.clicked.connect(self._step_down)

        self._spin = QSpinBox()
        self._spin.setObjectName("stepperValue")
        self._spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self._spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._spin.valueChanged.connect(self.valueChanged.emit)
        self._spin.valueChanged.connect(self._sync_button_states)

        self._plus_btn = QPushButton("+")
        self._plus_btn.setObjectName("stepperPlusBtn")
        self._plus_btn.setToolTip("값 늘리기")
        self._plus_btn.clicked.connect(self._step_up)

        layout.addWidget(self._minus_btn)
        layout.addWidget(self._spin, stretch=1)
        layout.addWidget(self._plus_btn)
        self._sync_button_states()

    def _step_down(self) -> None:
        """값 1 감소 / Decrease value by one step."""
        self._spin.stepDown()

    def _step_up(self) -> None:
        """값 1 증가 / Increase value by one step."""
        self._spin.stepUp()

    def _sync_button_states(self, _value: int | None = None) -> None:
        """최소·최대에서 버튼 비활성화 / Disable buttons at range limits."""
        self._minus_btn.setEnabled(self._spin.value() > self._spin.minimum())
        self._plus_btn.setEnabled(self._spin.value() < self._spin.maximum())

    def setRange(self, minimum: int, maximum: int) -> None:
        """허용 범위 설정 / Set allowed value range."""
        self._spin.setRange(minimum, maximum)
        self._sync_button_states()

    def setSingleStep(self, step: int) -> None:
        """스텝 크기 설정 / Set spin single-step size."""
        self._spin.setSingleStep(max(1, int(step)))

    def singleStep(self) -> int:
        """스텝 크기 조회 / Return spin single-step size."""
        return int(self._spin.singleStep())

    def setValue(self, value: int) -> None:
        """현재 값 설정 / Set current value."""
        self._spin.setValue(value)
        self._sync_button_states()

    def value(self) -> int:
        """현재 값 반환 / Return current value."""
        return int(self._spin.value())
