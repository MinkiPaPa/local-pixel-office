"""텍스트 청킹 / Text chunking for RAG."""

from __future__ import annotations


def split_text(
    text: str,
    chunk_size: int,
    overlap: int,
) -> list[str]:
    """텍스트를 겹치는 청크로 분할 / Split text into overlapping chunks."""
    cleaned = text.replace("\r\n", "\n").strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    step = max(1, chunk_size - overlap)
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        start += step
    return chunks
