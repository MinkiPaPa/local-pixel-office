"""채팅 파일 첨부 / Chat file attachments for prompt context."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from local_pixel_office.constants import (
    CHAT_ATTACHMENT_KIND_IMAGE,
    CHAT_ATTACHMENT_KIND_TEXT,
    CHAT_ATTACHMENT_MAX_BYTES,
    CHAT_ATTACHMENT_MAX_CHARS_PER_FILE,
    CHAT_ATTACHMENT_MAX_FILES,
    CHAT_ATTACHMENT_MAX_TOTAL_CHARS,
    CHAT_IMAGE_EXTENSIONS,
    RAG_INGEST_EXTENSIONS,
)
from local_pixel_office.rag.extractors import read_document_text

_IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}


def _chat_max_size_label() -> str:
    """첨부 최대 크기 라벨 / Human-readable max attachment size."""
    return f"{CHAT_ATTACHMENT_MAX_BYTES // (1024 * 1024)}MB"


@dataclass(frozen=True)
class ChatAttachment:
    """채팅 첨부 파일 / Loaded chat attachment."""

    path: Path
    name: str
    kind: str = CHAT_ATTACHMENT_KIND_TEXT
    text: str = ""
    image_b64: str = ""
    mime_type: str = ""
    truncated: bool = False


def _file_size(path: Path) -> int | None:
    """파일 크기 조회 / Read file size in bytes."""
    try:
        return path.stat().st_size
    except OSError:
        return None


def is_chat_image_file(path: Path) -> bool:
    """이미지 첨부 가능 여부 / Whether file is an attachable image."""
    if not path.is_file():
        return False
    if path.suffix.lower() not in CHAT_IMAGE_EXTENSIONS:
        return False
    size = _file_size(path)
    return size is not None and size <= CHAT_ATTACHMENT_MAX_BYTES


def is_chat_document_file(path: Path) -> bool:
    """문서 첨부 가능 여부 / Whether file is an attachable document."""
    if not path.is_file():
        return False
    if path.suffix.lower() not in RAG_INGEST_EXTENSIONS:
        return False
    size = _file_size(path)
    return size is not None and size <= CHAT_ATTACHMENT_MAX_BYTES


def is_chat_attachable_file(path: Path) -> bool:
    """채팅 첨부 가능 파일 여부 / Whether file can be attached to chat."""
    return is_chat_document_file(path) or is_chat_image_file(path)


def _truncate_text(text: str, limit: int) -> tuple[str, bool]:
    """텍스트 길이 제한 / Truncate text to a character limit."""
    if len(text) <= limit:
        return text, False
    return text[:limit] + "\n\n[... truncated ...]", True


def load_image_attachment(path: Path) -> ChatAttachment | str:
    """이미지 첨부 로드 / Load one image attachment as base64."""
    resolved = path.expanduser().resolve()
    if not is_chat_image_file(resolved):
        return f"지원하지 않거나 {_chat_max_size_label()}를 초과한 이미지입니다: {path.name}"
    suffix = resolved.suffix.lower()
    try:
        raw_bytes = resolved.read_bytes()
    except OSError as exc:
        return f"이미지를 읽을 수 없습니다 ({path.name}): {exc}"
    if not raw_bytes:
        return f"빈 이미지 파일입니다: {path.name}"
    return ChatAttachment(
        path=resolved,
        name=resolved.name,
        kind=CHAT_ATTACHMENT_KIND_IMAGE,
        image_b64=base64.b64encode(raw_bytes).decode("ascii"),
        mime_type=_IMAGE_MIME_TYPES.get(suffix, "image/png"),
    )


def load_text_attachment(path: Path, remaining_chars: int) -> ChatAttachment | str:
    """문서 첨부 로드 / Load one document attachment."""
    resolved = path.expanduser().resolve()
    if not is_chat_document_file(resolved):
        return f"지원하지 않거나 {_chat_max_size_label()}를 초과한 파일입니다: {path.name}"
    per_file_limit = min(CHAT_ATTACHMENT_MAX_CHARS_PER_FILE, max(0, remaining_chars))
    if per_file_limit <= 0:
        return f"첨부 용량 한도를 초과했습니다: {path.name}"
    try:
        raw_text = read_document_text(resolved).strip()
    except Exception as exc:  # noqa: BLE001 - surface to UI
        return f"파일을 읽을 수 없습니다 ({path.name}): {exc}"
    if not raw_text:
        return f"텍스트를 추출할 수 없습니다: {path.name}"
    text, truncated = _truncate_text(raw_text, per_file_limit)
    return ChatAttachment(
        path=resolved,
        name=resolved.name,
        kind=CHAT_ATTACHMENT_KIND_TEXT,
        text=text,
        truncated=truncated,
    )


def load_chat_attachment(path: Path, remaining_chars: int) -> ChatAttachment | str:
    """첨부 파일 로드 / Load one chat attachment or return an error message."""
    resolved = path.expanduser().resolve()
    if is_chat_image_file(resolved):
        return load_image_attachment(resolved)
    return load_text_attachment(resolved, remaining_chars)


def load_chat_attachments(paths: list[Path]) -> tuple[list[ChatAttachment], list[str]]:
    """여러 첨부 파일 로드 / Load multiple chat attachments."""
    attachments: list[ChatAttachment] = []
    errors: list[str] = []
    remaining = CHAT_ATTACHMENT_MAX_TOTAL_CHARS
    seen: set[str] = set()
    for raw_path in paths:
        if len(attachments) >= CHAT_ATTACHMENT_MAX_FILES:
            errors.append(f"첨부는 최대 {CHAT_ATTACHMENT_MAX_FILES}개까지 가능합니다.")
            break
        resolved = raw_path.expanduser().resolve()
        key = str(resolved)
        if key in seen:
            continue
        seen.add(key)
        result = load_chat_attachment(resolved, remaining)
        if isinstance(result, str):
            errors.append(result)
            continue
        attachments.append(result)
        if result.kind == CHAT_ATTACHMENT_KIND_TEXT:
            remaining -= len(result.text)
    return attachments, errors


def text_attachments(attachments: list[ChatAttachment]) -> list[ChatAttachment]:
    """문서 첨부만 반환 / Return document attachments only."""
    return [item for item in attachments if item.kind == CHAT_ATTACHMENT_KIND_TEXT]


def image_attachments(attachments: list[ChatAttachment]) -> list[ChatAttachment]:
    """이미지 첨부만 반환 / Return image attachments only."""
    return [item for item in attachments if item.kind == CHAT_ATTACHMENT_KIND_IMAGE]


def build_attachment_system_message(attachments: list[ChatAttachment]) -> str:
    """첨부 파일 system 프롬프트 생성 / Build system prompt from attachments."""
    docs = text_attachments(attachments)
    images = image_attachments(attachments)
    blocks: list[str] = []
    if docs:
        blocks.extend(
            [
                "The user attached the following file(s). Use their contents to answer the question.",
                "Answer in the user's language. If the files do not contain enough information, say so clearly.",
            ]
        )
        for attachment in docs:
            suffix = " (truncated)" if attachment.truncated else ""
            blocks.append(f"--- {attachment.name}{suffix} ---")
            blocks.append(attachment.text)
    if images:
        blocks.append(
            "The user attached image(s). The image bytes are included in the latest user message. "
            "Describe or analyze them as requested. Answer in the user's language."
        )
        for attachment in images:
            blocks.append(f"- image: {attachment.name} ({attachment.mime_type})")
    return "\n\n".join(blocks)


def format_user_display_text(user_text: str, attachments: list[ChatAttachment]) -> str:
    """히스토리 표시용 사용자 메시지 / Format user message shown in chat history."""
    labels: list[str] = []
    for attachment in attachments:
        prefix = "🖼" if attachment.kind == CHAT_ATTACHMENT_KIND_IMAGE else "📄"
        labels.append(f"{prefix} {attachment.name}")
    names = ", ".join(labels)
    attachment_line = f"[첨부: {names}]" if names else ""
    body = user_text.strip()
    if attachment_line and body:
        return f"{attachment_line}\n{body}"
    if attachment_line:
        if image_attachments(attachments) and not text_attachments(attachments):
            return f"{attachment_line}\n첨부 이미지를 설명·분석해 주세요."
        return f"{attachment_line}\n첨부 파일 내용을 바탕으로 요약·분석해 주세요."
    return body


def apply_attachments_to_api_messages(
    history_messages: list[dict[str, Any]],
    attachments: list[ChatAttachment],
) -> list[dict[str, Any]]:
    """Ollama API 메시지에 이미지 첨부 반영 / Inject image attachments into Ollama messages."""
    images = image_attachments(attachments)
    if not images:
        return history_messages
    payload = [item.image_b64 for item in images if item.image_b64]
    if not payload:
        return history_messages
    messages = [dict(message) for message in history_messages]
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].get("role") != "user":
            continue
        user_message = dict(messages[index])
        user_message["images"] = payload
        content = str(user_message.get("content", "")).strip()
        if not content:
            user_message["content"] = "첨부 이미지를 설명·분석해 주세요."
        messages[index] = user_message
        break
    return messages


def attachment_chip_labels(attachments: list[ChatAttachment]) -> list[tuple[str, str]]:
    """첨부 칩 라벨 / Build attachment chip labels for the UI."""
    labels: list[tuple[str, str]] = []
    for attachment in attachments:
        icon = "🖼" if attachment.kind == CHAT_ATTACHMENT_KIND_IMAGE else "📎"
        labels.append((icon, attachment.name))
    return labels


def paths_from_local_urls(urls: list) -> list[Path]:
    """드롭 URL에서 로컬 파일 경로 추출 / Extract local file paths from dropped URLs."""
    paths: list[Path] = []
    for url in urls:
        if not url.isLocalFile():
            continue
        local = Path(url.toLocalFile())
        if local.exists():
            paths.append(local)
    return paths
