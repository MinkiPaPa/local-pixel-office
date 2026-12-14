"""웹 검색·MCP 필요 여부 판별 / Decide web search and MCP tool routing."""

from __future__ import annotations

from local_pixel_office.constants import MCP_JAMF_KEYWORDS, WEB_SEARCH_MIN_QUERY_CHARS
from local_pixel_office.rag.query_classifier import (
    DOCUMENT_QUERY_KEYWORDS,
    RAG_INVENTORY_QUERY_KEYWORDS,
    WEB_SEARCH_GREETING_PHRASES,
    QueryIntent,
    classify_query,
    looks_like_jamf_category_query,
    looks_like_jamf_profile_id_query,
    normalize_phrase,
    should_search_web_from_classification,
    should_use_mcp_from_classification,
)


def should_search_web(query: str) -> bool:
    """채팅 pre-injection 웹 검색 여부 / Whether chat should pre-inject web search."""
    cleaned = query.strip()
    if len(cleaned) < WEB_SEARCH_MIN_QUERY_CHARS:
        return False
    return should_search_web_from_classification(classify_query(cleaned))


def is_greeting_query(query: str) -> bool:
    """인사 여부 / Whether query is a greeting only."""
    cleaned = query.strip()
    if not cleaned:
        return True
    return normalize_phrase(cleaned) in WEB_SEARCH_GREETING_PHRASES


def looks_like_document_query(query: str) -> bool:
    """문서·업무 질문 여부 / Whether query likely targets indexed documents."""
    cleaned = query.strip()
    if not cleaned:
        return False
    lowered = cleaned.lower()
    return any(
        keyword in cleaned or keyword in lowered
        for keyword in DOCUMENT_QUERY_KEYWORDS
    )


def is_rag_inventory_query(query: str) -> bool:
    """RAG 목록/상태 질문 여부 / Whether query asks what is indexed."""
    cleaned = query.strip()
    if not cleaned:
        return False
    lowered = cleaned.lower()
    return any(
        keyword in cleaned or keyword in lowered
        for keyword in RAG_INVENTORY_QUERY_KEYWORDS
    )


def is_casual_chat_query(query: str) -> bool:
    """인사·짧은 잡담 여부 / Whether query is a greeting or short casual chat."""
    return classify_query(query).primary == QueryIntent.CASUAL


def looks_like_jamf_query(query: str) -> bool:
    """Jamf Pro 인스턴스 질문 여부 / Whether query targets the connected Jamf Pro tenant."""
    cleaned = query.strip()
    if not cleaned:
        return False
    # 프로필 ID·카테고리 질의는 키워드 없이도 Jamf
    # Profile-by-id and category/profile asks are Jamf even without the word "Jamf"
    if looks_like_jamf_profile_id_query(cleaned) or looks_like_jamf_category_query(cleaned):
        return True
    lowered = cleaned.lower()
    return any(
        keyword in cleaned or keyword in lowered
        for keyword in MCP_JAMF_KEYWORDS
    )


def should_use_mcp_tools(query: str) -> bool:
    """MCP tool loop 사용 여부 / Whether MCP tool loop should run for this query."""
    cleaned = query.strip()
    if not cleaned:
        return False
    # Jamf 질문은 일반 지식 분류보다 MCP 우선 / Prefer MCP over generic knowledge routing
    if looks_like_jamf_query(cleaned):
        return True
    return should_use_mcp_from_classification(classify_query(cleaned))
