"""설정 대화상자 공통 UI / Shared settings-dialog UI helpers."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from local_pixel_office.constants import (
    SETTINGS_DIALOG_FORM_H_SPACING_PX,
    SETTINGS_DIALOG_FORM_V_SPACING_PX,
    SETTINGS_DIALOG_MARGIN_PX,
    SETTINGS_DIALOG_SPACING_PX,
)


def configure_settings_dialog(
    dialog: QDialog,
    *,
    object_name: str,
    min_width: int,
    min_height: int | None = None,
) -> None:
    """설정 대화상자 크기·식별자 설정 / Set settings dialog size and object name."""
    dialog.setObjectName(object_name)
    dialog.setMinimumWidth(min_width)
    if min_height is not None:
        dialog.setMinimumHeight(min_height)


def apply_dialog_layout_margins(layout: QVBoxLayout) -> None:
    """대화상자 여백·간격 / Apply consistent dialog content margins and spacing."""
    layout.setContentsMargins(
        SETTINGS_DIALOG_MARGIN_PX,
        SETTINGS_DIALOG_MARGIN_PX,
        SETTINGS_DIALOG_MARGIN_PX,
        SETTINGS_DIALOG_MARGIN_PX,
    )
    layout.setSpacing(SETTINGS_DIALOG_SPACING_PX)


def configure_form_layout(form: QFormLayout) -> None:
    """폼 레이아웃 정렬·간격 / Configure form label alignment and spacing."""
    form.setLabelAlignment(
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
    )
    form.setFormAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )
    form.setHorizontalSpacing(SETTINGS_DIALOG_FORM_H_SPACING_PX)
    form.setVerticalSpacing(SETTINGS_DIALOG_FORM_V_SPACING_PX)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)


def make_form_label(text: str) -> QLabel:
    """폼 라벨 생성 / Create a right-aligned form field label."""
    label = QLabel(text)
    label.setObjectName("formLabel")
    return label


def make_hint_label(text: str) -> QLabel:
    """보조 설명 라벨 / Create secondary hint/description label."""
    label = QLabel(text)
    label.setObjectName("hintLabel")
    label.setWordWrap(True)
    return label


def make_stats_label(text: str = "") -> QLabel:
    """통계·요약 라벨 / Create stats/summary label."""
    label = QLabel(text)
    label.setObjectName("statsLabel")
    return label


def make_status_label(text: str = "") -> QLabel:
    """상태 메시지 라벨 / Create status message label."""
    label = QLabel(text)
    label.setObjectName("statusLabel")
    label.setWordWrap(True)
    return label


def localize_dialog_buttons(buttons: QDialogButtonBox) -> None:
    """확인·취소 한글화 / Localize OK/Cancel button labels."""
    ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
    if ok_btn is not None:
        ok_btn.setText("확인")
    cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
    if cancel_btn is not None:
        cancel_btn.setText("취소")


def make_section_title(text: str) -> QLabel:
    """섹션 제목 / Create a two-column settings section title."""
    label = QLabel(text)
    label.setObjectName("sectionTitle")
    return label


def make_settings_card(title: str, *, expanding: bool = False) -> tuple[QFrame, QVBoxLayout]:
    """
    설정 섹션 카드.
    Build a titled card used by two-column settings dialogs.
    """
    card = QFrame()
    card.setObjectName("settingsCard")
    vertical = (
        QSizePolicy.Policy.Expanding if expanding else QSizePolicy.Policy.Maximum
    )
    card.setSizePolicy(QSizePolicy.Policy.Expanding, vertical)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(8)
    layout.addWidget(make_section_title(title))
    return card, layout


def make_two_column_body() -> tuple[QWidget, QVBoxLayout, QVBoxLayout]:
    """
    2열 설정 본문.
    Create a two-column settings body with equal-width left/right columns.
    """
    body = QWidget()
    body.setObjectName("settingsTwoColumnBody")
    columns = QHBoxLayout(body)
    columns.setContentsMargins(0, 0, 0, 0)
    columns.setSpacing(16)

    left_wrap = QWidget()
    left_wrap.setObjectName("settingsLeftColumn")
    left_wrap.setMinimumWidth(360)
    left = QVBoxLayout(left_wrap)
    left.setContentsMargins(0, 0, 0, 0)
    left.setSpacing(12)

    right_wrap = QWidget()
    right_wrap.setObjectName("settingsRightColumn")
    right_wrap.setMinimumWidth(360)
    right = QVBoxLayout(right_wrap)
    right.setContentsMargins(0, 0, 0, 0)
    right.setSpacing(12)

    columns.addWidget(left_wrap, stretch=1)
    columns.addWidget(right_wrap, stretch=1)
    return body, left, right


def _available_dialog_height(dialog: QDialog) -> int | None:
    """화면에서 쓸 수 있는 최대 높이 / Maximum height that still fits the current screen."""
    screen = dialog.screen()
    if screen is None:
        return None
    return max(200, screen.availableGeometry().height() - 48)


def fit_settings_dialog_to_contents(dialog: QDialog) -> None:
    """
    설정 창 세로 크기를 내용에 맞춘다.
    Size the settings dialog to its contents so a window scrollbar is not needed.
    """
    layout = dialog.layout()
    if layout is not None:
        layout.setSizeConstraint(QLayout.SizeConstraint.SetDefaultConstraint)
        layout.activate()
    dialog.ensurePolished()
    min_width = max(dialog.minimumWidth(), 1)
    # 목표 너비에서 word-wrap 높이를 계산 / Measure wrapped labels at the target width
    dialog.resize(min_width, max(dialog.height(), 1))
    if layout is not None:
        layout.activate()
    hint = dialog.sizeHint()
    width = max(min_width, hint.width())
    height = max(hint.height(), 1)
    max_height = _available_dialog_height(dialog)
    if max_height is not None:
        height = min(height, max_height)
    dialog.resize(width, height)
    if layout is not None and (max_height is None or hint.height() <= max_height):
        # 내용을 가리도록 줄이지 않음 / Prevent shrinking below content (avoids a scrollbar)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
