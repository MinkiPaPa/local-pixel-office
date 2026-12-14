"""Stabilty / store / Qt lifecycle improvements tests."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
  sys.path.insert(0, str(ROOT))

from PyQt6.QtWidgets import QApplication

_QT_APP = QApplication.instance() or QApplication(sys.argv)


class ImprovementRegressionTests(unittest.TestCase):
  """리뷰 개선 항목 회귀 / Regression coverage for review remediations."""

  def test_watch_ingest_worker_uses_dedicated_client(self) -> None:
    """Watch ingest는 전용 OllamaClient / Watch ingest uses a dedicated client."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.rag.folder_watcher import _WatchIngestWorker

    manager = AgentManager(AppConfig())
    shared = manager.client
    with patch.object(manager, "make_ollama_client") as mock_make:
      dedicated = MagicMock()
      mock_make.return_value = dedicated
      worker = _WatchIngestWorker([], AppConfig(), manager)
    mock_make.assert_called_once()
    self.assertIs(worker._client, dedicated)
    self.assertIsNot(worker._client, shared)
    worker.request_cancel()
    dedicated.cancel_inflight.assert_called_once()

  def test_rag_dialog_ingest_worker_uses_dedicated_client(self) -> None:
    """RagDialog ingest도 전용 client / Manual ingest uses dedicated client."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.gui.rag_dialog import _IngestWorker

    manager = AgentManager(AppConfig())
    with patch.object(manager, "make_ollama_client", return_value=MagicMock()) as mock_make:
      worker = _IngestWorker([], AppConfig(), manager)
    mock_make.assert_called_once()
    self.assertIsNot(worker._client, manager.client)

  def test_rag_store_concurrent_add_and_load(self) -> None:
    """동시 add/load가 손상 없이 동작 / Concurrent store ops stay consistent."""
    from local_pixel_office.rag.store import RagStore

    with tempfile.TemporaryDirectory() as tmp:
      store = RagStore(Path(tmp) / "index.json")
      errors: list[BaseException] = []

      def writer(index: int) -> None:
        try:
          for step in range(20):
            store.add_chunks(
              f"/tmp/doc-{index}.txt",
              [f"chunk-{index}-{step}"],
              [[float(index), float(step)]],
              float(step),
              "nomic-embed-text",
              replace=False,
            )
        except BaseException as exc:  # noqa: BLE001
          errors.append(exc)

      def reader() -> None:
        try:
          for _ in range(40):
            store.load()
            _ = len(store.index.chunks)
        except BaseException as exc:  # noqa: BLE001
          errors.append(exc)

      threads = [
        threading.Thread(target=writer, args=(1,)),
        threading.Thread(target=writer, args=(2,)),
        threading.Thread(target=reader),
      ]
      for thread in threads:
        thread.start()
      for thread in threads:
        thread.join(timeout=10)
      self.assertEqual(errors, [])
      store.load()
      self.assertGreater(len(store.index.chunks), 0)

  def test_terminal_tool_blocked_without_risk_ack(self) -> None:
    """터미널 ack 없으면 tool 호출 안 함 / Terminal tools blocked until risk ack."""
    import asyncio

    from local_pixel_office.mcp.tool_loop import _run_async_loop

    route = MagicMock()
    route.server_id = "terminal"
    route.tool_name = "run_command"
    tools = [{"type": "function", "function": {"name": "terminal__run_command"}}]
    routes = {"terminal__run_command": route}

    client = MagicMock()
    client.chat_message.side_effect = [
      {
        "role": "assistant",
        "content": "",
        "tool_calls": [
          {
            "id": "1",
            "function": {
              "name": "terminal__run_command",
              "arguments": {"command": "ls", "args": []},
            },
          }
        ],
      },
      {"role": "assistant", "content": "done", "tool_calls": []},
    ]

    async def fake_ensure(_servers):
      return MagicMock(), tools, routes

    call_count = {"n": 0}

    async def fake_call_tool(*_args, **_kwargs):
      call_count["n"] += 1
      return "ran"

    with patch(
      "local_pixel_office.mcp.tool_loop.enabled_servers",
      return_value=[MagicMock()],
    ):
      with patch(
        "local_pixel_office.mcp.tool_loop.mcp_pool_manager.ensure_connected",
        side_effect=fake_ensure,
      ):
        with patch(
          "local_pixel_office.mcp.tool_loop.mcp_pool_manager.call_tool",
          side_effect=fake_call_tool,
        ):
          result = asyncio.run(
            _run_async_loop(
              client,
              "m",
              [{"role": "user", "content": "run ls"}],
              None,
              None,
              terminal_risk_ack=False,
            )
          )

    self.assertEqual(call_count["n"], 0)
    self.assertEqual(result.text, "done")

  def test_chat_worker_kept_until_finished_slot(self) -> None:
    """finished 전 GC 방지 경로 / ChatWorker stays referenced until dispose."""
    from local_pixel_office.agent_manager import AgentManager, _ChatWorker
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus

    manager = AgentManager(AppConfig())
    manager.agents = {
      1: Agent(id=1, name="사원", model="m", palette=4, status=AgentStatus.IDLE),
    }
    worker = _ChatWorker(
      1,
      MagicMock(),
      "m",
      [],
      [{"role": "user", "content": "hi"}],
      AppConfig(),
      "hi",
      False,
      __import__("threading").Event(),
      parent=manager,
    )
    self.assertEqual(worker.objectName(), "ChatWorker-1")
    manager._workers[1] = worker
    manager.agents[1].is_streaming = True
    manager._worker_generation[1] = 1
    with patch.object(manager, "_flush_persist"):
      manager._on_finished(1, "ok", False, 1)
    self.assertIs(manager._workers.get(1), worker)
    manager._dispose_chat_worker(worker)
    self.assertNotIn(1, manager._workers)

  def test_watch_handoff_keeps_checker_focus(self) -> None:
    """핸드오프 후 확인자 포커스 유지 / Handoff keeps checker chat selected."""
    from local_pixel_office.gui.main_window import MainWindow
    from local_pixel_office.models import Agent, AgentStatus

    checker = Agent(id=1, name="리더", model="m", palette=0, status=AgentStatus.IDLE)
    analyst = Agent(id=2, name="인턴", model="m", palette=5, status=AgentStatus.IDLE)
    manager = MagicMock()
    manager.highest_rank_available_agent.return_value = checker
    manager.post_watch_index_notice.return_value = True
    manager.next_available_agent.return_value = analyst

    window = MagicMock()
    window.agent_manager = manager
    window.status_bar = MagicMock()
    window._on_agent_selected = MagicMock()
    window.config = MagicMock()
    window.config.rag_watch_auto_analyze = True
    window.config.rag_watch_auto_analyze_cooldown_sec = 0
    window._last_watch_auto_analyze_at = 0.0

    MainWindow._on_watch_files_indexed(window, ["/tmp/a.pdf"])

    window._on_agent_selected.assert_called_once_with(checker.id)
    manager.send_message.assert_called_once()
    self.assertEqual(manager.send_message.call_args.kwargs.get("allow_mcp"), False)

  def test_watch_auto_analyze_respects_kill_switch(self) -> None:
    """자동 분석 off면 send_message 없음 / Kill-switch skips auto-analyze."""
    from local_pixel_office.gui.main_window import MainWindow
    from local_pixel_office.models import Agent, AgentStatus

    checker = Agent(id=1, name="리더", model="m", palette=0, status=AgentStatus.IDLE)
    manager = MagicMock()
    manager.highest_rank_available_agent.return_value = checker
    manager.post_watch_index_notice.return_value = True

    window = MagicMock()
    window.agent_manager = manager
    window.status_bar = MagicMock()
    window._on_agent_selected = MagicMock()
    window.config = MagicMock()
    window.config.rag_watch_auto_analyze = False

    MainWindow._on_watch_files_indexed(window, ["/tmp/a.pdf"])
    manager.send_message.assert_not_called()

  def test_watch_auto_analyze_respects_cooldown(self) -> None:
    """쿨다운 중이면 분석 스킵 / Cooldown suppresses repeated auto-analyze."""
    from local_pixel_office.gui.main_window import MainWindow
    from local_pixel_office.models import Agent, AgentStatus

    checker = Agent(id=1, name="리더", model="m", palette=0, status=AgentStatus.IDLE)
    manager = MagicMock()
    manager.highest_rank_available_agent.return_value = checker
    manager.post_watch_index_notice.return_value = True

    window = MagicMock()
    window.agent_manager = manager
    window.status_bar = MagicMock()
    window._on_agent_selected = MagicMock()
    window.config = MagicMock()
    window.config.rag_watch_auto_analyze = True
    window.config.rag_watch_auto_analyze_cooldown_sec = 60
    window._last_watch_auto_analyze_at = __import__("time").monotonic()

    MainWindow._on_watch_files_indexed(window, ["/tmp/a.pdf"])
    manager.send_message.assert_not_called()

  def test_prompt_storage_strips_images(self) -> None:
    """스냅샷 저장 시 images 제거 / Stored prompts omit image payloads."""
    from local_pixel_office.prompt_snapshot import sanitize_message_for_storage

    cleaned = sanitize_message_for_storage(
      {
        "role": "user",
        "content": "see this",
        "images": ["base64-AAA", "base64-BBB"],
      }
    )
    self.assertNotIn("images", cleaned)
    self.assertEqual(cleaned["images_omitted"], 2)

  def test_clear_history_pops_prompt_snapshot(self) -> None:
    """히스토리 초기화 시 프롬프트 스냅샷 제거 / Clearing history drops prompt snapshot."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus
    from local_pixel_office.prompt_snapshot import ModelPromptSnapshot

    manager = AgentManager(AppConfig())
    manager.agents = {
      1: Agent(id=1, name="사원", model="m", palette=4, status=AgentStatus.IDLE),
    }
    manager._last_model_prompts[1] = ModelPromptSnapshot(
      agent_id=1,
      model="m",
      user_query="hi",
      mcp_enabled=False,
      messages=[{"role": "user", "content": "hi"}],
    )
    with patch.object(manager, "_flush_persist"):
      manager.clear_agent_history(1)
    self.assertIsNone(manager.get_last_model_prompt(1))

  def test_terminal_tools_hidden_from_schema_without_ack(self) -> None:
    """ack 없으면 ensure_connected에 terminal 미전달 / Terminal filtered before connect."""
    import asyncio

    from local_pixel_office.constants import MCP_TERMINAL_SERVER_ID
    from local_pixel_office.mcp.tool_loop import _run_async_loop

    terminal = MagicMock()
    terminal.id = MCP_TERMINAL_SERVER_ID
    other = MagicMock()
    other.id = "filesystem"
    seen: dict[str, list[str]] = {}

    async def fake_ensure(servers):
      seen["ids"] = [server.id for server in servers]
      return MagicMock(), [], {}

    async def fake_chat(*_args, **_kwargs):
      return "ok"

    with patch(
      "local_pixel_office.mcp.tool_loop.enabled_servers",
      return_value=[terminal, other],
    ):
      with patch(
        "local_pixel_office.mcp.tool_loop.mcp_pool_manager.ensure_connected",
        side_effect=fake_ensure,
      ):
        with patch(
          "local_pixel_office.mcp.tool_loop._call_ollama_chat",
          side_effect=fake_chat,
        ):
          result = asyncio.run(
            _run_async_loop(
              MagicMock(),
              "m",
              [{"role": "user", "content": "hi"}],
              None,
              None,
              terminal_risk_ack=False,
            )
          )
    self.assertEqual(seen["ids"], ["filesystem"])
    self.assertEqual(result.text, "ok")

  def test_keychain_set_uses_stdin_not_argv(self) -> None:
    """Keychain 비밀번호는 stdin / Secret must not appear in argv."""
    from local_pixel_office import secure_store

    secret = "super-secret-value"
    with patch.object(secure_store, "_keychain_available", return_value=True):
      with patch("local_pixel_office.secure_store.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        ok = secure_store.keychain_set_password("acct", secret)
    self.assertTrue(ok)
    argv = mock_run.call_args[0][0]
    self.assertNotIn(secret, argv)
    self.assertEqual(mock_run.call_args.kwargs.get("input"), secret)
    self.assertIn("-", argv)

  def test_instance_lock_exclusive(self) -> None:
    """단일 인스턴스 flock / Second acquire fails while lock held."""
    import fcntl
    import os

    from local_pixel_office import instance_lock

    if os.name == "nt":
      self.skipTest("flock path is POSIX")

    with tempfile.TemporaryDirectory() as tmp:
      data_dir = Path(tmp)
      with patch.object(instance_lock, "APP_DATA_DIR", data_dir):
        instance_lock._lock_handle = None
        blocker = open(data_dir / "app.lock", "a+", encoding="utf-8")
        try:
          fcntl.flock(blocker.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
          self.assertFalse(instance_lock.try_acquire_app_lock())
          fcntl.flock(blocker.fileno(), fcntl.LOCK_UN)
        finally:
          blocker.close()
        self.assertTrue(instance_lock.try_acquire_app_lock())
        instance_lock.release_app_lock()

  def test_drain_retained_workers_empty(self) -> None:
    """retained 없으면 drain True / Drain succeeds when nothing retained."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig

    manager = AgentManager(AppConfig())
    self.assertTrue(manager.drain_retained_workers(timeout_ms=100))

  def test_stop_probe_worker_retains_live_thread(self) -> None:
    """wait_ms=0 중단 시 살아있는 probe retain / Retain live probe instead of GC abort."""
    import time

    from local_pixel_office.gui import ollama_probe as op
    from local_pixel_office.gui.ollama_probe import OllamaProbeWorker, stop_probe_worker

    class SlowProbe(OllamaProbeWorker):
      def run(self) -> None:  # noqa: D102
        for _ in range(40):
          if self.isInterruptionRequested():
            return
          time.sleep(0.05)

    worker = SlowProbe("http://127.0.0.1:9", allow_remote=False)
    worker.start()
    time.sleep(0.05)
    self.assertTrue(worker.isRunning())
    self.assertFalse(stop_probe_worker(worker, wait_ms=0))
    self.assertIn(worker, op._retained_probe_workers)
    self.assertTrue(worker._lpo_retained)
    # 로컬 참조를 끊어도 abort 없이 retain 집합이 유지해야 함
    # Dropping the local name must not destroy a live QThread
    retained = next(iter(op._retained_probe_workers))
    worker_id = id(retained)
    del worker
    _QT_APP.processEvents()
    self.assertTrue(any(id(item) == worker_id for item in op._retained_probe_workers))
    # finished 슬롯이 아닌 테스트 스레드에서 wait — GIL 데드락 없음
    # Wait from the test thread (not finished slot) to drain the probe
    retained.wait(5_000)
    self.assertFalse(retained.isRunning())
    # finished → finish_probe_worker 가 retain 집합을 비우도록 이벤트 처리
    deadline = time.time() + 2
    while retained in op._retained_probe_workers and time.time() < deadline:
      _QT_APP.processEvents()
      time.sleep(0.02)
    self.assertNotIn(retained, op._retained_probe_workers)

  def test_corrupt_rag_refuses_empty_overwrite(self) -> None:
    """손상 인덱스를 빈 내용으로 덮지 않음 / Corrupt index not wiped by empty save."""
    from local_pixel_office.rag.store import RagStore

    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / "index.json"
      path.write_text("{not-json", encoding="utf-8")
      store = RagStore(path)
      store.load()
      self.assertTrue(store._disk_corrupt)
      store.save()
      self.assertEqual(path.read_text(encoding="utf-8"), "{not-json")

  def test_settings_import_disables_terminal_without_ack(self) -> None:
    """import 시 ack 없으면 terminal off / Bundle import mirrors dialog invariant."""
    import json
    import sys

    from local_pixel_office.config import AppConfig
    from local_pixel_office.constants import MCP_TERMINAL_SERVER_ID
    from local_pixel_office.settings_bundle import SETTINGS_BUNDLE_VERSION, import_settings_bundle

    with tempfile.TemporaryDirectory() as tmp:
      bundle = Path(tmp) / "bundle.json"
      server = {
        "id": MCP_TERMINAL_SERVER_ID,
        "label": "macOS Terminal",
        "enabled": True,
        "command": sys.executable,
        "args": ["-m", "local_pixel_office.mcp.servers.terminal_server"],
        "cwd": str(Path(__file__).resolve().parent.parent),
      }
      bundle.write_text(
        json.dumps(
          {
            "bundle_version": SETTINGS_BUNDLE_VERSION,
            "config": {"mcp_terminal_risk_ack": False, "mcp_enabled": True},
            "mcp_servers": [server],
            "layout": {"version": 1, "floors": [], "rooms": [], "objects": []},
          }
        ),
        encoding="utf-8",
      )
      config = AppConfig()
      with patch("local_pixel_office.settings_bundle.save_mcp_servers") as mock_save:
        with patch.object(AppConfig, "save"):
          with patch("local_pixel_office.settings_bundle.validate_layout"):
            with patch("local_pixel_office.settings_bundle.write_layout"):
              result = import_settings_bundle(bundle, config)
      self.assertFalse(result.config.mcp_terminal_risk_ack)
      self.assertTrue(mock_save.called)
      saved = mock_save.call_args[0][0]
      terminal = next(s for s in saved if s.id == MCP_TERMINAL_SERVER_ID)
      self.assertFalse(terminal.enabled)
      self.assertTrue(any("Terminal MCP was disabled" in w for w in result.warnings))

  def test_settings_import_disables_jamf_pro_without_ack(self) -> None:
    """import 시 ack 없으면 jamf_pro off / Bundle import disables Jamf Pro without ack."""
    import json
    import sys

    from local_pixel_office.config import AppConfig
    from local_pixel_office.constants import MCP_JAMF_PRO_SERVER_ID
    from local_pixel_office.settings_bundle import SETTINGS_BUNDLE_VERSION, import_settings_bundle

    with tempfile.TemporaryDirectory() as tmp:
      bundle = Path(tmp) / "bundle.json"
      server = {
        "id": MCP_JAMF_PRO_SERVER_ID,
        "label": "Jamf Pro (read-only)",
        "enabled": True,
        "command": sys.executable,
        "args": ["-m", "local_pixel_office.mcp.servers.jamf_pro_server"],
        "cwd": str(Path(__file__).resolve().parent.parent),
      }
      bundle.write_text(
        json.dumps(
          {
            "bundle_version": SETTINGS_BUNDLE_VERSION,
            "config": {
              "jamf_pro_ack": False,
              "jamf_pro_url": "https://company.jamfcloud.com",
              "mcp_enabled": True,
            },
            "mcp_servers": [server],
            "layout": {"version": 1, "floors": [], "rooms": [], "objects": []},
          }
        ),
        encoding="utf-8",
      )
      config = AppConfig()
      with patch("local_pixel_office.settings_bundle.save_mcp_servers") as mock_save:
        with patch.object(AppConfig, "save"):
          with patch("local_pixel_office.settings_bundle.validate_layout"):
            with patch("local_pixel_office.settings_bundle.write_layout"):
              result = import_settings_bundle(bundle, config)
      self.assertFalse(result.config.jamf_pro_ack)
      self.assertEqual(result.config.jamf_pro_url, "https://company.jamfcloud.com")
      saved = mock_save.call_args[0][0]
      jamf_pro = next(s for s in saved if s.id == MCP_JAMF_PRO_SERVER_ID)
      self.assertFalse(jamf_pro.enabled)
      self.assertTrue(any("Jamf Pro MCP was disabled" in w for w in result.warnings))

  def test_watch_analysis_prompt_omits_absolute_paths(self) -> None:
    """분석 프롬프트에 절대 경로 없음 / Analysis prompt keeps basenames only."""
    from local_pixel_office.agent_manager import build_watch_index_analysis_prompt

    prompt = build_watch_index_analysis_prompt(["/secret/area/report.pdf"])
    self.assertIn("report.pdf", prompt)
    self.assertNotIn("/secret/area/report.pdf", prompt)

  def test_rag_save_uses_private_mode(self) -> None:
    """RAG 저장 파일 권한 0600 / RAG index saved with owner-only mode."""
    import os
    import stat

    from local_pixel_office.rag.store import RagChunk, RagStore

    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / "index.json"
      store = RagStore(path)
      store.index.chunks = [
        RagChunk(id="1", source="/a.txt", text="hello", embedding=[0.1, 0.2]),
      ]
      store.save()
      mode = stat.S_IMODE(os.stat(path).st_mode)
      self.assertEqual(mode, 0o600)

  def test_rag_search_uses_index_snapshot(self) -> None:
    """검색은 스냅샷 사용 / Search runs against snapshot_index copy."""
    from local_pixel_office.config import AppConfig
    from local_pixel_office.rag.service import RagService
    from local_pixel_office.rag.store import RagChunk, RagIndex

    service = RagService()
    index = RagIndex(
      embed_model="m",
      embed_dimension=2,
      chunks=[RagChunk(id="1", source="a.txt", text="hello world", embedding=[1.0, 0.0])],
    )
    with patch.object(service.store, "snapshot_index", return_value=index) as snap:
      with patch.object(service.store, "is_compatible_with") as compat:
        client = MagicMock()
        client.embed.return_value = [1.0, 0.0]
        hits, err = service._retrieve_local(
          client,
          "프로젝트 문서 요약해줘",
          AppConfig(rag_enabled=True, rag_embed_model="m"),
        )
    snap.assert_called_once()
    compat.assert_not_called()
    self.assertIsNone(err)
    self.assertEqual(len(hits), 1)

  def test_peer_ip_rejects_private(self) -> None:
    """연결 peer private IP 거부 / Reject private peer addresses after connect."""
    from local_pixel_office.url_safety import peer_ip_is_safe

    self.assertFalse(peer_ip_is_safe("127.0.0.1"))
    self.assertFalse(peer_ip_is_safe("10.0.0.5"))
    self.assertTrue(peer_ip_is_safe("1.1.1.1"))

  def test_rag_snapshot_index_is_cached_until_mutate(self) -> None:
    """검색 스냅샷 재사용 / snapshot_index returns same object until mutate."""
    from local_pixel_office.rag.store import RagStore

    with tempfile.TemporaryDirectory() as tmp:
      store = RagStore(Path(tmp) / "index.json")
      store.add_chunks("a.txt", ["hello"], [[1.0, 0.0]], 1.0, "m")
      first = store.snapshot_index()
      second = store.snapshot_index()
      self.assertIs(first, second)
      store.add_chunks("b.txt", ["world"], [[0.0, 1.0]], 1.0, "m")
      third = store.snapshot_index()
      self.assertIsNot(first, third)
      self.assertEqual(len(third.chunks), 2)

  def test_corrupt_config_save_does_not_overwrite(self) -> None:
    """손상 config를 기본값으로 덮지 않음 / Corrupt config is not overwritten on save."""
    from local_pixel_office.config import AppConfig

    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / "config.json"
      path.write_text("{not-json", encoding="utf-8")
      with patch("local_pixel_office.config.CONFIG_FILE", path):
        config, warning = AppConfig.load_with_status()
        self.assertIsNotNone(warning)
        self.assertTrue(config._disk_corrupt)
        config.sound_enabled = False
        config.save()
      self.assertEqual(path.read_text(encoding="utf-8"), "{not-json")

  def test_collect_files_skips_symlinks(self) -> None:
    """ingest가 symlink를 따라가지 않음 / collect_files skips symlink targets."""
    from local_pixel_office.rag.ingest import collect_files

    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      (root / "keep.txt").write_text("ok", encoding="utf-8")
      outside = root / "outside.txt"
      outside.write_text("secret", encoding="utf-8")
      link = root / "linked.txt"
      try:
        link.symlink_to(outside)
      except OSError:
        self.skipTest("symlink not supported")
      files = collect_files([root])
      names = {path.name for path in files}
      self.assertIn("keep.txt", names)
      self.assertNotIn("linked.txt", names)

  def test_settings_import_resets_high_risk_acks(self) -> None:
    """가져오기 시 고위험 ack 재확인 / Import resets terminal/Jamf/remote acks."""
    import json

    from local_pixel_office.config import AppConfig
    from local_pixel_office.settings_bundle import SETTINGS_BUNDLE_VERSION, import_settings_bundle

    with tempfile.TemporaryDirectory() as tmp:
      bundle = Path(tmp) / "bundle.json"
      bundle.write_text(
        json.dumps(
          {
            "bundle_version": SETTINGS_BUNDLE_VERSION,
            "config": {
              "mcp_terminal_risk_ack": True,
              "mcp_terminal_allow_interpreters": True,
              "jamf_pro_ack": True,
              "ollama_allow_remote": True,
              "mcp_enabled": True,
            },
            "mcp_servers": [],
            "layout": {"version": 1, "floors": [], "rooms": [], "objects": []},
          }
        ),
        encoding="utf-8",
      )
      config = AppConfig()
      with patch.object(AppConfig, "save"):
        with patch("local_pixel_office.settings_bundle.validate_layout"):
          with patch("local_pixel_office.settings_bundle.write_layout"):
            with patch("local_pixel_office.settings_bundle.save_mcp_servers"):
              result = import_settings_bundle(bundle, config)
      self.assertFalse(result.config.mcp_terminal_risk_ack)
      self.assertFalse(result.config.mcp_terminal_allow_interpreters)
      self.assertFalse(result.config.jamf_pro_ack)
      self.assertFalse(result.config.ollama_allow_remote)
      self.assertTrue(any("Terminal MCP risk acknowledgement was reset" in w for w in result.warnings))
      self.assertTrue(any("Terminal interpreter opt-in was reset" in w for w in result.warnings))
      self.assertTrue(any("Jamf Pro acknowledgement was reset" in w for w in result.warnings))
      self.assertTrue(any("Remote Ollama host permission was reset" in w for w in result.warnings))

  def test_restore_from_config_drops_agents_missing_from_meta(self) -> None:
    """설정 복원 시 번들에 없는 에이전트 제거 / Restore drops agents absent from agent_meta."""
    from local_pixel_office.agent_manager import AgentManager
    from local_pixel_office.config import AppConfig
    from local_pixel_office.models import Agent, AgentStatus

    config = AppConfig(
      agent_meta={
        "1": {"name": "Keep", "model": "llama3.2", "palette": 0, "hue_shift": 0},
      }
    )
    manager = AgentManager(config)
    manager.agents[1] = Agent(id=1, name="Old", model="llama3.2", status=AgentStatus.IDLE)
    manager.agents[2] = Agent(id=2, name="Extra", model="llama3.2", status=AgentStatus.IDLE)
    with patch.object(manager, "_flush_persist"):
      with patch("local_pixel_office.agent_manager.delete_agent_history"):
        manager.restore_from_config()
    self.assertIn(1, manager.agents)
    self.assertNotIn(2, manager.agents)


if __name__ == "__main__":
  unittest.main()
