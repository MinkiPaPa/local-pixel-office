"""음성 입력(STT) 헬퍼 / Speech-to-text helpers for macOS dictation."""

from __future__ import annotations

import shutil
import subprocess


def system_dictation_available() -> bool:
    """macOS 환경 여부 / Whether we are on macOS where system dictation exists."""
    import sys

    return sys.platform == "darwin"


def start_system_dictation() -> tuple[bool, str]:
    """
    시스템 받아쓰기 안내/트리거.
    Prefer focusing the chat box and guiding Fn-Fn; optionally poke Accessibility.
    Returns (ok, message).
    """
    if not system_dictation_available():
        return False, "음성 입력은 macOS에서만 지원합니다."
    # 시스템 받아쓰기는 OS 단축키에 의존 / Rely on OS dictation shortcut
    # Accessibility로 키 입력을 강제하지 않음 (권한·보안) / Do not synthesize keystrokes
    return (
        True,
        "채팅 입력창에 커서를 둔 뒤 Fn 키를 두 번 눌러 받아쓰기를 시작하세요.\n"
        "(시스템 설정 → 키보드 → 받아쓰기에서 활성화되어 있어야 합니다.)",
    )


def try_local_whisper_transcribe(
    wav_path: str,
    *,
    timeout_sec: float = 120.0,
) -> tuple[str | None, str | None]:
    """
    PATH의 whisper CLI가 있으면 변환 시도.
    Optional local whisper CLI transcription; returns (text, error).
    """
    binary = shutil.which("whisper")
    if not binary:
        return None, "whisper CLI가 없습니다 (선택 설치)."
    try:
        completed = subprocess.run(
            [binary, wav_path, "--model", "base", "--language", "ko", "--output_format", "txt"],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, str(exc)
    if completed.returncode != 0:
        return None, (completed.stderr or completed.stdout or "whisper failed").strip()
    # whisper는 보통 같은 이름 .txt 생성 / Usually writes sibling .txt
    from pathlib import Path

    txt = Path(wav_path).with_suffix(".txt")
    if txt.is_file():
        try:
            return txt.read_text(encoding="utf-8").strip(), None
        except OSError as exc:
            return None, str(exc)
    out = (completed.stdout or "").strip()
    return (out or None), None if out else "empty transcription"


def describe_speech_status() -> str:
    """설정/상태에 쓸 한 줄 / One-line speech capability status."""
    if not system_dictation_available():
        return "음성 입력: 미지원 플랫폼"
    whisper = "있음" if shutil.which("whisper") else "없음"
    return f"음성 입력: macOS 받아쓰기 · whisper CLI {whisper}"
