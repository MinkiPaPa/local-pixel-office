"""RAG watch-folder sync tests / 감시 폴더 동기화 테스트."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class RagWatchFolderTests(unittest.TestCase):
  """감시 폴더 동기화 단위 테스트 / Watch-folder sync unit tests."""

  def test_normalize_watch_folder_rejects_missing(self) -> None:
    """존재하지 않는 경로 거부 / Reject missing watch folders."""
    from local_pixel_office.rag.watch_sync import normalize_watch_folder

    self.assertIsNone(normalize_watch_folder(""))
    self.assertIsNone(normalize_watch_folder("/path/that/does/not/exist-xyz"))

  def test_watch_folder_sync_plan_add_and_remove(self) -> None:
    """추가·삭제 계획 / Plan ingest and removal for watch folder."""
    from local_pixel_office.rag.store import RagStore
    from local_pixel_office.rag.watch_sync import watch_folder_sync_plan

    with tempfile.TemporaryDirectory() as tmp:
      base = Path(tmp)
      root = base / "watch"
      root.mkdir()
      keep = root / "keep.txt"
      remove_target = root / "gone.txt"
      keep.write_text("hello keep", encoding="utf-8")
      remove_target.write_text("will remove disk file later", encoding="utf-8")

      store = RagStore(base / "index.json")
      store.add_chunks(
        str(remove_target.resolve()),
        ["gone text"],
        [[0.1, 0.2]],
        remove_target.stat().st_mtime,
        "nomic-embed-text",
      )
      remove_target.unlink()

      added = root / "new.txt"
      added.write_text("brand new", encoding="utf-8")

      to_ingest, to_remove, newly_added = watch_folder_sync_plan(store, root)
      self.assertEqual(
        {p.resolve() for p in to_ingest},
        {keep.resolve(), added.resolve()},
      )
      self.assertEqual(set(to_remove), {str(remove_target.resolve())})
      self.assertEqual({p.resolve() for p in newly_added}, {keep.resolve(), added.resolve()})

  def test_watch_folder_sync_plan_reindexes_mtime_change(self) -> None:
    """mtime 변경 재인덱싱 / Changed files are scheduled for re-ingest."""
    from local_pixel_office.rag.store import RagStore
    from local_pixel_office.rag.watch_sync import watch_folder_sync_plan

    with tempfile.TemporaryDirectory() as tmp:
      base = Path(tmp)
      root = base / "watch"
      root.mkdir()
      path = root / "note.txt"
      path.write_text("v1", encoding="utf-8")
      store = RagStore(base / "index.json")
      store.add_chunks(
        str(path.resolve()),
        ["v1"],
        [[0.1, 0.2]],
        path.stat().st_mtime - 10,
        "nomic-embed-text",
      )
      time.sleep(0.05)
      path.write_text("v2", encoding="utf-8")
      to_ingest, to_remove, newly_added = watch_folder_sync_plan(store, root)
      self.assertEqual(to_remove, [])
      self.assertEqual([p.resolve() for p in to_ingest], [path.resolve()])
      self.assertEqual(newly_added, [])

  def test_indexed_sources_under_folder_scopes_paths(self) -> None:
    """폴더 범위 소스만 / Only sources under watch root are managed."""
    from local_pixel_office.rag.store import RagStore
    from local_pixel_office.rag.watch_sync import indexed_sources_under_folder

    with tempfile.TemporaryDirectory() as tmp:
      base = Path(tmp)
      root = base / "watch"
      root.mkdir()
      outside = base / "outside.txt"
      inside = root / "inside.txt"
      outside.write_text("x", encoding="utf-8")
      inside.write_text("y", encoding="utf-8")
      store = RagStore(base / "index.json")
      store.add_chunks(str(outside.resolve()), ["x"], [[0.1]], 1.0, "m")
      store.add_chunks(str(inside.resolve()), ["y"], [[0.2]], 1.0, "m")
      matched = indexed_sources_under_folder(store, root)
      self.assertEqual(matched, [str(inside.resolve())])


  def test_ingest_skip_reason_reports_oversized_files(self) -> None:
    """크기 제한 초과 사유 / Oversized files expose a skip reason."""
    from unittest.mock import patch

    from local_pixel_office.rag import ingest as ingest_mod

    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / "big.log"
      path.write_bytes(b"x" * 100)
      with patch.object(ingest_mod, "RAG_MAX_FILE_BYTES", 50):
        reason = ingest_mod.ingest_skip_reason(path)
        self.assertIsNotNone(reason)
        self.assertIn("크기", reason or "")
        self.assertFalse(ingest_mod.is_ingestible_file(path))

      ok = Path(tmp) / "ok.log"
      ok.write_text("hello log", encoding="utf-8")
      self.assertIsNone(ingest_mod.ingest_skip_reason(ok))
      self.assertTrue(ingest_mod.is_ingestible_file(ok))


  def test_resolve_chunk_params_scales_for_large_text(self) -> None:
    """대용량 적응 청킹 / Large texts use larger chunk sizes."""
    from local_pixel_office.constants import RAG_EMBED_MAX_CHARS, RAG_LARGE_CHUNK_SIZE
    from local_pixel_office.rag.ingest import resolve_chunk_params

    small_size, small_overlap = resolve_chunk_params("hello", 800, 120)
    self.assertEqual((small_size, small_overlap), (800, 120))
    large_size, _ = resolve_chunk_params("x" * 250_000, 800, 120)
    self.assertEqual(large_size, min(RAG_LARGE_CHUNK_SIZE, RAG_EMBED_MAX_CHARS))
    huge_size, _ = resolve_chunk_params("y" * 1_500_000, 800, 120)
    self.assertLessEqual(huge_size, RAG_EMBED_MAX_CHARS)

  def test_embed_text_for_index_splits_on_failure(self) -> None:
    """컨텍스트 초과 시 분할 / Split and retry when embedding fails."""
    from unittest.mock import MagicMock

    from local_pixel_office.rag.ingest import embed_text_for_index

    client = MagicMock()
    # 원문 2회 실패 후 절반씩 성공 / Fail full text twice, then succeed on halves
    client.embed.side_effect = [
      [],
      [],
      [0.1, 0.2],
      [0.3, 0.4],
    ]
    pieces = embed_text_for_index(client, "nomic-embed-text", "A" * 400 + "\n" + "B" * 400)
    self.assertEqual(len(pieces), 2)
    self.assertTrue(all(len(vec) == 2 for _, vec in pieces))

  def test_build_watch_index_analysis_prompt_lists_targets(self) -> None:
    """분석 요청문 포맷 / Analysis prompt lists indexed targets."""
    from unittest.mock import MagicMock, patch

    from local_pixel_office.agent_manager import (
      build_watch_index_analysis_prompt,
      build_watch_index_notice_message,
    )
    from local_pixel_office.config import AppConfig
    from local_pixel_office.rag.query_router import is_rag_inventory_query
    from local_pixel_office.rag.service import RagService

    notice = build_watch_index_notice_message(["/tmp/report.pdf"])
    self.assertIn("확인했습니다", notice)
    self.assertIn("report.pdf", notice)
    prompt = build_watch_index_analysis_prompt(["/tmp/report.pdf", "/tmp/app.log"])
    self.assertIn("report.pdf", prompt)
    self.assertIn("app.log", prompt)
    self.assertIn("분석해 주세요", prompt)
    # inventory 오분류 방지 / Must not trip inventory-only retrieval
    self.assertFalse(is_rag_inventory_query(prompt))
    service = RagService()
    config = AppConfig(rag_enabled=True, web_search_enabled=False)
    with patch.object(service, "_retrieve_local", return_value=([], None)) as mock_local:
      with patch.object(service.store, "load"):
        service.retrieve_system_message(MagicMock(), prompt, config)
    mock_local.assert_called()

  def test_send_message_allow_mcp_false_forces_no_tools(self) -> None:
    """allow_mcp=False 시 MCP 비활성 / Watch auto-analyze disables MCP tool loop."""
    from unittest.mock import MagicMock, patch

    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus

    config = AppConfig(mcp_enabled=True)
    manager = AgentManager(config)
    manager.agents = {
      1: Agent(id=1, name="사원", model="m", palette=4, status=AgentStatus.IDLE),
    }
    with patch.object(manager, "_make_ollama_client", return_value=MagicMock()):
      with patch("local_pixel_office.agent_manager._ChatWorker") as mock_worker_cls:
        worker = MagicMock()
        mock_worker_cls.return_value = worker
        manager.send_message(
          1,
          "아래 새 문서를 요약하고 분석해 주세요.\n대상 파일: a.pdf",
          allow_mcp=False,
        )
    args = mock_worker_cls.call_args.args
    # _ChatWorker(..., use_mcp, cancel_event)
    self.assertFalse(args[7])

  def test_watch_files_indexed_handoff_forces_no_mcp(self) -> None:
    """MainWindow 핸드오프는 allow_mcp=False / Handoff uses AgentManager.handoff without MCP."""
    from unittest.mock import MagicMock

    from local_pixel_office.gui.main_window import MainWindow
    from local_pixel_office.models import Agent, AgentStatus

    checker = Agent(id=1, name="리더", model="m", palette=0, status=AgentStatus.IDLE)
    analyst = Agent(id=2, name="인턴", model="m", palette=5, status=AgentStatus.IDLE)
    manager = MagicMock()
    manager.highest_rank_available_agent.return_value = checker
    manager.post_watch_index_notice.return_value = True
    manager.next_available_agent.return_value = analyst
    manager.handoff.return_value = True

    window = MagicMock()
    window.agent_manager = manager
    window.status_bar = MagicMock()
    window._on_agent_selected = MagicMock()
    window.config = MagicMock()
    window.config.rag_watch_auto_analyze = True
    window.config.rag_watch_auto_analyze_cooldown_sec = 0
    window._last_watch_auto_analyze_at = 0.0

    MainWindow._on_watch_files_indexed(window, ["/tmp/report.pdf", "/tmp/app.log"])

    manager.highest_rank_available_agent.assert_called_once()
    manager.post_watch_index_notice.assert_called_once_with(
      checker.id, ["/tmp/report.pdf", "/tmp/app.log"]
    )
    manager.next_available_agent.assert_called_once_with(exclude_ids={checker.id})
    manager.handoff.assert_called_once()
    call_args = manager.handoff.call_args
    self.assertEqual(call_args.args[0], checker.id)
    self.assertEqual(call_args.args[1], analyst.id)
    self.assertIn("report.pdf", call_args.args[2])
    self.assertEqual(call_args.kwargs.get("allow_mcp"), False)
    self.assertEqual(call_args.kwargs.get("mode"), "chat")

  def test_folder_watcher_emits_only_watch_files_indexed(self) -> None:
    """로그 전용 시그널 없음 / Watcher exposes only the unified files signal."""
    from local_pixel_office.rag.folder_watcher import RagFolderWatcher

    self.assertTrue(hasattr(RagFolderWatcher, "watch_files_indexed"))
    self.assertFalse(hasattr(RagFolderWatcher, "watch_logs_indexed"))

  def test_watch_handoff_highest_checker_lowest_analyst(self) -> None:
    """인지=최고 직급, 분석=확인자 제외 최하위 / Highest checker, lowest analyst."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus

    manager = AgentManager(AppConfig())
    manager.agents = {
      1: Agent(id=1, name="리더", model="m", palette=0, status=AgentStatus.IDLE),
      2: Agent(id=2, name="인턴", model="m", palette=5, status=AgentStatus.IDLE),
      3: Agent(id=3, name="사원", model="m", palette=4, status=AgentStatus.IDLE),
    }
    checker = manager.highest_rank_available_agent()
    self.assertIsNotNone(checker)
    assert checker is not None
    self.assertEqual(checker.id, 1)
    self.assertEqual(checker.palette, 0)

    analyst = manager.next_available_agent(exclude_ids={checker.id})
    self.assertIsNotNone(analyst)
    assert analyst is not None
    self.assertEqual(analyst.id, 2)
    self.assertEqual(analyst.palette, 5)

    self.assertTrue(manager.post_watch_index_notice(checker.id, ["/tmp/doc.txt"]))
    self.assertEqual(checker.status, AgentStatus.WAITING)

  def test_highest_rank_available_agent_prefers_leader(self) -> None:
    """최고 직급 선택 / Prefer lowest palette (리더) when available."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus

    manager = AgentManager(AppConfig())
    manager.agents = {
      1: Agent(id=1, name="리더", model="m", palette=0, status=AgentStatus.IDLE),
      2: Agent(id=2, name="인턴", model="m", palette=5, status=AgentStatus.IDLE),
      3: Agent(id=3, name="사원", model="m", palette=4, status=AgentStatus.THINKING),
    }
    chosen = manager.highest_rank_available_agent()
    self.assertIsNotNone(chosen)
    assert chosen is not None
    self.assertEqual(chosen.id, 1)

    ok = manager.post_watch_index_notice(1, ["/tmp/new.log"])
    self.assertTrue(ok)
    self.assertEqual(chosen.status, AgentStatus.WAITING)
    self.assertIn("new.log", chosen.messages[-1].content)


if __name__ == "__main__":
  unittest.main()
