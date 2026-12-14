"""Mail inbox watcher and last-seen state tests."""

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


class MailWatchStateTests(unittest.TestCase):
  """메일 감시 last-seen 단위 테스트 / Mail-watch state unit tests."""

  def test_inbox_message_key_prefers_id(self) -> None:
    """message_id 우선 / Prefer Graph/AppleScript message id."""
    from local_pixel_office.mail.inbox import InboxMessage, inbox_message_key

    message = InboxMessage(
      subject="A",
      sender="b@x.com",
      date_received="now",
      body="body",
      message_id="MSG-1",
    )
    self.assertEqual(inbox_message_key(message), "id:MSG-1")

  def test_evaluate_new_mail_seeds_then_notifies(self) -> None:
    """최초 seed 후 변경분만 알림 / Seed first, then notify on change."""
    from local_pixel_office.mail import watch_state as state_mod
    from local_pixel_office.mail.inbox import InboxMessage

    with tempfile.TemporaryDirectory() as tmp:
      state_file = Path(tmp) / "mail_watch_state.json"
      with patch.object(state_mod, "MAIL_WATCH_STATE_FILE", state_file):
        with patch.object(state_mod, "APP_DATA_DIR", Path(tmp)):
          first = InboxMessage(
            subject="One",
            sender="a@b.com",
            date_received="t1",
            body="hello",
            message_id="1",
            client="outlook",
          )
          notify, status = state_mod.evaluate_new_mail("outlook", first)
          self.assertIsNone(notify)
          self.assertIn("기준", status)

          notify2, _ = state_mod.evaluate_new_mail("outlook", first)
          self.assertIsNone(notify2)

          second = InboxMessage(
            subject="Two",
            sender="a@b.com",
            date_received="t2",
            body="world",
            message_id="2",
            client="outlook",
          )
          notify3, status3 = state_mod.evaluate_new_mail("outlook", second)
          self.assertIsNotNone(notify3)
          assert notify3 is not None
          self.assertEqual(notify3.message_id, "2")
          self.assertIn("새 메일", status3)

          payload = json.loads(state_file.read_text(encoding="utf-8"))
          self.assertEqual(
            payload["by_client"]["outlook"]["last_seen_key"],
            "id:2",
          )

  def test_evaluate_new_mails_multi_cursor(self) -> None:
    """다건 커서: 중간 메일 유실 없이 오래된 순 알림 / Multi-mail cursor oldest-first."""
    from local_pixel_office.mail import watch_state as state_mod
    from local_pixel_office.mail.inbox import InboxMessage

    def msg(mid: str) -> InboxMessage:
      return InboxMessage(
        subject=mid,
        sender="a@b.com",
        date_received=mid,
        body=mid,
        message_id=mid,
        client="outlook",
      )

    with tempfile.TemporaryDirectory() as tmp:
      state_file = Path(tmp) / "mail_watch_state.json"
      with patch.object(state_mod, "MAIL_WATCH_STATE_FILE", state_file):
        with patch.object(state_mod, "APP_DATA_DIR", Path(tmp)):
          # Seed with newest=3
          notify, status = state_mod.evaluate_new_mails(
            "outlook",
            [msg("3"), msg("2"), msg("1")],
          )
          self.assertEqual(notify, [])
          self.assertIn("기준", status)

          # New mails 5,4 above last_seen=3 — notify 4 then 5
          notify2, status2 = state_mod.evaluate_new_mails(
            "outlook",
            [msg("5"), msg("4"), msg("3"), msg("2")],
          )
          self.assertEqual([m.message_id for m in notify2], ["4", "5"])
          self.assertIn("2통", status2)
          payload = json.loads(state_file.read_text(encoding="utf-8"))
          self.assertEqual(
            payload["by_client"]["outlook"]["last_seen_key"],
            "id:5",
          )

  def test_parse_payload_with_id(self) -> None:
    """ID 라인 파싱 / Parse AppleScript payload with ID prefix."""
    from local_pixel_office.mail.inbox import _parse_inbox_payload

    payload = (
      "ID:42\n"
      "SUBJECT:Hello\n"
      "FROM:Alice <a@example.com>\n"
      "DATE:Wednesday, July 15, 2026 at 12:00:00\n"
      "ACCOUNT:Work\n"
      "---\n"
      "Body"
    )
    message = _parse_inbox_payload(payload, client="mail_app")
    self.assertIsNotNone(message)
    assert message is not None
    self.assertEqual(message.message_id, "42")
    self.assertEqual(message.subject, "Hello")


  def test_mcp_get_latest_inbox_message_marks_seen(self) -> None:
    """MCP 수신함 조회 last-seen 갱신 / MCP inbox read updates watch cursor."""
    import json
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.config import AppConfig
    from local_pixel_office.mail import watch_state as state_mod
    from local_pixel_office.mail.inbox import InboxMessage
    from local_pixel_office.mcp.servers import mail_server

    message = InboxMessage(
      subject="Hi",
      sender="a@b.com",
      date_received="now",
      body="body",
      message_id="M1",
      client="outlook",
    )
    with tempfile.TemporaryDirectory() as tmp:
      state_file = Path(tmp) / "mail_watch_state.json"
      with patch.object(state_mod, "MAIL_WATCH_STATE_FILE", state_file):
        with patch.object(state_mod, "APP_DATA_DIR", Path(tmp)):
          with patch.object(
            AppConfig,
            "load",
            return_value=AppConfig(mail_client="outlook"),
          ):
            with patch(
              "local_pixel_office.mail.inbox.fetch_latest_inbox_message",
              return_value=(message, None),
            ):
              with patch(
                "local_pixel_office.mail.inbox.format_inbox_message_for_chat",
                return_value="notice",
              ):
                text = mail_server.get_latest_inbox_message()
      self.assertEqual(text, "notice")
      payload = json.loads(state_file.read_text(encoding="utf-8"))
      self.assertEqual(
        payload["by_client"]["outlook"]["last_seen_key"],
        "id:M1",
      )


if __name__ == "__main__":
  unittest.main()
