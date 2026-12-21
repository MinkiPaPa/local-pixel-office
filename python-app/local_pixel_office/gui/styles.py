"""픽셀 아트 UI 스타일 / Pixel-art UI styles (Tokyo Night + purple accents)."""

import sys

from local_pixel_office.constants import (
    SETTINGS_DIALOG_FONT_SIZE_PX,
    UI_BASE_FONT_SIZE_PX,
    UI_STATUS_BAR_FONT_SIZE_PX,
    UI_TITLE_FONT_SIZE_PX,
)

# macOS는 설치된 기본 폰트만 사용 (없는 폰트 별칭 탐색 경고 방지)
# macOS uses installed system fonts only (avoids missing-font alias scan warnings)
if sys.platform == "darwin":
    UI_FONT_STACK = '"Apple SD Gothic Neo", "Helvetica Neue"'
else:
    UI_FONT_STACK = '"Malgun Gothic", "Nanum Gothic", "Noto Sans CJK KR", sans-serif'
MONO_FONT_STACK = '"Menlo", "Monaco", "Courier New", monospace'

# 첨부 레퍼런스 톤 / Reference palette from product mock
# bg #1a1b26 · panel #16161e · accent #7c6cff · ok #9ece6a · text #c0caf5
APP_STYLESHEET = f"""
QMainWindow, QWidget {{
    background-color: #1a1b26;
    color: #c0caf5;
    font-family: {UI_FONT_STACK};
    font-size: {UI_BASE_FONT_SIZE_PX}px;
}}
QWidget#mainChrome {{
    background-color: #1a1b26;
}}
QWidget#topToolbar {{
    background-color: #16161e;
    border-bottom: 1px solid #2a2e3a;
}}
QLabel#brandLabel {{
    background: transparent;
    border: none;
    color: #c0caf5;
    font-size: {UI_TITLE_FONT_SIZE_PX}px;
    font-weight: 700;
    padding: 0 8px 0 2px;
}}
QWidget#officePanel {{
    background-color: #12131a;
    border: 1px solid #2a2e3a;
    border-radius: 10px;
}}
QWidget#chatPanel {{
    background-color: #16161e;
    border: 1px solid #2a2e3a;
    border-radius: 10px;
}}
/* 에이전트 전환용 아바타 버튼 / Clickable agent avatar switcher */
QLabel#agentAvatarBtn {{
    background-color: #24283b;
    border: 1px solid #3b4261;
    border-radius: 10px;
}}
QLabel#agentAvatarBtn:hover {{
    border-color: #7c6cff;
    background-color: #2f3549;
}}
QPlainTextEdit#chatInputEdit, QTextEdit#chatInputEdit {{
    font-family: {UI_FONT_STACK};
}}
QPlainTextEdit#chatInputEdit:focus, QTextEdit#chatInputEdit:focus {{
    border: 1px solid #7c6cff;
}}
QDialog {{
    background-color: #1a1b26;
    color: #c0caf5;
    font-family: {UI_FONT_STACK};
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
}}
QDialog QLabel#formLabel {{
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    font-weight: 600;
    color: #a9b1d6;
    padding-right: 4px;
    min-width: 108px;
}}
QDialog QFrame#settingsCard {{
    background-color: #16161e;
    border: 1px solid #2a2e3a;
    border-radius: 10px;
}}
QDialog QLabel#sectionTitle {{
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    font-weight: 700;
    color: #7c6cff;
    padding: 0 0 4px 0;
}}
QDialog QLabel#hintLabel {{
    font-size: {UI_BASE_FONT_SIZE_PX}px;
    color: #565f89;
    padding: 2px 0 6px 0;
    line-height: 1.45;
}}
QDialog QLabel#statsLabel {{
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    font-weight: 600;
    color: #9ece6a;
    padding: 10px 0 6px 0;
}}
QDialog QLabel#statusLabel {{
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    color: #a9b1d6;
    padding: 4px 0;
}}
QDialog QLabel#titleLabel {{
    font-size: {UI_TITLE_FONT_SIZE_PX}px;
    font-weight: bold;
    color: #7c6cff;
    padding-bottom: 4px;
}}
QCheckBox {{
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    spacing: 10px;
    padding: 2px 0;
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border: 1px solid #3b4261;
    border-radius: 4px;
    background-color: #16161e;
}}
QCheckBox::indicator:hover {{
    border-color: #7c6cff;
}}
QCheckBox::indicator:checked {{
    background-color: #7c6cff;
    border-color: #7c6cff;
}}
QSpinBox {{
    background-color: #16161e;
    color: #c0caf5;
    border: 1px solid #3b4261;
    border-radius: 8px;
    padding: 6px 8px;
    min-height: 32px;
    min-width: 80px;
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    font-family: {UI_FONT_STACK};
}}
QSpinBox::up-button, QSpinBox::down-button {{
    width: 24px;
    border: none;
    background-color: #24283b;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: #3b4261;
}}
QWidget#stepperSpinBox QPushButton#stepperMinusBtn,
QWidget#stepperSpinBox QPushButton#stepperPlusBtn {{
    min-width: 38px;
    max-width: 38px;
    min-height: 36px;
    max-height: 36px;
    font-size: 22px;
    font-weight: bold;
    padding: 0;
    border: 1px solid #3b4261;
    border-radius: 8px;
    background-color: #24283b;
}}
QWidget#stepperSpinBox QPushButton#stepperMinusBtn:hover,
QWidget#stepperSpinBox QPushButton#stepperPlusBtn:hover {{
    background-color: #3b4261;
    border-color: #7c6cff;
    color: #c0caf5;
}}
QWidget#stepperSpinBox QPushButton#stepperMinusBtn:disabled,
QWidget#stepperSpinBox QPushButton#stepperPlusBtn:disabled {{
    color: #565f89;
    background-color: #16161e;
    border-color: #2a2e3a;
}}
QWidget#stepperSpinBox QSpinBox#stepperValue {{
    border: 1px solid #3b4261;
    border-radius: 8px;
    min-width: 56px;
    max-width: 72px;
    min-height: 36px;
    padding: 4px 2px;
    font-size: {UI_TITLE_FONT_SIZE_PX}px;
    font-weight: 600;
}}
QListWidget {{
    background-color: #16161e;
    color: #c0caf5;
    border: 1px solid #3b4261;
    border-radius: 8px;
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    padding: 4px;
    outline: none;
}}
QListWidget::item {{
    padding: 8px 10px;
    min-height: 28px;
    border-bottom: 1px solid #2a2e3a;
}}
QListWidget::item:selected {{
    background-color: #7c6cff;
    color: #1a1b26;
}}
QListWidget::item:hover {{
    background-color: #24283b;
}}
QDialogButtonBox QPushButton {{
    min-width: 92px;
    min-height: 34px;
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    font-weight: 600;
    padding: 8px 18px;
}}
QPlainTextEdit#logView {{
    font-family: {MONO_FONT_STACK};
    font-size: {UI_BASE_FONT_SIZE_PX}px;
}}
QPlainTextEdit#statusLog {{
    background-color: #16161e;
    color: #a9b1d6;
    border: 1px solid #3b4261;
    border-radius: 8px;
    padding: 6px 8px;
    font-size: {UI_BASE_FONT_SIZE_PX}px;
    font-family: {MONO_FONT_STACK};
}}
QPushButton {{
    background-color: #24283b;
    color: #c0caf5;
    border: 1px solid #3b4261;
    border-radius: 8px;
    padding: 8px 14px;
    min-height: 28px;
    font-size: {UI_BASE_FONT_SIZE_PX}px;
}}
QPushButton:hover {{
    background-color: #3b4261;
    border-color: #7c6cff;
}}
QPushButton:pressed {{
    background-color: #414868;
}}
QPushButton:disabled {{
    color: #565f89;
    border-color: #2a2e3a;
}}
QPushButton#primaryButton {{
    background-color: #7c6cff;
    color: #ffffff;
    border: 1px solid #7c6cff;
    font-weight: 700;
}}
QPushButton#primaryButton:hover {{
    background-color: #8f82ff;
    border-color: #8f82ff;
}}
QPushButton#primaryButton:disabled {{
    background-color: #3b4261;
    color: #565f89;
    border-color: #3b4261;
}}
QPushButton#ghostButton {{
    background-color: transparent;
    border: 1px solid #3b4261;
    color: #a9b1d6;
}}
QPushButton#ghostButton:hover {{
    border-color: #7c6cff;
    color: #c0caf5;
}}
/* 상단 툴바 메뉴 버튼 크기 최적화 / Compact top toolbar menu buttons */
QWidget#topToolbar QPushButton {{
    padding: 4px 10px;
    min-height: 24px;
    max-height: 28px;
    border-radius: 6px;
    font-size: 12px;
}}
/* 아티팩트 비우기 버튼 최소 크기 / Minimal artifact clear button */
QPushButton#artifactClearBtn {{
    background-color: transparent;
    border: 1px solid #3b4261;
    border-radius: 4px;
    color: #7982a9;
    padding: 1px 8px;
    min-height: 18px;
    max-height: 20px;
    font-size: 11px;
}}
QPushButton#artifactClearBtn:hover {{
    border-color: #7c6cff;
    color: #c0caf5;
}}
/* 채팅 하단 액션 버튼 컴팩트화 / Compact chat action buttons */
QWidget#chatActionBar QPushButton, QWidget#chatActionBar QToolButton {{
    padding: 3px 10px;
    min-height: 20px;
    max-height: 20px;
    border-radius: 6px;
    font-size: 12px;
}}
QWidget#chatActionBar QToolButton::menu-indicator {{
    image: none;
    width: 0px;
}}
QPushButton#attachmentRemoveBtn {{
    background-color: #3b4261;
    color: #c0caf5;
    border: 1px solid #414868;
    border-radius: 6px;
    padding: 0px;
    min-height: 24px;
    max-height: 24px;
    min-width: 24px;
    max-width: 24px;
    font-size: 16px;
    font-weight: bold;
}}
QPushButton#attachmentRemoveBtn:hover {{
    background-color: #f7768e;
    border-color: #f7768e;
    color: #1a1b26;
}}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox {{
    background-color: #12131a;
    color: #c0caf5;
    border: 1px solid #3b4261;
    border-radius: 8px;
    padding: 8px 10px;
    min-height: 32px;
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    selection-background-color: #7c6cff;
    font-family: {UI_FONT_STACK};
}}
QComboBox::drop-down {{
    border: none;
    width: 28px;
}}
/* CSS 삼각형으로 화살표 명시 (스타일 적용 시 기본 화살표가 사라지는 문제 방지)
   Explicit CSS triangle arrow (default arrow disappears once the drop-down is styled) */
QComboBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-top: 6px solid #c0caf5;
    margin-right: 10px;
}}
QComboBox:disabled {{
    color: #565f89;
}}
QComboBox QAbstractItemView {{
    background-color: #1a1b26;
    border: 1px solid #3b4261;
    selection-background-color: #7c6cff;
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    padding: 4px;
}}
QComboBox QAbstractItemView::item {{
    min-height: 28px;
    padding: 4px 8px;
}}
QLabel#titleLabel {{
    font-size: {UI_TITLE_FONT_SIZE_PX}px;
    font-weight: bold;
    color: #c0caf5;
}}
QLabel#agentBadge {{
    background-color: #7c6cff;
    color: #ffffff;
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}}
QLabel#statusChip {{
    color: #9ece6a;
    font-size: {UI_STATUS_BAR_FONT_SIZE_PX}px;
}}
QStatusBar {{
    background-color: #16161e;
    color: #a9b1d6;
    border-top: 1px solid #2a2e3a;
    font-size: {UI_STATUS_BAR_FONT_SIZE_PX}px;
}}
QStatusBar QLabel {{
    color: #a9b1d6;
    padding: 0 8px;
}}
QSplitter::handle {{
    background-color: #2a2e3a;
    width: 2px;
}}
QScrollBar:vertical {{
    background: #16161e;
    width: 10px;
    border: none;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: #3b4261;
    min-height: 24px;
    border-radius: 4px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QMenuBar {{
    background-color: #16161e;
    color: #c0caf5;
    border-bottom: 1px solid #2a2e3a;
}}
QMenuBar::item:selected {{
    background-color: #24283b;
}}
QMenu {{
    background-color: #16161e;
    color: #c0caf5;
    border: 1px solid #2a2e3a;
}}
QMenu::item:selected {{
    background-color: #7c6cff;
    color: #ffffff;
}}
QToolButton {{
    background-color: #24283b;
    color: #c0caf5;
    border: 1px solid #3b4261;
    border-radius: 8px;
    padding: 8px 12px;
}}
QToolButton:hover {{
    border-color: #7c6cff;
}}
"""

STATUS_COLORS = {
    "idle": "#a9b1d6",
    "thinking": "#e0af68",
    "responding": "#7aa2f7",
    "waiting": "#7c6cff",
    "error": "#f7768e",
}
