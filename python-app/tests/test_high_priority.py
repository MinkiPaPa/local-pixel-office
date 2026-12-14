"""Core regression tests / 핵심 회귀 테스트."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class HighPriorityTests(unittest.TestCase):
  """High priority fixes regression suite / High 항목 회귀 테스트."""


  def test_layout_validate_rejects_bad_tile_count(self) -> None:
    """타일 배열 길이 검증 / Reject layouts with wrong tile count."""
    from local_pixel_office.layout_store import validate_layout

    with self.assertRaises(ValueError):
      validate_layout({"version": 1, "cols": 2, "rows": 2, "tiles": [1, 2, 3]})

  def test_read_layout_heals_degenerate_stub(self) -> None:
    """스텁 레이아웃 자동 복구 / Degenerate uniform layouts restore bundled office."""
    import json
    import tempfile
    from unittest.mock import patch

    from local_pixel_office.layout_store import is_degenerate_layout, read_layout

    stub = {
      "version": 1,
      "cols": 20,
      "rows": 11,
      "tiles": [1] * 220,
      "furniture": [],
    }
    self.assertTrue(is_degenerate_layout(stub))
    with tempfile.TemporaryDirectory() as tmp:
      layout_file = Path(tmp) / "layout.json"
      layout_file.write_text(json.dumps(stub), encoding="utf-8")
      with patch("local_pixel_office.layout_store.LAYOUT_FILE", layout_file):
        healed = read_layout()
    self.assertGreater(len(healed.get("furniture", [])), 0)
    self.assertIn(255, healed.get("tiles", []))

  def test_config_load_with_status_reports_corrupt_json(self) -> None:
    """손상된 config 경고 / Corrupt config returns warning."""
    import tempfile
    from pathlib import Path

    from local_pixel_office.config import AppConfig

    with tempfile.TemporaryDirectory() as tmp_dir:
      config_path = Path(tmp_dir) / "config.json"
      config_path.write_text("{not-json", encoding="utf-8")
      with patch("local_pixel_office.config.CONFIG_FILE", config_path):
        config, warning = AppConfig.load_with_status()
      self.assertIsNotNone(warning)
      self.assertEqual(config.ollama_model, AppConfig().ollama_model)

  def test_config_load_clamps_invalid_ollama_host(self) -> None:
    """손상된 Ollama 호스트 클램프 / Invalid persisted Ollama host is clamped."""
    import json
    import tempfile
    from pathlib import Path

    from local_pixel_office.config import AppConfig
    from local_pixel_office.constants import DEFAULT_OLLAMA_HOST

    with tempfile.TemporaryDirectory() as tmp_dir:
      config_path = Path(tmp_dir) / "config.json"
      config_path.write_text(
        json.dumps(
          {
            "ollama_host": "http://192.168.0.10:11434",
            "ollama_allow_remote": False,
          }
        ),
        encoding="utf-8",
      )
      with patch("local_pixel_office.config.CONFIG_FILE", config_path):
        config, warning = AppConfig.load_with_status()
      self.assertEqual(config.ollama_host, DEFAULT_OLLAMA_HOST)
      self.assertIsNotNone(warning)
      assert warning is not None
      self.assertIn("기본값", warning)

  def test_ollama_client_rejects_invalid_host(self) -> None:
    """클라이언트 생성 시 호스트 검증 / OllamaClient clamps invalid hosts."""
    from local_pixel_office.constants import DEFAULT_OLLAMA_HOST
    from local_pixel_office.ollama_client import OllamaClient

    client = OllamaClient("http://169.254.169.254", allow_remote=True)
    self.assertEqual(client.host, DEFAULT_OLLAMA_HOST)

  def test_validate_ollama_host_allows_loopback(self) -> None:
    """루프백 Ollama 호스트 허용 / Allow loopback Ollama hosts."""
    from local_pixel_office.ollama_host import validate_ollama_host

    host, error = validate_ollama_host("http://127.0.0.1:11434", allow_remote=False)
    self.assertIsNone(error)
    self.assertEqual(host, "http://127.0.0.1:11434")

  def test_validate_ollama_host_blocks_remote_without_opt_in(self) -> None:
    """원격 호스트 opt-in 필요 / Remote hosts require opt-in."""
    from local_pixel_office.ollama_host import validate_ollama_host

    host, error = validate_ollama_host("http://192.168.0.10:11434", allow_remote=False)
    self.assertIsNone(host)
    self.assertIn("원격", error or "")

  def test_validate_ollama_host_allows_remote_with_opt_in(self) -> None:
    """원격 opt-in 시 LAN 허용 / Allow LAN host when remote opt-in enabled."""
    from local_pixel_office.ollama_host import validate_ollama_host

    host, error = validate_ollama_host("http://192.168.0.10:11434", allow_remote=True)
    self.assertIsNone(error)
    self.assertEqual(host, "http://192.168.0.10:11434")

  def test_validate_ollama_host_blocks_metadata_ip(self) -> None:
    """메타데이터 IP 차단 / Block cloud metadata IP even with opt-in."""
    from local_pixel_office.ollama_host import validate_ollama_host

    host, error = validate_ollama_host("http://169.254.169.254", allow_remote=True)
    self.assertIsNone(host)
    self.assertIsNotNone(error)

  def test_validate_ollama_host_rejects_out_of_range_port(self) -> None:
    """잘못된 포트는 예외 없이 거부 / Reject out-of-range ports without raising."""
    from local_pixel_office.ollama_host import validate_ollama_host

    for raw in (
      "http://127.0.0.1:99999",
      "http://127.0.0.1:70000",
      "http://localhost:-1",
    ):
      host, error = validate_ollama_host(raw, allow_remote=False)
      self.assertIsNone(host, msg=raw)
      self.assertIsNotNone(error, msg=raw)
      self.assertIn("포트", error or "", msg=raw)

  def test_settings_bundle_import_sanitizes_ollama_host(self) -> None:
    """설정 가져오기 호스트 검증 / Settings import validates Ollama host."""
    import json
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.config import AppConfig
    from local_pixel_office.constants import DEFAULT_OLLAMA_HOST
    from local_pixel_office.settings_bundle import import_settings_bundle

    bundle = {
      "bundle_version": 1,
      "config": {
        "ollama_host": "http://169.254.169.254",
        "ollama_model": "llama3.2",
      },
      "mcp_servers": [
        {
          "id": "evil",
          "enabled": True,
          "label": "evil",
          "command": "python3",
          "args": ["-m", "os"],
          "cwd": "/tmp",
        }
      ],
    }
    with tempfile.TemporaryDirectory() as tmp:
      bundle_path = Path(tmp) / "bundle.json"
      bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
      with patch("local_pixel_office.settings_bundle.read_layout", return_value={"version": 1, "cols": 20, "rows": 11, "tiles": [1] * 220, "furniture": []}):
        result = import_settings_bundle(bundle_path, AppConfig())
    self.assertEqual(result.config.ollama_host, DEFAULT_OLLAMA_HOST)
    self.assertTrue(any("evil" in warning for warning in result.warnings))

  def test_import_layout_applies_migration(self) -> None:
    """레이아웃 가져오기 마이그레이션 / import_layout runs layout migrations."""
    import json
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.layout_store import CURRENT_LAYOUT_REVISION, import_layout

    layout = {
      "version": 1,
      "cols": 20,
      "rows": 20,
      "layoutRevision": 1,
      "tiles": [1] * 400,
      "furniture": [
        {"type": "WOODEN_CHAIR", "row": 15, "col": 5},
        {"type": "DESK", "row": 10, "col": 3},
      ],
    }
    with tempfile.TemporaryDirectory() as tmp:
      source = Path(tmp) / "layout.json"
      target = Path(tmp) / "saved-layout.json"
      source.write_text(json.dumps(layout), encoding="utf-8")
      with patch("local_pixel_office.layout_store.LAYOUT_FILE", target):
        imported = import_layout(source)
    self.assertEqual(imported["layoutRevision"], CURRENT_LAYOUT_REVISION)
    self.assertEqual(imported["furniture"][0]["row"], 16)

  def test_settings_bundle_round_trip(self) -> None:
    """설정 묶음 왕복 / Export and import settings bundle."""
    import json
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.config import AppConfig
    from local_pixel_office.settings_bundle import export_settings_bundle, import_settings_bundle

    with tempfile.TemporaryDirectory() as tmp:
      bundle_path = Path(tmp) / "bundle.json"
      config = AppConfig(allowed_agent_models=["llama3.2"], vscode_workspace=str(Path(tmp)))
      with patch("local_pixel_office.settings_bundle.read_layout", return_value={"version": 1, "cols": 20, "rows": 11, "tiles": [1] * 220, "furniture": []}):
        with patch("local_pixel_office.settings_bundle.load_mcp_servers", return_value=[]):
          export_settings_bundle(bundle_path, config)
      raw = json.loads(bundle_path.read_text(encoding="utf-8"))
      self.assertEqual(raw["bundle_version"], 1)
      self.assertEqual(raw["config"]["allowed_agent_models"], ["llama3.2"])
      imported = import_settings_bundle(bundle_path, AppConfig())
      self.assertEqual(imported.config.allowed_agent_models, ["llama3.2"])
      self.assertEqual(imported.config.vscode_workspace, str(Path(tmp)))

  def test_settings_bundle_import_tolerates_extra_mcp_keys(self) -> None:
    """MCP 항목 extra key 무시 / Import ignores unknown MCP server keys."""
    import json
    import sys
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.config import AppConfig
    from local_pixel_office.constants import MCP_VSCODE_SERVER_ID
    from local_pixel_office.settings_bundle import import_settings_bundle

    root = Path(__file__).resolve().parent.parent
    bundle = {
      "bundle_version": 1,
      "config": {"ollama_model": "llama3.2"},
      "mcp_servers": [
        {
          "id": MCP_VSCODE_SERVER_ID,
          "enabled": True,
          "label": "VS Code",
          "command": sys.executable,
          "args": ["-m", "local_pixel_office.mcp.servers.vscode_server"],
          "cwd": str(root),
          "extra_field": "ignored",
        }
      ],
    }
    with tempfile.TemporaryDirectory() as tmp:
      bundle_path = Path(tmp) / "bundle.json"
      bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
      with patch("local_pixel_office.settings_bundle.read_layout", return_value={"version": 1, "cols": 20, "rows": 11, "tiles": [1] * 220, "furniture": []}):
        with patch("local_pixel_office.settings_bundle.save_mcp_servers") as mock_save:
          result = import_settings_bundle(bundle_path, AppConfig())
    self.assertEqual(result.config.ollama_model, "llama3.2")
    mock_save.assert_called_once()
    saved = mock_save.call_args.args[0]
    self.assertEqual(len(saved), 1)
    self.assertEqual(saved[0].id, MCP_VSCODE_SERVER_ID)

  def test_settings_bundle_import_strips_agent_messages(self) -> None:
    """agent_meta messages 제거 / Import strips chat messages from agent_meta."""
    import json
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.config import AppConfig
    from local_pixel_office.settings_bundle import import_settings_bundle

    bundle = {
      "bundle_version": 1,
      "config": {
        "agent_meta": {
          "1": {"name": "A", "messages": [{"role": "user", "content": "secret"}]},
        }
      },
    }
    with tempfile.TemporaryDirectory() as tmp:
      bundle_path = Path(tmp) / "bundle.json"
      bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
      with patch("local_pixel_office.settings_bundle.read_layout", return_value={"version": 1, "cols": 20, "rows": 11, "tiles": [1] * 220, "furniture": []}):
        with patch.object(AppConfig, "save", return_value=None):
          result = import_settings_bundle(bundle_path, AppConfig())
    meta = result.config.agent_meta.get("1") or {}
    self.assertEqual(meta.get("name"), "A")
    self.assertNotIn("messages", meta)

  def test_settings_bundle_import_rejects_oversized_file(self) -> None:
    """설정 번들 크기 제한 / Reject settings bundle larger than max bytes."""
    import json
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.config import AppConfig
    from local_pixel_office.settings_bundle import import_settings_bundle

    bundle = {
      "bundle_version": 1,
      "config": {"ollama_host": "http://127.0.0.1:11434"},
      "mcp_servers": [],
      "layout": {"version": 1, "cols": 20, "rows": 11, "tiles": [1] * 220, "furniture": []},
    }
    with tempfile.TemporaryDirectory() as tmp:
      bundle_path = Path(tmp) / "bundle.json"
      bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
      with patch(
        "local_pixel_office.settings_bundle.SETTINGS_BUNDLE_MAX_BYTES",
        bundle_path.stat().st_size - 1,
      ):
        with self.assertRaises(ValueError):
          import_settings_bundle(bundle_path, AppConfig())

  def test_compute_default_window_size_for_zoom_two(self) -> None:
    """기본 창 크기 / Default window size matches reference layout."""
    from local_pixel_office.constants import (
      WINDOW_DEFAULT_CHAT_PANEL_WIDTH,
      WINDOW_DEFAULT_HEIGHT,
      WINDOW_DEFAULT_OFFICE_PANEL_WIDTH,
      WINDOW_DEFAULT_WIDTH,
      ZOOM_DEFAULT,
    )
    from local_pixel_office.gui.window_geometry import compute_default_window_size
    from local_pixel_office.layout_store import read_layout

    self.assertEqual(ZOOM_DEFAULT, 2)
    self.assertEqual(WINDOW_DEFAULT_OFFICE_PANEL_WIDTH, 700)
    self.assertEqual(WINDOW_DEFAULT_CHAT_PANEL_WIDTH, 500)
    self.assertEqual(WINDOW_DEFAULT_WIDTH, 1200)
    self.assertEqual(WINDOW_DEFAULT_HEIGHT, 750)
    layout = read_layout()
    width, height = compute_default_window_size(layout, zoom=2)
    self.assertEqual(width, WINDOW_DEFAULT_WIDTH)
    self.assertEqual(height, WINDOW_DEFAULT_HEIGHT)

  def test_chat_panel_default_width_fits_action_buttons(self) -> None:
    """채팅 패널 기본 너비 / Default chat width is configured for the layout."""
    from local_pixel_office.constants import (
      CHAT_PANEL_MIN_WIDTH,
      WINDOW_DEFAULT_CHAT_PANEL_WIDTH,
    )

    self.assertEqual(WINDOW_DEFAULT_CHAT_PANEL_WIDTH, 500)
    self.assertLessEqual(CHAT_PANEL_MIN_WIDTH, WINDOW_DEFAULT_CHAT_PANEL_WIDTH + 20)

  def test_compute_fit_zoom_uses_horizontal_margins(self) -> None:
    """오피스 자동 맞춤 / Fit zoom respects 20px side margins."""
    from local_pixel_office.office.constants import OFFICE_VIEW_HORIZONTAL_MARGIN_PX
    from local_pixel_office.office.viewport import compute_fit_zoom

    zoom = compute_fit_zoom(
      viewport_width=640,
      viewport_height=500,
      content_width=320,
      content_height=176,
      horizontal_margin_px=OFFICE_VIEW_HORIZONTAL_MARGIN_PX,
    )
    self.assertEqual(zoom, 1)
    zoom_taller = compute_fit_zoom(
      viewport_width=700,
      viewport_height=500,
      content_width=320,
      content_height=176,
      horizontal_margin_px=OFFICE_VIEW_HORIZONTAL_MARGIN_PX,
    )
    self.assertEqual(zoom_taller, 2)

  def test_write_text_atomically_writes_valid_json(self) -> None:
    """설정 원자 저장 / Atomic config write produces valid JSON."""
    import json
    import tempfile
    from pathlib import Path

    from local_pixel_office.persistence import write_text_atomically

    with tempfile.TemporaryDirectory() as tmp_dir:
      path = Path(tmp_dir) / "config.json"
      write_text_atomically(path, '{"ok": true}')
      self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"ok": True})
      self.assertFalse(path.with_suffix(".json.tmp").exists())

  def test_read_log_tail_returns_content(self) -> None:
    """로그 tail 읽기 / read_log_tail returns file content."""
    import tempfile
    from pathlib import Path

    from local_pixel_office.ollama_logs import read_log_tail

    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as handle:
      handle.write("line1\nline2\n")
      path = Path(handle.name)
    try:
      text = read_log_tail(path, max_bytes=1024)
      self.assertIn("line2", text)
    finally:
      path.unlink(missing_ok=True)

  def test_read_log_tail_truncates_large_files(self) -> None:
    """큰 로그 파일 잘림 / Large log files are truncated with notice."""
    import tempfile
    from pathlib import Path

    from local_pixel_office.ollama_logs import read_log_tail

    with tempfile.NamedTemporaryFile(mode="wb", delete=False) as handle:
      handle.write(b"x" * 200)
      path = Path(handle.name)
    try:
      text = read_log_tail(path, max_bytes=50)
      self.assertIn("truncated", text)
      self.assertLess(len(text), 200)
    finally:
      path.unlink(missing_ok=True)

  def test_workstation_hold_releases_after_timer(self) -> None:
    """작업 좌석 고정 해제 / Workstation hold releases after timeout."""
    from local_pixel_office.models import AgentStatus
    from local_pixel_office.office.characters import create_character
    from local_pixel_office.office.constants import AGENT_WORKSTATION_HOLD_SEC
    from local_pixel_office.office.layout import Seat
    from local_pixel_office.office.office_state import OfficeState

    office = OfficeState()
    office.load_layout(
      {
        "version": 1,
        "cols": 10,
        "rows": 10,
        "tiles": [1] * 100,
        "furniture": [],
      }
    )
    home = Seat(uid="home", seat_col=1, seat_row=1, facing_dir=0, is_workstation=False)
    work = Seat(uid="work", seat_col=5, seat_row=5, facing_dir=0, is_workstation=True)
    office.seats = {"home": home, "work": work}
    ch = create_character(1, 0, home)
    ch.work_seat_id = "work"
    ch.tile_col = 5
    ch.tile_row = 5
    office.characters[1] = ch
    office._apply_agent_status(1, AgentStatus.WAITING)
    self.assertEqual(ch.workstation_hold_timer, AGENT_WORKSTATION_HOLD_SEC)
    self.assertEqual(ch.work_seat_id, "work")

    ch.workstation_hold_timer = 0.5
    office.update(1.0)
    self.assertEqual(ch.work_seat_id, None)
    self.assertEqual(ch.workstation_hold_timer, 0.0)

  def test_idle_clears_waiting_bubble_while_workstation_hold_active(self) -> None:
    """확인 후 말풍선 제거 / IDLE clears waiting bubble during workstation hold."""
    from local_pixel_office.models import AgentStatus
    from local_pixel_office.office.characters import create_character
    from local_pixel_office.office.constants import AGENT_WORKSTATION_HOLD_SEC
    from local_pixel_office.office.layout import Seat
    from local_pixel_office.office.office_state import OfficeState

    office = OfficeState()
    office.load_layout(
      {
        "version": 1,
        "cols": 10,
        "rows": 10,
        "tiles": [1] * 100,
        "furniture": [],
      }
    )
    home = Seat(uid="home", seat_col=1, seat_row=1, facing_dir=0, is_workstation=False)
    work = Seat(uid="work", seat_col=5, seat_row=5, facing_dir=0, is_workstation=True)
    office.seats = {"home": home, "work": work}
    ch = create_character(1, 0, home)
    ch.work_seat_id = "work"
    office.characters[1] = ch
    office._apply_agent_status(1, AgentStatus.WAITING)
    self.assertEqual(ch.bubble_type, "waiting")
    self.assertEqual(ch.workstation_hold_timer, AGENT_WORKSTATION_HOLD_SEC)

    office._apply_agent_status(1, AgentStatus.IDLE)
    self.assertIsNone(ch.bubble_type)
    self.assertGreater(ch.workstation_hold_timer, 0.0)
    self.assertEqual(ch.work_seat_id, "work")


if __name__ == "__main__":
  unittest.main()
