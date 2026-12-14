"""문서 수집 및 인덱싱 / Document ingestion for RAG."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from local_pixel_office.constants import (
    RAG_EMBED_MAX_CHARS,
    RAG_HUGE_CHUNK_OVERLAP,
    RAG_HUGE_CHUNK_SIZE,
    RAG_HUGE_TEXT_CHARS,
    RAG_INGEST_EXTENSIONS,
    RAG_INGEST_FLUSH_EVERY,
    RAG_INGEST_SKIP_DIR_NAMES,
    RAG_LARGE_CHUNK_OVERLAP,
    RAG_LARGE_CHUNK_SIZE,
    RAG_LARGE_TEXT_CHARS,
    RAG_MAX_FILE_BYTES,
)
from local_pixel_office.ollama_client import OllamaClient
from local_pixel_office.rag.chunker import split_text
from local_pixel_office.rag.extractors import read_document_text
from local_pixel_office.rag.store import RagStore


@dataclass
class IngestResult:
    """인덱싱 결과 / Document ingestion result."""

    files_ok: int = 0
    chunks_added: int = 0
    failures: list[str] = field(default_factory=list)
    cancelled: bool = False
    sources_ok: list[str] = field(default_factory=list)


def ingest_skip_reason(path: Path) -> str | None:
    """인덱싱 제외 사유 / Why a path is skipped, or None if ingestible."""
    if not path.is_file():
        return "파일이 아닙니다"
    if path.suffix.lower() not in RAG_INGEST_EXTENSIONS:
        suffix = path.suffix or "(확장자 없음)"
        return f"미지원 확장자 {suffix}"
    try:
        size = path.stat().st_size
    except OSError:
        return "파일 크기를 읽을 수 없습니다"
    if size > RAG_MAX_FILE_BYTES:
        limit_mb = RAG_MAX_FILE_BYTES / (1024 * 1024)
        size_mb = size / (1024 * 1024)
        return f"크기 제한 초과 ({size_mb:.1f}MB > {limit_mb:.0f}MB)"
    return None


def is_ingestible_file(path: Path) -> bool:
    """인덱싱 가능 파일 여부 / Whether file can be ingested."""
    return ingest_skip_reason(path) is None


def read_text_file(path: Path) -> str:
    """문서 텍스트 읽기 / Read document text for indexing."""
    return read_document_text(path)


def resolve_chunk_params(
    text: str,
    chunk_size: int,
    chunk_overlap: int,
) -> tuple[int, int]:
    """텍스트 길이에 따른 청크 설정 / Adaptive chunk size for large documents."""
    length = len(text)
    # 임베딩 모델 컨텍스트 상한 적용 / Cap by embed model context budget
    max_chars = max(200, int(RAG_EMBED_MAX_CHARS))
    if length >= RAG_HUGE_TEXT_CHARS:
        size, overlap = RAG_HUGE_CHUNK_SIZE, RAG_HUGE_CHUNK_OVERLAP
    elif length >= RAG_LARGE_TEXT_CHARS:
        size, overlap = RAG_LARGE_CHUNK_SIZE, RAG_LARGE_CHUNK_OVERLAP
    else:
        size, overlap = chunk_size, chunk_overlap
    size = min(size, max_chars)
    overlap = min(overlap, max(0, size // 4))
    return size, overlap


def _embed_with_retry(client: OllamaClient, model: str, text: str) -> list[float]:
    """임베딩 1회 재시도 / Embed text with one retry on empty result."""
    vector = client.embed(model, text)
    if vector:
        return vector
    return client.embed(model, text)


def embed_text_for_index(
    client: OllamaClient,
    model: str,
    text: str,
    *,
    min_chars: int = 200,
) -> list[tuple[str, list[float]]]:
    """컨텍스트 초과 시 분할 임베딩 / Embed text, splitting when context is exceeded."""
    cleaned = text.strip()
    if not cleaned:
        return []
    vector = _embed_with_retry(client, model, cleaned)
    if vector:
        return [(cleaned, vector)]
    if len(cleaned) <= min_chars:
        return []
    # 절반으로 나눠 재시도 / Bisect oversized or failing prompts
    mid = len(cleaned) // 2
    split_at = cleaned.rfind("\n", 0, mid)
    if split_at < min_chars:
        split_at = mid
    left = cleaned[:split_at].strip()
    right = cleaned[split_at:].strip()
    if not left or not right:
        # 강제 균등 분할 / Force even split when separators are missing
        left = cleaned[:mid].strip()
        right = cleaned[mid:].strip()
    if not left or not right:
        return []
    return embed_text_for_index(client, model, left, min_chars=min_chars) + embed_text_for_index(
        client, model, right, min_chars=min_chars
    )


def _path_has_skipped_dir(path: Path) -> bool:
    """제외 디렉터리 포함 여부 / Whether path passes through a skipped directory."""
    return any(part in RAG_INGEST_SKIP_DIR_NAMES for part in path.parts)


def collect_files(paths: list[Path]) -> list[Path]:
    """경로 목록에서 인덱싱 대상 파일 수집 / Collect ingestible files from paths."""
    files: list[Path] = []
    seen: set[str] = set()
    for raw in paths:
        path = raw.expanduser().resolve()
        if path.is_file() and is_ingestible_file(path):
            key = str(path)
            if key not in seen:
                seen.add(key)
                files.append(path)
            continue
        if not path.is_dir():
            continue
        for candidate in path.rglob("*"):
            try:
                if candidate.is_symlink():
                    continue
            except OSError:
                continue
            if _path_has_skipped_dir(candidate.relative_to(path)):
                continue
            if not is_ingestible_file(candidate):
                continue
            key = str(candidate)
            if key in seen:
                continue
            seen.add(key)
            files.append(candidate)
    return sorted(files, key=lambda p: str(p))


def ingest_file(
    store: RagStore,
    client: OllamaClient,
    path: Path,
    embed_model: str,
    chunk_size: int,
    chunk_overlap: int,
    on_chunk_progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    on_flush: Callable[[], None] | None = None,
) -> tuple[int, str | None]:
    """단일 파일 인덱싱 / Index a single file with batched disk flushes."""
    if store.index.chunks and store.index.embed_model and embed_model != store.index.embed_model:
        return 0, (
            f"embedding model mismatch: index uses `{store.index.embed_model}`, "
            f"requested `{embed_model}`. Clear the index or re-index all documents."
        )
    text = read_text_file(path)
    if not text.strip():
        return 0, "empty file or unreadable content"
    use_size, use_overlap = resolve_chunk_params(text, chunk_size, chunk_overlap)
    chunks = split_text(text, use_size, use_overlap)
    if not chunks:
        return 0, "no text chunks produced"
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0.0

    source = str(path.resolve())
    batch_texts: list[str] = []
    batch_embeddings: list[list[float]] = []
    replaced = False
    total_added = 0
    flush_every = max(1, int(RAG_INGEST_FLUSH_EVERY))
    skipped_chunks = 0

    def flush_batch() -> None:
        """배치를 디스크에 반영 / Persist current embedding batch."""
        nonlocal replaced, total_added, batch_texts, batch_embeddings
        if not batch_texts:
            return
        added = store.add_chunks(
            source,
            batch_texts,
            batch_embeddings,
            mtime,
            embed_model,
            replace=not replaced,
        )
        replaced = True
        total_added += added
        batch_texts = []
        batch_embeddings = []
        if on_flush and added > 0:
            on_flush()

    for index, chunk in enumerate(chunks, start=1):
        if should_cancel and should_cancel():
            flush_batch()
            if total_added > 0:
                return total_added, "cancelled after partial index"
            return 0, "cancelled"
        pieces = embed_text_for_index(client, embed_model, chunk)
        if not pieces:
            skipped_chunks += 1
            if on_chunk_progress and (index == 1 or index % 10 == 0 or index == len(chunks)):
                on_chunk_progress(index, len(chunks), path.name)
            continue
        for piece_text, vector in pieces:
            if store.index.chunks and not store.is_compatible_with(embed_model, len(vector)):
                flush_batch()
                return total_added, (
                    f"embedding dimension mismatch at chunk {index}/{len(chunks)}. "
                    "Clear the index before switching embedding models."
                )
            batch_texts.append(piece_text)
            batch_embeddings.append(vector)
            if len(batch_texts) >= flush_every:
                flush_batch()
        if on_chunk_progress and (index == 1 or index % 10 == 0 or index == len(chunks)):
            on_chunk_progress(index, len(chunks), path.name)

    flush_batch()
    if total_added <= 0:
        if skipped_chunks:
            return 0, f"embedding failed for all chunks ({skipped_chunks} skipped)"
        return 0, "no chunks were stored"
    if skipped_chunks:
        return total_added, f"skipped {skipped_chunks} unembeddable chunk(s)"
    return total_added, None


def ingest_paths(
    store: RagStore,
    client: OllamaClient,
    paths: list[Path],
    embed_model: str,
    chunk_size: int,
    chunk_overlap: int,
    on_progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    on_chunk_progress: Callable[[int, int, str], None] | None = None,
    on_flush: Callable[[], None] | None = None,
) -> IngestResult:
    """여러 경로 인덱싱 / Index multiple files."""
    files = collect_files(paths)
    result = IngestResult()
    for i, path in enumerate(files):
        if should_cancel and should_cancel():
            result.cancelled = True
            break
        if on_progress:
            on_progress(i + 1, len(files), str(path))
        added, error = ingest_file(
            store,
            client,
            path,
            embed_model,
            chunk_size,
            chunk_overlap,
            on_chunk_progress=on_chunk_progress,
            should_cancel=should_cancel,
            on_flush=on_flush,
        )
        if added > 0:
            result.files_ok += 1
            result.chunks_added += added
            result.sources_ok.append(str(path.resolve()))
            if error and error.startswith("cancelled"):
                result.cancelled = True
                break
            if error:
                result.failures.append(f"{path.name}: {error}")
        elif error:
            if error == "cancelled":
                result.cancelled = True
                break
            result.failures.append(f"{path.name}: {error}")
    return result
