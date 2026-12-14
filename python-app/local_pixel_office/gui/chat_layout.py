"""채팅 패널 레이아웃 계산 / Chat panel layout sizing helpers."""

from __future__ import annotations

from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import QPushButton

from local_pixel_office.constants import (
    CHAT_BUTTON_HORIZONTAL_PADDING_PX,
    CHAT_BUTTON_ROW_SPACING_PX,
    CHAT_INPUT_FONT_FAMILIES,
    CHAT_INPUT_FONT_SIZE_PT,
    CHAT_PANEL_HORIZONTAL_MARGINS_PX,
)

CHAT_ACTION_BUTTON_LABELS: tuple[str, ...] = (
    "전송",
    "취소",
    "확인",
    "이어서 진행",
    "더보기",
)


def _chat_button_font() -> QFont:
    """채팅 버튼 폰트 / Font used by chat action buttons."""
    font = QFont()
    font.setFamilies(CHAT_INPUT_FONT_FAMILIES)
    font.setPointSize(CHAT_INPUT_FONT_SIZE_PT)
    return font


def minimum_chat_action_row_width(
    labels: tuple[str, ...] = CHAT_ACTION_BUTTON_LABELS,
) -> int:
    """하단 버튼 행 최소 너비 / Minimum width for the chat action button row."""
    if not labels:
        return CHAT_PANEL_HORIZONTAL_MARGINS_PX
    metrics = QFontMetrics(_chat_button_font())
    button_widths = [
        metrics.horizontalAdvance(label) + CHAT_BUTTON_HORIZONTAL_PADDING_PX
        for label in labels
    ]
    spacing = CHAT_BUTTON_ROW_SPACING_PX * max(0, len(labels) - 1)
    return CHAT_PANEL_HORIZONTAL_MARGINS_PX + sum(button_widths) + spacing


def apply_chat_action_button_widths(buttons: list[QPushButton]) -> int:
    """버튼 최소 너비 적용 / Apply per-button minimum widths and return row width."""
    if not buttons:
        return CHAT_PANEL_HORIZONTAL_MARGINS_PX
    metrics = QFontMetrics(_chat_button_font())
    total = CHAT_PANEL_HORIZONTAL_MARGINS_PX
    for index, button in enumerate(buttons):
        label = button.text()
        width = metrics.horizontalAdvance(label) + CHAT_BUTTON_HORIZONTAL_PADDING_PX
        button.setMinimumWidth(width)
        total += width
        if index:
            total += CHAT_BUTTON_ROW_SPACING_PX
    return total
