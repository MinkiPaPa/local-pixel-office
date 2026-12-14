"""터미널 감사 로그 테스트 / Terminal audit log unit tests."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from local_pixel_office.mcp import terminal_audit


class TerminalAuditTests(unittest.TestCase):
    """감사 JSONL 기록 / Append-only audit JSONL."""

    def test_append_and_read_tail(self) -> None:
        """기록 후 tail 조회 / Append then read recent records."""
        with tempfile.TemporaryDirectory() as tmp:
            audit_file = Path(tmp) / "terminal_audit.jsonl"
            with patch.object(terminal_audit, "TERMINAL_AUDIT_FILE", audit_file), patch.object(
                terminal_audit, "MCP_DIR", Path(tmp)
            ):
                terminal_audit.append_terminal_audit(
                    event="run",
                    tool="run_command",
                    command="git status",
                    cwd="/tmp/ws",
                )
                terminal_audit.append_terminal_audit(
                    event="completed",
                    tool="run_command",
                    command="git status",
                    cwd="/tmp/ws",
                    exit_code=0,
                )
                records = terminal_audit.read_terminal_audit_tail(10)
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0]["event"], "run")
            self.assertEqual(records[1]["exit_code"], 0)
            self.assertNotIn("stdout", records[0])
            raw = audit_file.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(raw), 2)
            self.assertEqual(json.loads(raw[0])["command"], "git status")

    def test_truncates_long_command(self) -> None:
        """긴 명령은 잘라 저장 / Long commands are truncated in the log."""
        with tempfile.TemporaryDirectory() as tmp:
            audit_file = Path(tmp) / "terminal_audit.jsonl"
            long_cmd = "x" * 800
            with patch.object(terminal_audit, "TERMINAL_AUDIT_FILE", audit_file), patch.object(
                terminal_audit, "MCP_DIR", Path(tmp)
            ):
                terminal_audit.append_terminal_audit(
                    event="run",
                    tool="run_command",
                    command=long_cmd,
                )
                records = terminal_audit.read_terminal_audit_tail(1)
            self.assertEqual(len(records), 1)
            self.assertTrue(records[0]["command"].endswith("…"))
            self.assertLessEqual(len(records[0]["command"]), 501)

    def test_format_and_clear(self) -> None:
        """포맷·비우기 / Format lines and clear file."""
        with tempfile.TemporaryDirectory() as tmp:
            audit_file = Path(tmp) / "terminal_audit.jsonl"
            with patch.object(terminal_audit, "TERMINAL_AUDIT_FILE", audit_file), patch.object(
                terminal_audit, "MCP_DIR", Path(tmp)
            ):
                terminal_audit.append_terminal_audit(
                    event="allowed",
                    tool="run_command",
                    command="git status",
                    cwd="/tmp/ws",
                    detail="user_confirm",
                )
                text = terminal_audit.format_terminal_audit_lines(
                    terminal_audit.read_terminal_audit_tail(5)
                )
                self.assertIn("allowed", text)
                self.assertIn("git status", text)
                terminal_audit.clear_terminal_audit()
                self.assertEqual(terminal_audit.read_terminal_audit_tail(5), [])

    def test_trust_summary(self) -> None:
        """신뢰 상태 문구 / Trust posture one-liner."""
        text = terminal_audit.summarize_terminal_trust(
            risk_ack=True,
            confirm_each=True,
            allow_interpreters=False,
        )
        self.assertIn("동의함", text)
        self.assertIn("매번 확인", text)
        self.assertIn("인터프리터 차단", text)


if __name__ == "__main__":
    unittest.main()
