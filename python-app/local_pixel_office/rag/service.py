"""RAG 서비스 / RAG service facade."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from local_pixel_office.config import AppConfig
from local_pixel_office.constants import (
    DEFAULT_RAG_CHUNK_OVERLAP,
    DEFAULT_RAG_CHUNK_SIZE,
    DEFAULT_RAG_EMBED_MODEL,
    DEFAULT_RAG_TOP_K,
    DEFAULT_WEB_SEARCH_MAX_RESULTS,
    WEB_SEARCH_MODE_ALWAYS,
    WEB_SEARCH_MODE_AUTO,
    WEB_SEARCH_MODE_MCP_ONLY,
)
from local_pixel_office.ollama_client import OllamaClient
from local_pixel_office.rag.ingest import IngestResult, ingest_paths
from local_pixel_office.rag.query_router import (
    is_casual_chat_query,
    is_rag_inventory_query,
    should_search_web,
)
from local_pixel_office.rag.retriever import (
    RetrievedChunk,
    build_combined_system_message,
    build_context_block,
    build_inventory_block,
    search_index,
)
from local_pixel_office.rag.store import RagStore, index_is_compatible
from local_pixel_office.rag.web_search import WebSearchOutcome, search_web_enriched

RAG_INDEX_MISMATCH_MESSAGE = (
    "RAG index is out of date for the current embedding model. "
    "Please re-index your documents in Settings > RAG before relying on retrieval."
)


class RagService:
    """로컬 RAG 오케스트레이션 / Local RAG orchestration."""

    def __init__(self) -> None:
        self.store = RagStore()
        self.store.load()

    def stats(self) -> dict[str, int | str | bool]:
        """인덱스 통계 / Index statistics."""
        self.store.load()
        index = self.store.snapshot_index()
        sources = index.sources()
        return {
            "sources": len(sources),
            "chunks": len(index.chunks),
            "embed_model": index.embed_model or "",
            "embed_dimension": self.store.embed_dimension(),
        }

    def list_sources(self) -> list[tuple[str, int]]:
        """소스 목록 / List indexed sources with chunk counts."""
        self.store.load()
        items = list(self.store.snapshot_index().sources().items())
        items.sort(key=lambda pair: pair[0])
        return items

    def clear_index(self) -> None:
        """인덱스 초기화 / Clear vector index."""
        self.store.clear()

    def export_index_snapshot(self) -> dict[str, object]:
        """인덱스 스냅샷 / Export index snapshot."""
        self.store.load()
        return self.store.export_snapshot()

    def restore_index_snapshot(self, snapshot: dict[str, object]) -> None:
        """인덱스 스냅샷 복원 / Restore index snapshot."""
        self.store.restore_snapshot(snapshot)

    def remove_source(self, source: str) -> None:
        """소스 제거 / Remove one source from index."""
        self.store.remove_source(source)

    def ingest(
        self,
        client: OllamaClient,
        paths: list[Path],
        config: AppConfig,
        on_progress: Callable[[int, int, str], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
        on_chunk_progress: Callable[[int, int, str], None] | None = None,
        on_flush: Callable[[], None] | None = None,
    ) -> IngestResult:
        """문서 인덱싱 / Ingest documents into local index."""
        return ingest_paths(
            self.store,
            client,
            paths,
            config.rag_embed_model or DEFAULT_RAG_EMBED_MODEL,
            config.rag_chunk_size or DEFAULT_RAG_CHUNK_SIZE,
            config.rag_chunk_overlap or DEFAULT_RAG_CHUNK_OVERLAP,
            on_progress,
            should_cancel,
            on_chunk_progress,
            on_flush,
        )

    def _retrieve_local(
        self,
        client: OllamaClient,
        query: str,
        config: AppConfig,
        top_k: int | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> tuple[list[RetrievedChunk], str | None]:
        """로컬 문서 검색 / Search local indexed documents."""
        if should_cancel and should_cancel():
            return [], None
        if not config.rag_enabled:
            return [], None
        if is_casual_chat_query(query):
            return [], None
        # 검색 전에 스냅샷을 떠 ingest 경합을 피함 / Snapshot before search to avoid ingest races
        index = self.store.snapshot_index()
        if not query.strip() or not index.chunks:
            return [], None
        embed_model = config.rag_embed_model or index.embed_model or DEFAULT_RAG_EMBED_MODEL
        query_vec = client.embed(embed_model, query.strip())
        if should_cancel and should_cancel():
            return [], None
        if not query_vec:
            return [], "Local RAG embedding failed. Check Ollama and the embedding model."
        if not index_is_compatible(index, embed_model, len(query_vec)):
            return [], RAG_INDEX_MISMATCH_MESSAGE
        limit = max(1, int(top_k or config.rag_top_k or DEFAULT_RAG_TOP_K))
        return search_index(index, query_vec, limit, query.strip()), None

    def _should_preinject_web(self, query: str, config: AppConfig) -> bool:
        """채팅 pre-injection 웹 검색 여부 / Whether chat should auto-run web search."""
        if not config.web_search_enabled:
            return False
        if not query.strip():
            return False
        # 인덱스 목록 질문은 웹 검색 생략 / Skip web for RAG inventory questions
        if is_rag_inventory_query(query):
            return False
        mode = (config.web_search_mode or WEB_SEARCH_MODE_AUTO).strip().lower()
        if mode == WEB_SEARCH_MODE_MCP_ONLY:
            return should_search_web(query)
        if mode == WEB_SEARCH_MODE_ALWAYS:
            return True
        return should_search_web(query)

    def _retrieve_web(
        self,
        query: str,
        config: AppConfig,
        should_cancel: Callable[[], bool] | None = None,
    ) -> WebSearchOutcome:
        """웹 검색 / Free DuckDuckGo web search."""
        if should_cancel and should_cancel():
            return WebSearchOutcome(results=[])
        if not self._should_preinject_web(query, config):
            return WebSearchOutcome(results=[])
        max_results = max(1, int(config.web_search_max_results or DEFAULT_WEB_SEARCH_MAX_RESULTS))
        return search_web_enriched(query.strip(), max_results, should_cancel=should_cancel)

    def _inventory_block_for_query(
        self,
        config: AppConfig,
        *,
        skip_local: bool,
        inventory_query: bool,
        casual: bool,
    ) -> str | None:
        """인벤토리 블록 생성 / Build inventory block when needed."""
        if not config.rag_enabled or skip_local:
            return None
        if not inventory_query and casual:
            return None
        index = self.store.snapshot_index()
        sources = list(index.sources().items())
        sources.sort(key=lambda pair: pair[0])
        return build_inventory_block(
            sources,
            total_chunks=len(index.chunks),
            embed_model=index.embed_model or "",
        )

    def retrieve_system_message(
        self,
        client: OllamaClient,
        query: str,
        config: AppConfig,
        skip_local: bool = False,
        should_cancel: Callable[[], bool] | None = None,
    ) -> str | None:
        """질의 관련 컨텍스트 시스템 메시지 / Build system message from local + web context."""
        if should_cancel and should_cancel():
            return None
        if not config.rag_enabled and not config.web_search_enabled:
            return None

        inventory_query = is_rag_inventory_query(query)
        casual = is_casual_chat_query(query)
        need_web = self._should_preinject_web(query, config)
        need_local = (
            config.rag_enabled
            and not skip_local
            and not inventory_query
            and not casual
        )
        need_inventory = (
            config.rag_enabled
            and not skip_local
            and (inventory_query or not casual)
        )
        # 인사·잡담이고 웹도 불필요하면 즉시 반환 / Fast path: casual with no web
        if casual and not need_web and not inventory_query:
            return None
        # 인벤토리만 필요하면 embed·웹 생략 / Inventory-only: skip embed and web
        if inventory_query and not need_web:
            self.store.load()
            if should_cancel and should_cancel():
                return None
            inventory_block = self._inventory_block_for_query(
                config,
                skip_local=skip_local,
                inventory_query=True,
                casual=False,
            )
            return build_combined_system_message(
                [],
                [],
                inventory_block=inventory_block,
            )

        # 로컬·웹이 필요할 때만 인덱스 로드 / Load index only when local context is needed
        if need_local or need_inventory:
            self.store.load()
            if should_cancel and should_cancel():
                return None

        inventory_block = self._inventory_block_for_query(
            config,
            skip_local=skip_local,
            inventory_query=inventory_query,
            casual=casual,
        )

        local_results: list[RetrievedChunk] = []
        local_warning: str | None = None
        web_outcome = WebSearchOutcome(results=[])

        if need_local and need_web:
            # embed와 웹 검색을 병렬 실행 / Run local embed and web search in parallel
            with ThreadPoolExecutor(max_workers=2) as pool:
                local_future = pool.submit(
                    self._retrieve_local,
                    client,
                    query,
                    config,
                    None,
                    should_cancel,
                )
                web_future = pool.submit(
                    self._retrieve_web,
                    query,
                    config,
                    should_cancel,
                )
                local_results, local_warning = local_future.result()
                web_outcome = web_future.result()
        elif need_local:
            local_results, local_warning = self._retrieve_local(
                client,
                query,
                config,
                should_cancel=should_cancel,
            )
        elif need_web:
            web_outcome = self._retrieve_web(query, config, should_cancel=should_cancel)

        if should_cancel and should_cancel():
            return None
        return build_combined_system_message(
            local_results,
            web_outcome.results,
            local_warning=local_warning,
            web_warning=web_outcome.error,
            fetched_pages=web_outcome.fetched_pages,
            inventory_block=inventory_block,
        )

    def retrieve_local_context(
        self,
        client: OllamaClient,
        query: str,
        config: AppConfig,
        top_k: int | None = None,
    ) -> str:
        """MCP용 로컬 검색 컨텍스트 / Local search context for MCP tools."""
        if not config.rag_enabled:
            return "Error: RAG is disabled in app settings."
        self.store.load()
        if not self.store.index.chunks:
            return "No indexed chunks. Add documents in the app's RAG dialog first."
        if not client.is_available():
            return "Error: Ollama is not available. Run `ollama serve` first."

        results, warning = self._retrieve_local(client, query, config, top_k=top_k)
        if warning and not results:
            return warning
        context = build_context_block(results)
        if not context:
            if warning:
                return warning
            return "No relevant chunks found."
        if warning:
            return f"{warning}\n\n{context}"
        return context

    def retrieve_web_context(
        self,
        query: str,
        config: AppConfig,
        max_results: int | None = None,
    ) -> str:
        """MCP용 웹 검색 컨텍스트 / Web search context for MCP tools."""
        from local_pixel_office.rag.retriever import (
            build_fetched_pages_block,
            build_web_context_block,
        )

        if not config.web_search_enabled:
            return "Error: Web search is disabled in app settings."
        limit = max_results if max_results is not None else config.web_search_max_results
        outcome = search_web_enriched(
            query.strip(),
            max(1, int(limit or DEFAULT_WEB_SEARCH_MAX_RESULTS)),
        )
        if outcome.error and not outcome.results and not outcome.fetched_pages:
            return f"Web search failed: {outcome.error}"
        parts: list[str] = []
        if outcome.search_queries:
            parts.append("Search queries: " + ", ".join(outcome.search_queries))
        context = build_web_context_block(outcome.results)
        if context:
            parts.append(context)
        fetched = build_fetched_pages_block(outcome.fetched_pages)
        if fetched:
            parts.append(fetched)
        if not parts:
            return outcome.error or "No web search results found."
        if outcome.error:
            return f"Web search note: {outcome.error}\n\n" + "\n\n".join(parts)
        return "\n\n".join(parts)


rag_service = RagService()
