"""
Local Pixel Office MCP 서버 / Office + RAG MCP server.

macOS 실행 / Run on macOS:
    cd python-app
    source .venv/bin/activate
    python -m local_pixel_office.mcp.servers.office_server

제공 도구 / Tools:
    - search_knowledge
    - search_web
    - list_knowledge_sources
    - knowledge_stats
    - office_health
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from local_pixel_office.config import AppConfig
from local_pixel_office.constants import (
    DEFAULT_RAG_EMBED_MODEL,
    DEFAULT_RAG_TOP_K,
    DEFAULT_WEB_SEARCH_MAX_RESULTS,
)
from local_pixel_office.ollama_client import OllamaClient
from local_pixel_office.rag.service import rag_service

# MCP 서버 인스턴스 / MCP server instance
mcp = FastMCP("local-pixel-office")


def _load_config() -> AppConfig:
    """앱 설정 로드 / Load persisted app configuration."""
    return AppConfig.load()


def _ollama_client() -> OllamaClient:
    """Ollama 클라이언트 생성 / Create Ollama client from config."""
    config = _load_config()
    return OllamaClient(
        config.ollama_host,
        allow_remote=config.ollama_allow_remote,
    )


@mcp.tool()
def office_health() -> str:
    """Ollama 및 RAG 인덱스 상태를 확인합니다 / Check Ollama and RAG index health."""
    config = _load_config()
    client = _ollama_client()
    rag_service.store.load()
    stats = rag_service.stats()
    ollama_ok = client.is_available()
    lines = [
        f"ollama_host: {config.ollama_host}",
        f"ollama_available: {ollama_ok}",
        f"default_model: {config.ollama_model}",
        f"rag_enabled: {config.rag_enabled}",
        f"rag_sources: {stats['sources']}",
        f"rag_chunks: {stats['chunks']}",
        f"rag_embed_model: {stats['embed_model'] or DEFAULT_RAG_EMBED_MODEL}",
        f"web_search_enabled: {config.web_search_enabled}",
        f"web_search_mode: {config.web_search_mode}",
    ]
    return "\n".join(lines)


@mcp.tool()
def knowledge_stats() -> str:
    """로컬 지식 베이스 통계를 반환합니다 / Return local knowledge base statistics."""
    rag_service.store.load()
    stats = rag_service.stats()
    return (
        f"sources: {stats['sources']}\n"
        f"chunks: {stats['chunks']}\n"
        f"embed_model: {stats['embed_model'] or '(none)'}"
    )


@mcp.tool()
def list_knowledge_sources() -> str:
    """인덱싱된 문서 목록을 반환합니다 / List indexed document sources."""
    sources = rag_service.list_sources()
    if not sources:
        return "No indexed sources."
    lines = [f"{path} ({count} chunks)" for path, count in sources]
    return "\n".join(lines)

@mcp.tool()
def search_knowledge(query: str, top_k: int = DEFAULT_RAG_TOP_K) -> str:
    """로컬 RAG 인덱스에서 관련 문서를 검색합니다 / Search the local RAG index."""
    query = query.strip()
    if not query:
        return "Error: query must not be empty."

    config = _load_config()
    client = _ollama_client()
    return rag_service.retrieve_local_context(
        client,
        query,
        config,
        top_k=max(1, min(int(top_k), 12)),
    )


@mcp.tool()
def search_web(query: str, max_results: int = DEFAULT_WEB_SEARCH_MAX_RESULTS) -> str:
    """DuckDuckGo 무료 웹 검색을 수행합니다 / Run free DuckDuckGo web search."""
    query = query.strip()
    if not query:
        return "Error: query must not be empty."

    config = _load_config()
    return rag_service.retrieve_web_context(
        query,
        config,
        max_results=max(1, min(int(max_results), 10)),
    )


@mcp.resource("office://config")
def office_config_resource() -> dict[str, str | int | bool]:
    """앱 설정 요약 리소스 / Summarized app configuration resource."""
    config = _load_config()
    stats = rag_service.stats()
    return {
        "ollama_host": config.ollama_host,
        "ollama_model": config.ollama_model,
        "rag_enabled": config.rag_enabled,
        "web_search_enabled": config.web_search_enabled,
        "web_search_mode": config.web_search_mode,
        "rag_sources": int(stats["sources"]),
        "rag_chunks": int(stats["chunks"]),
    }


def main() -> None:
    """stdio 전송으로 서버 실행 / Run server over stdio transport."""
    mcp.run()


if __name__ == "__main__":
    main()
