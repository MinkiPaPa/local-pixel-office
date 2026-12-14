"""Next-phase regression tests / 단기·중기 개선 회귀 테스트."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class NextPhaseTests(unittest.TestCase):
  """단기·중기 개선 항목 회귀 / Short and mid-term improvement coverage."""

  def test_url_safety_blocks_private_and_metadata(self) -> None:
    """SSRF 가드 / Block private and metadata URLs."""
    from local_pixel_office.url_safety import is_safe_public_http_url, validate_public_http_url

    for url in (
      "http://127.0.0.1/secret",
      "http://169.254.169.254/latest/meta-data",
      "http://localhost/admin",
      "file:///etc/passwd",
    ):
      ok, error = validate_public_http_url(url)
      self.assertIsNone(ok, url)
      self.assertIsNotNone(error, url)
      self.assertFalse(is_safe_public_http_url(url))

  def test_fetch_page_text_blocks_ssrf_before_request(self) -> None:
    """fetch 전 SSRF 차단 / fetch_page_text rejects unsafe hosts without HTTP."""
    from local_pixel_office.rag.web_search import fetch_page_text

    with patch("local_pixel_office.rag.web_search.requests.get") as mock_get:
      text, error = fetch_page_text("http://127.0.0.1/secret")
    self.assertEqual(text, "")
    self.assertIsNotNone(error)
    mock_get.assert_not_called()

  def test_fetch_page_text_rejects_too_many_redirects(self) -> None:
    """리다이렉트 한도 / Too many redirects returns an error."""
    from local_pixel_office.constants import WEB_FETCH_MAX_REDIRECTS
    from local_pixel_office.rag.web_search import fetch_page_text

    response = MagicMock()
    response.is_redirect = True
    response.status_code = 302
    response.headers = {"Location": "/next"}
    response.close = MagicMock()

    with patch(
      "local_pixel_office.rag.web_search.validate_public_http_url",
      side_effect=lambda url: (url, None),
    ):
      with patch(
        "local_pixel_office.rag.web_search.extract_response_peer_ip",
        return_value="1.1.1.1",
      ):
        with patch(
          "local_pixel_office.rag.web_search.requests.get",
          return_value=response,
        ) as mock_get:
          text, error = fetch_page_text("https://example.com/start")
    self.assertEqual(text, "")
    self.assertIn("Too many redirects", error or "")
    self.assertEqual(mock_get.call_count, WEB_FETCH_MAX_REDIRECTS + 1)

  def test_fetch_page_text_resolves_relative_redirect(self) -> None:
    """상대 리다이렉트 / Relative Location headers are resolved."""
    from local_pixel_office.rag.web_search import fetch_page_text

    redirect = MagicMock()
    redirect.is_redirect = True
    redirect.status_code = 302
    redirect.headers = {"Location": "/done"}
    redirect.close = MagicMock()

    final = MagicMock()
    final.is_redirect = False
    final.status_code = 200
    final.headers = {"Content-Type": "text/html"}
    final.text = "<html><body>Hello World</body></html>"
    final.raise_for_status = MagicMock()
    final.close = MagicMock()

    urls: list[str] = []

    def fake_get(url, **_kwargs):
      urls.append(url)
      return redirect if len(urls) == 1 else final

    with patch(
      "local_pixel_office.rag.web_search.validate_public_http_url",
      side_effect=lambda url: (url, None),
    ):
      with patch(
        "local_pixel_office.rag.web_search.extract_response_peer_ip",
        return_value="1.1.1.1",
      ):
        with patch("local_pixel_office.rag.web_search.requests.get", side_effect=fake_get):
          text, error = fetch_page_text("https://example.com/start")
    self.assertIsNone(error)
    self.assertIn("Hello World", text)
    self.assertEqual(urls[1], "https://example.com/done")

  def test_fetch_page_text_fails_closed_without_peer(self) -> None:
    """peer 없으면 fetch 차단 / Fail closed when the connection peer cannot be read."""
    from local_pixel_office.rag.web_search import fetch_page_text

    response = MagicMock()
    response.is_redirect = False
    response.status_code = 200
    response.close = MagicMock()

    with patch(
      "local_pixel_office.rag.web_search.validate_public_http_url",
      side_effect=lambda url: (url, None),
    ):
      with patch(
        "local_pixel_office.rag.web_search.extract_response_peer_ip",
        return_value=None,
      ):
        with patch(
          "local_pixel_office.rag.web_search.requests.get",
          return_value=response,
        ) as mock_get:
          text, error = fetch_page_text("https://example.com/page")
    self.assertEqual(text, "")
    self.assertIsNotNone(error)
    self.assertIn("peer", (error or "").lower())
    mock_get.assert_called_once()
    response.close.assert_called()

  def test_split_terminal_command_uses_argv(self) -> None:
    """터미널 argv 분리 / shell=False argv splitting."""
    from local_pixel_office.mcp.terminal_paths import split_terminal_command

    self.assertEqual(split_terminal_command("ls -la './docs'"), ["ls", "-la", "./docs"])
    with self.assertRaises(ValueError):
      split_terminal_command("echo 'unterminated")

  def test_run_command_uses_shell_false(self) -> None:
    """run_command shell=False / Terminal MCP runs argv without shell."""
    from local_pixel_office.mcp.servers import terminal_server

    completed = MagicMock(returncode=0, stdout="ok\n", stderr="")
    with patch(
      "local_pixel_office.mcp.servers.terminal_server.validate_terminal_command"
    ):
      with patch(
        "local_pixel_office.mcp.servers.terminal_server.resolve_terminal_cwd",
        return_value=Path("/tmp"),
      ):
        with patch(
          "local_pixel_office.mcp.servers.terminal_server.subprocess.run",
          return_value=completed,
        ) as mock_run:
          result = terminal_server.run_command("echo hello")
    self.assertIn("hello", mock_run.call_args.args[0])
    self.assertFalse(mock_run.call_args.kwargs.get("shell", True))
    self.assertIn("ok", result)

  def test_tool_loop_suppresses_mid_round_tokens(self) -> None:
    """tool round 토큰 억제 / Mid-round assistant tokens are not streamed."""
    import asyncio

    from local_pixel_office.mcp.tool_loop import _run_async_loop

    tokens: list[str] = []
    client = MagicMock()
    call_count = {"n": 0}

    async def message_then_final(*args, **_kwargs):
      call_count["n"] += 1
      on_token = args[5] if len(args) > 5 else _kwargs.get("on_token")
      self.assertIsNone(on_token)
      if call_count["n"] == 1:
        return {
          "role": "assistant",
          "content": "partial before tools",
          "tool_calls": [
            {"id": "1", "function": {"name": "office__ping", "arguments": {}}}
          ],
        }
      return {"role": "assistant", "content": "final answer", "tool_calls": []}

    async def ensure_connected(_servers):
      route = MagicMock()
      route.server_id = "office"
      route.tool_name = "ping"
      return object(), [{"type": "function"}], {"office__ping": route}

    async def invoke(_sid, _name, _args, **_kwargs):
      return "pong"

    with patch(
      "local_pixel_office.mcp.tool_loop.enabled_servers",
      return_value=[MagicMock()],
    ):
      with patch(
        "local_pixel_office.mcp.tool_loop.mcp_pool_manager.ensure_connected",
        side_effect=ensure_connected,
      ):
        with patch(
          "local_pixel_office.mcp.tool_loop._call_ollama_message",
          side_effect=message_then_final,
        ):
          with patch(
            "local_pixel_office.mcp.tool_loop._invoke_mcp_tool",
            side_effect=invoke,
          ):
            result = asyncio.run(
              _run_async_loop(
                client,
                "model",
                [{"role": "user", "content": "hi"}],
                on_token=tokens.append,
                on_tool=None,
                max_tool_rounds=4,
              )
            )
    self.assertEqual(result.text, "final answer")
    self.assertEqual(tokens, ["final answer"])

  def test_terminal_validate_rejects_cd_and_redirect(self) -> None:
    """shell=False 비호환 명령 거부 / Reject builtins and redirects."""
    from local_pixel_office.mcp.terminal_paths import validate_terminal_command

    with self.assertRaises(ValueError):
      validate_terminal_command("cd /tmp")
    with self.assertRaises(ValueError):
      validate_terminal_command("echo hi > out.txt")
    with self.assertRaises(ValueError):
      validate_terminal_command("FOO=bar ls")

  def test_document_like_keeps_local_rag_even_for_code_mix(self) -> None:
    """문서 키워드면 RAG 유지 / Document-like keywords keep local RAG."""
    from local_pixel_office.rag.query_classifier import QueryIntent, classify_query
    from local_pixel_office.rag.query_router import (
      looks_like_document_query,
      should_use_mcp_tools,
    )

    query = "견적서 파일에서 단가 확인해줘"
    classification = classify_query(query)
    self.assertTrue(should_use_mcp_tools(query) or classification.primary == QueryIntent.DOCUMENT)
    keep_local_rag = (
      classification.primary == QueryIntent.DOCUMENT
      or classification.scores.get(QueryIntent.DOCUMENT, 0) >= 2
      or looks_like_document_query(query)
    )
    self.assertTrue(keep_local_rag)

  def test_document_intent_keeps_local_rag_with_mcp(self) -> None:
    """문서 intent RAG 유지 / DOCUMENT questions keep local RAG under MCP."""
    from local_pixel_office.rag.query_classifier import QueryIntent, classify_query
    from local_pixel_office.rag.query_router import should_use_mcp_tools

    query = "견적 단가?"
    classification = classify_query(query)
    self.assertEqual(classification.primary, QueryIntent.DOCUMENT)
    self.assertTrue(should_use_mcp_tools(query))
    skip_local_rag = should_use_mcp_tools(query) and classification.primary != QueryIntent.DOCUMENT
    self.assertFalse(skip_local_rag)

  def test_agent_to_meta_excludes_messages_by_default(self) -> None:
    """to_meta 기본값 / Default to_meta omits messages."""
    from local_pixel_office.models import Agent, ChatMessage

    agent = Agent(
      id=1,
      name="A",
      model="m",
      messages=[ChatMessage(role="user", content="hi")],
    )
    self.assertNotIn("messages", agent.to_meta())
    self.assertIn("messages", agent.to_meta(include_messages=True))

  def test_office_needs_animation_and_dirty_update(self) -> None:
    """오피스 dirty update / update returns dirty flag for animation loop."""
    from local_pixel_office.office.characters import CharacterState, create_character
    from local_pixel_office.office.layout import Seat
    from local_pixel_office.office.office_state import OfficeState

    office = OfficeState()
    office.load_layout(
      {
        "version": 1,
        "cols": 8,
        "rows": 8,
        "tiles": [1] * 64,
        "furniture": [],
      }
    )
    seat = Seat(uid="s1", seat_col=1, seat_row=1, facing_dir=0, is_workstation=True)
    office.seats = {"s1": seat}
    ch = create_character(1, 0, seat)
    ch.state = CharacterState.IDLE
    ch.wander_timer = 999
    office.characters[1] = ch
    self.assertFalse(office.needs_animation())
    dirty = office.update(0.01)
    self.assertIsInstance(dirty, bool)
    ch.is_active = True
    self.assertTrue(office.needs_animation())


if __name__ == "__main__":
  unittest.main()
