"""메일 수신함 감시 상태 / Persist last-seen inbox message per mail client."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from local_pixel_office.constants import APP_DATA_DIR, MAIL_WATCH_STATE_FILE
from local_pixel_office.mail.inbox import InboxMessage, inbox_message_key
from local_pixel_office.persistence import ensure_private_dir, write_text_atomically

_process_lock = threading.Lock()
_LOCK_FILE = MAIL_WATCH_STATE_FILE.with_suffix(".lock")


@contextmanager
def _mail_state_lock() -> Iterator[None]:
    """
    프로세스·스레드 간 상태 파일 직렬화.
    Serialize mail-watch state across threads and local processes via flock.
    """
    ensure_private_dir(APP_DATA_DIR, mode=0o700)
    with _process_lock:
        handle = open(_LOCK_FILE, "a+", encoding="utf-8")
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            handle.close()


@dataclass
class MailWatchClientState:
    """클라이언트별 last-seen / Per-client last-seen cursor."""

    last_seen_key: str = ""
    last_seen_received: str = ""
    seeded: bool = False


def _default_state() -> dict[str, MailWatchClientState]:
    """빈 상태 / Empty by-client state map."""
    return {}


def _load_mail_watch_state_unlocked() -> dict[str, MailWatchClientState]:
    """락 보유 중 로드 / Load mail-watch state (caller holds file lock)."""
    if not MAIL_WATCH_STATE_FILE.exists():
        return _default_state()
    try:
        raw = json.loads(MAIL_WATCH_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return _default_state()
    if not isinstance(raw, dict):
        return _default_state()
    by_client = raw.get("by_client")
    if not isinstance(by_client, dict):
        return _default_state()
    result: dict[str, MailWatchClientState] = {}
    for client, entry in by_client.items():
        if not isinstance(entry, dict):
            continue
        result[str(client)] = MailWatchClientState(
            last_seen_key=str(entry.get("last_seen_key") or ""),
            last_seen_received=str(entry.get("last_seen_received") or ""),
            seeded=bool(entry.get("seeded", False)),
        )
    return result


def load_mail_watch_state() -> dict[str, MailWatchClientState]:
    """감시 상태 로드 / Load mail-watch last-seen state."""
    with _mail_state_lock():
        return _load_mail_watch_state_unlocked()


def _save_mail_watch_state_unlocked(state: dict[str, MailWatchClientState]) -> None:
    """락 보유 중 저장 / Persist mail-watch state (caller holds file lock)."""
    ensure_private_dir(APP_DATA_DIR, mode=0o700)
    payload = {
        "by_client": {
            client: {
                "last_seen_key": entry.last_seen_key,
                "last_seen_received": entry.last_seen_received,
                "seeded": entry.seeded,
            }
            for client, entry in state.items()
        }
    }
    write_text_atomically(
        MAIL_WATCH_STATE_FILE,
        json.dumps(payload, indent=2, ensure_ascii=False),
        mode=0o600,
    )


def save_mail_watch_state(state: dict[str, MailWatchClientState]) -> None:
    """감시 상태 저장 / Persist mail-watch last-seen state."""
    with _mail_state_lock():
        _save_mail_watch_state_unlocked(state)


def get_client_state(
    state: dict[str, MailWatchClientState],
    client: str,
) -> MailWatchClientState:
    """클라이언트 상태 조회 / Get or create per-client state."""
    entry = state.get(client)
    if entry is None:
        entry = MailWatchClientState()
        state[client] = entry
    return entry


def mark_mail_seen(client: str, message: InboxMessage) -> None:
    """수동/자동 조회 후 last-seen 갱신 / Update last-seen after any successful read."""
    with _mail_state_lock():
        state = _load_mail_watch_state_unlocked()
        entry = get_client_state(state, client)
        entry.last_seen_key = inbox_message_key(message)
        entry.last_seen_received = message.date_received
        entry.seeded = True
        _save_mail_watch_state_unlocked(state)


def evaluate_new_mails(
    client: str,
    messages: list[InboxMessage],
) -> tuple[list[InboxMessage], str]:
    """
    다건 커서: 최신순 목록에서 last_seen까지 잘라 신규만 반환.
    Multi-mail cursor: newest-first list; notify older-first among new.
    Returns (messages_to_notify_oldest_first, status_text).
    """
    if not messages:
        return [], "받은편지함이 비어 있습니다."

    with _mail_state_lock():
        state = _load_mail_watch_state_unlocked()
        entry = get_client_state(state, client)
        newest = messages[0]

        # 최초 활성화: 최신만 seed, 알리지 않음 / First sighting seeds without notify
        if not entry.seeded:
            entry.last_seen_key = inbox_message_key(newest)
            entry.last_seen_received = newest.date_received
            entry.seeded = True
            _save_mail_watch_state_unlocked(state)
            return [], "메일 감시 기준을 설정했습니다. 이후 새 메일만 알립니다."

        # 최신→과거로 걷다 last_seen을 만나면 중단 / Walk newest-first until last_seen
        new_newest_first: list[InboxMessage] = []
        for message in messages:
            key = inbox_message_key(message)
            if key == entry.last_seen_key:
                break
            new_newest_first.append(message)

        if not new_newest_first:
            return [], ""

        # last_seen 커서를 가장 최신 신규로 갱신 / Advance cursor to newest new mail
        tip = new_newest_first[0]
        entry.last_seen_key = inbox_message_key(tip)
        entry.last_seen_received = tip.date_received
        _save_mail_watch_state_unlocked(state)

    # 알림은 오래된 순으로 / Notify chronological order (oldest first)
    to_notify = list(reversed(new_newest_first))
    count = len(to_notify)
    if count == 1:
        return to_notify, "새 메일을 감지했습니다."
    return to_notify, f"새 메일 {count}통을 감지했습니다."


def evaluate_new_mail(
    client: str,
    message: InboxMessage | None,
) -> tuple[InboxMessage | None, str]:
    """
    단건 호환 래퍼 / Single-message wrapper around evaluate_new_mails.
    Returns (message_to_notify_or_None, status_text).
    """
    if message is None:
        return None, "받은편지함이 비어 있습니다."
    notify_list, status = evaluate_new_mails(client, [message])
    if not notify_list:
        return None, status
    return notify_list[0], status
