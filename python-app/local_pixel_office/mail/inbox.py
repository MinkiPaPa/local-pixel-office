"""macOS 메일 수신함 조회 / Read latest inbox mail from Mail.app or Outlook."""

from __future__ import annotations

import hashlib
import platform
import re
import subprocess
from dataclasses import dataclass

from local_pixel_office.constants import (
    DEFAULT_MAIL_CLIENT,
    MAIL_CLIENT_LABELS,
    MAIL_CLIENT_MAIL_APP,
    MAIL_CLIENT_OUTLOOK,
    MAIL_CLIENTS,
    MAIL_NOTICE_BODY_MAX_CHARS,
    MAIL_WATCH_FETCH_TOP,
)
from local_pixel_office.mail.outlook_graph import (
    fetch_inbox_message_by_id,
    fetch_latest_inbox_via_graph,
    fetch_recent_inbox_via_graph,
    is_outlook_graph_connected,
)

# 본문 채팅 표시 상한 / Cap body length for chat notices
MAIL_INBOX_BODY_MAX_CHARS = 6_000
MAIL_INBOX_TIMEOUT_SEC = 45.0
_APPLESCRIPT_MSG_SEPARATOR = "###MAIL###"

_FIELD_RE = re.compile(
    r"^(?:ID:(.*?)\n)?SUBJECT:(.*?)\nFROM:(.*?)\nDATE:(.*?)\nACCOUNT:(.*?)\n---\n(.*)\Z",
    re.DOTALL,
)

_OUTLOOK_GRAPH_CONNECT_HINT = (
    "New Outlook은 AppleScript를 지원하지 않습니다. "
    "설정에서 「Microsoft 계정 연결」을 실행한 뒤 "
    "Microsoft Graph로 받은편지함을 읽으세요."
)


@dataclass
class InboxMessage:
    """받은편지함 메시지 / One inbox email message."""

    subject: str
    sender: str
    date_received: str
    body: str
    account: str = ""
    client: str = MAIL_CLIENT_MAIL_APP
    message_id: str = ""


def is_mail_inbox_supported() -> bool:
    """Mail 수신함 조회 지원 여부 / Whether inbox reading is supported on this OS."""
    # New Outlook(Graph)은 OS 무관, Mail.app/클래식 Outlook은 macOS만
    # Graph works anywhere; Mail.app / classic Outlook need macOS AppleScript
    return platform.system() == "Darwin" or is_outlook_graph_connected()


def normalize_mail_client(value: object) -> str:
    """메일 앱 id 정규화 / Normalize mail client id."""
    client = str(value or DEFAULT_MAIL_CLIENT).strip().lower()
    if client in MAIL_CLIENTS:
        return client
    return DEFAULT_MAIL_CLIENT


def mail_inbox_unsupported_reason(client: str | None = None) -> str | None:
    """
    선택 클라이언트로 수신함 조회가 불가한 이유 (가능하면 None).
    Why inbox read is unavailable for the selected client, or None if OK.
    """
    selected = normalize_mail_client(client)
    if platform.system() == "Darwin":
        return None
    if selected == MAIL_CLIENT_OUTLOOK:
        if is_outlook_graph_connected():
            return None
        return (
            "New Outlook 메일 읽기는 Microsoft 계정 연결(Graph API)이 필요합니다. "
            "설정에서 「Microsoft 계정 연결」을 실행하세요."
        )
    return (
        "Apple Mail 받은편지함 조회는 macOS에서만 가능합니다. "
        "메일 앱을 Microsoft Outlook으로 바꾸고 설정에서 Microsoft 계정을 연결하세요."
    )


def mail_client_label(client: str) -> str:
    """메일 앱 표시 이름 / Display label for mail client."""
    return MAIL_CLIENT_LABELS.get(normalize_mail_client(client), str(client))


def inbox_message_key(message: InboxMessage) -> str:
    """
    메일 고유 키 (id 우선, 없으면 fingerprint).
    Stable key for last-seen tracking (id preferred, else fingerprint).
    """
    mid = (message.message_id or "").strip()
    if mid:
        return f"id:{mid}"
    raw = "|".join(
        [
            message.subject.strip(),
            message.sender.strip(),
            message.date_received.strip(),
            (message.body or "")[:200],
        ]
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"fp:{digest}"


def _inbox_from_graph_dict(data: dict[str, str]) -> InboxMessage:
    """Graph API 결과를 InboxMessage로 변환 / Map Graph payload to InboxMessage."""
    return InboxMessage(
        subject=str(data.get("subject") or "(제목 없음)"),
        sender=str(data.get("sender") or "(보낸 사람 없음)"),
        date_received=str(data.get("date_received") or ""),
        body=str(data.get("body") or ""),
        account=str(data.get("account") or "Microsoft Graph / New Outlook"),
        client=MAIL_CLIENT_OUTLOOK,
        message_id=str(data.get("id") or ""),
    )


def _applescript_mail_app_latest() -> str:
    """Apple Mail 최신 수신 / AppleScript for Mail.app newest inbox message."""
    max_body = MAIL_INBOX_BODY_MAX_CHARS
    return f"""
tell application "Mail"
  if not (exists inbox) then
    return "ERROR:Inbox mailbox not available"
  end if
  set msgCount to (count of messages of inbox)
  if msgCount is 0 then
    return "EMPTY"
  end if
  set m to message 1 of inbox
  set mid to ""
  try
    set mid to (id of m) as string
  end try
  set subj to subject of m
  set snd to sender of m
  set recv to (date received of m) as string
  set acct to ""
  try
    set acct to name of account of mailbox of m
  end try
  set bodyText to content of m
  if (length of bodyText) > {max_body} then
    set bodyText to text 1 thru {max_body} of bodyText
    set bodyText to bodyText & linefeed & "...[truncated]"
  end if
  set AppleScript's text item delimiters to ""
  return "ID:" & mid & linefeed & "SUBJECT:" & subj & linefeed & "FROM:" & snd & linefeed & "DATE:" & recv & linefeed & "ACCOUNT:" & acct & linefeed & "---" & linefeed & bodyText
end tell
"""


def _applescript_outlook_latest() -> str:
    """Outlook 최신 수신 / AppleScript for Microsoft Outlook newest inbox message."""
    max_body = MAIL_INBOX_BODY_MAX_CHARS
    return f"""
tell application "Microsoft Outlook"
  try
    set inboxFolder to inbox
  on error
    return "ERROR:Outlook inbox not available. Classic Outlook AppleScript support may be required."
  end try
  set msgCount to (count of messages of inboxFolder)
  if msgCount is 0 then
    return "EMPTY"
  end if
  set m to item 1 of (get messages of inboxFolder)
  set mid to ""
  try
    set mid to (id of m) as string
  end try
  set subj to subject of m
  set snd to ""
  try
    set snd to address of sender of m
  on error
    try
      set snd to (name of sender of m) as text
    on error
      try
        set snd to sender of m as text
      end try
    end try
  end try
  set recv to ""
  try
    set recv to (time received of m) as string
  end try
  set acct to ""
  try
    set acct to name of account of m
  end try
  set bodyText to ""
  try
    set bodyText to plain text content of m
  on error
    try
      set bodyText to content of m as text
    end try
  end try
  if (length of bodyText) > {max_body} then
    set bodyText to text 1 thru {max_body} of bodyText
    set bodyText to bodyText & linefeed & "...[truncated]"
  end if
  set AppleScript's text item delimiters to ""
  return "ID:" & mid & linefeed & "SUBJECT:" & subj & linefeed & "FROM:" & snd & linefeed & "DATE:" & recv & linefeed & "ACCOUNT:" & acct & linefeed & "---" & linefeed & bodyText
end tell
"""


def _applescript_mail_app_recent(top: int) -> str:
    """Apple Mail 최근 N통 / AppleScript for Mail.app recent inbox messages."""
    max_body = MAIL_INBOX_BODY_MAX_CHARS
    count = max(1, min(int(top), 50))
    return f"""
tell application "Mail"
  if not (exists inbox) then
    return "ERROR:Inbox mailbox not available"
  end if
  set msgCount to (count of messages of inbox)
  if msgCount is 0 then
    return "EMPTY"
  end if
  set fetchCount to msgCount
  if fetchCount > {count} then
    set fetchCount to {count}
  end if
  set chunks to {{}}
  repeat with i from 1 to fetchCount
    set m to message i of inbox
    set mid to ""
    try
      set mid to (id of m) as string
    end try
    set subj to subject of m
    set snd to sender of m
    set recv to (date received of m) as string
    set acct to ""
    try
      set acct to name of account of mailbox of m
    end try
    set bodyText to content of m
    if (length of bodyText) > {max_body} then
      set bodyText to text 1 thru {max_body} of bodyText
      set bodyText to bodyText & linefeed & "...[truncated]"
    end if
    set chunkText to "ID:" & mid & linefeed & "SUBJECT:" & subj & linefeed & "FROM:" & snd & linefeed & "DATE:" & recv & linefeed & "ACCOUNT:" & acct & linefeed & "---" & linefeed & bodyText
    set end of chunks to chunkText
  end repeat
  set AppleScript's text item delimiters to "{_APPLESCRIPT_MSG_SEPARATOR}"
  return chunks as string
end tell
"""


def _applescript_outlook_recent(top: int) -> str:
    """Outlook 최근 N통 / AppleScript for classic Outlook recent inbox messages."""
    max_body = MAIL_INBOX_BODY_MAX_CHARS
    count = max(1, min(int(top), 50))
    return f"""
tell application "Microsoft Outlook"
  try
    set inboxFolder to inbox
  on error
    return "ERROR:Outlook inbox not available. Classic Outlook AppleScript support may be required."
  end try
  set msgCount to (count of messages of inboxFolder)
  if msgCount is 0 then
    return "EMPTY"
  end if
  set fetchCount to msgCount
  if fetchCount > {count} then
    set fetchCount to {count}
  end if
  set chunks to {{}}
  repeat with i from 1 to fetchCount
    set m to item i of (get messages of inboxFolder)
    set mid to ""
    try
      set mid to (id of m) as string
    end try
    set subj to subject of m
    set snd to ""
    try
      set snd to address of sender of m
    on error
      try
        set snd to (name of sender of m) as text
      on error
        try
          set snd to sender of m as text
        end try
      end try
    end try
    set recv to ""
    try
      set recv to (time received of m) as string
    end try
    set acct to ""
    try
      set acct to name of account of m
    end try
    set bodyText to ""
    try
      set bodyText to plain text content of m
    on error
      try
        set bodyText to content of m as text
      end try
    end try
    if (length of bodyText) > {max_body} then
      set bodyText to text 1 thru {max_body} of bodyText
      set bodyText to bodyText & linefeed & "...[truncated]"
    end if
    set chunkText to "ID:" & mid & linefeed & "SUBJECT:" & subj & linefeed & "FROM:" & snd & linefeed & "DATE:" & recv & linefeed & "ACCOUNT:" & acct & linefeed & "---" & linefeed & bodyText
    set end of chunks to chunkText
  end repeat
  set AppleScript's text item delimiters to "{_APPLESCRIPT_MSG_SEPARATOR}"
  return chunks as string
end tell
"""


def _script_for_client(client: str, *, top: int = 1) -> str:
    """선택 클라이언트용 스크립트 / AppleScript for the selected mail client."""
    selected = normalize_mail_client(client)
    if top > 1:
        if selected == MAIL_CLIENT_OUTLOOK:
            return _applescript_outlook_recent(top)
        return _applescript_mail_app_recent(top)
    if selected == MAIL_CLIENT_OUTLOOK:
        return _applescript_outlook_latest()
    return _applescript_mail_app_latest()


def _parse_inbox_payload(payload: str, *, client: str) -> InboxMessage | None:
    """스크립트 출력 파싱 / Parse osascript payload into InboxMessage."""
    text = payload.strip("\n")
    if not text or text == "EMPTY":
        return None
    if text.startswith("ERROR:"):
        raise RuntimeError(text.removeprefix("ERROR:").strip() or "Mail inbox read failed")
    match = _FIELD_RE.match(text)
    if not match:
        return InboxMessage(
            subject="(제목 없음)",
            sender="(보낸 사람 없음)",
            date_received="",
            body=text[:MAIL_INBOX_BODY_MAX_CHARS],
            account="",
            client=normalize_mail_client(client),
        )
    message_id, subject, sender, date_received, account, body = match.groups()
    return InboxMessage(
        subject=subject.strip() or "(제목 없음)",
        sender=sender.strip() or "(보낸 사람 없음)",
        date_received=date_received.strip(),
        body=body.strip(),
        account=account.strip(),
        client=normalize_mail_client(client),
        message_id=(message_id or "").strip(),
    )


def _parse_inbox_payloads(payload: str, *, client: str) -> list[InboxMessage]:
    """다건 스크립트 출력 파싱 / Parse multi-message osascript payload."""
    text = payload.strip("\n")
    if not text or text == "EMPTY":
        return []
    if text.startswith("ERROR:"):
        raise RuntimeError(text.removeprefix("ERROR:").strip() or "Mail inbox read failed")
    parts = text.split(_APPLESCRIPT_MSG_SEPARATOR)
    messages: list[InboxMessage] = []
    for part in parts:
        chunk = part.strip()
        if not chunk:
            continue
        message = _parse_inbox_payload(chunk, client=client)
        if message is not None:
            messages.append(message)
    return messages


def _fetch_via_applescript(client: str) -> tuple[InboxMessage | None, str | None]:
    """AppleScript로 최신 메일 조회 / Fetch newest inbox via osascript."""
    messages, error = _fetch_via_applescript_recent(client, top=1)
    if error and not messages:
        return None, error
    if not messages:
        label = mail_client_label(normalize_mail_client(client))
        return None, f"{label} 받은편지함이 비어 있습니다."
    return messages[0], None


def _fetch_via_applescript_recent(
    client: str,
    *,
    top: int,
) -> tuple[list[InboxMessage] | None, str | None]:
    """AppleScript로 최근 N통 조회 / Fetch recent inbox messages via osascript."""
    if platform.system() != "Darwin":
        return None, "AppleScript mail reading is only supported on macOS."
    selected = normalize_mail_client(client)
    label = mail_client_label(selected)
    script = _script_for_client(selected, top=max(1, min(int(top), 50)))
    try:
        completed = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=MAIL_INBOX_TIMEOUT_SEC,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, f"{label}에서 메일 읽기 시간이 초과되었습니다. 앱이 응답 중인지 확인하세요."
    except OSError as exc:
        return None, f"Failed to run osascript: {exc}"

    stderr = (completed.stderr or "").strip()
    stdout = (completed.stdout or "").strip("\n")
    if completed.returncode != 0:
        detail = stderr or stdout or f"exit {completed.returncode}"
        app_hint = "Mail" if selected == MAIL_CLIENT_MAIL_APP else "Microsoft Outlook"
        return None, (
            f"{label}에서 메일을 읽지 못했습니다. "
            "시스템 설정 > 개인정보 보호 및 보안 > 자동화에서 "
            f"이 앱이 {app_hint}을(를) 제어하도록 허용했는지 확인하세요.\n"
            f"상세: {detail}"
        )
    try:
        messages = _parse_inbox_payloads(stdout, client=selected)
    except RuntimeError as exc:
        return None, str(exc)
    if not messages:
        return None, f"{label} 받은편지함이 비어 있습니다."
    return messages, None


def _fetch_outlook_latest() -> tuple[InboxMessage | None, str | None]:
    """
    Outlook 최신 메일: Graph(New) 우선, 실패 시 클래식 AppleScript.
    Prefer Microsoft Graph for New Outlook; fall back to classic AppleScript.
    """
    label = mail_client_label(MAIL_CLIENT_OUTLOOK)
    graph_error: str | None = None

    # Graph 토큰이 있으면 New Outlook 경로 우선 / Prefer Graph when signed in
    if is_outlook_graph_connected():
        data, graph_error = fetch_latest_inbox_via_graph(
            max_body_chars=MAIL_INBOX_BODY_MAX_CHARS
        )
        if data is not None:
            return _inbox_from_graph_dict(data), None
        if graph_error == "EMPTY":
            return None, f"{label} 받은편지함이 비어 있습니다."

    # 클래식 Outlook AppleScript 시도 / Try classic Outlook on macOS
    if platform.system() == "Darwin":
        message, classic_error = _fetch_via_applescript(MAIL_CLIENT_OUTLOOK)
        if message is not None:
            return message, None
        if classic_error and "비어 있습니다" in classic_error:
            return None, classic_error
        if not is_outlook_graph_connected():
            detail = classic_error or "AppleScript failed"
            return None, f"{_OUTLOOK_GRAPH_CONNECT_HINT}\n\n(클래식 Outlook: {detail})"
        if graph_error:
            return None, (
                f"{graph_error}\n\n"
                f"클래식 Outlook AppleScript도 실패했습니다: {classic_error}"
            )
        return None, classic_error

    # macOS가 아니고 Graph도 없거나 실패 / Non-macOS: Graph only
    if graph_error:
        return None, graph_error
    return None, _OUTLOOK_GRAPH_CONNECT_HINT


def _fetch_outlook_recent(
    *,
    top: int,
) -> tuple[list[InboxMessage] | None, str | None]:
    """
    Outlook 최근 N통 (감시용). Graph 우선, 없으면 최신 1통.
    Recent N for watch; Graph preferred, else single classic message.
    """
    label = mail_client_label(MAIL_CLIENT_OUTLOOK)
    graph_error: str | None = None

    if is_outlook_graph_connected():
        data_list, graph_error = fetch_recent_inbox_via_graph(
            top=top,
            max_body_chars=MAIL_NOTICE_BODY_MAX_CHARS,
        )
        if data_list is not None:
            return [_inbox_from_graph_dict(item) for item in data_list], None
        if graph_error == "EMPTY":
            return None, f"{label} 받은편지함이 비어 있습니다."

    # AppleScript 다건 조회 / Classic path: recent N via AppleScript
    if platform.system() == "Darwin":
        messages, classic_error = _fetch_via_applescript_recent(
            MAIL_CLIENT_OUTLOOK,
            top=top,
        )
        if messages:
            return messages, None
        if classic_error and "비어 있습니다" in classic_error:
            return None, classic_error
        if not is_outlook_graph_connected():
            detail = classic_error or "AppleScript failed"
            return None, f"{_OUTLOOK_GRAPH_CONNECT_HINT}\n\n(클래식 Outlook: {detail})"
        return None, graph_error or classic_error
    if graph_error:
        return None, graph_error
    return None, _OUTLOOK_GRAPH_CONNECT_HINT


def fetch_latest_inbox_message(
    client: str | None = None,
) -> tuple[InboxMessage | None, str | None]:
    """
    선택 메일 앱 받은편지함 최신 메일 조회.
    Fetch the latest inbox message from Mail.app or Outlook (New/Classic).
    """
    selected = normalize_mail_client(client)
    unsupported = mail_inbox_unsupported_reason(selected)
    if unsupported:
        return None, unsupported
    if selected == MAIL_CLIENT_OUTLOOK:
        return _fetch_outlook_latest()
    return _fetch_via_applescript(selected)


def fetch_recent_inbox_messages(
    client: str | None = None,
    *,
    top: int = MAIL_WATCH_FETCH_TOP,
) -> tuple[list[InboxMessage] | None, str | None]:
    """
    감시용 최근 N통 (최신순). Graph·AppleScript 모두 N통 조회.
    Recent N for watch (newest-first); Graph and AppleScript both fetch N.
    """
    selected = normalize_mail_client(client)
    unsupported = mail_inbox_unsupported_reason(selected)
    if unsupported:
        return None, unsupported
    count = max(1, min(int(top), 50))
    if selected == MAIL_CLIENT_OUTLOOK:
        return _fetch_outlook_recent(top=count)
    return _fetch_via_applescript_recent(selected, top=count)


def enrich_inbox_message_body(message: InboxMessage) -> InboxMessage:
    """
    감시 preview 메일을 Graph full body로 보강 (실패 시 원본 유지).
    Enrich watch preview with Graph full body; keep original on failure.
    """
    mid = (message.message_id or "").strip()
    if not mid:
        return message
    if normalize_mail_client(message.client) != MAIL_CLIENT_OUTLOOK:
        return message
    if not is_outlook_graph_connected():
        return message
    data, error = fetch_inbox_message_by_id(
        mid,
        max_body_chars=MAIL_INBOX_BODY_MAX_CHARS,
    )
    if error or data is None:
        return message
    enriched = _inbox_from_graph_dict(data)
    # id/제목은 커서 안정성을 위해 유지 / Keep ids for cursor stability
    return InboxMessage(
        subject=enriched.subject or message.subject,
        sender=enriched.sender or message.sender,
        date_received=enriched.date_received or message.date_received,
        body=enriched.body or message.body,
        account=enriched.account or message.account,
        client=message.client,
        message_id=mid,
    )


def format_inbox_message_for_chat(
    message: InboxMessage,
    *,
    auto_arrived: bool = False,
) -> str:
    """채팅용 메일 요약 본문 / Format inbox message for agent chat notice."""
    label = mail_client_label(message.client)
    if auto_arrived:
        head = f"{label} 받은편지함에 새 메일이 도착했습니다."
    else:
        head = f"{label} 받은편지함에서 가장 최근 메일을 확인했습니다."
    # 채팅 영속 용량 완화 / Cap body persisted into chat history
    body = message.body or "(본문 없음)"
    if len(body) > MAIL_NOTICE_BODY_MAX_CHARS:
        body = body[:MAIL_NOTICE_BODY_MAX_CHARS] + "\n...[truncated]"
    lines = [
        head,
        "",
        f"- 메일 앱: {label}",
        f"- 제목: {message.subject}",
        f"- 보낸 사람: {message.sender}",
    ]
    if message.date_received:
        lines.append(f"- 받은 시각: {message.date_received}")
    if message.account:
        lines.append(f"- 계정: {message.account}")
    lines.append("")
    lines.append("—— 메일 본문 ——")
    lines.append(body)
    lines.append("")
    lines.append("이 메일에 대해 다음으로 어떤 작업을 진행할까요?")
    lines.append("예: 요약, 회신 초안 작성, 할 일 추출, 중요도 판단 등")
    return "\n".join(lines)
