"""RAG 검색 및 프롬프트 구성 / RAG retrieval and prompt building."""

from __future__ import annotations

import math
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from local_pixel_office.constants import (
    RAG_KEYWORD_BONUS_MAX,
    RAG_MIN_SCORE,
    RAG_SOURCE_PATH_BONUS,
    RAG_VECTORIZED_MIN_CHUNKS,
)
from local_pixel_office.rag.store import RagChunk, RagIndex
from local_pixel_office.rag.web_search import WebFetchedPage, WebSearchResult

RAG_COMBINED_PREFIX = (
    "You are a helpful local assistant for software and office work.\n"
    "Use the retrieved local documents and web search results below when they are relevant.\n"
    "When a Local Knowledge Base Inventory section is present, treat it as ground truth "
    "about which files are indexed. Do NOT say the knowledge base is empty when sources "
    "are listed there.\n"
    "When web search results or fetched page excerpts are provided, you MUST answer using them.\n"
    "Do NOT say you cannot browse the internet or access websites when search results are present.\n"
    "Summarize the findings clearly in the user's language and cite source URLs.\n"
    "If the context is insufficient, say what was found and what is still missing.\n\n"
)

RAG_INVENTORY_SECTION_HEADER = "--- Local Knowledge Base Inventory ---\n"
RAG_LOCAL_SECTION_HEADER = "--- Retrieved Local Context ---\n"
RAG_WEB_SECTION_HEADER = "--- Web Search Results ---\n"
RAG_FETCHED_PAGE_HEADER = "--- Fetched Web Page Excerpts ---\n"
RAG_LOCAL_WARNING_HEADER = "--- Local RAG Warning ---\n"
RAG_WEB_WARNING_HEADER = "--- Web Search Warning ---\n"

_TOKEN_PATTERN = re.compile(r"[\w가-힣]+", re.UNICODE)


@dataclass
class RetrievedChunk:
    """검색 결과 / Retrieved chunk with score."""

    chunk: RagChunk
    score: float


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """코사인 유사도 / Cosine similarity between two vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


# 인덱스 객체별 numpy 행렬 캐시 / Per-index embedding matrix cache
_VECTOR_CACHE: dict[int, tuple[int, Any, list]] = {}
_VECTOR_CACHE_LOCK = threading.Lock()


def invalidate_vector_cache(index_id: int | None = None) -> None:
    """벡터 행렬 캐시 삭제 / Drop cached NumPy matrix for one or all indexes."""
    with _VECTOR_CACHE_LOCK:
        if index_id is None:
            _VECTOR_CACHE.clear()
            return
        _VECTOR_CACHE.pop(index_id, None)


def _cached_embedding_matrix(index: RagIndex, dim: int):
    """
    동일 인덱스 객체에 대한 임베딩 행렬 재사용.
    Reuse NumPy embedding matrix for an unchanged index object.
    """
    try:
        import numpy as np
    except ImportError:
        return None, None
    key = id(index)
    chunk_count = len(index.chunks)
    with _VECTOR_CACHE_LOCK:
        cached = _VECTOR_CACHE.get(key)
        if cached is not None and cached[0] == chunk_count:
            return cached[1], cached[2]
    rows: list[list[float]] = []
    valid_chunks: list[RagChunk] = []
    for chunk in index.chunks:
        if len(chunk.embedding) != dim:
            continue
        rows.append(chunk.embedding)
        valid_chunks.append(chunk)
    if not rows:
        return None, None
    matrix = np.asarray(rows, dtype=np.float64)
    with _VECTOR_CACHE_LOCK:
        _VECTOR_CACHE[key] = (chunk_count, matrix, valid_chunks)
        # 캐시 폭주 방지 / Bound cache size
        if len(_VECTOR_CACHE) > 8:
            oldest = next(iter(_VECTOR_CACHE))
            if oldest != key:
                _VECTOR_CACHE.pop(oldest, None)
    return matrix, valid_chunks


def _query_tokens(query: str) -> list[str]:
    """질의 토큰 추출 / Extract query tokens for keyword overlap."""
    return [token.lower() for token in _TOKEN_PATTERN.findall(query) if len(token) >= 2]


def keyword_overlap_bonus(query: str, text: str) -> float:
    """키워드 겹침 보너스 / Bonus when query tokens appear in chunk text."""
    tokens = _query_tokens(query)
    if not tokens:
        return 0.0
    lowered = text.lower()
    hits = sum(1 for token in tokens if token in lowered)
    if hits == 0:
        return 0.0
    ratio = hits / len(tokens)
    return min(RAG_KEYWORD_BONUS_MAX, ratio * RAG_KEYWORD_BONUS_MAX)


def source_path_bonus(query: str, source: str) -> float:
    """파일명·경로 보너스 / Bonus when query intent matches source path."""
    query_lower = query.lower()
    source_lower = source.lower()
    filename = Path(source).name.lower()
    bonus = 0.0

    for token in _query_tokens(query):
        if token in filename or token in source_lower:
            bonus += 0.03

    if any(keyword in query_lower for keyword in ("릴리즈", "release", "패치", "cve")):
        if ".docx" in source_lower or "릴리즈" in source_lower or "release" in source_lower:
            bonus += RAG_SOURCE_PATH_BONUS
    if any(keyword in query_lower for keyword in ("견적", "단가", "수량", "담당자")):
        if ".xlsx" in source_lower or "견적" in source_lower:
            bonus += RAG_SOURCE_PATH_BONUS

    return min(bonus, RAG_KEYWORD_BONUS_MAX)


def search_index(
    index: RagIndex,
    query_embedding: list[float],
    top_k: int,
    query: str = "",
) -> list[RetrievedChunk]:
    """인덱스에서 유사 청크 검색 / Search similar chunks in index."""
    if not index.chunks or not query_embedding:
        return []
    if len(index.chunks) >= RAG_VECTORIZED_MIN_CHUNKS:
        vectorized = _search_index_vectorized(index, query_embedding, top_k, query)
        if vectorized is not None:
            return vectorized
    return _search_index_linear(index, query_embedding, top_k, query)


def _search_index_linear(
    index: RagIndex,
    query_embedding: list[float],
    top_k: int,
    query: str,
) -> list[RetrievedChunk]:
    """선형 검색 / Linear cosine scan fallback."""
    scored: list[RetrievedChunk] = []
    for chunk in index.chunks:
        score = cosine_similarity(query_embedding, chunk.embedding)
        if query:
            score += keyword_overlap_bonus(query, chunk.text)
            score += source_path_bonus(query, chunk.source)
        if score < RAG_MIN_SCORE:
            continue
        scored.append(RetrievedChunk(chunk=chunk, score=score))
    scored.sort(key=lambda item: item.score, reverse=True)
    return scored[: max(1, top_k)]


def _search_index_vectorized(
    index: RagIndex,
    query_embedding: list[float],
    top_k: int,
    query: str,
) -> list[RetrievedChunk] | None:
    """벡터화 검색 / Optional NumPy batch cosine similarity."""
    try:
        import numpy as np
    except ImportError:
        return None

    dim = len(query_embedding)
    matrix, valid_chunks = _cached_embedding_matrix(index, dim)
    if matrix is None or not valid_chunks:
        return None

    query_vec = np.asarray(query_embedding, dtype=np.float64)
    dots = matrix @ query_vec
    norms = np.linalg.norm(matrix, axis=1) * float(np.linalg.norm(query_vec))
    sims = np.divide(dots, norms, out=np.zeros_like(dots), where=norms > 0)

    scored: list[RetrievedChunk] = []
    for chunk, sim in zip(valid_chunks, sims.tolist(), strict=False):
        score = float(sim)
        if query:
            score += keyword_overlap_bonus(query, chunk.text)
            score += source_path_bonus(query, chunk.source)
        if score < RAG_MIN_SCORE:
            continue
        scored.append(RetrievedChunk(chunk=chunk, score=score))
    scored.sort(key=lambda item: item.score, reverse=True)
    return scored[: max(1, top_k)]


def build_context_block(results: list[RetrievedChunk]) -> str:
    """검색 결과를 컨텍스트 문자열로 / Format retrieval results as context text."""
    if not results:
        return ""
    parts: list[str] = []
    for i, item in enumerate(results, start=1):
        parts.append(
            f"[{i}] source: {item.chunk.source}\n"
            f"score: {item.score:.3f}\n"
            f"{item.chunk.text}\n"
        )
    return "\n".join(parts)


def build_web_context_block(results: list[WebSearchResult]) -> str:
    """웹 검색 결과 포맷 / Format web search results as context text."""
    if not results:
        return ""
    parts: list[str] = []
    for i, item in enumerate(results, start=1):
        parts.append(
            f"[{i}] title: {item.title}\n"
            f"url: {item.url}\n"
            f"{item.snippet}\n"
        )
    return "\n".join(parts)


def build_fetched_pages_block(pages: list[WebFetchedPage]) -> str:
    """페이지 발췌 포맷 / Format fetched page excerpts."""
    if not pages:
        return ""
    parts: list[str] = []
    for i, page in enumerate(pages, start=1):
        parts.append(f"[{i}] url: {page.url}\n{page.text}\n")
    return "\n".join(parts)


def build_inventory_block(
    sources: list[tuple[str, int]],
    *,
    total_chunks: int,
    embed_model: str = "",
) -> str:
    """인덱스 목록 포맷 / Format indexed source inventory for the model."""
    lines = [
        f"indexed_sources: {len(sources)}",
        f"total_chunks: {total_chunks}",
        f"embed_model: {embed_model or '(none)'}",
    ]
    if not sources:
        lines.append("status: EMPTY — no documents are indexed.")
        return "\n".join(lines) + "\n"
    lines.append("status: READY — documents are indexed and searchable.")
    lines.append("sources:")
    for path, count in sources:
        lines.append(f"- {path} ({count} chunks)")
    return "\n".join(lines) + "\n"


def build_combined_system_message(
    local_results: list[RetrievedChunk],
    web_results: list[WebSearchResult],
    local_warning: str | None = None,
    web_warning: str | None = None,
    fetched_pages: list[WebFetchedPage] | None = None,
    inventory_block: str | None = None,
) -> str | None:
    """로컬+웹 통합 시스템 메시지 / Build system message from local and web context."""
    sections: list[str] = []
    if inventory_block and inventory_block.strip():
        sections.append(RAG_INVENTORY_SECTION_HEADER + inventory_block.strip() + "\n")
    if local_warning:
        sections.append(RAG_LOCAL_WARNING_HEADER + local_warning.strip() + "\n")
    local_context = build_context_block(local_results)
    if local_context:
        sections.append(RAG_LOCAL_SECTION_HEADER + local_context)
    if web_warning:
        sections.append(RAG_WEB_WARNING_HEADER + web_warning.strip() + "\n")
    web_context = build_web_context_block(web_results)
    if web_context:
        sections.append(RAG_WEB_SECTION_HEADER + web_context)
    fetched_context = build_fetched_pages_block(fetched_pages or [])
    if fetched_context:
        sections.append(RAG_FETCHED_PAGE_HEADER + fetched_context)
    if not sections:
        return None
    return RAG_COMBINED_PREFIX + "\n".join(sections)
