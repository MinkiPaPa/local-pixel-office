"""P0 기능 단위 테스트 / Unit tests for P0 approval, memory, schedule, handoff."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class ToolApprovalTests(unittest.TestCase):
    """도구 Confirm 정책 / Tool confirmation policy."""

    def test_terminal_requires_confirm_when_enabled(self) -> None:
        from local_pixel_office.mcp.tool_approval import requires_user_confirm

        self.assertTrue(
            requires_user_confirm(
                "terminal",
                "run_command",
                terminal_confirm_each=True,
                tool_confirm_writes=False,
            )
        )
        self.assertFalse(
            requires_user_confirm(
                "terminal",
                "run_command",
                terminal_confirm_each=False,
                tool_confirm_writes=True,
            )
        )

    def test_excel_vscode_writes_gated(self) -> None:
        from local_pixel_office.mcp.tool_approval import requires_user_confirm

        self.assertTrue(
            requires_user_confirm(
                "excel",
                "write_cell",
                terminal_confirm_each=False,
                tool_confirm_writes=True,
            )
        )
        self.assertTrue(
            requires_user_confirm(
                "vscode",
                "write_file",
                terminal_confirm_each=False,
                tool_confirm_writes=True,
            )
        )
        self.assertFalse(
            requires_user_confirm(
                "vscode",
                "open_in_editor",
                terminal_confirm_each=True,
                tool_confirm_writes=True,
            )
        )

    def test_summarize_terminal_includes_command(self) -> None:
        from local_pixel_office.mcp.tool_approval import summarize_tool_call

        text = summarize_tool_call(
            "terminal",
            "run_command",
            {"command": "ls -la", "working_directory": "/tmp"},
        )
        self.assertIn("ls -la", text)
        self.assertIn("/tmp", text)


class AgentMemoryTests(unittest.TestCase):
    """장기 메모리 저장소 / Long-term memory store."""

    def test_append_load_format(self) -> None:
        from local_pixel_office import agent_memory_store as store

        with tempfile.TemporaryDirectory() as tmp:
            mem_dir = Path(tmp)
            with patch.object(store, "AGENT_HISTORY_DIR", mem_dir):
                with patch(
                    "local_pixel_office.agent_memory_store.AGENT_HISTORY_DIR",
                    mem_dir,
                ):
                    self.assertTrue(store.append_agent_memory(7, " prefers dark mode "))
                    notes = store.load_agent_memory(7)
                    self.assertEqual(notes, ["prefers dark mode"])
                    prompt = store.format_memory_system_prompt(notes)
                    self.assertIn("prefers dark mode", prompt)
                    store.delete_agent_memory(7)
                    self.assertEqual(store.load_agent_memory(7), [])


class ScheduleTemplateTests(unittest.TestCase):
    """스케줄 템플릿 / Schedule job templates."""

    def test_known_jobs_have_prompts(self) -> None:
        from local_pixel_office.schedule.templates import (
            SCHEDULE_JOB_IDS,
            build_schedule_prompt,
        )

        for job_id in SCHEDULE_JOB_IDS:
            prompt = build_schedule_prompt(job_id)
            self.assertTrue(prompt.strip())
            self.assertIn("예약", prompt)


class HandoffNoticeTests(unittest.TestCase):
    """핸드오프 안내문 / Handoff notice builder."""

    def test_handoff_notice_mentions_agents(self) -> None:
        from local_pixel_office.agent_notices import build_handoff_notice_message

        text = build_handoff_notice_message(
            from_name="부장",
            to_name="인턴",
            summary="로그 분석 부탁",
        )
        self.assertIn("부장", text)
        self.assertIn("인턴", text)
        self.assertIn("로그 분석", text)


if __name__ == "__main__":
    unittest.main()
