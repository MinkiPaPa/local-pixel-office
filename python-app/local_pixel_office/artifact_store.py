"""채팅 아티팩트 저장 / In-session artifacts from tools and handoffs."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Artifact:
    """아티팩트 한 건 / One pinned artifact entry."""

    title: str
    body: str
    kind: str = "tool"  # tool | handoff | note | rag
    agent_id: int | None = None
    created_at: float = field(default_factory=time.time)

    def preview(self, limit: int = 80) -> str:
        """목록용 미리보기 / Short list preview."""
        text = " ".join(str(self.body or "").split())
        if len(text) <= limit:
            return text
        return text[: limit - 1] + "…"


class ArtifactStore:
    """세션 내 아티팩트 목록 / Session-scoped artifact list (not persisted)."""

    def __init__(self, *, max_items: int = 40) -> None:
        self._items: list[Artifact] = []
        self._max_items = max(1, int(max_items))

    def add(
        self,
        title: str,
        body: str,
        *,
        kind: str = "tool",
        agent_id: int | None = None,
    ) -> Artifact | None:
        """아티팩트 추가 / Append artifact; skip empties."""
        cleaned_title = str(title or "").strip() or "Untitled"
        cleaned_body = str(body or "").strip()
        if not cleaned_body:
            return None
        item = Artifact(
            title=cleaned_title[:120],
            body=cleaned_body[:20_000],
            kind=str(kind or "tool"),
            agent_id=agent_id,
        )
        self._items.append(item)
        if len(self._items) > self._max_items:
            self._items = self._items[-self._max_items :]
        return item

    def items(self) -> list[Artifact]:
        """최신순 목록 / Newest-first copy."""
        return list(reversed(self._items))

    def clear(self) -> None:
        """전체 삭제 / Clear all artifacts."""
        self._items.clear()

    def get(self, index: int) -> Artifact | None:
        """최신순 인덱스 조회 / Get by newest-first index."""
        ordered = self.items()
        if index < 0 or index >= len(ordered):
            return None
        return ordered[index]


# 앱 전역 세션 스토어 / Process-wide session store
artifact_store = ArtifactStore()


def format_tool_artifact_title(tool_name: str, arguments: dict[str, Any] | None) -> str:
    """도구 아티팩트 제목 / Title for a tool-call artifact."""
    name = str(tool_name or "tool").strip() or "tool"
    args = arguments if isinstance(arguments, dict) else {}
    hint = ""
    for key in ("command", "file_path", "file_name", "query", "profile_id", "id"):
        value = str(args.get(key) or "").strip()
        if value:
            hint = value[:40]
            break
    return f"{name}: {hint}" if hint else name
