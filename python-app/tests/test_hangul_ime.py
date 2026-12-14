"""한글 IME 입력 복구 단위 테스트 / Unit tests for Hangul IME repair helpers."""

from __future__ import annotations

import sys
import unicodedata
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class HangulImeHelperTests(unittest.TestCase):
    """자모 분리·NFC 복구 / Jamo split and NFC repair helpers."""

    def test_nfc_composes_nfd_hangul_syllable(self) -> None:
        """NFD 한글을 NFC 음절로 정규화 / NFD Hangul becomes one NFC syllable."""
        # '한' in NFD = choseong ᄒ + jungseong ᅡ + jongseong ᆫ
        nfd = unicodedata.normalize("NFD", "한")
        self.assertGreater(len(nfd), 1)
        self.assertEqual(unicodedata.normalize("NFC", nfd), "한")

    def test_try_compose_jamo_run_builds_syllable(self) -> None:
        """호환 자모 열 조합 / Compose compatibility jamo into a syllable."""
        from local_pixel_office.gui.chat_input_edit import _try_compose_jamo_run

        self.assertEqual(_try_compose_jamo_run("한"[:0] + "ㅇㅏ"), "아")
        self.assertEqual(_try_compose_jamo_run("ㅇㅏㄴ"), "안")
        self.assertIsNone(_try_compose_jamo_run("ㅇ"))

    def test_attach_jongseong_merges_final(self) -> None:
        """종성 병합 / Attach jongseong onto an open syllable."""
        from local_pixel_office.gui.chat_input_edit import _attach_jongseong

        self.assertEqual(_attach_jongseong("아", "ㄴ"), "안")
        self.assertIsNone(_attach_jongseong("안", "ㄴ"))

    def test_korean_active_prefers_tis_over_latin_qt(self) -> None:
        """TIS 한글이면 Qt Latin이어도 한글로 판정 / Trust TIS Korean over Qt Latin locale."""
        from PyQt6.QtCore import QLocale
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication(sys.argv)
        from local_pixel_office.gui import chat_input_edit as cie

        with patch.object(cie, "_qt_input_locale", return_value=QLocale(QLocale.Language.English)):
            with patch.object(cie, "_macos_system_input_is_korean", return_value=True):
                self.assertTrue(cie._korean_input_active_now())

    def test_korean_inactive_when_tis_says_abc(self) -> None:
        """TIS ABC면 비한글 / TIS ABC means non-Korean."""
        from PyQt6.QtCore import QLocale
        from PyQt6.QtWidgets import QApplication

        QApplication.instance() or QApplication(sys.argv)
        from local_pixel_office.gui import chat_input_edit as cie

        with patch.object(cie, "_qt_input_locale", return_value=QLocale(QLocale.Language.Korean)):
            with patch.object(cie, "_macos_system_input_is_korean", return_value=False):
                # Qt Korean이 있으면 True가 우선 / Explicit Qt Korean still wins
                self.assertTrue(cie._korean_input_active_now())
        with patch.object(cie, "_qt_input_locale", return_value=QLocale(QLocale.Language.English)):
            with patch.object(cie, "_macos_system_input_is_korean", return_value=False):
                self.assertFalse(cie._korean_input_active_now())


if __name__ == "__main__":
    unittest.main()
