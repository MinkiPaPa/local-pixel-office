"""RAG 벡터 인덱스 저장 / RAG vector index persistence."""

from __future__ import annotations

import json
import logging
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from local_pixel_office.constants import RAG_DIR, RAG_INDEX_FILE
from local_pixel_office.persistence import ensure_private_dir, write_text_atomically

logger = logging.getLogger(__name__)


@dataclass
class RagChunk:
    """인덱스 청크 / Indexed document chunk."""

    id: str
    source: str
    text: str
    embedding: list[float]
    mtime: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """JSON 직렬화 / Serialize to JSON dict."""
        return {
            "id": self.id,
            "source": self.source,
            "text": self.text,
            "embedding": self.embedding,
            "mtime": self.mtime,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RagChunk:
        """JSON 역직렬화 / Deserialize from JSON dict."""
        return cls(
            id=str(data.get("id", "")),
            source=str(data.get("source", "")),
            text=str(data.get("text", "")),
            embedding=[float(v) for v in data.get("embedding", [])],
            mtime=float(data.get("mtime", 0.0)),
        )


@dataclass
class RagIndex:
    """전체 RAG 인덱스 / Full RAG index."""

    version: int = 1
    embed_model: str = ""
    embed_dimension: int = 0
    chunks: list[RagChunk] = field(default_factory=list)

    def sources(self) -> dict[str, int]:
        """소스별 청크 수 / Chunk count per source path."""
        counts: dict[str, int] = {}
        for chunk in self.chunks:
            counts[chunk.source] = counts.get(chunk.source, 0) + 1
        return counts


def index_is_compatible(
    index: RagIndex,
    embed_model: str,
    query_dimension: int,
) -> bool:
    """인덱스·질의 임베딩 호환 여부 / Whether index matches query embedding."""
    if not index.chunks:
        return True
    if index.embed_model and embed_model != index.embed_model:
        return False
    index_dim = index.embed_dimension
    if index_dim <= 0:
        index_dim = len(index.chunks[0].embedding)
    if index_dim > 0 and query_dimension != index_dim:
        return False
    return True


class RagStore:
    """로컬 JSON 벡터 스토어 / Local JSON vector store."""

    def __init__(self, path: Path = RAG_INDEX_FILE) -> None:
        self.path = path
        self.index = RagIndex()
        self._lock = threading.RLock()
        self._disk_mtime: float | None = None
        # 손상 인덱스 덮어쓰기 방지 / Block empty overwrite after corrupt load
        self._disk_corrupt = False
        self._search_snapshot: RagIndex | None = None

    def _path_mtime(self) -> float | None:
        """인덱스 파일 mtime / Index file modification time."""
        if not self.path.exists():
            return None
        return self.path.stat().st_mtime

    def load(self) -> RagIndex:
        """인덱스 파일 로드 / Load index from disk."""
        with self._lock:
            mtime = self._path_mtime()
            if mtime is not None and self._disk_mtime == mtime:
                return self.index
            if mtime is None:
                self.index = RagIndex()
                self._disk_mtime = None
                self._invalidate_search_cache()
                return self.index
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                chunks = [RagChunk.from_dict(item) for item in data.get("chunks", [])]
                embed_dimension = int(data.get("embed_dimension", 0))
                if embed_dimension <= 0 and chunks:
                    embed_dimension = len(chunks[0].embedding)
                self.index = RagIndex(
                    version=int(data.get("version", 1)),
                    embed_model=str(data.get("embed_model", "")),
                    embed_dimension=embed_dimension,
                    chunks=chunks,
                )
                self._disk_mtime = mtime
                self._disk_corrupt = False
                self._invalidate_search_cache()
            except (json.JSONDecodeError, OSError, TypeError, ValueError):
                logger.exception("Corrupt or unreadable RAG index: %s", self.path)
                self._disk_corrupt = True
                # 기존 메모리 인덱스가 있으면 유지 / Keep in-memory index when present
                if not self.index.chunks:
                    self.index = RagIndex()
                    self._invalidate_search_cache()
                # mtime을 성공으로 찍지 않음 → 재시도 가능 / Avoid sticky empty cache
            return self.index

    def save(self) -> None:
        """인덱스 파일 저장 / Save index to disk."""
        with self._lock:
            self._save_unlocked()

    def embed_dimension(self) -> int:
        """저장된 임베딩 차원 / Stored embedding dimension."""
        with self._lock:
            if self.index.embed_dimension > 0:
                return self.index.embed_dimension
            if self.index.chunks:
                return len(self.index.chunks[0].embedding)
            return 0

    def is_compatible_with(self, embed_model: str, query_dimension: int) -> bool:
        """임베딩 모델·차원 호환 여부 / Whether index matches query embedding."""
        with self._lock:
            return index_is_compatible(self.index, embed_model, query_dimension)

    def snapshot_index(self) -> RagIndex:
        """
        검색용 인덱스 스냅샷.
        Reuse cached snapshot until ingest mutates the store.
        """
        with self._lock:
            if self._search_snapshot is not None:
                return self._search_snapshot
            snapshot = RagIndex(
                version=self.index.version,
                embed_model=self.index.embed_model,
                embed_dimension=self.index.embed_dimension,
                chunks=list(self.index.chunks),
            )
            self._search_snapshot = snapshot
            return snapshot

    def _invalidate_search_cache(self) -> None:
        """검색 스냅샷·행렬 캐시 무효화 / Drop cached search snapshot and vector matrix."""
        from local_pixel_office.rag.retriever import invalidate_vector_cache

        if self._search_snapshot is not None:
            invalidate_vector_cache(id(self._search_snapshot))
        invalidate_vector_cache(id(self.index))
        self._search_snapshot = None

    def export_snapshot(self) -> dict[str, Any]:
        """인덱스 스냅샷 내보내기 / Export index snapshot for rollback."""
        with self._lock:
            return {
                "version": self.index.version,
                "embed_model": self.index.embed_model,
                "embed_dimension": self.index.embed_dimension,
                "chunks": [chunk.to_dict() for chunk in self.index.chunks],
            }

    def restore_snapshot(self, snapshot: dict[str, Any]) -> None:
        """인덱스 스냅샷 복원 / Restore index from snapshot."""
        with self._lock:
            chunks = [RagChunk.from_dict(item) for item in snapshot.get("chunks", [])]
            embed_dimension = int(snapshot.get("embed_dimension", 0))
            if embed_dimension <= 0 and chunks:
                embed_dimension = len(chunks[0].embedding)
            self.index = RagIndex(
                version=int(snapshot.get("version", 1)),
                embed_model=str(snapshot.get("embed_model", "")),
                embed_dimension=embed_dimension,
                chunks=chunks,
            )
            self._invalidate_search_cache()
            self._save_unlocked()

    def clear(self) -> None:
        """인덱스 비우기 / Clear all chunks."""
        with self._lock:
            self.index = RagIndex(embed_model=self.index.embed_model)
            self._invalidate_search_cache()
            self._save_unlocked()

    def remove_source(self, source: str) -> None:
        """소스 파일 청크 제거 / Remove chunks for one source."""
        with self._lock:
            self.index.chunks = [c for c in self.index.chunks if c.source != source]
            if not self.index.chunks:
                self.index.embed_dimension = 0
            self._invalidate_search_cache()
            self._save_unlocked()

    def add_chunks(
        self,
        source: str,
        texts: list[str],
        embeddings: list[list[float]],
        mtime: float,
        embed_model: str,
        *,
        replace: bool = True,
    ) -> int:
        """소스 청크 추가 / Add chunks for a source (optionally replace existing)."""
        with self._lock:
            if replace:
                # 기존 동일 소스 교체 / Replace existing chunks for this source
                self.index.chunks = [c for c in self.index.chunks if c.source != source]
            added = 0
            for text, embedding in zip(texts, embeddings, strict=False):
                if not text or not embedding:
                    continue
                self.index.chunks.append(
                    RagChunk(
                        id=uuid.uuid4().hex,
                        source=source,
                        text=text,
                        embedding=embedding,
                        mtime=mtime,
                    )
                )
                added += 1
            if added > 0:
                self.index.embed_model = embed_model
                self.index.embed_dimension = len(embeddings[0])
            self._invalidate_search_cache()
            self._save_unlocked()
            return added

    def _save_unlocked(self) -> None:
        """락 보유 상태에서 저장 / Save while lock is already held."""
        if self._disk_corrupt and not self.index.chunks:
            # 손상 파일을 빈 인덱스로 덮지 않음 / Refuse to wipe corrupt index with empty data
            logger.error(
                "Refusing to overwrite corrupt RAG index with empty data: %s",
                self.path,
            )
            return
        ensure_private_dir(RAG_DIR, mode=0o700)
        payload = {
            "version": self.index.version,
            "embed_model": self.index.embed_model,
            "embed_dimension": self.index.embed_dimension,
            "chunks": [chunk.to_dict() for chunk in self.index.chunks],
        }
        write_text_atomically(
            self.path,
            json.dumps(payload, ensure_ascii=False),
            mode=0o600,
        )
        self._disk_mtime = self._path_mtime()
        self._disk_corrupt = False
