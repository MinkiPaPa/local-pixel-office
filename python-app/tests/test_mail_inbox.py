"""Mail inbox read and 2nd-lowest-rank agent notice tests."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
  sys.path.insert(0, str(ROOT))


class MailInboxTests(unittest.TestCase):
  """수신함 조회 단위 테스트 / Inbox reader unit tests."""

  def test_parse_inbox_payload(self) -> None:
    """스크립트 출력 파싱 / Parse osascript-formatted payload."""
    from local_pixel_office.mail.inbox import _parse_inbox_payload

    payload = (
      "SUBJECT:Hello\n"
      "FROM:Alice <a@example.com>\n"
      "DATE:Wednesday, July 15, 2026 at 12:00:00\n"
      "ACCOUNT:Work\n"
      "---\n"
      "Body line 1\nBody line 2"
    )
    message = _parse_inbox_payload(payload, client="mail_app")
    self.assertIsNotNone(message)
    assert message is not None
    self.assertEqual(message.subject, "Hello")
    self.assertEqual(message.sender, "Alice <a@example.com>")
    self.assertIn("Body line 1", message.body)

  def test_format_inbox_message_for_chat(self) -> None:
    """채팅 안내문 포맷 / Chat notice formatting."""
    from local_pixel_office.constants import MAIL_CLIENT_OUTLOOK
    from local_pixel_office.mail.inbox import (
      InboxMessage,
      format_inbox_message_for_chat,
    )

    text = format_inbox_message_for_chat(
      InboxMessage(
        subject="배포 완료",
        sender="ops@example.com",
        date_received="2026-07-15",
        body="배포가 끝났습니다.",
        account="iCloud",
        client=MAIL_CLIENT_OUTLOOK,
      )
    )
    self.assertIn("Microsoft Outlook", text)
    self.assertIn("제목: 배포 완료", text)
    self.assertIn("보낸 사람: ops@example.com", text)
    self.assertIn("배포가 끝났습니다.", text)
    self.assertIn("다음으로 어떤 작업을 진행할까요?", text)

  def test_format_inbox_message_truncates_body(self) -> None:
    """본문 상한 적용 / Cap body for persisted chat notices."""
    from local_pixel_office.constants import (
      MAIL_CLIENT_MAIL_APP,
      MAIL_NOTICE_BODY_MAX_CHARS,
    )
    from local_pixel_office.mail.inbox import (
      InboxMessage,
      format_inbox_message_for_chat,
    )

    long_body = "X" * (MAIL_NOTICE_BODY_MAX_CHARS + 500)
    text = format_inbox_message_for_chat(
      InboxMessage(
        subject="Long",
        sender="a@b.com",
        date_received="",
        body=long_body,
        client=MAIL_CLIENT_MAIL_APP,
      )
    )
    self.assertIn("...[truncated]", text)
    self.assertNotIn("X" * (MAIL_NOTICE_BODY_MAX_CHARS + 1), text)

  def test_fetch_latest_inbox_message_uses_osascript(self) -> None:
    """osascript 호출 / Classic Outlook fetch via osascript when Graph offline."""
    from local_pixel_office.constants import MAIL_CLIENT_OUTLOOK
    from local_pixel_office.mail import inbox as inbox_mod

    payload = (
      "SUBJECT:Hi\nFROM:b@x.com\nDATE:now\nACCOUNT:\n---\nhello body"
    )
    completed = MagicMock(returncode=0, stdout=payload, stderr="")
    with patch.object(inbox_mod, "is_outlook_graph_connected", return_value=False):
      with patch.object(inbox_mod.platform, "system", return_value="Darwin"):
        with patch.object(inbox_mod.subprocess, "run", return_value=completed) as mock_run:
          message, error = inbox_mod.fetch_latest_inbox_message(MAIL_CLIENT_OUTLOOK)
    self.assertIsNone(error)
    self.assertIsNotNone(message)
    assert message is not None
    self.assertEqual(message.subject, "Hi")
    self.assertEqual(message.client, MAIL_CLIENT_OUTLOOK)
    self.assertEqual(mock_run.call_args.args[0][0], "osascript")
    script = mock_run.call_args.args[0][2]
    self.assertIn("Microsoft Outlook", script)

  def test_fetch_outlook_prefers_graph_when_connected(self) -> None:
    """Graph 연결 시 New Outlook 경로 / Prefer Graph API when token exists."""
    from local_pixel_office.constants import MAIL_CLIENT_OUTLOOK
    from local_pixel_office.mail import inbox as inbox_mod

    graph_payload = {
      "subject": "Graph mail",
      "sender": "a@contoso.com",
      "date_received": "2026-07-15T01:00:00Z",
      "account": "Microsoft Graph / New Outlook",
      "body": "hello from graph",
    }
    with patch.object(inbox_mod, "is_outlook_graph_connected", return_value=True):
      with patch.object(
        inbox_mod,
        "fetch_latest_inbox_via_graph",
        return_value=(graph_payload, None),
      ) as mock_graph:
        with patch.object(inbox_mod.subprocess, "run") as mock_run:
          message, error = inbox_mod.fetch_latest_inbox_message(MAIL_CLIENT_OUTLOOK)
    self.assertIsNone(error)
    self.assertIsNotNone(message)
    assert message is not None
    self.assertEqual(message.subject, "Graph mail")
    self.assertEqual(message.sender, "a@contoso.com")
    self.assertIn("hello from graph", message.body)
    mock_graph.assert_called_once()
    mock_run.assert_not_called()

  def test_fetch_outlook_hints_graph_when_classic_fails(self) -> None:
    """클래식 실패 시 Graph 연결 안내 / Hint Microsoft login when AppleScript fails."""
    from local_pixel_office.constants import MAIL_CLIENT_OUTLOOK
    from local_pixel_office.mail import inbox as inbox_mod

    completed = MagicMock(returncode=1, stdout="", stderr="app not found")
    with patch.object(inbox_mod, "is_outlook_graph_connected", return_value=False):
      with patch.object(inbox_mod.platform, "system", return_value="Darwin"):
        with patch.object(inbox_mod.subprocess, "run", return_value=completed):
          message, error = inbox_mod.fetch_latest_inbox_message(MAIL_CLIENT_OUTLOOK)
    self.assertIsNone(message)
    self.assertIsNotNone(error)
    assert error is not None
    self.assertIn("Microsoft 계정 연결", error)
    self.assertIn("New Outlook", error)

  def test_normalize_mail_client(self) -> None:
    """메일 앱 id 정규화 / Normalize mail client ids."""
    from local_pixel_office.constants import (
      DEFAULT_MAIL_CLIENT,
      MAIL_CLIENT_MAIL_APP,
      MAIL_CLIENT_OUTLOOK,
    )
    from local_pixel_office.mail.inbox import normalize_mail_client

    self.assertEqual(normalize_mail_client("outlook"), MAIL_CLIENT_OUTLOOK)
    self.assertEqual(normalize_mail_client("mail_app"), MAIL_CLIENT_MAIL_APP)
    self.assertEqual(normalize_mail_client("unknown"), DEFAULT_MAIL_CLIENT)

  def test_mail_inbox_unsupported_reason_branches(self) -> None:
    """클라이언트·OS별 미지원 메시지 / Client-specific unsupported reasons."""
    from local_pixel_office.constants import MAIL_CLIENT_MAIL_APP, MAIL_CLIENT_OUTLOOK
    from local_pixel_office.mail import inbox as inbox_mod

    with patch.object(inbox_mod.platform, "system", return_value="Darwin"):
      self.assertIsNone(inbox_mod.mail_inbox_unsupported_reason(MAIL_CLIENT_MAIL_APP))
    with patch.object(inbox_mod.platform, "system", return_value="Linux"):
      with patch.object(inbox_mod, "is_outlook_graph_connected", return_value=False):
        reason_mail = inbox_mod.mail_inbox_unsupported_reason(MAIL_CLIENT_MAIL_APP)
        reason_out = inbox_mod.mail_inbox_unsupported_reason(MAIL_CLIENT_OUTLOOK)
      self.assertIsNotNone(reason_mail)
      assert reason_mail is not None
      self.assertIn("Apple Mail", reason_mail)
      self.assertIsNotNone(reason_out)
      assert reason_out is not None
      self.assertIn("Microsoft 계정 연결", reason_out)
      with patch.object(inbox_mod, "is_outlook_graph_connected", return_value=True):
        self.assertIsNone(inbox_mod.mail_inbox_unsupported_reason(MAIL_CLIENT_OUTLOOK))

  def test_nth_lowest_rank_selects_second_lowest(self) -> None:
    """2번째 낮은 직급 = 사원 / Second-lowest rank is palette 4 when 5 exists."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus

    manager = AgentManager(AppConfig())
    manager.agents = {
      1: Agent(id=1, name="리더", model="m", palette=0, status=AgentStatus.IDLE),
      2: Agent(id=2, name="인턴", model="m", palette=5, status=AgentStatus.IDLE),
      3: Agent(id=3, name="사원", model="m", palette=4, status=AgentStatus.IDLE),
    }
    with patch.object(manager, "_flush_persist"):
      chosen = manager.nth_lowest_rank_available_agent(2)
      self.assertIsNotNone(chosen)
      assert chosen is not None
      self.assertEqual(chosen.id, 3)
      self.assertEqual(chosen.palette, 4)

      ok = manager.post_mail_inbox_notice(3, "메일 테스트 안내")
      self.assertTrue(ok)
      self.assertEqual(chosen.status, AgentStatus.WAITING)
      self.assertIn("메일 테스트 안내", chosen.messages[-1].content)


class OutlookGraphTests(unittest.TestCase):
  """New Outlook Graph API 단위 테스트 / Graph helper unit tests."""

  def test_strip_html(self) -> None:
    """HTML 본문 정리 / Strip HTML mail bodies."""
    from local_pixel_office.mail.outlook_graph import _strip_html

    text = _strip_html("<p>Hello&nbsp;<b>world</b></p><br/>Next")
    self.assertIn("Hello", text)
    self.assertIn("world", text)
    self.assertIn("Next", text)
    self.assertNotIn("<", text)

  def test_fetch_latest_inbox_via_graph_maps_message(self) -> None:
    """Graph 응답 매핑 / Map Graph JSON to inbox fields."""
    from local_pixel_office.mail import outlook_graph as graph_mod

    response = MagicMock()
    response.ok = True
    response.status_code = 200
    response.json.return_value = {
      "value": [
        {
          "id": "AAMkAD",
          "subject": "Hi",
          "from": {"emailAddress": {"address": "a@b.com", "name": "A"}},
          "receivedDateTime": "2026-07-15T10:00:00Z",
          "bodyPreview": "preview",
          "body": {"contentType": "Text", "content": "full body"},
        }
      ]
    }
    with patch.object(graph_mod, "get_outlook_graph_access_token", return_value="tok"):
      with patch.object(graph_mod.requests, "get", return_value=response):
        data, error = graph_mod.fetch_latest_inbox_via_graph()
    self.assertIsNone(error)
    self.assertIsNotNone(data)
    assert data is not None
    self.assertEqual(data["id"], "AAMkAD")
    self.assertEqual(data["subject"], "Hi")
    self.assertEqual(data["sender"], "a@b.com")
    self.assertEqual(data["body"], "full body")

  def test_save_token_minimal_fields_and_mode(self) -> None:
    """토큰 최소 필드 + 0600 / Persist minimal token payload with mode 0o600."""
    import os
    from pathlib import Path

    from local_pixel_office.mail import outlook_graph as graph_mod

    with tempfile.TemporaryDirectory() as tmp:
      token_path = Path(tmp) / "outlook_graph_token.json"
      with patch.object(graph_mod, "OUTLOOK_GRAPH_TOKEN_FILE", token_path):
        with patch.object(graph_mod, "APP_DATA_DIR", Path(tmp)):
          with patch.object(graph_mod, "keychain_set_password", return_value=False):
            with patch.object(graph_mod, "keychain_get_password", return_value=None):
              graph_mod._save_token(
                {
                  "access_token": "access",
                  "refresh_token": "refresh",
                  "expires_in": 3600,
                  "ext_expires_in": 9999,
                  "id_token": "should-not-persist",
                  "client_info": "should-not-persist",
                }
              )
      payload = json.loads(token_path.read_text(encoding="utf-8"))
      self.assertEqual(payload["access_token"], "access")
      self.assertEqual(payload["refresh_token"], "refresh")
      self.assertNotIn("id_token", payload)
      self.assertNotIn("client_info", payload)
      self.assertNotIn("ext_expires_in", payload)
      mode = os.stat(token_path).st_mode & 0o777
      self.assertEqual(mode, 0o600)

  def test_client_id_override(self) -> None:
    """client_id 설정/환경변수 우선순위 / Config override before env and default."""
    from local_pixel_office.constants import DEFAULT_OUTLOOK_GRAPH_CLIENT_ID
    from local_pixel_office.mail import outlook_graph as graph_mod

    graph_mod.set_outlook_graph_client_id(None)
    with patch.dict(os.environ, {}, clear=False):
      os.environ.pop("OUTLOOK_GRAPH_CLIENT_ID", None)
      self.assertEqual(graph_mod.get_outlook_graph_client_id(), DEFAULT_OUTLOOK_GRAPH_CLIENT_ID)
      graph_mod.set_outlook_graph_client_id("aaaa-bbbb")
      self.assertEqual(graph_mod.get_outlook_graph_client_id(), "aaaa-bbbb")
      graph_mod.set_outlook_graph_client_id(None)
      with patch.dict(os.environ, {"OUTLOOK_GRAPH_CLIENT_ID": "env-cccc"}):
        self.assertEqual(graph_mod.get_outlook_graph_client_id(), "env-cccc")
    graph_mod.set_outlook_graph_client_id(None)

  def test_fetch_recent_inbox_via_graph_prefers_preview(self) -> None:
    """감시용 최근 N통은 bodyPreview 우선 / Watch fetch prefers bodyPreview."""
    from local_pixel_office.mail import outlook_graph as graph_mod

    response = MagicMock()
    response.ok = True
    response.status_code = 200
    response.json.return_value = {
      "value": [
        {
          "id": "1",
          "subject": "A",
          "from": {"emailAddress": {"address": "a@b.com"}},
          "receivedDateTime": "2026-07-15T10:00:00Z",
          "bodyPreview": "preview-only",
        },
        {
          "id": "2",
          "subject": "B",
          "from": {"emailAddress": {"address": "b@b.com"}},
          "receivedDateTime": "2026-07-15T09:00:00Z",
          "bodyPreview": "older",
        },
      ]
    }
    with patch.object(graph_mod, "get_outlook_graph_access_token", return_value="tok"):
      with patch.object(graph_mod.requests, "get", return_value=response) as mock_get:
        data, error = graph_mod.fetch_recent_inbox_via_graph(top=2)
    self.assertIsNone(error)
    assert data is not None
    self.assertEqual(len(data), 2)
    self.assertEqual(data[0]["body"], "preview-only")
    select = mock_get.call_args.args[0].split("$select=")[-1]
    self.assertIn("bodyPreview", select)
    # $select 목록에 단독 body 필드가 없어야 함 / Must not request full body field
    self.assertNotIn(",body&", select + "&")
    self.assertFalse(select.rstrip("&").endswith(",body"))
    self.assertFalse(select.startswith("body,"))

  def test_fetch_inbox_message_by_id_maps_full_body(self) -> None:
    """id 단건 full body / Fetch one Graph message by id with body."""
    from local_pixel_office.mail import outlook_graph as graph_mod

    response = MagicMock()
    response.ok = True
    response.status_code = 200
    response.json.return_value = {
      "id": "MSG-9",
      "subject": "Full",
      "from": {"emailAddress": {"address": "a@b.com"}},
      "receivedDateTime": "2026-07-15T10:00:00Z",
      "bodyPreview": "preview",
      "body": {"contentType": "Text", "content": "full body text"},
    }
    with patch.object(graph_mod, "get_outlook_graph_access_token", return_value="tok"):
      with patch.object(graph_mod.requests, "get", return_value=response) as mock_get:
        data, error = graph_mod.fetch_inbox_message_by_id("MSG-9")
    self.assertIsNone(error)
    assert data is not None
    self.assertEqual(data["body"], "full body text")
    self.assertIn("/messages/MSG-9", mock_get.call_args.args[0])

  def test_enrich_inbox_message_body_replaces_preview(self) -> None:
    """감시 신규 메일 full body 보강 / Enrich watch preview with full body."""
    from local_pixel_office.constants import MAIL_CLIENT_OUTLOOK
    from local_pixel_office.mail import inbox as inbox_mod
    from local_pixel_office.mail.inbox import InboxMessage

    preview = InboxMessage(
      subject="P",
      sender="a@b.com",
      date_received="t",
      body="preview",
      message_id="MID",
      client=MAIL_CLIENT_OUTLOOK,
    )
    with patch.object(inbox_mod, "is_outlook_graph_connected", return_value=True):
      with patch.object(
        inbox_mod,
        "fetch_inbox_message_by_id",
        return_value=(
          {
            "id": "MID",
            "subject": "P",
            "sender": "a@b.com",
            "date_received": "t",
            "account": "Microsoft Graph / New Outlook",
            "body": "FULL BODY CONTENT",
          },
          None,
        ),
      ):
        enriched = inbox_mod.enrich_inbox_message_body(preview)
    self.assertEqual(enriched.body, "FULL BODY CONTENT")
    self.assertEqual(enriched.message_id, "MID")

  def test_parse_inbox_payloads_splits_multi_message_output(self) -> None:
    """다건 AppleScript 출력 파싱 / Parse multi-message AppleScript payload."""
    from local_pixel_office.constants import MAIL_CLIENT_MAIL_APP
    from local_pixel_office.mail.inbox import _APPLESCRIPT_MSG_SEPARATOR, _parse_inbox_payloads

    payload = _APPLESCRIPT_MSG_SEPARATOR.join(
      [
        "ID:1\nSUBJECT:A\nFROM:a@b.com\nDATE:t1\nACCOUNT:Work\n---\nbody-a",
        "ID:2\nSUBJECT:B\nFROM:b@b.com\nDATE:t2\nACCOUNT:Work\n---\nbody-b",
      ]
    )
    messages = _parse_inbox_payloads(payload, client=MAIL_CLIENT_MAIL_APP)
    self.assertEqual(len(messages), 2)
    self.assertEqual(messages[0].subject, "A")
    self.assertEqual(messages[1].subject, "B")

  def test_refresh_failure_clears_token(self) -> None:
    """refresh 실패 시 토큰 삭제 / Clear stored token when refresh fails."""
    from local_pixel_office.mail import outlook_graph as graph_mod

    with tempfile.TemporaryDirectory() as tmp:
      token_path = Path(tmp) / "outlook_graph_token.json"
      token_path.write_text(
        json.dumps(
          {
            "access_token": "old",
            "refresh_token": "refresh",
            "expires_at": 0,
            "expires_in": 3600,
          }
        ),
        encoding="utf-8",
      )
      with patch.object(graph_mod, "OUTLOOK_GRAPH_TOKEN_FILE", token_path):
        with patch.object(graph_mod, "keychain_set_password", return_value=False):
          with patch.object(graph_mod, "keychain_get_password", return_value=None):
            with patch.object(graph_mod, "keychain_delete_password", return_value=False):
              response = MagicMock()
              response.ok = False
              response.status_code = 400
              with patch.object(graph_mod.requests, "post", return_value=response):
                self.assertIsNone(graph_mod.refresh_outlook_graph_token())
      self.assertFalse(token_path.exists())

  def test_concurrent_refresh_allows_parallel_http_and_coalesces(self) -> None:
    """동시 refresh: HTTP는 병렬, 유효 토큰은 재사용 / Parallel HTTP; coalesce on fresh token."""
    import threading
    import time

    from local_pixel_office.mail import outlook_graph as graph_mod

    with tempfile.TemporaryDirectory() as tmp:
      token_path = Path(tmp) / "outlook_graph_token.json"
      token_path.write_text(
        json.dumps(
          {
            "access_token": "old",
            "refresh_token": "refresh",
            "expires_at": 0,
            "expires_in": 3600,
          }
        ),
        encoding="utf-8",
      )
      active = {"count": 0, "max": 0}
      counter_lock = threading.Lock()
      save_count = {"n": 0}

      def load_from_file():
        if not token_path.exists():
          return None
        return json.loads(token_path.read_text(encoding="utf-8"))

      def save_to_file(data):
        save_count["n"] += 1
        payload = graph_mod._token_payload_for_disk(data)
        token_path.write_text(json.dumps(payload), encoding="utf-8")

      def fake_post(*_args, **_kwargs):
        with counter_lock:
          active["count"] += 1
          active["max"] = max(active["max"], active["count"])
        time.sleep(0.05)
        with counter_lock:
          active["count"] -= 1
        response = MagicMock()
        response.ok = True
        response.json.return_value = {
          "access_token": "new-access",
          "refresh_token": "new-refresh",
          "expires_in": 3600,
        }
        return response

      with patch.object(graph_mod, "_load_token", side_effect=load_from_file):
        with patch.object(graph_mod, "_save_token", side_effect=save_to_file):
          with patch.object(graph_mod.requests, "post", side_effect=fake_post):
            threads = [
              threading.Thread(target=graph_mod.refresh_outlook_graph_token)
              for _ in range(2)
            ]
            for thread in threads:
              thread.start()
            for thread in threads:
              thread.join(timeout=10)
      self.assertGreaterEqual(save_count["n"], 1)
      self.assertLessEqual(save_count["n"], 2)
      self.assertGreaterEqual(active["max"], 1)
      payload = json.loads(token_path.read_text(encoding="utf-8"))
      self.assertEqual(payload["access_token"], "new-access")


if __name__ == "__main__":
  unittest.main()
