"""알림음 / Notification sound."""

from __future__ import annotations

import subprocess
import sys


def play_chime(enabled: bool = True) -> None:
    """에이전트 응답 완료 알림음 / Play chime on agent turn completion."""
    if not enabled:
        return
    if sys.platform == "darwin":
        try:
            subprocess.Popen(
                ["afplay", "/System/Library/Sounds/Glass.aiff"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass
