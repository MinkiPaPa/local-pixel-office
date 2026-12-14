"""채팅 입력 초안 복구 / Persist per-agent chat drafts for crash recovery."""

from __future__ import annotations

from pathlib import Path

from local_pixel_office.constants import AGENT_HISTORY_DIR
from local_pixel_office.persistence import ensure_private_dir, write_text_atomically

_DRAFT_MAX_CHARS = 20_000


def draft_path(agent_id: int) -> Path:
    """초안 파일 경로 / Path to per-agent draft text."""
    return AGENT_HISTORY_DIR / f"{agent_id}.draft.txt"


def save_draft(agent_id: int, text: str) -> None:
    """초안 저장 / Persist draft text (empty clears file)."""
    ensure_private_dir(AGENT_HISTORY_DIR, mode=0o700)
    path = draft_path(agent_id)
    cleaned = str(text or "")[:_DRAFT_MAX_CHARS]
    if not cleaned.strip():
        if path.exists():
            path.unlink()
        return
    write_text_atomically(path, cleaned, mode=0o600)


def load_draft(agent_id: int) -> str:
    """초안 로드 / Load draft text."""
    path = draft_path(agent_id)
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8")[:_DRAFT_MAX_CHARS]
    except OSError:
        return ""


def delete_draft(agent_id: int) -> None:
    """초안 삭제 / Remove draft file."""
    path = draft_path(agent_id)
    if path.exists():
        path.unlink()
