"""requirements.lock 핀·형식 검사 / Lockfile pin and format checks."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LOCK_FILE = ROOT / "requirements.lock"
PIN_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]+==[A-Za-z0-9_.+\-]+$")
EDITABLE_PATTERN = re.compile(r"^-e\s+")
RUNTIME_PACKAGES = (
    "PyQt6",
    "requests",
    "pillow",
    "pypdf",
    "python-docx",
    "openpyxl",
    "python-pptx",
    "mcp",
    "ddgs",
)


def _lock_lines() -> list[str]:
    """lock 파일 유효 라인 / Non-empty, non-comment lock lines."""
    text = LOCK_FILE.read_text(encoding="utf-8")
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


class RequirementsLockTests(unittest.TestCase):
    """requirements.lock freeze 계약 / Lockfile freeze contract."""

    def test_lockfile_exists(self) -> None:
        """lock 파일 존재 / Lockfile is present."""
        self.assertTrue(LOCK_FILE.is_file(), f"missing {LOCK_FILE}")

    def test_lockfile_has_no_editable_paths(self) -> None:
        """머신별 editable 경로 금지 / No machine-specific -e paths."""
        for line in _lock_lines():
            self.assertFalse(
                EDITABLE_PATTERN.match(line),
                f"editable install must not appear in lockfile: {line}",
            )

    def test_lockfile_lines_are_pinned(self) -> None:
        """모든 의존성이 == 핀 / Every dependency is pinned with ==."""
        lines = _lock_lines()
        self.assertGreater(len(lines), 10)
        for line in lines:
            self.assertRegex(
                line,
                PIN_PATTERN,
                f"unpinned or invalid lock line: {line}",
            )

    def test_lockfile_pins_runtime_dependencies(self) -> None:
        """런타임 패키지가 lock에 핀됨 / Runtime deps from pyproject are pinned."""
        names = {line.split("==", 1)[0].lower() for line in _lock_lines()}
        for package in RUNTIME_PACKAGES:
            self.assertIn(
                package.lower(),
                names,
                f"{package} must be pinned in requirements.lock",
            )


if __name__ == "__main__":
    unittest.main()
