"""P1 기능 단위 테스트 / Unit tests for palette helpers, artifacts, drafts, skills, diagnostics."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class ArtifactStoreTests(unittest.TestCase):
    """세션 아티팩트 저장소 / In-session artifact store."""

    def test_add_items_newest_first_and_cap(self) -> None:
        from local_pixel_office.artifact_store import ArtifactStore, format_tool_artifact_title

        store = ArtifactStore(max_items=3)
        self.assertIsNone(store.add("empty", "  "))
        store.add("a", "body-a", kind="tool")
        store.add("b", "body-b", kind="handoff", agent_id=2)
        store.add("c", "body-c", kind="rag")
        store.add("d", "body-d", kind="note")
        items = store.items()
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0].title, "d")
        self.assertEqual(items[2].title, "b")
        self.assertEqual(store.get(0).body, "body-d")
        title = format_tool_artifact_title("run_command", {"command": "ls -la /tmp"})
        self.assertIn("run_command", title)
        self.assertIn("ls -la", title)
        store.clear()
        self.assertEqual(store.items(), [])


class DraftStoreTests(unittest.TestCase):
    """채팅 초안 복구 / Chat draft persistence."""

    def test_save_load_delete(self) -> None:
        from local_pixel_office import draft_store as store

        with tempfile.TemporaryDirectory() as tmp:
            hist = Path(tmp)
            with patch.object(store, "AGENT_HISTORY_DIR", hist):
                with patch(
                    "local_pixel_office.draft_store.AGENT_HISTORY_DIR",
                    hist,
                ):
                    store.save_draft(3, "  hello draft  ")
                    self.assertEqual(store.load_draft(3), "  hello draft  ")
                    store.save_draft(3, "   ")
                    self.assertEqual(store.load_draft(3), "")
                    self.assertFalse(store.draft_path(3).exists())
                    store.save_draft(3, "again")
                    store.delete_draft(3)
                    self.assertEqual(store.load_draft(3), "")


class SkillsLoaderTests(unittest.TestCase):
    """스킬 팩 로드 / Markdown skill pack loading."""

    def test_profile_and_common_skills(self) -> None:
        from local_pixel_office import skills_loader as loader

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "common.md").write_text("# Common\nBe brief.", encoding="utf-8")
            (root / "coding.md").write_text("# Coding\nPrefer diffs.", encoding="utf-8")
            (root / "coding-extra.md").write_text("# Extra\nTests first.", encoding="utf-8")
            (root / "jamf_pro.md").write_text("# Jamf\nUse IDs.", encoding="utf-8")
            (root / "evil.md").write_text(
                "```python\nimport os\nos.system('x')\n```",
                encoding="utf-8",
            )
            with patch.object(loader, "skill_search_roots", return_value=[root]):
                skills = loader.load_skills_for_profile("coding")
                names = [name for name, _ in skills]
                self.assertIn("common.md", names)
                self.assertIn("coding.md", names)
                self.assertIn("coding-extra.md", names)
                self.assertNotIn("jamf_pro.md", names)
                self.assertNotIn("evil.md", names)
                prompt = loader.format_skills_system_prompt("coding")
                self.assertIn("Skill packs", prompt)
                self.assertIn("Prefer diffs", prompt)


class DiagnosticsTests(unittest.TestCase):
    """진단 번들 / Redacted diagnostics zip."""

    def test_zip_contains_meta_without_secrets(self) -> None:
        from local_pixel_office.config import AppConfig
        from local_pixel_office.diagnostics import build_diagnostics_zip

        cfg = AppConfig()
        cfg.ollama_host = "http://127.0.0.1:11434"
        cfg.jamf_pro_url = "https://example.jamfcloud.com"
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "diag.zip"
            out = build_diagnostics_zip(dest, cfg)
            self.assertTrue(out.is_file())
            with zipfile.ZipFile(out, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("meta.json", names)
                self.assertIn("config_redacted.json", names)
                self.assertIn("README.txt", names)
                redacted = json.loads(zf.read("config_redacted.json"))
            self.assertEqual(redacted["ollama_host"], cfg.ollama_host)
            self.assertNotIn("jamf_pro_password", redacted)
            self.assertNotIn("password", json.dumps(redacted).lower())


class SpeechInputTests(unittest.TestCase):
    """음성 입력 헬퍼 / Speech helper status."""

    def test_describe_status(self) -> None:
        from local_pixel_office.speech_input import (
            describe_speech_status,
            start_system_dictation,
            system_dictation_available,
        )

        status = describe_speech_status()
        self.assertIn("음성 입력", status)
        ok, message = start_system_dictation()
        if system_dictation_available():
            self.assertTrue(ok)
            self.assertIn("Fn", message)
        else:
            self.assertFalse(ok)


class CommandPaletteFilterTests(unittest.TestCase):
    """명령 팔레트 필터 로직 / Palette filter matching (no Qt dialog)."""

    def test_keyword_match(self) -> None:
        from local_pixel_office.gui.command_palette import PaletteCommand

        ran: list[str] = []

        def _cb(name: str = "x") -> None:
            ran.append(name)

        commands = [
            PaletteCommand("mcp", "MCP 서버", "jamf terminal", lambda: _cb("mcp")),
            PaletteCommand("rag", "지식 베이스", "rag index", lambda: _cb("rag")),
        ]
        query = "jamf"
        filtered = [
            c
            for c in commands
            if query in f"{c.title} {c.keywords} {c.id}".lower()
        ]
        self.assertEqual([c.id for c in filtered], ["mcp"])
        filtered[0].callback()
        self.assertEqual(ran, ["mcp"])


if __name__ == "__main__":
    unittest.main()
