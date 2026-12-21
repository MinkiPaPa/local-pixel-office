"""ChatInputEdit 키 입력(특수문자·숫자·한글 IME) 단위 테스트 / Unit tests for ChatInputEdit key handling."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication

from local_pixel_office.gui.chat_input_edit import ChatInputEdit


def _ensure_qapp() -> QApplication:
    """테스트용 QApplication 인스턴스 확보 / Ensure a QApplication exists for widget tests."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_key_press(key: Qt.Key, text: str) -> QKeyEvent:
    """테스트용 QKeyEvent 생성 / Create a KeyPress QKeyEvent for testing."""
    return QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, text)


class ChatInputEditKeyHandlingTests(unittest.TestCase):
    """한글 입력 상태에서 특수문자·숫자·영문 키 처리 검증 / Verify key handling under Korean IME."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = _ensure_qapp()

    def test_korean_ime_allows_punctuation_digits_and_space(self) -> None:
        """한글 입력 상태에서도 마침표·특수문자·숫자·공백이 정상 입력되어야 함 / Allow punctuation, digits, and space under Korean IME."""
        with patch("local_pixel_office.gui.chat_input_edit._korean_input_active_now", return_value=True):
            edit = ChatInputEdit()
            edit._guard_first_syllable = True
            edit._awaiting_first_ime = True

            samples = [
                (Qt.Key.Key_Period, "."),
                (Qt.Key.Key_Comma, ","),
                (Qt.Key.Key_Question, "?"),
                (Qt.Key.Key_Exclam, "!"),
                (Qt.Key.Key_Space, " "),
                (Qt.Key.Key_1, "1"),
                (Qt.Key.Key_At, "@"),
                (Qt.Key.Key_Minus, "-"),
            ]
            for qt_key, ch in samples:
                edit.keyPressEvent(_make_key_press(qt_key, ch))

            self.assertEqual(edit.toPlainText(), ".,?! 1@-")

    def test_korean_ime_still_defers_ascii_letters(self) -> None:
        """한글 입력 상태에서 영문 알파벳은 IME 조합을 위해 직접 삽입을 차단해야 함 / Defer ASCII letters to Korean IME."""
        with patch("local_pixel_office.gui.chat_input_edit._korean_input_active_now", return_value=True):
            edit = ChatInputEdit()
            edit.keyPressEvent(_make_key_press(Qt.Key.Key_D, "d"))
            edit.keyPressEvent(_make_key_press(Qt.Key.Key_K, "k"))
            self.assertEqual(edit.toPlainText(), "")

    def test_english_input_allows_letters_and_punctuation(self) -> None:
        """영문 입력 상태에서는 알파벳과 특수문자 모두 정상 입력되어야 함 / Allow letters and punctuation under English input."""
        with patch("local_pixel_office.gui.chat_input_edit._korean_input_active_now", return_value=False):
            edit = ChatInputEdit()
            for qt_key, ch in [
                (Qt.Key.Key_H, "h"),
                (Qt.Key.Key_I, "i"),
                (Qt.Key.Key_Period, "."),
            ]:
                edit.keyPressEvent(_make_key_press(qt_key, ch))
            self.assertEqual(edit.toPlainText(), "hi.")


if __name__ == "__main__":
    unittest.main()
