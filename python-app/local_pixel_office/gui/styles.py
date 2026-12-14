"""픽셀 아트 UI 스타일 / Pixel-art UI styles."""

from local_pixel_office.constants import (
    SETTINGS_DIALOG_FONT_SIZE_PX,
    UI_BASE_FONT_SIZE_PX,
    UI_STATUS_BAR_FONT_SIZE_PX,
    UI_TITLE_FONT_SIZE_PX,
)

UI_FONT_STACK = (
    '"Apple SD Gothic Neo", "Nanum Gothic", '
    '"Noto Sans CJK KR", "Helvetica Neue", sans-serif'
)
MONO_FONT_STACK = '"Menlo", "Monaco", "Courier New", monospace'

APP_STYLESHEET = f"""
QMainWindow, QWidget {{
    background-color: #1e1e2e;
    color: #cdd6f4;
    font-family: {UI_FONT_STACK};
    font-size: {UI_BASE_FONT_SIZE_PX}px;
}}
QPlainTextEdit#chatInputEdit, QTextEdit#chatInputEdit {{
    font-family: {UI_FONT_STACK};
}}
QDialog {{
    background-color: #1e1e2e;
    color: #cdd6f4;
    font-family: {UI_FONT_STACK};
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
}}
QDialog QLabel#formLabel {{
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    font-weight: 600;
    color: #bac2de;
    padding-right: 4px;
    min-width: 108px;
}}
QDialog QFrame#settingsCard {{
    background-color: #181825;
    border: 2px solid #313244;
    border-radius: 0px;
}}
QDialog QLabel#sectionTitle {{
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    font-weight: 700;
    color: #15E4BF;
    padding: 0 0 4px 0;
}}
QDialog QLabel#hintLabel {{
    font-size: {UI_BASE_FONT_SIZE_PX}px;
    color: #a6adc8;
    padding: 2px 0 6px 0;
    line-height: 1.45;
}}
QDialog QLabel#statsLabel {{
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    font-weight: 600;
    color: #15E4BF;
    padding: 10px 0 6px 0;
}}
QDialog QLabel#statusLabel {{
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    color: #a6adc8;
    padding: 4px 0;
}}
QDialog QLabel#titleLabel {{
    font-size: {UI_TITLE_FONT_SIZE_PX}px;
    font-weight: bold;
    color: #15E4BF;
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
    border: 2px solid #45475a;
    border-radius: 0px;
    background-color: #181825;
}}
QCheckBox::indicator:hover {{
    border-color: #6758FF;
}}
QCheckBox::indicator:checked {{
    background-color: #6758FF;
    border-color: #6758FF;
}}
QSpinBox {{
    background-color: #181825;
    color: #cdd6f4;
    border: 2px solid #45475a;
    border-radius: 0px;
    padding: 6px 8px;
    min-height: 32px;
    min-width: 80px;
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    font-family: {UI_FONT_STACK};
}}
QSpinBox::up-button, QSpinBox::down-button {{
    width: 24px;
    border: none;
    background-color: #313244;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: #45475a;
}}
QSpinBox::up-arrow, QSpinBox::down-arrow {{
    width: 8px;
    height: 8px;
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
    border: 2px solid #45475a;
    background-color: #313244;
}}
QWidget#stepperSpinBox QPushButton#stepperMinusBtn {{
    border-right: 1px solid #585b70;
}}
QWidget#stepperSpinBox QPushButton#stepperPlusBtn {{
    border-left: 1px solid #585b70;
}}
QWidget#stepperSpinBox QPushButton#stepperMinusBtn:hover,
QWidget#stepperSpinBox QPushButton#stepperPlusBtn:hover {{
    background-color: #45475a;
    border-color: #6758FF;
    color: #15E4BF;
}}
QWidget#stepperSpinBox QPushButton#stepperMinusBtn:disabled,
QWidget#stepperSpinBox QPushButton#stepperPlusBtn:disabled {{
    color: #6c7086;
    background-color: #181825;
    border-color: #313244;
}}
QWidget#stepperSpinBox QSpinBox#stepperValue {{
    border-top: 2px solid #45475a;
    border-bottom: 2px solid #45475a;
    border-left: none;
    border-right: none;
    min-width: 56px;
    max-width: 72px;
    min-height: 36px;
    padding: 4px 2px;
    font-size: {UI_TITLE_FONT_SIZE_PX}px;
    font-weight: 600;
}}
QListWidget {{
    background-color: #181825;
    color: #cdd6f4;
    border: 2px solid #45475a;
    border-radius: 0px;
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    padding: 4px;
    outline: none;
}}
QListWidget::item {{
    padding: 8px 10px;
    min-height: 28px;
    border-bottom: 1px solid #313244;
}}
QListWidget::item:selected {{
    background-color: #6758FF;
    color: #1e1e2e;
}}
QListWidget::item:hover {{
    background-color: #313244;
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
    background-color: #181825;
    color: #a6adc8;
    border: 2px solid #45475a;
    border-radius: 0px;
    padding: 6px 8px;
    font-size: {UI_BASE_FONT_SIZE_PX}px;
    font-family: {MONO_FONT_STACK};
}}
QPushButton {{
    background-color: #313244;
    color: #cdd6f4;
    border: 2px solid #45475a;
    border-radius: 0px;
    padding: 8px 14px;
    min-height: 28px;
    font-size: {UI_BASE_FONT_SIZE_PX}px;
}}
QPushButton:hover {{
    background-color: #45475a;
    border-color: #6758FF;
}}
QPushButton:pressed {{
    background-color: #585b70;
}}
QPushButton:disabled {{
    color: #6c7086;
    border-color: #313244;
}}
QPushButton#attachmentRemoveBtn {{
    background-color: #45475a;
    color: #cdd6f4;
    border: 2px solid #585b70;
    border-radius: 0px;
    padding: 0px;
    min-height: 24px;
    max-height: 24px;
    min-width: 24px;
    max-width: 24px;
    font-size: 16px;
    font-weight: bold;
}}
QPushButton#attachmentRemoveBtn:hover {{
    background-color: #FF5353;
    border-color: #FF5353;
    color: #1e1e2e;
}}
QPushButton#attachmentRemoveBtn:pressed {{
    background-color: #d94444;
    border-color: #d94444;
}}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox {{
    background-color: #181825;
    color: #cdd6f4;
    border: 2px solid #45475a;
    border-radius: 0px;
    padding: 8px 10px;
    min-height: 32px;
    font-size: {SETTINGS_DIALOG_FONT_SIZE_PX}px;
    selection-background-color: #6758FF;
    font-family: {UI_FONT_STACK};
}}
QComboBox::drop-down {{
    border: none;
    width: 28px;
}}
QComboBox QAbstractItemView {{
    background-color: #1e1e2e;
    border: 2px solid #45475a;
    selection-background-color: #6758FF;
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
    color: #15E4BF;
}}
QStatusBar {{
    background-color: #181825;
    color: #a6adc8;
    border-top: 2px solid #45475a;
    font-size: {UI_STATUS_BAR_FONT_SIZE_PX}px;
}}
QSplitter::handle {{
    background-color: #45475a;
    width: 2px;
}}
QScrollBar:vertical {{
    background: #181825;
    width: 12px;
    border: none;
}}
QScrollBar::handle:vertical {{
    background: #45475a;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""

STATUS_COLORS = {
    "idle": "#a6adc8",
    "thinking": "#FFB347",
    "responding": "#15E4BF",
    "waiting": "#6758FF",
    "error": "#FF5353",
}
