"""Regression tests / 회귀 테스트."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtWidgets import QApplication

_QT_APP = QApplication.instance() or QApplication(sys.argv)

class AgentTests(unittest.TestCase):
  """Agent manager regression suite"""

  def test_agent_meta_round_trip_with_messages(self) -> None:
    """에이전트 메타·채팅 기록 직렬화 / Round-trip agent metadata with chat history."""
    from local_pixel_office.models import Agent, ChatMessage

    agent = Agent(
      id=1,
      name="Agent #1",
      model="llama3.2",
      messages=[
        ChatMessage(role="user", content="hello"),
        ChatMessage(role="assistant", content="hi there"),
      ],
    )
    restored = Agent.from_meta(1, agent.to_meta(include_messages=True), "llama3.2")
    self.assertEqual(len(restored.messages), 2)
    self.assertEqual(restored.messages[0].content, "hello")
    self.assertEqual(restored.messages[1].content, "hi there")
    self.assertEqual(restored.model, "llama3.2")

  def test_list_chat_models_excludes_embed_models(self) -> None:
    """임베딩 모델 제외 / Chat model list excludes embedding models."""
    from local_pixel_office.ollama_client import OllamaClient, OllamaModel

    client = OllamaClient()
    with patch.object(
      client,
      "list_models",
      return_value=[
        OllamaModel(name="gemma4:latest", capabilities=["completion", "tools"]),
        OllamaModel(name="nomic-embed-text:latest", capabilities=["embedding"]),
      ],
    ):
      models = client.list_chat_models()
    self.assertEqual(models, ["gemma4:latest"])

  def test_list_chat_models_keeps_agent_model(self) -> None:
    """에이전트 모델 유지 / Ensure missing agent model stays selectable."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.ollama_client import OllamaClient

    config = AppConfig()
    manager = AgentManager(config)
    with patch.object(OllamaClient, "list_chat_models", return_value=["gemma4:latest"]):
      models = manager.list_chat_models(ensure_model="custom-model:7b")
    self.assertEqual(models[0], "custom-model:7b")
    self.assertIn("gemma4:latest", models)

  def test_list_chat_models_only_configured_hides_unused(self) -> None:
    """설정에 없는 모델 숨김 / Hide installed models not referenced in app config."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus
    from local_pixel_office.ollama_client import OllamaClient

    config = AppConfig(
      ollama_model="gemma4:12b-mlx",
      allowed_agent_models=["gemma4:12b-mlx"],
    )
    manager = AgentManager(config)
    manager.agents[1] = Agent(
      id=1,
      name="Agent",
      model="gemma4:12b-mlx",
      palette=0,
      hue_shift=0,
      status=AgentStatus.IDLE,
    )
    with patch.object(
      OllamaClient,
      "list_chat_models",
      return_value=["gemma4:12b-mlx", "gemma4:latest", "llama3.2"],
    ):
      models = manager.list_chat_models(only_configured=True)
    self.assertEqual(models, ["gemma4:12b-mlx"])

  def test_allowed_agent_models_restrict_agent_picker(self) -> None:
    """허용 모델만 에이전트 선택 가능 / Allowed models gate agent model lists."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.ollama_client import OllamaClient

    config = AppConfig(
      ollama_model="gemma4:12b-mlx",
      allowed_agent_models=["gemma4:12b-mlx", "llama3.2"],
    )
    manager = AgentManager(config)
    with patch.object(
      OllamaClient,
      "list_chat_models",
      return_value=["gemma4:12b-mlx", "gemma4:latest", "llama3.2"],
    ):
      models = manager.list_chat_models(only_configured=True)
    self.assertEqual(models, ["gemma4:12b-mlx", "llama3.2"])

  def test_filter_chat_models_does_not_call_client(self) -> None:
    """필터는 HTTP를 호출하지 않음 / filter_chat_models does not touch OllamaClient."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.ollama_client import OllamaClient

    config = AppConfig(
      ollama_model="gemma4:12b-mlx",
      allowed_agent_models=["gemma4:12b-mlx", "llama3.2"],
    )
    manager = AgentManager(config)
    with patch.object(OllamaClient, "list_chat_models") as mocked:
      models = manager.filter_chat_models(
        ["gemma4:12b-mlx", "llama3.2", "other"],
        ensure_model="custom-model:7b",
        only_configured=True,
      )
    mocked.assert_not_called()
    self.assertEqual(models[0], "custom-model:7b")
    self.assertEqual(models[1:], ["gemma4:12b-mlx", "llama3.2"])

  def test_reconcile_agent_models_uses_default_when_disallowed(self) -> None:
    """허용 밖 모델은 기본값으로 / Agents fall back to default when model is disallowed."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus

    config = AppConfig(
      ollama_model="gemma4:12b-mlx",
      allowed_agent_models=["gemma4:12b-mlx"],
    )
    manager = AgentManager(config)
    manager.agents[1] = Agent(
      id=1,
      name="Agent",
      model="gemma4:latest",
      palette=0,
      hue_shift=0,
      status=AgentStatus.IDLE,
    )
    manager.update_allowed_agent_models(["gemma4:12b-mlx"])
    self.assertEqual(manager.agents[1].model, "gemma4:12b-mlx")

  def test_trim_messages_for_context_limits_history(self) -> None:
    """채팅 컨텍스트 상한 / Chat context trim keeps recent messages only."""
    from local_pixel_office.chat_context import trim_messages_for_context
    from local_pixel_office.constants import CHAT_CONTEXT_MESSAGE_LIMIT
    from local_pixel_office.models import ChatMessage

    messages = [
      ChatMessage(role="user", content=f"msg-{index}")
      for index in range(CHAT_CONTEXT_MESSAGE_LIMIT + 10)
    ]
    trimmed = trim_messages_for_context(messages)
    self.assertEqual(len(trimmed), CHAT_CONTEXT_MESSAGE_LIMIT)
    self.assertEqual(trimmed[0].content, "msg-10")
    self.assertEqual(trimmed[-1].content, f"msg-{CHAT_CONTEXT_MESSAGE_LIMIT + 9}")

  def test_stop_worker_only_cancels_worker_client(self) -> None:
    """워커별 Ollama 취소 / Stopping one worker does not cancel another client."""
    from unittest.mock import MagicMock

    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.ollama_client import OllamaClient

    manager = AgentManager(AppConfig())
    worker_a = MagicMock()
    worker_a.client = MagicMock(spec=OllamaClient)
    worker_a.isRunning.return_value = False
    worker_a.agent_id = 1
    worker_b = MagicMock()
    worker_b.client = MagicMock(spec=OllamaClient)
    worker_b.isRunning.return_value = False
    worker_b.agent_id = 2
    manager._workers[1] = worker_a
    manager._workers[2] = worker_b
    manager._cancel_events[1] = __import__("threading").Event()
    manager._cancel_events[2] = __import__("threading").Event()
    shared = manager.client
    shared.cancel_inflight = MagicMock()

    manager._stop_worker(1)

    worker_a.client.cancel_inflight.assert_called_once()
    worker_b.client.cancel_inflight.assert_not_called()
    shared.cancel_inflight.assert_not_called()

  def test_release_worker_keeps_qthread_until_finished(self) -> None:
    """응답 완료 후에도 finished 전까지 워커 참조 유지 / Keep ChatWorker until QThread finished."""
    from unittest.mock import MagicMock

    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus

    manager = AgentManager(AppConfig())
    manager.agents = {
      1: Agent(id=1, name="사원", model="m", palette=4, status=AgentStatus.THINKING),
    }
    manager.agents[1].is_streaming = True
    worker = MagicMock()
    worker.agent_id = 1
    worker.isRunning.return_value = False
    manager._workers[1] = worker
    manager._cancel_events[1] = __import__("threading").Event()
    manager._worker_generation[1] = 1

    manager._on_finished(1, "done", False, 1)

    # finished_ok 처리 후에도 QThread 참조 유지 / Ref must survive until finished slot
    self.assertIs(manager._workers.get(1), worker)
    self.assertNotIn(1, manager._cancel_events)

    # finished 핸들러와 동일하게 dispose / Same path as QThread.finished slot
    manager._dispose_chat_worker(worker)
    self.assertNotIn(1, manager._workers)
    worker.deleteLater.assert_called_once()

  def test_ollama_chat_message_raises_on_network_error(self) -> None:
    """Ollama 네트워크 오류 / chat_message surfaces HTTP failures."""
    from unittest.mock import MagicMock, patch

    import requests
    from local_pixel_office.ollama_client import OllamaClient, OllamaRequestError

    client = OllamaClient()

    def fake_post(*_args, **_kwargs):
      response = MagicMock()
      response.raise_for_status.side_effect = requests.RequestException("connection refused")
      return response

    with patch("local_pixel_office.ollama_client.requests.post", side_effect=fake_post):
      with self.assertRaises(OllamaRequestError):
        client.chat_message("llama3.2", [{"role": "user", "content": "hi"}])

  def test_agent_manager_persist_debounce_coalesces_writes(self) -> None:
    """persist 디바운스 / Debounced persist coalesces rapid metadata writes."""
    from unittest.mock import patch

    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig

    manager = AgentManager(AppConfig())
    with patch.object(manager._persist_timer, "start") as mock_start:
      manager._persist()
      manager._persist()
      manager._persist()
    self.assertEqual(mock_start.call_count, 3)

  def test_agent_manager_flush_persist_runs_immediately(self) -> None:
    """persist 즉시 저장 / flush_persist writes without waiting for debounce."""
    from unittest.mock import patch

    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig

    manager = AgentManager(AppConfig())
    with patch.object(manager, "_persist_now") as mock_persist:
      manager._persist()
      manager._flush_persist()
      _QT_APP.processEvents()
    mock_persist.assert_called_once()

  def test_ollama_chat_message_streams_tokens(self) -> None:
    """MCP용 chat_message 토큰 콜백 / chat_message can stream content tokens."""
    from unittest.mock import MagicMock, patch

    from local_pixel_office.ollama_client import OllamaClient

    client = OllamaClient()
    tokens: list[str] = []
    payload_lines = [
      '{"message":{"role":"assistant","content":"Hel"},"done":false}',
      '{"message":{"role":"assistant","content":"lo"},"done":true}',
    ]

    def fake_post(*_args, **_kwargs):
      response = MagicMock()
      response.iter_lines.return_value = iter(payload_lines)
      response.raise_for_status = MagicMock()
      return response

    with patch("local_pixel_office.ollama_client.requests.post", side_effect=fake_post):
      message = client.chat_message("llama3.2", [{"role": "user", "content": "hi"}], on_token=tokens.append)
    self.assertEqual("".join(tokens), "Hello")
    self.assertEqual(message.get("content"), "Hello")

  def test_load_chat_attachment_reads_plain_text(self) -> None:
    """텍스트 첨부 로드 / Load plain-text chat attachment."""
    import tempfile

    from local_pixel_office.chat_attachments import load_chat_attachment

    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".txt", delete=False) as handle:
      handle.write("hello attachment")
      path = Path(handle.name)
    try:
      result = load_chat_attachment(path, remaining_chars=1000)
      self.assertIsInstance(result, object)
      from local_pixel_office.chat_attachments import ChatAttachment

      assert isinstance(result, ChatAttachment)
      self.assertEqual(result.text, "hello attachment")
      self.assertEqual(result.name, path.name)
    finally:
      path.unlink(missing_ok=True)

  def test_build_attachment_system_message_includes_file_body(self) -> None:
    """첨부 system 메시지 생성 / Build attachment system prompt."""
    from local_pixel_office.chat_attachments import ChatAttachment, build_attachment_system_message

    attachment = ChatAttachment(path=Path("demo.txt"), name="demo.txt", text="file body")
    message = build_attachment_system_message([attachment])
    self.assertIn("demo.txt", message)
    self.assertIn("file body", message)

  def test_format_user_display_text_with_attachment_only(self) -> None:
    """첨부만 있을 때 표시 텍스트 / Display text when only attachments are sent."""
    from local_pixel_office.chat_attachments import ChatAttachment, format_user_display_text
    from local_pixel_office.constants import CHAT_ATTACHMENT_KIND_TEXT

    doc = ChatAttachment(
      path=Path("report.pdf"),
      name="report.pdf",
      kind=CHAT_ATTACHMENT_KIND_TEXT,
      text="body",
    )
    text = format_user_display_text("", [doc])
    self.assertIn("[첨부:", text)
    self.assertIn("요약", text)

  def test_load_image_attachment_encodes_base64(self) -> None:
    """이미지 첨부 base64 인코딩 / Encode image attachment as base64."""
    import base64
    import tempfile

    from local_pixel_office.chat_attachments import load_image_attachment
    from local_pixel_office.constants import CHAT_ATTACHMENT_KIND_IMAGE

  # 1x1 PNG
    png_bytes = base64.b64decode(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
      handle.write(png_bytes)
      path = Path(handle.name)
    try:
      result = load_image_attachment(path)
      from local_pixel_office.chat_attachments import ChatAttachment

      self.assertIsInstance(result, ChatAttachment)
      assert isinstance(result, ChatAttachment)
      self.assertEqual(result.kind, CHAT_ATTACHMENT_KIND_IMAGE)
      self.assertTrue(result.image_b64)
      self.assertEqual(result.mime_type, "image/png")
    finally:
      path.unlink(missing_ok=True)

  def test_apply_attachments_to_api_messages_adds_images(self) -> None:
    """API 메시지에 이미지 주입 / Inject images into Ollama API messages."""
    from local_pixel_office.chat_attachments import (
      ChatAttachment,
      apply_attachments_to_api_messages,
    )
    from local_pixel_office.constants import CHAT_ATTACHMENT_KIND_IMAGE

    attachment = ChatAttachment(
      path=Path("demo.png"),
      name="demo.png",
      kind=CHAT_ATTACHMENT_KIND_IMAGE,
      image_b64="abc123",
      mime_type="image/png",
    )
    messages = apply_attachments_to_api_messages(
      [{"role": "user", "content": "설명해줘"}],
      [attachment],
    )
    self.assertEqual(messages[-1]["images"], ["abc123"])

  def test_model_supports_vision_from_capabilities(self) -> None:
    """Ollama capabilities 비전 판별 / Detect vision from /api/show capabilities."""
    from local_pixel_office.ollama_client import OllamaClient

    client = OllamaClient()
    with patch.object(client, "show_model", return_value={"capabilities": ["completion", "vision"]}):
      self.assertTrue(client.model_supports_vision("demo-vision:latest"))
    with patch.object(client, "show_model", return_value={"capabilities": ["completion"]}):
      self.assertFalse(client.model_supports_vision("demo-text:latest"))

  def test_image_attachment_validation_error_for_text_model(self) -> None:
    """텍스트 모델 이미지 첨부 거부 / Reject image attachments on text-only models."""
    from local_pixel_office.ollama_client import OllamaClient
    from local_pixel_office.ollama_vision import image_attachment_validation_error

    client = OllamaClient()
    with patch.object(client, "model_supports_vision", return_value=False):
      error = image_attachment_validation_error(client, "llama3.2:latest", has_images=True)
    self.assertIsNotNone(error)
    assert error is not None
    self.assertIn("이미지 처리를 지원하지 않습니다", error)

  def test_clear_agent_history_preserves_agent(self) -> None:
    """히스토리 초기화 시 에이전트 유지 / Clear history without removing agent."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import AgentStatus, ChatMessage

    config = AppConfig()
    manager = AgentManager(config)
    agent = manager.create_agent(model="gemma4:latest")
    assert agent is not None
    agent.messages.append(ChatMessage(role="user", content="hello"))
    agent.messages.append(ChatMessage(role="assistant", content="hi"))
    manager.clear_agent_history(agent.id)
    kept = manager.get_agent(agent.id)
    assert kept is not None
    self.assertEqual(kept.messages, [])
    self.assertEqual(kept.status, AgentStatus.IDLE)
    self.assertFalse(kept.is_streaming)

  def test_resolve_user_query_uses_display_text_for_attachments(self) -> None:
    """첨부 전용 질의 / Attachment-only turns use display text for routing."""
    from local_pixel_office.agent_manager import resolve_user_query

    self.assertEqual(
      resolve_user_query("", "[첨부] notes.txt"),
      "[첨부] notes.txt",
    )
    self.assertEqual(resolve_user_query(" hello ", "ignored"), "hello")

  def test_agent_history_store_splits_messages_from_meta(self) -> None:
    """히스토리 분리 저장 / Chat history persists outside config meta."""
    import json
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.agent_history_store import (
      load_agent_history,
      meta_without_messages,
      save_agent_history,
    )
    from local_pixel_office.models import Agent, ChatMessage

    with tempfile.TemporaryDirectory() as tmp:
      history_dir = Path(tmp) / "agents"
      with patch("local_pixel_office.agent_history_store.AGENT_HISTORY_DIR", history_dir):
        agent = Agent(
          id=3,
          name="Intern",
          model="gemma4:latest",
          messages=[ChatMessage(role="user", content="hello")],
        )
        save_agent_history(agent.id, agent.messages)
        meta = meta_without_messages(agent.to_meta())
        self.assertNotIn("messages", meta)
        restored = load_agent_history(3)
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0].content, "hello")
        payload = json.loads((history_dir / "3.json").read_text(encoding="utf-8"))
        self.assertIn("messages", payload)

  def test_ollama_client_cancel_inflight_closes_response(self) -> None:
    """Ollama 취소 / cancel_inflight closes the active HTTP response."""
    from unittest.mock import MagicMock

    from local_pixel_office.ollama_client import OllamaClient

    client = OllamaClient()
    response = MagicMock()
    client._set_inflight(response)
    client.cancel_inflight()
    response.close.assert_called_once()
    client.cancel_inflight()

  def test_embed_registers_inflight_response(self) -> None:
    """embed도 inflight 추적 / embed() tracks HTTP response for cancel."""
    from unittest.mock import MagicMock, patch

    from local_pixel_office.ollama_client import OllamaClient

    client = OllamaClient()
    response = MagicMock()
    response.json.return_value = {"embedding": [0.1, 0.2]}
    captured: list[object] = []

    def fake_post(*_args, **_kwargs):
      captured.append(client._inflight_response)
      return response

    with patch("local_pixel_office.ollama_client.requests.post", side_effect=fake_post):
      vec = client.embed("nomic-embed-text", "hello")
    self.assertEqual(vec, [0.1, 0.2])
    self.assertIsNone(client._inflight_response)
    self.assertTrue(response.raise_for_status.called)
    response.close.assert_called_once()

  def test_list_models_registers_inflight_response(self) -> None:
    """태그 GET inflight 추적 / list_models() tracks /api/tags for cancel."""
    from unittest.mock import MagicMock, patch

    from local_pixel_office.ollama_client import OllamaClient

    client = OllamaClient()
    response = MagicMock()
    response.status_code = 200
    seen: list[object] = []

    def fake_json():
      seen.append(client._inflight_response)
      return {"models": [{"name": "gemma4:latest"}]}

    response.json.side_effect = fake_json

    with patch("local_pixel_office.ollama_client.requests.get", return_value=response):
      models = client.list_models()
    self.assertEqual([model.name for model in models], ["gemma4:latest"])
    self.assertEqual(seen, [response])
    self.assertIsNone(client._inflight_response)
    response.close.assert_called()

  def test_is_available_registers_inflight_response(self) -> None:
    """연결 확인 GET inflight 추적 / is_available() tracks /api/tags for cancel."""
    from unittest.mock import MagicMock, patch

    from local_pixel_office.ollama_client import OllamaClient

    client = OllamaClient()
    response = MagicMock()
    response.status_code = 200
    seen: list[object] = []
    response.close.side_effect = lambda: seen.append(client._inflight_response)

    with patch("local_pixel_office.ollama_client.requests.get", return_value=response):
      available = client.is_available()
    self.assertTrue(available)
    self.assertEqual(seen, [response])
    self.assertIsNone(client._inflight_response)
    response.close.assert_called()

  def test_merge_stream_message_appends_tool_call_argument_chunks(self) -> None:
    """스트리밍 tool_calls 인자 병합 / Streamed tool argument fragments are concatenated."""
    from local_pixel_office.ollama_client import _merge_stream_message

    first = _merge_stream_message(
      {"role": "assistant", "content": ""},
      {
        "role": "assistant",
        "tool_calls": [
          {"id": "c1", "function": {"name": "read_file", "arguments": "{\"path\":"}},
        ],
      },
    )
    merged = _merge_stream_message(
      first,
      {
        "tool_calls": [
          {"function": {"arguments": "\"a.txt\"}"}},
        ],
      },
    )
    calls = merged.get("tool_calls") or []
    self.assertEqual(calls[0]["function"]["name"], "read_file")
    self.assertEqual(calls[0]["function"]["arguments"], "{\"path\":\"a.txt\"}")


if __name__ == "__main__":
  unittest.main()
