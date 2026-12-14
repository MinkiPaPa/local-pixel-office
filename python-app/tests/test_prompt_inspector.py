"""프롬프트 스냅샷·검사기 관련 테스트 / Prompt snapshot and inspector tests."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
  sys.path.insert(0, str(ROOT))

from PyQt6.QtWidgets import QApplication

_QT_APP = QApplication.instance() or QApplication(sys.argv)


class PromptSnapshotTests(unittest.TestCase):
  """모델 프롬프트 검사 / Model prompt inspector coverage."""

  def test_sanitize_omits_image_payload(self) -> None:
    """이미지 blob은 표시용으로 생략 / Omit image blobs in inspector view."""
    from local_pixel_office.prompt_snapshot import sanitize_message_for_display

    cleaned = sanitize_message_for_display(
      {
        "role": "user",
        "content": [
          {"type": "text", "text": "안녕"},
          {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
      }
    )
    self.assertEqual(cleaned["role"], "user")
    self.assertIn("안녕", cleaned["content"])
    self.assertIn("[image omitted]", cleaned["content"])
    self.assertNotIn("AAAA", cleaned["content"])

  def test_chat_worker_emits_prompt_snapshot(self) -> None:
    """워커가 API 직전 스냅샷 emit / Worker emits snapshot before chat call."""
    import threading

    from local_pixel_office.agent_manager import AgentManager, _ChatWorker
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus
    from local_pixel_office.prompt_snapshot import ModelPromptSnapshot

    manager = AgentManager(AppConfig(rag_enabled=False, mcp_enabled=False))
    manager.agents = {
      1: Agent(id=1, name="사원", model="m", palette=4, status=AgentStatus.IDLE),
    }
    captured: list[ModelPromptSnapshot] = []
    manager.model_prompt_captured.connect(
      lambda aid: captured.append(manager.get_last_model_prompt(aid))  # type: ignore[arg-type]
    )

    worker = _ChatWorker(
      1,
      MagicMock(),
      "m",
      [{"role": "system", "content": "preamble"}],
      [{"role": "user", "content": "hello"}],
      AppConfig(rag_enabled=False, mcp_enabled=False),
      "hello",
      False,
      threading.Event(),
      parent=manager,
    )
    with patch(
      "local_pixel_office.chat_worker.rag_service.retrieve_system_message",
      return_value="RAG CONTEXT",
    ):
      with patch(
        "local_pixel_office.chat_worker.run_chat_with_mcp",
        return_value=MagicMock(text="ok", hit_tool_round_limit=False),
      ):
        worker.prompt_captured.connect(
          lambda aid, snap: manager._on_prompt_captured(aid, snap, 1)
        )
        manager._worker_generation[1] = 1
        worker.run()

    snapshot = manager.get_last_model_prompt(1)
    self.assertIsNotNone(snapshot)
    assert snapshot is not None
    roles = [message["role"] for message in snapshot.messages]
    self.assertIn("system", roles)
    self.assertIn("user", roles)
    joined = "\n".join(str(message.get("content")) for message in snapshot.messages)
    self.assertIn("RAG CONTEXT", joined)
    self.assertIn("hello", joined)


if __name__ == "__main__":
  unittest.main()
