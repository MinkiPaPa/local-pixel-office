"""Regression tests / 회귀 테스트."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from local_pixel_office.rag.retriever import cosine_similarity
from local_pixel_office.rag.store import RagChunk, RagStore


class RagTests(unittest.TestCase):
  """RAG and query routing regression suite"""

  def test_cosine_similarity_dimension_mismatch_returns_zero(self) -> None:
    """차원 불일치 시 0 반환 / Dimension mismatch yields zero similarity."""
    self.assertEqual(cosine_similarity([1.0, 0.0], [1.0]), 0.0)

  def test_rag_store_is_compatible_with_dimension(self) -> None:
    """RAG 차원 불일치 감지 / Detect RAG embedding dimension mismatch."""
    store = RagStore(Path("/tmp/unused-index.json"))
    store.index.embed_model = "nomic-embed-text"
    store.index.embed_dimension = 3
    store.index.chunks = [
      RagChunk(id="1", source="a.txt", text="hello", embedding=[1.0, 2.0, 3.0])
    ]
    self.assertFalse(store.is_compatible_with("nomic-embed-text", 768))
    self.assertTrue(store.is_compatible_with("nomic-embed-text", 3))

  def test_collect_files_skips_venv_and_node_modules(self) -> None:
    """RAG 폴더 수집 시 제외 디렉터리 / Skip venv and node_modules during ingest."""
    import tempfile
    from pathlib import Path

    from local_pixel_office.rag.ingest import collect_files

    with tempfile.TemporaryDirectory() as tmp_dir:
      root = Path(tmp_dir)
      (root / "readme.md").write_text("hello", encoding="utf-8")
      venv_file = root / ".venv" / "lib" / "pkg.py"
      venv_file.parent.mkdir(parents=True)
      venv_file.write_text("skip", encoding="utf-8")
      node_file = root / "node_modules" / "pkg" / "index.js"
      node_file.parent.mkdir(parents=True)
      node_file.write_text("skip", encoding="utf-8")
      files = collect_files([root])
      names = {path.name for path in files}
      self.assertIn("readme.md", names)
      self.assertNotIn("pkg.py", names)
      self.assertNotIn("index.js", names)

  def test_rag_store_snapshot_round_trip(self) -> None:
    """RAG 인덱스 스냅샷 복원 / RAG index snapshot round trip."""
    import tempfile
    from pathlib import Path

    from local_pixel_office.rag.store import RagChunk, RagStore

    with tempfile.TemporaryDirectory() as tmp_dir:
      store = RagStore(Path(tmp_dir) / "index.json")
      store.index.chunks = [
        RagChunk(id="1", source="/tmp/a.txt", text="hello", embedding=[1.0, 0.0]),
      ]
      store.index.embed_model = "nomic-embed-text"
      store.index.embed_dimension = 2
      snapshot = store.export_snapshot()
      store.clear()
      self.assertEqual(len(store.index.chunks), 0)
      store.restore_snapshot(snapshot)
      self.assertEqual(len(store.index.chunks), 1)
      self.assertEqual(store.index.chunks[0].text, "hello")

  def test_ingest_paths_honours_cancel(self) -> None:
    """인덱싱 취소 플래그 / ingest_paths stops when should_cancel is set."""
    import tempfile
    from pathlib import Path
    from unittest.mock import MagicMock

    from local_pixel_office.rag.ingest import ingest_paths
    from local_pixel_office.rag.store import RagStore

    with tempfile.TemporaryDirectory() as tmp_dir:
      root = Path(tmp_dir)
      (root / "a.txt").write_text("aaa", encoding="utf-8")
      (root / "b.txt").write_text("bbb", encoding="utf-8")
      store = RagStore(root / "index.json")
      client = MagicMock()
      client.embed.return_value = [1.0, 0.0]

      def should_cancel() -> bool:
        # 첫 파일 저장 후 다음 파일에서 취소 / Cancel once the first file is indexed
        return len(store.index.chunks) > 0

      result = ingest_paths(
        store,
        client,
        [root],
        "nomic-embed-text",
        800,
        120,
        should_cancel=should_cancel,
      )
      self.assertTrue(result.cancelled)
      self.assertEqual(result.files_ok, 1)

  def test_refine_search_query_strips_url_and_polite_phrases(self) -> None:
    """검색 질의 정제 / Refine search query removes URLs and filler phrases."""
    from local_pixel_office.rag.web_search import refine_search_query

    refined = refine_search_query("www.weather.go.kr 에서 오늘 서울의 날씨를 확인해줘")
    self.assertNotIn("www.", refined)
    self.assertIn("서울", refined)
    self.assertIn("날씨", refined)

  def test_extract_urls_from_query(self) -> None:
    """URL 추출 / Extract URLs from user query."""
    from local_pixel_office.rag.web_search import extract_urls_from_query

    urls = extract_urls_from_query("https://example.com 와 www.weather.go.kr 확인")
    self.assertEqual(len(urls), 2)
    self.assertTrue(urls[0].startswith("https://"))

  def test_should_use_mcp_tools_for_terminal_request(self) -> None:
    """터미널 요청 라우팅 / Terminal-like queries enable MCP tools."""
    from local_pixel_office.rag.query_router import should_use_mcp_tools

    self.assertTrue(should_use_mcp_tools("터미널에서 pip install requests 실행해줘"))

  def test_build_combined_system_message_includes_web(self) -> None:
    """로컬+웹 통합 메시지 / Combined RAG system message includes web section."""
    from local_pixel_office.rag.retriever import RetrievedChunk, build_combined_system_message
    from local_pixel_office.rag.store import RagChunk
    from local_pixel_office.rag.web_search import WebSearchResult

    local = [
      RetrievedChunk(
        chunk=RagChunk(id="1", source="doc.txt", text="local info", embedding=[1.0]),
        score=0.9,
      )
    ]
    web = [WebSearchResult(title="Example", url="https://example.com", snippet="web info")]
    msg = build_combined_system_message(local, web)
    self.assertIsNotNone(msg)
    assert msg is not None
    self.assertIn("doc.txt", msg)
    self.assertIn("example.com", msg)
    self.assertIn("Web Search Results", msg)

  def test_build_combined_system_message_keeps_web_on_local_warning(self) -> None:
    """로컬 경고 시에도 웹 섹션 유지 / Keep web section when local RAG warns."""
    from local_pixel_office.rag.retriever import build_combined_system_message
    from local_pixel_office.rag.web_search import WebSearchResult

    web = [WebSearchResult(title="News", url="https://example.com", snippet="latest")]
    msg = build_combined_system_message([], web, local_warning="index mismatch")
    self.assertIsNotNone(msg)
    assert msg is not None
    self.assertIn("Local RAG Warning", msg)
    self.assertIn("Web Search Results", msg)

  def test_search_index_filters_low_scores(self) -> None:
    """낮은 유사도 청크 제외 / Filter chunks below minimum score."""
    from local_pixel_office.constants import RAG_MIN_SCORE
    from local_pixel_office.rag.retriever import search_index
    from local_pixel_office.rag.store import RagChunk, RagIndex

    index = RagIndex(
      chunks=[
        RagChunk(id="1", source="a.txt", text="good", embedding=[1.0, 0.0]),
        RagChunk(id="2", source="b.txt", text="weak", embedding=[0.01, 1.0]),
      ]
    )
    results = search_index(index, [1.0, 0.0], top_k=5)
    self.assertEqual(len(results), 1)
    self.assertGreaterEqual(results[0].score, RAG_MIN_SCORE)

  def test_should_search_web_skips_greeting(self) -> None:
    """인사에는 웹 검색 생략 / Skip web search for greetings."""
    from local_pixel_office.rag.query_router import should_search_web

    self.assertFalse(should_search_web("안녕"))
    self.assertFalse(should_search_web("hello"))

  def test_should_search_web_triggers_for_current_info(self) -> None:
    """최신 정보 질문은 웹 검색 / Trigger web search for current-info queries."""
    from local_pixel_office.rag.query_router import should_search_web

    self.assertTrue(should_search_web("오늘 서울 날씨 알려줘"))
    self.assertTrue(should_search_web("latest Python release notes"))

  def test_should_search_web_skips_code_review(self) -> None:
    """코드 리뷰는 웹 검색 생략 / Skip web search for local coding tasks."""
    from local_pixel_office.rag.query_router import should_search_web

    self.assertFalse(should_search_web("이 코드 리뷰해줘"))
    self.assertFalse(should_search_web("please code review this function"))

  def test_rag_service_auto_mode_skips_web_for_greeting(self) -> None:
    """자동 모드에서 인사 시 웹 미호출 / Auto mode skips web on greetings."""
    from unittest.mock import MagicMock

    from local_pixel_office.config import AppConfig
    from local_pixel_office.constants import WEB_SEARCH_MODE_AUTO
    from local_pixel_office.rag.service import RagService

    service = RagService()
    config = AppConfig(web_search_enabled=True, web_search_mode=WEB_SEARCH_MODE_AUTO)
    with patch.object(service.store, "load") as mock_load:
      with patch.object(service, "_retrieve_local", return_value=([], None)):
        with patch("local_pixel_office.rag.service.search_web_enriched") as mock_search:
          result = service.retrieve_system_message(MagicMock(), "안녕", config)
    mock_search.assert_not_called()
    mock_load.assert_not_called()
    self.assertIsNone(result)

  def test_rag_service_inventory_skips_embed_and_web(self) -> None:
    """인벤토리 질문은 embed·웹 생략 / Inventory queries skip embed and web."""
    from unittest.mock import MagicMock

    from local_pixel_office.config import AppConfig
    from local_pixel_office.rag.service import RagService

    service = RagService()
    config = AppConfig(rag_enabled=True, web_search_enabled=True)
    with patch.object(service, "_retrieve_local") as mock_local:
      with patch("local_pixel_office.rag.service.search_web_enriched") as mock_search:
        result = service.retrieve_system_message(
          MagicMock(),
          "인덱싱된 문서 목록 보여줘",
          config,
        )
    mock_local.assert_not_called()
    mock_search.assert_not_called()
    self.assertIsNotNone(result)

  def test_rag_service_honors_should_cancel(self) -> None:
    """cancel 시 RAG pre-injection 중단 / Cooperative cancel stops pre-injection."""
    from unittest.mock import MagicMock

    from local_pixel_office.config import AppConfig
    from local_pixel_office.rag.service import RagService

    service = RagService()
    config = AppConfig(rag_enabled=True, web_search_enabled=True)
    cancelled = {"value": False}

    def should_cancel() -> bool:
      return cancelled["value"]

    with patch.object(service, "_retrieve_local") as mock_local:
      cancelled["value"] = True
      result = service.retrieve_system_message(
        MagicMock(),
        "문서 요약해줘",
        config,
        should_cancel=should_cancel,
      )
    mock_local.assert_not_called()
    self.assertIsNone(result)

  def test_rag_service_mcp_only_mode_still_preinjects_web_queries(self) -> None:
    """MCP 전용 모드도 웹 질의는 pre-injection / MCP-only still pre-injects web-like queries."""
    from unittest.mock import MagicMock

    from local_pixel_office.config import AppConfig
    from local_pixel_office.constants import WEB_SEARCH_MODE_MCP_ONLY
    from local_pixel_office.rag.service import RagService
    from local_pixel_office.rag.web_search import WebSearchOutcome

    service = RagService()
    config = AppConfig(
      web_search_enabled=True,
      web_search_mode=WEB_SEARCH_MODE_MCP_ONLY,
    )
    with patch.object(service, "_retrieve_local", return_value=([], None)):
      with patch(
        "local_pixel_office.rag.service.search_web_enriched",
        return_value=WebSearchOutcome(results=[]),
      ) as mock_search:
        service.retrieve_system_message(
          MagicMock(),
          "오늘 뉴스 요약해줘",
          config,
        )
    mock_search.assert_called_once()

  def test_rag_service_mcp_only_mode_skips_casual_chat(self) -> None:
    """MCP 전용 모드는 잡담에 웹 생략 / MCP-only skips web on casual chat."""
    from unittest.mock import MagicMock

    from local_pixel_office.config import AppConfig
    from local_pixel_office.constants import WEB_SEARCH_MODE_MCP_ONLY
    from local_pixel_office.rag.service import RagService

    service = RagService()
    config = AppConfig(
      web_search_enabled=True,
      web_search_mode=WEB_SEARCH_MODE_MCP_ONLY,
    )
    with patch.object(service, "_retrieve_local", return_value=([], None)):
      with patch("local_pixel_office.rag.service.search_web_enriched") as mock_search:
        result = service.retrieve_system_message(
          MagicMock(),
          "hi",
          config,
        )
    mock_search.assert_not_called()
    self.assertIsNone(result)

  def test_should_use_mcp_tools_for_jamf_url_question(self) -> None:
    """Jamf URL 질문 MCP 라우팅 / Jamf URL questions should enable MCP tools."""
    from local_pixel_office.rag.query_classifier import QueryIntent, classify_query
    from local_pixel_office.rag.query_router import should_use_mcp_tools

    query = "현재 연결된 Jamf Pro URL 알려줘"
    classification = classify_query(query)
    self.assertEqual(classification.primary, QueryIntent.MCP_JAMF)
    self.assertTrue(should_use_mcp_tools(query))

  def test_should_use_mcp_tools_skips_greeting(self) -> None:
    """스마트 MCP 라우팅 / Smart MCP routing for tool loop."""
    from local_pixel_office.rag.query_router import should_use_mcp_tools

    self.assertFalse(should_use_mcp_tools("안녕하세요"))
    self.assertFalse(should_use_mcp_tools("오늘 뉴스 요약해줘"))
    self.assertTrue(should_use_mcp_tools("견적 단가?"))
    self.assertFalse(should_use_mcp_tools("파이썬이 뭐야?"))
    self.assertTrue(should_use_mcp_tools("main.py에 함수 추가해줘"))

  def test_classify_query_avoids_mcp_for_knowledge_question(self) -> None:
    """지식 질문 MCP 오탐 방지 / Knowledge questions should not trigger MCP."""
    from local_pixel_office.rag.query_classifier import QueryIntent, classify_query
    from local_pixel_office.rag.query_router import should_use_mcp_tools

    classification = classify_query("파이썬이 뭐야?")
    self.assertIn(classification.primary, (QueryIntent.GENERAL, QueryIntent.CASUAL))
    self.assertFalse(should_use_mcp_tools("파이썬이 뭐야?"))

  def test_web_intent_skips_mcp_but_keeps_web_search(self) -> None:
    """웹 질의 MCP 생략 / Web queries skip MCP while keeping web pre-injection."""
    from local_pixel_office.rag.query_classifier import QueryIntent, classify_query
    from local_pixel_office.rag.query_router import should_search_web, should_use_mcp_tools

    query = "오늘 뉴스 요약해줘"
    classification = classify_query(query)
    self.assertEqual(classification.primary, QueryIntent.WEB)
    self.assertFalse(should_use_mcp_tools(query))
    self.assertTrue(should_search_web(query))

  def test_is_casual_chat_skips_greeting_not_document_query(self) -> None:
    """문서 질문은 casual 아님 / Document-like short queries are not casual."""
    from local_pixel_office.rag.query_router import is_casual_chat_query

    self.assertTrue(is_casual_chat_query("안녕"))
    self.assertFalse(is_casual_chat_query("견적 단가?"))
    self.assertFalse(is_casual_chat_query("Jamf 릴리즈 요약"))

  def test_rag_inventory_query_injected_into_system_message(self) -> None:
    """RAG 목록 질문을 인벤토리로 주입 / Inventory meta-questions get source list."""
    import tempfile
    from pathlib import Path
    from unittest.mock import MagicMock

    from local_pixel_office.config import AppConfig
    from local_pixel_office.rag.query_router import is_rag_inventory_query
    from local_pixel_office.rag.service import RagService
    from local_pixel_office.rag.store import RagStore

    self.assertTrue(is_rag_inventory_query("지금 인덱싱한 파일 목록을 알려"))
    self.assertTrue(is_rag_inventory_query("RAG 기능으로 연결된 파일이 있어?"))

    with tempfile.TemporaryDirectory() as tmp_dir:
      store = RagStore(Path(tmp_dir) / "index.json")
      store.add_chunks(
        "/tmp/demo.log",
        ["hello chunk"],
        [[0.1, 0.2]],
        1.0,
        "nomic-embed-text",
      )
      service = RagService()
      service.store = store
      config = AppConfig(rag_enabled=True, web_search_enabled=False)
      message = service.retrieve_system_message(
        MagicMock(),
        "지금 인덱싱한 파일 목록을 알려",
        config,
      )
      self.assertIsNotNone(message)
      assert message is not None
      self.assertIn("Local Knowledge Base Inventory", message)
      self.assertIn("/tmp/demo.log", message)
      self.assertIn("READY", message)
      self.assertNotIn("Retrieved Local Context", message)

  def test_search_index_prefers_matching_source_path(self) -> None:
    """경로 보너스로 관련 문서 상위 / Source path bonus ranks relevant files higher."""
    from local_pixel_office.rag.retriever import search_index
    from local_pixel_office.rag.store import RagChunk, RagIndex

    embedding = [1.0, 0.0, 0.0]
    index = RagIndex(
      chunks=[
        RagChunk(
          id="1",
          source="/tmp/Jamf 견적서 양식.xlsx",
          text="견적 단가 표",
          embedding=[0.9, 0.1, 0.0],
        ),
        RagChunk(
          id="2",
          source="/tmp/Jamf Pro 릴리즈 요약.docx",
          text="릴리즈 패치 노트",
          embedding=[0.9, 0.1, 0.0],
        ),
      ]
    )
    quote_results = search_index(index, embedding, top_k=1, query="견적 단가")
    release_results = search_index(index, embedding, top_k=1, query="릴리즈 패치")
    self.assertIn("견적", quote_results[0].chunk.source)
    self.assertIn("릴리즈", release_results[0].chunk.source)

  def test_rag_store_skips_reload_when_mtime_unchanged(self) -> None:
    """RAG 캐시 / RagStore avoids reloading unchanged index files."""
    import json
    import tempfile
    from pathlib import Path

    from local_pixel_office.rag.store import RagIndex, RagStore

    with tempfile.TemporaryDirectory() as tmp:
      index_path = Path(tmp) / "index.json"
      index_path.write_text(
        json.dumps(
          {
            "version": 1,
            "embed_model": "nomic-embed-text:latest",
            "embed_dimension": 2,
            "chunks": [],
          }
        ),
        encoding="utf-8",
      )
      store = RagStore(index_path)
      first = store.load()
      first.embed_model = "mutated-in-memory"
      with patch.object(store, "_path_mtime", return_value=index_path.stat().st_mtime):
        second = store.load()
      self.assertEqual(second.embed_model, "mutated-in-memory")
      store.index = RagIndex()
      with patch.object(store, "_path_mtime", return_value=index_path.stat().st_mtime + 1):
        store._disk_mtime = None
        third = store.load()
      self.assertEqual(third.embed_model, "nomic-embed-text:latest")

  def test_web_search_enriched_uses_ttl_cache(self) -> None:
    """웹 검색 TTL 캐시 / Enriched web search reuses cached outcomes."""
    from local_pixel_office.rag import web_search as web_mod
    from local_pixel_office.rag.web_search import (
      WebSearchOutcome,
      WebSearchResult,
      clear_web_search_cache,
      search_web_enriched,
    )

    clear_web_search_cache()
    cached_outcome = WebSearchOutcome(
      results=[WebSearchResult(title="T", url="https://example.com", snippet="S")],
      search_queries=["서울 날씨"],
    )
    call_count = {"n": 0}

    def fake_search_web(query: str, max_results: int) -> WebSearchOutcome:
      call_count["n"] += 1
      return cached_outcome

    with patch.object(web_mod, "search_web", side_effect=fake_search_web):
      with patch.object(web_mod, "_secondary_search_queries", return_value=[]):
        with patch.object(web_mod, "extract_urls_from_query", return_value=[]):
          first = search_web_enriched("서울 날씨 알려줘", 3)
          second = search_web_enriched("서울 날씨 알려줘", 3)
    self.assertEqual(call_count["n"], 1)
    self.assertEqual(first.results[0].title, "T")
    self.assertEqual(second.results[0].title, "T")
    clear_web_search_cache()


if __name__ == "__main__":
  unittest.main()
