"""채팅 입력 위젯 / Chat input widget with Korean IME support."""

from __future__ import annotations

import ctypes
import subprocess
import sys
import unicodedata
from ctypes import c_char_p, c_void_p

from PyQt6.QtCore import QLocale, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QGuiApplication,
    QInputMethodEvent,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPalette,
    QTextCursor,
)
from PyQt6.QtWidgets import QTextEdit

from local_pixel_office.constants import (
    CHAT_IME_WARMUP_CHAR,
    CHAT_INPUT_CARET_BLINK_MS,
    CHAT_INPUT_CARET_COLOR,
    CHAT_INPUT_CARET_WIDTH,
    CHAT_INPUT_FONT_FAMILIES,
    CHAT_INPUT_FONT_SIZE_PT,
    CHAT_INPUT_MAX_ASCII_LEAK_CHARS,
    CHAT_INPUT_SOURCE_POLL_MS,
)

# IME 직접 삽입을 허용할 키 / Keys that always use default QTextEdit handling
_IME_PASSTHROUGH_KEYS = frozenset(
    {
        Qt.Key.Key_Backspace,
        Qt.Key.Key_Delete,
        Qt.Key.Key_Left,
        Qt.Key.Key_Right,
        Qt.Key.Key_Up,
        Qt.Key.Key_Down,
        Qt.Key.Key_Home,
        Qt.Key.Key_End,
        Qt.Key.Key_PageUp,
        Qt.Key.Key_PageDown,
        Qt.Key.Key_Tab,
        Qt.Key.Key_Escape,
    }
)

# 영문 입력 소스로 간주할 Qt 로케일 / Qt locales treated as Latin/English input
_LATIN_INPUT_LANGUAGES = frozenset(
    {
        QLocale.Language.English,
        QLocale.Language.C,
    }
)

# 초성 자모 → 인덱스 / Choseong jamo to index
_CHOSEONG_INDEX = {
    "ㄱ": 0,
    "ㄲ": 1,
    "ㄴ": 2,
    "ㄷ": 3,
    "ㄸ": 4,
    "ㄹ": 5,
    "ㅁ": 6,
    "ㅂ": 7,
    "ㅃ": 8,
    "ㅅ": 9,
    "ㅆ": 10,
    "ㅇ": 11,
    "ㅈ": 12,
    "ㅉ": 13,
    "ㅊ": 14,
    "ㅋ": 15,
    "ㅌ": 16,
    "ㅍ": 17,
    "ㅎ": 18,
}

# 중성 자모 → 인덱스 / Jungseong jamo to index
_JUNGSEONG_INDEX = {
    "ㅏ": 0,
    "ㅐ": 1,
    "ㅑ": 2,
    "ㅒ": 3,
    "ㅓ": 4,
    "ㅔ": 5,
    "ㅕ": 6,
    "ㅖ": 7,
    "ㅗ": 8,
    "ㅘ": 9,
    "ㅙ": 10,
    "ㅚ": 11,
    "ㅛ": 12,
    "ㅜ": 13,
    "ㅝ": 14,
    "ㅞ": 15,
    "ㅟ": 16,
    "ㅠ": 17,
    "ㅡ": 18,
    "ㅢ": 19,
    "ㅣ": 20,
}

# 종성 자모 → 유니코드 종성 인덱스 / Jongseong jamo to Unicode final index
_JONGSEONG_INDEX = {
    "ㄱ": 1,
    "ㄲ": 2,
    "ㄳ": 3,
    "ㄴ": 4,
    "ㄵ": 5,
    "ㄶ": 6,
    "ㄷ": 7,
    "ㄹ": 8,
    "ㄺ": 9,
    "ㄻ": 10,
    "ㄼ": 11,
    "ㄽ": 12,
    "ㄾ": 13,
    "ㄿ": 14,
    "ㅀ": 15,
    "ㅁ": 16,
    "ㅂ": 17,
    "ㅄ": 18,
    "ㅅ": 19,
    "ㅆ": 20,
    "ㅇ": 21,
    "ㅈ": 22,
    "ㅊ": 23,
    "ㅋ": 24,
    "ㅌ": 25,
    "ㅍ": 26,
    "ㅎ": 27,
}

def _is_compat_jamo(ch: str) -> bool:
    """호환 자모 여부 / Whether a character is a compatibility Hangul jamo."""
    if not ch:
        return False
    return 0x3131 <= ord(ch) <= 0x318E


def _is_hangul_char(ch: str) -> bool:
    """한글 여부 / Whether a character is Hangul."""
    if not ch:
        return False
    code = ord(ch)
    return (
        0xAC00 <= code <= 0xD7A3
        or 0x1100 <= code <= 0x11FF
        or 0x3130 <= code <= 0x318F
        or 0xA960 <= code <= 0xA97F
        or 0xD7B0 <= code <= 0xD7FF
    )


def _is_hangul_syllable(ch: str) -> bool:
    """완성형 한글 음절 여부 / Whether a character is a composed Hangul syllable."""
    if not ch:
        return False
    return 0xAC00 <= ord(ch) <= 0xD7A3


def _try_compose_jamo_run(jamos: str) -> str | None:
    """자모 열을 음절로 조합 / Compose a jamo sequence into one Hangul syllable."""
    if len(jamos) == 2:
        cho = _CHOSEONG_INDEX.get(jamos[0])
        jung = _JUNGSEONG_INDEX.get(jamos[1])
        if cho is not None and jung is not None:
            return chr(0xAC00 + cho * 588 + jung * 28)
    if len(jamos) == 3:
        cho = _CHOSEONG_INDEX.get(jamos[0])
        jung = _JUNGSEONG_INDEX.get(jamos[1])
        jong = _JONGSEONG_INDEX.get(jamos[2])
        if cho is not None and jung is not None and jong is not None:
            return chr(0xAC00 + cho * 588 + jung * 28 + jong)
    return None


def _attach_jongseong(syllable: str, jong_jamo: str) -> str | None:
    """종성 자모를 앞 음절에 결합 / Attach a jongseong jamo to the previous syllable."""
    if len(syllable) != 1 or len(jong_jamo) != 1:
        return None
    code = ord(syllable)
    if not _is_hangul_syllable(syllable):
        return None
    if (code - 0xAC00) % 28 != 0:
        return None
    jong_index = _JONGSEONG_INDEX.get(jong_jamo)
    if jong_index is None:
        return None
    return chr(code + jong_index)


def _macos_input_source_id_via_tis() -> str:
    """
    TIS로 현재 입력 소스 ID 조회 (한글 IME 포함).
    Read current input source id via Text Input Source API (includes Korean IME).
    """
    if sys.platform != "darwin":
        return ""
    try:
        hi = ctypes.CDLL(
            "/System/Library/Frameworks/ApplicationServices.framework"
            "/Frameworks/HIToolbox.framework/HIToolbox"
        )
        cf = ctypes.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )
        tis_copy = hi.TISCopyCurrentKeyboardInputSource
        tis_copy.restype = c_void_p
        tis_get = hi.TISGetInputSourceProperty
        tis_get.argtypes = [c_void_p, c_void_p]
        tis_get.restype = c_void_p
        prop_id = c_void_p.in_dll(hi, "kTISPropertyInputSourceID")
        source = tis_copy()
        if not source:
            return ""
        cf_str = tis_get(source, prop_id)
        if not cf_str:
            return ""
        buf = ctypes.create_string_buffer(512)
        cf.CFStringGetCString.argtypes = [c_void_p, c_char_p, ctypes.c_long, ctypes.c_uint32]
        cf.CFStringGetCString.restype = ctypes.c_bool
        # kCFStringEncodingUTF8 = 0x08000100
        if not cf.CFStringGetCString(cf_str, buf, 512, 0x08000100):
            return ""
        return buf.value.decode("utf-8", errors="replace").strip()
    except Exception:  # noqa: BLE001 - fall back to defaults
        return ""


def _macos_input_source_id_via_defaults() -> str:
    """defaults 폴백 (레이아웃 위주) / Fallback layout id from defaults."""
    try:
        result = subprocess.run(
            [
                "defaults",
                "read",
                "com.apple.HIToolbox",
                "AppleCurrentKeyboardLayoutInputSourceID",
            ],
            capture_output=True,
            text=True,
            timeout=0.3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()


def _macos_system_input_is_korean() -> bool | None:
    """
    macOS 현재 한글 입력 소스 여부.
    Whether the current macOS input source is Korean.
    Returns None when detection fails (unknown).
    """
    if sys.platform != "darwin":
        return None
    source_id = _macos_input_source_id_via_tis() or _macos_input_source_id_via_defaults()
    if not source_id:
        return None
    lowered = source_id.lower()
    if "korean" in lowered or "kotoeri" in lowered or "hangul" in lowered:
        return True
    if any(
        token in lowered
        for token in ("abc", "u.s.", "british", "australian", "canadian", "irish")
    ):
        return False
    return None


def _qt_input_locale() -> QLocale:
    """Qt IME 로케일 / Locale reported by Qt input method."""
    return QGuiApplication.inputMethod().locale()


def _qt_input_is_latin(self_locale: QLocale | None = None) -> bool:
    """영문(라틴) 입력 소스 여부 / Whether Qt reports a Latin/English input source."""
    locale = self_locale or _qt_input_locale()
    return locale.language() in _LATIN_INPUT_LANGUAGES


def _korean_input_active_now() -> bool:
    """
    현재 한글 입력 소스 여부 (실시간).
    Whether Korean input is active right now.
    Prefer macOS TIS (IME) over Qt locale — Qt often stays English while Hangul IME is on.
    """
    locale = _qt_input_locale()
    if locale.language() == QLocale.Language.Korean:
        return True
    if sys.platform == "darwin":
        mac = _macos_system_input_is_korean()
        if mac is True:
            return True
        if mac is False:
            return False
        # TIS 미확인 시: Qt가 Latin이 아니면 한글로 간주 (오탐보다 미탐 방지)
        # If TIS unknown, treat non-Latin Qt locale as Korean to avoid missed detection
        return not _qt_input_is_latin(locale)
    if _qt_input_is_latin(locale):
        return False
    return False


def _is_ascii_letter_text(text: str) -> bool:
    """한글 두벌식 IME 조합 대상인 ASCII 영문 알파벳 여부 / Whether text is ASCII letters composed by Korean IME."""
    return bool(text) and text.isascii() and text.isalpha()


class ChatInputEdit(QTextEdit):
    """한글 IME 지원 채팅 입력 / Chat input with Korean IME-friendly handling."""

    send_requested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("chatInputEdit")
        self.setAcceptRichText(False)
        # macOS 한글 IME 준비(문서 편집) 후 Qt 기본 커서 깜빡임이 멈추므로 직접 그린다
        # Qt's native caret stops blinking after the macOS IME warmup edit, so draw our own
        self.setCursorWidth(0)
        self._caret_visible = False
        self._caret_timer = QTimer(self)
        self._caret_timer.setInterval(CHAT_INPUT_CARET_BLINK_MS)
        self._caret_timer.timeout.connect(self._toggle_caret)
        self.cursorPositionChanged.connect(self._restart_caret_blink)
        self.textChanged.connect(self._restart_caret_blink)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Text, QColor("#e4e8f7"))
        self.setPalette(pal)
        self.viewport().setPalette(pal)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        self.setInputMethodHints(Qt.InputMethodHint.ImhNone)
        self._ime_has_preedit = False
        self._awaiting_first_ime = False
        self._guard_first_syllable = False
        self._saved_placeholder = ""
        self._last_korean_input_active = _korean_input_active_now()
        self._input_poll_timer = QTimer(self)
        self._input_poll_timer.setInterval(CHAT_INPUT_SOURCE_POLL_MS)
        self._input_poll_timer.timeout.connect(self._check_input_source_transition)
        self._apply_font()
        self._install_send_shortcuts()

    def _apply_font(self) -> None:
        """한글 조합용 폰트 적용 / Apply Korean-friendly font."""
        font = QFont()
        font.setFamilies(CHAT_INPUT_FONT_FAMILIES)
        font.setPointSize(CHAT_INPUT_FONT_SIZE_PT)
        self.setFont(font)

    def _caret_should_draw(self) -> bool:
        """커서 표시 조건 (포커스 + 활성 창 + 조합 중 아님) / Caret draw condition."""
        return (
            self._caret_visible
            and self.hasFocus()
            and self.isActiveWindow()
            and not self._ime_has_preedit
        )

    def _restart_caret_blink(self) -> None:
        """입력/이동 시 커서를 즉시 표시하고 깜빡임 재시작 / Show caret now and restart blink."""
        if not self.hasFocus():
            return
        self._caret_visible = True
        self._caret_timer.start()
        self.viewport().update()

    def _stop_caret_blink(self) -> None:
        """커서 깜빡임 중지 및 숨김 / Stop blinking and hide the caret."""
        self._caret_timer.stop()
        self._caret_visible = False
        self.viewport().update()

    def _toggle_caret(self) -> None:
        """깜빡임 타이머 콜백 / Blink timer tick."""
        self._caret_visible = not self._caret_visible
        self.viewport().update()

    def _install_send_shortcuts(self) -> None:
        """전송 단축키 (IME 간섭 없음) / Send shortcuts without IME interference."""
        for sequence in ("Meta+Return", "Ctrl+Return"):
            action = QAction(self)
            action.setShortcut(QKeySequence(sequence))
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            action.triggered.connect(self.send_requested.emit)
            self.addAction(action)

    def _on_switched_to_korean(self) -> None:
        """영문→한글 전환 처리 / Handle English-to-Korean input source switch."""
        self._guard_first_syllable = True
        self._awaiting_first_ime = True
        self._ime_has_preedit = False
        self._warmup_macos_ime()

    def _on_switched_from_korean(self) -> None:
        """한글→영문 전환 처리 / Handle Korean-to-English input source switch."""
        self._guard_first_syllable = False
        self._awaiting_first_ime = False
        self._ime_has_preedit = False

    def _check_input_source_transition(self) -> None:
        """입력 소스 전환 감지 / Detect input source transitions."""
        korean_now = _korean_input_active_now()
        if korean_now and not self._last_korean_input_active:
            self._on_switched_to_korean()
        elif not korean_now and self._last_korean_input_active:
            self._on_switched_from_korean()
        self._last_korean_input_active = korean_now

    def _should_defer_key_to_ime_only(self, event: QKeyEvent) -> bool:
        """한글 IME 조합 중 직접 삽입 차단 / Block QTextEdit insert during Korean IME composition."""
        # preedit 중이면 한글 감지가 틀려도 라틴 삽입 차단 / Always block latin while composing
        koreanish = (
            _korean_input_active_now()
            or self._ime_has_preedit
            or self._guard_first_syllable
            or self._awaiting_first_ime
        )
        if not koreanish:
            return False
        if event.key() in _IME_PASSTHROUGH_KEYS:
            return False
        modifiers = event.modifiers()
        if modifiers & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.MetaModifier
            | Qt.KeyboardModifier.AltModifier
        ):
            return False
        text = event.text()
        if not text or not text.isprintable():
            return False
        # 한글 IME가 조합하는 키는 영문 알파벳(a-z, A-Z)뿐이므로
        # 마침표·쉼표 등 특수문자, 숫자, 공백은 직접 입력을 허용한다.
        # Korean IME only composes ASCII letters (a-z, A-Z); allow punctuation, digits, and space directly.
        if not _is_ascii_letter_text(text):
            return False
        return (
            self._guard_first_syllable
            or self._awaiting_first_ime
            or self._ime_has_preedit
            or text.isascii()
        )

    def _warmup_macos_ime(self) -> None:
        """
        macOS 한글 IME 포커스 준비 (reset 호출 금지 — 조합 중 reset은 자모 분리 유발).
        Prime macOS Korean IME focus without im.reset() (reset splits Hangul composition).
        """
        im = QGuiApplication.inputMethod()
        self.updateMicroFocus(Qt.InputMethodQuery.ImQueryAll)
        im.update(Qt.InputMethodQuery.ImQueryAll)
        if not _korean_input_active_now():
            self._awaiting_first_ime = False
            self._guard_first_syllable = False
            return
        cursor = self.textCursor()
        anchor = cursor.position()
        cursor.beginEditBlock()
        cursor.insertText(CHAT_IME_WARMUP_CHAR)
        cursor.setPosition(anchor)
        cursor.setPosition(anchor + len(CHAT_IME_WARMUP_CHAR), QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        cursor.endEditBlock()
        self._awaiting_first_ime = True
        self.updateMicroFocus(Qt.InputMethodQuery.ImQueryAll)
        im.update(Qt.InputMethodQuery.ImQueryAll)

    def _strip_ascii_leaks_before(self, position: int) -> None:
        """IME 조합 전 유입된 라틴 문자 제거 / Remove latin chars leaked before IME commit."""
        text = self.toPlainText()
        start = position
        while start > 0 and text[start - 1].isascii() and text[start - 1].isalpha():
            start -= 1
            if position - start >= CHAT_INPUT_MAX_ASCII_LEAK_CHARS:
                break
        if start == position:
            return
        next_index = position
        if next_index < len(text) and not _is_hangul_char(text[next_index]):
            return
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.setPosition(start)
        cursor.setPosition(position, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        cursor.endEditBlock()

    def _merge_orphan_jongseong_at_cursor(self) -> None:
        """분리된 종성 자모 병합 (아 ㄴ → 안) / Merge split jongseong jamo (e.g. 아 + ㄴ → 안)."""
        cursor = self.textCursor()
        end = cursor.position()
        text = self.toPlainText()
        if end <= 0:
            return

        jamo_end = end
        jamo_start = jamo_end - 1
        while jamo_start >= 0 and text[jamo_start].isspace():
            jamo_start -= 1
        if jamo_start < 0:
            return
        jong_jamo = text[jamo_start]
        if jong_jamo not in _JONGSEONG_INDEX:
            return

        syllable_end = jamo_start
        while syllable_end > 0 and text[syllable_end - 1].isspace():
            syllable_end -= 1
        if syllable_end <= 0:
            return
        syllable_char = text[syllable_end - 1]
        merged = _attach_jongseong(syllable_char, jong_jamo)
        if not merged:
            return

        replace_start = syllable_end - 1
        cursor.beginEditBlock()
        cursor.setPosition(replace_start)
        cursor.setPosition(jamo_end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(merged)
        cursor.endEditBlock()

    def _compose_trailing_jamo_at_cursor(self) -> None:
        """분리된 자모 열 병합 (ㅇㅏㄴ → 안) / Merge split jamo run (e.g. ㅇㅏㄴ → 안)."""
        cursor = self.textCursor()
        end = cursor.position()
        text = self.toPlainText()
        if end <= 0:
            return

        jamos: list[str] = []
        index = end - 1
        while index >= 0 and _is_compat_jamo(text[index]):
            jamos.append(text[index])
            index -= 1
            if len(jamos) >= 5:
                break
        jamos.reverse()
        if len(jamos) < 2:
            return

        for length in (3, 2):
            if len(jamos) < length:
                continue
            run = "".join(jamos[-length:])
            syllable = _try_compose_jamo_run(run)
            if not syllable:
                continue
            replace_start = end - length
            cursor.beginEditBlock()
            cursor.setPosition(replace_start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(syllable)
            cursor.endEditBlock()
            return

    def _normalize_nfc_around_cursor(self) -> None:
        """
        커서 주변 NFD 한글을 NFC로 정규화 (자모 분리 표시 방지).
        Normalize nearby Hangul from NFD to NFC so syllables are not shown as split jamo.
        """
        cursor = self.textCursor()
        pos = cursor.position()
        text = self.toPlainText()
        if not text:
            return
        start = max(0, pos - 24)
        end = min(len(text), pos + 8)
        chunk = text[start:end]
        normalized = unicodedata.normalize("NFC", chunk)
        if normalized == chunk:
            return
        # 커서 상대 위치 보존 / Preserve caret relative to normalized prefix
        prefix = unicodedata.normalize("NFC", text[start:pos])
        cursor.beginEditBlock()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(normalized)
        cursor.setPosition(start + len(prefix))
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def _fix_korean_after_commit(self) -> None:
        """커밋 후 한글 분리 복구 / Repair split Hangul after an IME commit."""
        # 1) macOS NFD → NFC  2) 종성 병합  3) 호환 자모 열 조합
        self._normalize_nfc_around_cursor()
        self._strip_ascii_leaks_before(self.textCursor().position())
        self._merge_orphan_jongseong_at_cursor()
        self._compose_trailing_jamo_at_cursor()

    def _cursor_preceded_by_syllable(self) -> bool:
        """커서 앞 완성 음절 여부 / Whether a composed syllable sits before the cursor."""
        position = self.textCursor().position()
        if position <= 0:
            return False
        text = self.toPlainText()
        index = position - 1
        while index >= 0 and text[index].isspace():
            index -= 1
        return index >= 0 and _is_hangul_syllable(text[index])

    def _clear_first_syllable_guard_if_ready(self) -> None:
        """첫 음절 조합 완료 시 가드 해제 / Clear first-syllable guard once composition is stable."""
        if not self._guard_first_syllable:
            return
        if self._cursor_preceded_by_syllable():
            self._guard_first_syllable = False
            self._awaiting_first_ime = False

    def setPlaceholderText(self, text: str) -> None:  # noqa: N802 - Qt API
        """안내 문구 저장 (포커스 중에는 숨김) / Store placeholder text (hidden while focused)."""
        self._saved_placeholder = text or ""
        super().setPlaceholderText("" if self.hasFocus() else self._saved_placeholder)

    def focusInEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        """포커스 획득 시 안내 문구 숨김 및 IME 준비 / Hide placeholder and prime IME on focus."""
        super().focusInEvent(event)
        super().setPlaceholderText("")
        self.ensureCursorVisible()
        self._ime_has_preedit = False
        self._restart_caret_blink()
        self._last_korean_input_active = _korean_input_active_now()
        self._guard_first_syllable = self._last_korean_input_active
        self._awaiting_first_ime = self._last_korean_input_active
        self._input_poll_timer.start()
        QTimer.singleShot(0, self._warmup_macos_ime)

    def focusOutEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        """포커스 해제 시 안내 문구 복원 및 조합 상태 초기화 / Restore placeholder and reset IME on blur."""
        self._input_poll_timer.stop()
        self._stop_caret_blink()
        self._awaiting_first_ime = False
        self._guard_first_syllable = False
        self._ime_has_preedit = False
        super().setPlaceholderText(self._saved_placeholder)
        super().focusOutEvent(event)

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        """기본 렌더링 후 직접 커서 그리기 / Paint text, then draw the self-managed caret."""
        super().paintEvent(event)
        if not self._caret_should_draw():
            return
        rect = self.cursorRect()
        # 빈 문서에서 IME 준비 후 커서 높이가 줄어드는 경우 보정 / Keep full line height on empty doc
        height = max(rect.height(), self.fontMetrics().height())
        painter = QPainter(self.viewport())
        painter.fillRect(rect.x(), rect.y(), CHAT_INPUT_CARET_WIDTH, height, QColor(CHAT_INPUT_CARET_COLOR))
        painter.end()

    def changeEvent(self, event) -> None:  # noqa: ANN001, N802 - Qt API
        """입력 소스 변경 시 IME 재초기화 / Re-prime IME on input source change."""
        if event.type() == event.Type.ActivationChange:
            # 창 활성 상태에 맞춰 커서 표시 갱신 / Sync caret with window activation
            if self.isActiveWindow():
                self._restart_caret_blink()
            else:
                self.viewport().update()
        if event.type() == event.Type.LanguageChange:
            self._check_input_source_transition()
            if _korean_input_active_now():
                QTimer.singleShot(0, self._warmup_macos_ime)
        super().changeEvent(event)

    def inputMethodQuery(self, query: Qt.InputMethodQuery):  # noqa: ANN001, N802
        """IME 후보창 위치 제공 / Provide cursor rect for IME candidate window."""
        if query == Qt.InputMethodQuery.ImCursorRectangle:
            return self.cursorRect()
        return super().inputMethodQuery(query)

    def insertFromMimeData(self, source) -> None:  # noqa: ANN001, N802 - Qt API
        """붙여넣기 시 NFC 정규화 / Normalize pasted text to NFC Hangul."""
        if source is None:
            return
        if source.hasText():
            text = unicodedata.normalize("NFC", source.text())
            self.textCursor().insertText(text)
            return
        super().insertFromMimeData(source)

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:  # noqa: N802
        """IME 이벤트 처리 + 누수/분리 문자 정리 / Handle IME events and fix leaked/split chars."""
        if event.preeditString():
            self._guard_first_syllable = False
            self._awaiting_first_ime = False
        self._ime_has_preedit = bool(event.preeditString())
        super().inputMethodEvent(event)
        if not event.preeditString():
            self._ime_has_preedit = False
        # 조합 시작/종료 시 커서 표시 갱신 / Refresh caret when composition starts or ends
        self._restart_caret_blink()
        if not event.commitString():
            return
        # 커밋 문자열은 항상 NFC 복구 — 한글 소스 오탐 시에도 자모 분리 방지
        # Always NFC-repair on commit so Hangul split is fixed even if source detection fails
        self._fix_korean_after_commit()
        if _korean_input_active_now():
            self._clear_first_syllable_guard_if_ready()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """한글 IME 키는 직접 삽입하지 않음 / Route Korean IME keys without direct insert."""
        self._check_input_source_transition()
        if self._should_defer_key_to_ime_only(event):
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Shift 릴리스 무시 (Qt 한글 조합 버그 회피) / Ignore Shift release (Qt Hangul workaround)."""
        if event.key() == Qt.Key.Key_Shift and _korean_input_active_now():
            event.accept()
            return
        super().keyReleaseEvent(event)
