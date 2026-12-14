"""Regression tests / 회귀 테스트."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from local_pixel_office.mcp.config_store import McpServerConfig, validate_server_config
from local_pixel_office.mcp.excel_paths import resolve_excel_path
from local_pixel_office.mcp.tool_loop import _extract_tool_calls, _parse_tool_arguments


class McpTests(unittest.TestCase):
  """MCP integration regression suite"""

  def test_parse_tool_arguments_json_string(self) -> None:
    """JSON 문자열 tool 인자 파싱 / Parse JSON string tool arguments."""
    self.assertEqual(_parse_tool_arguments('{"query": "hello"}'), {"query": "hello"})

  def test_extract_tool_calls_includes_id(self) -> None:
    """tool_call id 추출 / Extract tool call id from assistant message."""
    calls = _extract_tool_calls(
      {
        "tool_calls": [
          {
            "id": "call-1",
            "function": {"name": "office_search", "arguments": {"query": "x"}},
          }
        ]
      }
    )
    self.assertEqual(calls[0]["id"], "call-1")
    self.assertEqual(calls[0]["name"], "office_search")

  def test_validate_server_config_rejects_unknown_module(self) -> None:
    """허용되지 않은 MCP 모듈 거부 / Reject unknown MCP module."""
    server = McpServerConfig(
      id="evil",
      command=sys.executable,
      args=["-m", "os"],
      cwd=str(ROOT),
    )
    self.assertFalse(validate_server_config(server))

  def test_resolve_excel_path_blocks_traversal(self) -> None:
    """엑셀 경로 traversal 차단 / Block Excel path traversal."""
    work_dir = ROOT / "tests" / "_excel_work"
    work_dir.mkdir(parents=True, exist_ok=True)
    with patch("local_pixel_office.mcp.excel_paths.EXCEL_WORK_DIR", work_dir):
      with self.assertRaises(ValueError):
        resolve_excel_path("/etc/passwd.xlsx", must_exist=False)
      with self.assertRaises(ValueError):
        resolve_excel_path("../outside.xlsx", must_exist=False)

  def test_resolve_excel_path_preserves_relative_subdir(self) -> None:
    """상대 하위경로 보존 / Keep relative subdir under excel work dir."""
    work_dir = ROOT / "tests" / "_excel_work_rel"
    work_dir.mkdir(parents=True, exist_ok=True)
    with patch("local_pixel_office.mcp.excel_paths.EXCEL_WORK_DIR", work_dir):
      path = resolve_excel_path("reports/q1.xlsx", must_exist=False)
    self.assertEqual(path, (work_dir / "reports" / "q1.xlsx").resolve())

  def test_parse_mail_tags_extracts_to_and_body(self) -> None:
    """메일 태그 파싱 / Parse TO and 내용 tags from mail draft."""
    from local_pixel_office.mail.compose import parse_mail_tags

    draft = parse_mail_tags(
      "TO :\nuser@example.com\n\n내용 :\n안녕하세요.\n회의 일정 공유드립니다."
    )
    self.assertEqual(draft.to, "user@example.com")
    self.assertIn("회의 일정", draft.body)

  def test_parse_mail_tags_rejects_invalid_email(self) -> None:
    """잘못된 이메일 거부 / Reject invalid recipient email."""
    from local_pixel_office.mail.compose import parse_mail_tags

    with self.assertRaises(ValueError):
      parse_mail_tags("TO :\nnot-an-email\n\n내용 :\nhello")

  def test_build_mailto_url_includes_subject_and_body(self) -> None:
    """mailto URL 생성 / Build mailto URL with subject and body."""
    from local_pixel_office.mail.compose import ParsedMailDraft, build_mailto_url

    url = build_mailto_url(
      ParsedMailDraft(
        to="user@example.com",
        subject="Hello",
        body="Test body",
      )
    )
    self.assertTrue(url.startswith("mailto:user%40example.com?"))
    self.assertIn("subject=Hello", url)
    self.assertIn("body=Test%20body", url)

  def test_validate_server_config_accepts_mail_module(self) -> None:
    """메일 MCP 모듈 허용 / Allow mail MCP server module."""
    server = McpServerConfig(
      id="mail",
      command=sys.executable,
      args=["-m", "local_pixel_office.mcp.servers.mail_server"],
      cwd=str(ROOT),
    )
    self.assertTrue(validate_server_config(server))

  def test_validate_server_config_accepts_terminal_module(self) -> None:
    """터미널 MCP 모듈 허용 / Allow terminal MCP server module."""
    server = McpServerConfig(
      id="terminal",
      command=sys.executable,
      args=["-m", "local_pixel_office.mcp.servers.terminal_server"],
      cwd=str(ROOT),
    )
    self.assertTrue(validate_server_config(server))

  def test_terminal_validate_command_blocks_sudo(self) -> None:
    """위험 명령 차단 / Terminal MCP blocks dangerous commands."""
    from local_pixel_office.mcp.terminal_paths import validate_terminal_command

    with self.assertRaises(ValueError):
      validate_terminal_command("sudo rm -rf /")

  def test_terminal_validate_command_blocks_shell_metacharacters(self) -> None:
    """셸 메타문자 차단 / Terminal MCP blocks shell chaining metacharacters."""
    from local_pixel_office.mcp.terminal_paths import validate_terminal_command

    for command in ("echo ok; rm -rf /", "ls | cat", "a && b", "echo $(whoami)", "echo $HOME"):
      with self.assertRaises(ValueError, msg=command):
        validate_terminal_command(command)

  def test_build_terminal_run_script_uses_exec_argv(self) -> None:
    """Terminal AppleScript exec argv / run_in_terminal uses exec with quoted argv."""
    from pathlib import Path

    from local_pixel_office.mcp.terminal_paths import build_terminal_run_script

    cwd = Path("/tmp/workspace")
    script = build_terminal_run_script("echo hello world", cwd)
    self.assertIn("cd /tmp/workspace && exec echo hello world", script)
    self.assertNotIn("; rm", script)

  def test_terminal_resolve_cwd_stays_in_allowed_root(self) -> None:
    """작업 디렉터리 제한 / Terminal cwd must stay inside allowed roots."""
    import tempfile

    from local_pixel_office.mcp.terminal_paths import resolve_terminal_cwd

    with tempfile.TemporaryDirectory() as tmp:
      work_dir = Path(tmp) / "workspace"
      work_dir.mkdir()
      outside = Path(tmp) / "outside"
      outside.mkdir()
      with patch(
        "local_pixel_office.mcp.terminal_paths.get_vscode_workspace",
        return_value=work_dir.resolve(),
      ):
        cwd = resolve_terminal_cwd("")
        self.assertEqual(cwd, work_dir.resolve())
        with self.assertRaises(ValueError):
          resolve_terminal_cwd(str(outside))

  def test_terminal_blocks_app_data_token_path(self) -> None:
    """앱 데이터·토큰 경로 차단 / Terminal MCP rejects app-data token paths."""
    from local_pixel_office.constants import APP_DATA_DIR
    from local_pixel_office.mcp.terminal_paths import (
      terminal_allowed_roots,
      validate_terminal_command,
    )

    roots = terminal_allowed_roots()
    self.assertNotIn(APP_DATA_DIR.resolve(), roots)
    with self.assertRaises(ValueError):
      validate_terminal_command("cat outlook_graph_token.json")
    with self.assertRaises(ValueError):
      validate_terminal_command(f"cat {APP_DATA_DIR / 'outlook_graph_token.json'}")

  def test_terminal_blocks_interpreter_inline_flags(self) -> None:
    """인터프리터 -c/-e 차단 / Block python -c and node -e style execution."""
    from local_pixel_office.mcp.terminal_paths import validate_terminal_command

    for command in (
      'python -c "open(\\"/etc/passwd\\").read()"',
      'python3 -c "print(1)"',
      "node -e console.log(1)",
      "ruby -e 'puts 1'",
      "perl -e 'print 1'",
      "php -r 'echo 1;'",
      # wrapper bypass paths / env·xcrun must not skip flag checks
      'env python3 -c "print(1)"',
      'xcrun python3 -c "print(1)"',
      '/usr/bin/env python3 -c "print(1)"',
      'env FOO=1 python3 -c "print(1)"',
    ):
      with self.assertRaises(ValueError, msg=command):
        validate_terminal_command(command)

  def test_terminal_blocks_interpreter_print_and_module_eval(self) -> None:
    """node -p, python -m code -c, bun/swift -e, awk system 차단."""
    from local_pixel_office.mcp.terminal_paths import validate_terminal_command

    for command in (
      "node -p 1",
      "node --print 1",
      "python3 -m code -c print(1)",
      "bun -e console.log(1)",
      "swift -e print(1)",
      "perl -ne print",
      "awk BEGIN{system(\"id\")}",
    ):
      with self.assertRaises(ValueError, msg=command):
        validate_terminal_command(command)

  def test_terminal_blocks_dangerous_env_assignments(self) -> None:
    """env NODE_OPTIONS/PYTHON* 주입 차단 / Block interpreter option injection via env."""
    from local_pixel_office.mcp.terminal_paths import validate_terminal_command

    for command in (
      "env NODE_OPTIONS=--require=/tmp/x.js ls",
      "env PYTHONPATH=/tmp ls",
      "env PYTHONSTARTUP=/tmp/sitecustomize.py ls",
      "env RUBYOPT=-r/tmp/x ls",
    ):
      with self.assertRaises(ValueError, msg=command):
        validate_terminal_command(command)
    validate_terminal_command("env FOO=1 ls")

  def test_terminal_interpreters_require_opt_in(self) -> None:
    """인터프리터는 옵트인 전까지 차단 / Interpreters stay blocked until opted in."""
    from local_pixel_office.config import AppConfig
    from local_pixel_office.mcp.terminal_paths import validate_terminal_command

    with patch(
      "local_pixel_office.config.AppConfig.load",
      return_value=AppConfig(),
    ):
      with self.assertRaises(ValueError):
        validate_terminal_command("python3 script.py")
      with self.assertRaises(ValueError):
        validate_terminal_command("node app.js")

    opted = AppConfig(mcp_terminal_allow_interpreters=True)
    with patch("local_pixel_office.config.AppConfig.load", return_value=opted):
      validate_terminal_command("python3 script.py")
      with self.assertRaises(ValueError):
        validate_terminal_command('python3 -c "print(1)"')
      with self.assertRaises(ValueError):
        validate_terminal_command("python3 -m http.server")
      validate_terminal_command("python3 -m pytest")

  def test_async_runner_timeout_cancels_coroutine(self) -> None:
    """타임아웃 시 코루틴 cancel / Timeout cancels the in-flight coroutine."""
    import asyncio
    import time

    from local_pixel_office.mcp.async_runner import AsyncRunner

    runner = AsyncRunner()
    outcome: list[str] = []

    async def hung() -> str:
      try:
        await asyncio.sleep(30)
        outcome.append("completed")
        return "done"
      except asyncio.CancelledError:
        outcome.append("cancelled")
        raise

    try:
      with self.assertRaises(TimeoutError):
        runner.run(hung(), timeout=0.2)
      deadline = time.time() + 2.0
      while time.time() < deadline and not outcome:
        time.sleep(0.05)
      self.assertEqual(outcome, ["cancelled"])
    finally:
      runner.shutdown()

  def test_drain_inflight_tasks_cancels_after_timeout(self) -> None:
    """drain 타임아웃 후 잔여 task cancel / Drain cancels leftover inflight tasks."""
    import asyncio
    import time

    from local_pixel_office.mcp.pool_manager import drain_inflight_tasks

    cancelled: list[bool] = []

    async def never_ends() -> None:
      try:
        await asyncio.sleep(30)
      except asyncio.CancelledError:
        cancelled.append(True)
        raise

    async def scenario() -> None:
      task = asyncio.create_task(never_ends())
      inflight = {task}
      started = time.monotonic()
      await drain_inflight_tasks(inflight, timeout=0.2, cancel_grace=0.5)
      elapsed = time.monotonic() - started
      self.assertLess(elapsed, 1.5)
      self.assertTrue(task.done())
      self.assertEqual(cancelled, [True])
      self.assertEqual(inflight, set())

    asyncio.run(scenario())

  def test_terminal_blocks_shell_launchers(self) -> None:
    """셸·osascript 직접 실행 차단 / Block shell launchers and osascript."""
    from local_pixel_office.mcp.terminal_paths import validate_terminal_command

    for command in ("bash -lc ls", "zsh -c ls", "sh -c ls", "osascript -e 'beep'"):
      with self.assertRaises(ValueError, msg=command):
        validate_terminal_command(command)

  def test_terminal_blocks_disallowed_executable(self) -> None:
    """허용 목록 외 실행 파일 차단 / Reject executables outside allowlist."""
    from local_pixel_office.mcp.terminal_paths import validate_terminal_command

    with self.assertRaises(ValueError):
      validate_terminal_command("curl https://example.com")
    with self.assertRaises(ValueError):
      validate_terminal_command("rm -rf .")
    with self.assertRaises(ValueError):
      validate_terminal_command("find . -name '*.txt'")
    with self.assertRaises(ValueError):
      validate_terminal_command("env rm -r .")
    with self.assertRaises(ValueError):
      validate_terminal_command("xcrun rm notes.xlsx")
    with self.assertRaises(ValueError):
      validate_terminal_command("env bash -c ls")

  def test_terminal_system_prompt_mentions_high_risk_allowlist(self) -> None:
    """시스템 프롬프트에 고위험 allowlist 안내 / Prompt warns about remaining risk."""
    from local_pixel_office.mcp.terminal_paths import build_terminal_system_prompt

    with patch(
      "local_pixel_office.mcp.terminal_paths.terminal_allowed_roots",
      return_value=[Path("/tmp/ws")],
    ):
      prompt = build_terminal_system_prompt()
    self.assertIn("High risk", prompt)
    self.assertIn("brew", prompt)
    self.assertIn("rm, find", prompt)
    self.assertIn("/tmp/ws", prompt)

  def test_terminal_argv_paths_block_outside_roots(self) -> None:
    """argv 절대·상대 경로 샌드박스 / Block argv paths outside allowed roots."""
    import tempfile

    from local_pixel_office.mcp.terminal_paths import (
      resolve_terminal_cwd,
      validate_terminal_argv_paths,
      validate_terminal_command,
    )

    with tempfile.TemporaryDirectory() as tmp:
      work_dir = Path(tmp) / "workspace"
      work_dir.mkdir()
      with patch(
        "local_pixel_office.mcp.terminal_paths.get_vscode_workspace",
        return_value=work_dir.resolve(),
      ):
        cwd = resolve_terminal_cwd("")
        validate_terminal_command("cat README.md")
        with self.assertRaises(ValueError):
          validate_terminal_argv_paths("cat /etc/passwd", cwd)
        with self.assertRaises(ValueError):
          validate_terminal_argv_paths("cat ../../../etc/passwd", cwd)

  def test_terminal_run_command_captures_output(self) -> None:
    """명령 실행 출력 / Terminal run_command returns subprocess output."""
    import tempfile

    from local_pixel_office.mcp.servers import terminal_server

    with tempfile.TemporaryDirectory() as tmp:
      work_dir = Path(tmp) / "workspace"
      work_dir.mkdir()
      with patch(
        "local_pixel_office.mcp.terminal_paths.get_vscode_workspace",
        return_value=work_dir.resolve(),
      ):
        result = terminal_server.run_command("echo hello-terminal")
        self.assertIn("exit_code: 0", result)
        self.assertIn("hello-terminal", result)

  def test_sanitize_server_warnings_flags_invalid_module(self) -> None:
    """MCP 검증 경고 / Warn when server config fails validation."""
    import sys

    from local_pixel_office.mcp.config_store import McpServerConfig, sanitize_server_warnings

    server = McpServerConfig(
      id="evil",
      enabled=True,
      command=sys.executable,
      args=["-m", "os"],
      cwd=str(ROOT),
    )
    warnings = sanitize_server_warnings([server])
    self.assertEqual(len(warnings), 1)
    self.assertIn("evil", warnings[0])

  def test_mcp_pool_bootstrap_inside_async_runner_does_not_deadlock(self) -> None:
    """MCP 풀 부트스트랩 데드락 방지 / MCP pool bootstrap avoids async runner deadlock."""
    import time

    from local_pixel_office.mcp.async_runner import mcp_async_runner
    from local_pixel_office.mcp.pool_manager import mcp_pool_manager

    servers = [
      McpServerConfig(
        id="echo",
        enabled=True,
        label="Echo",
        command=sys.executable,
        args=["-m", "local_pixel_office.mcp.servers.echo_server"],
        cwd=str(ROOT),
      )
    ]

    async def connect_once() -> int:
      _pool, _tools, _routes = await mcp_pool_manager.ensure_connected(servers)
      return len(_tools)

    try:
      start = time.time()
      tool_count = mcp_async_runner.run(connect_once(), timeout=20)
      elapsed = time.time() - start
      self.assertGreater(tool_count, 0)
      self.assertLess(elapsed, 15)
    finally:
      mcp_pool_manager.shutdown()

  def test_mcp_pool_shutdown_timeout_does_not_respawn_worker(self) -> None:
    """shutdown 타임아웃 시 워커 재생성 금지 / Timed-out shutdown must not spawn a second worker."""
    import asyncio

    from local_pixel_office.mcp.async_runner import mcp_async_runner
    from local_pixel_office.mcp.pool_manager import McpPoolManager

    manager = McpPoolManager()
    manager._bootstrapped = True
    manager._queue = object()  # type: ignore[assignment]
    setup_calls = {"count": 0}

    async def fake_setup() -> None:
      setup_calls["count"] += 1

    with patch.object(manager, "_submit_sync", side_effect=TimeoutError("timed out")):
      with patch.object(mcp_async_runner, "shutdown"):
        with patch.object(mcp_async_runner, "is_loop_alive", return_value=True):
          manager.shutdown()
          self.assertTrue(manager._shutdown_requested)
          self.assertTrue(manager._bootstrapped)
          with patch.object(manager, "_setup_worker", side_effect=fake_setup):
            with self.assertRaises(RuntimeError) as ctx:
              asyncio.run(manager._ensure_bootstrapped_async())
    self.assertIn("shut down", str(ctx.exception).lower())
    self.assertEqual(setup_calls["count"], 0)

  def test_mcp_pool_allows_restart_after_clean_shutdown(self) -> None:
    """정상 shutdown 이후에는 재연결 허용 / Clean shutdown allows a later reconnect."""
    import asyncio

    from local_pixel_office.mcp.async_runner import mcp_async_runner
    from local_pixel_office.mcp.pool_manager import McpPoolManager

    manager = McpPoolManager()
    manager._bootstrapped = True
    manager._queue = object()  # type: ignore[assignment]
    setup_calls = {"count": 0}

    async def fake_setup() -> None:
      setup_calls["count"] += 1
      manager._queue = asyncio.Queue()

    with patch.object(manager, "_submit_sync"):
      with patch.object(mcp_async_runner, "shutdown"):
        with patch.object(mcp_async_runner, "is_loop_alive", return_value=False):
          manager.shutdown()
    self.assertTrue(manager._shutdown_requested)
    self.assertFalse(manager._bootstrapped)
    with patch.object(mcp_async_runner, "is_loop_alive", return_value=False):
      with patch.object(manager, "_setup_worker", side_effect=fake_setup):
        asyncio.run(manager._ensure_bootstrapped_async())
    self.assertEqual(setup_calls["count"], 1)
    self.assertFalse(manager._shutdown_requested)
    self.assertTrue(manager._bootstrapped)

  def test_heal_bundled_servers_rewrites_stale_python_and_cwd(self) -> None:
    """구 MCP 경로 복구 / Heal stale bundled MCP server paths after project move."""
    from local_pixel_office.mcp.config_store import heal_bundled_servers

    stale_root = "/Users/bryankim/Downloads/old-project/python-app"
    servers = [
      McpServerConfig(
        id="office",
        enabled=True,
        label="Local Pixel Office",
        command=f"{stale_root}/.venv/bin/python",
        args=["-m", "local_pixel_office.mcp.servers.office_server"],
        cwd=stale_root,
      )
    ]
    healed, changed = heal_bundled_servers(servers)
    self.assertTrue(changed)
    self.assertTrue(validate_server_config(healed[0]))
    self.assertEqual(healed[0].command, sys.executable)
    self.assertEqual(healed[0].cwd, str(ROOT))

  def test_heal_bundled_servers_rewrites_foreign_conda_python(self) -> None:
    """conda 등 타 인터프리터를 현재 실행 python으로 맞춤 / Align foreign conda python to runtime."""
    from local_pixel_office.mcp.config_store import heal_bundled_servers

    foreign = "/opt/anaconda3/envs/ncskdev/bin/python"
    if Path(foreign).expanduser().absolute() == Path(sys.executable).expanduser().absolute():
      self.skipTest("runtime already uses the foreign interpreter path")
    servers = [
      McpServerConfig(
        id="excel",
        enabled=True,
        label="Local Excel",
        command=foreign,
        args=["-m", "local_pixel_office.mcp.servers.excel_server"],
        cwd=str(ROOT),
      )
    ]
    healed, changed = heal_bundled_servers(servers)
    self.assertTrue(changed)
    self.assertEqual(healed[0].command, sys.executable)
    self.assertTrue(validate_server_config(healed[0]))

  def test_is_allowed_python_rejects_resolved_base_when_venv_runtime(self) -> None:
    """venv 실행 중 base 경로 거절 / Do not treat symlink-resolved base Python as the venv."""
    from local_pixel_office.mcp import config_store

    venv_python = ROOT / ".venv" / "bin" / "python"
    if not venv_python.exists():
      self.skipTest("project .venv missing")
    if Path(sys.executable).expanduser().absolute() != venv_python.expanduser().absolute():
      self.skipTest("test must run under project .venv python")
    base = Path(sys.executable).resolve()
    if base == Path(sys.executable).expanduser().absolute():
      self.skipTest("venv python is not a symlink to another binary")
    self.assertFalse(config_store._is_allowed_python(str(base)))
    self.assertTrue(config_store._is_allowed_python(str(venv_python)))
    self.assertTrue(config_store._is_allowed_python(sys.executable))

  def test_validate_jamf_remote_mcp_url(self) -> None:
    """Jamf 원격 MCP URL 허용·거부 / Allow only the Jamf docs MCP URL."""
    from local_pixel_office.constants import (
      DEFAULT_MCP_JAMF_URL,
      MCP_JAMF_SERVER_ID,
      MCP_TRANSPORT_HTTP,
    )
    from local_pixel_office.mcp.config_store import validate_remote_mcp_url

    url, error = validate_remote_mcp_url(DEFAULT_MCP_JAMF_URL)
    self.assertIsNone(error)
    self.assertEqual(url, DEFAULT_MCP_JAMF_URL)

    _, http_error = validate_remote_mcp_url("http://developer.jamf.com/mcp")
    self.assertIsNotNone(http_error)

    _, host_error = validate_remote_mcp_url("https://evil.example/mcp")
    self.assertIsNotNone(host_error)

    _, path_error = validate_remote_mcp_url("https://developer.jamf.com/other")
    self.assertIsNotNone(path_error)

    _, query_error = validate_remote_mcp_url("https://developer.jamf.com/mcp?x=1")
    self.assertIsNotNone(query_error)

    jamf = McpServerConfig(
      id=MCP_JAMF_SERVER_ID,
      enabled=False,
      transport=MCP_TRANSPORT_HTTP,
      url=DEFAULT_MCP_JAMF_URL,
      command="",
    )
    self.assertTrue(validate_server_config(jamf))

    wrong_id = McpServerConfig(
      id="evil",
      transport=MCP_TRANSPORT_HTTP,
      url=DEFAULT_MCP_JAMF_URL,
      command="",
    )
    self.assertFalse(validate_server_config(wrong_id))

    wrong_host = McpServerConfig(
      id=MCP_JAMF_SERVER_ID,
      transport=MCP_TRANSPORT_HTTP,
      url="https://example.com/mcp",
      command="",
    )
    self.assertFalse(validate_server_config(wrong_host))

  def test_default_servers_include_disabled_jamf(self) -> None:
    """기본 목록에 Jamf 원격 MCP 포함 / Default servers include disabled Jamf MCP."""
    from local_pixel_office.constants import MCP_JAMF_SERVER_ID, MCP_TRANSPORT_HTTP
    from local_pixel_office.mcp.config_store import default_servers

    jamf = next(server for server in default_servers() if server.id == MCP_JAMF_SERVER_ID)
    self.assertFalse(jamf.enabled)
    self.assertEqual(jamf.transport, MCP_TRANSPORT_HTTP)
    self.assertTrue(validate_server_config(jamf))

  def test_heal_jamf_server_restores_http_defaults(self) -> None:
    """Jamf MCP 전송·URL 복구 / Heal Jamf server back to remote HTTP defaults."""
    from local_pixel_office.constants import (
      DEFAULT_MCP_JAMF_URL,
      MCP_JAMF_SERVER_ID,
      MCP_TRANSPORT_HTTP,
    )
    from local_pixel_office.mcp.config_store import heal_bundled_servers

    servers = [
      McpServerConfig(
        id=MCP_JAMF_SERVER_ID,
        enabled=True,
        label="Jamf",
        command=sys.executable,
        args=["-m", "os"],
        cwd="/tmp",
      )
    ]
    healed, changed = heal_bundled_servers(servers)
    self.assertTrue(changed)
    self.assertEqual(healed[0].transport, MCP_TRANSPORT_HTTP)
    self.assertEqual(healed[0].url, DEFAULT_MCP_JAMF_URL)
    self.assertTrue(healed[0].enabled)
    self.assertTrue(validate_server_config(healed[0]))

  def test_parse_mcp_server_item_keeps_jamf_http_fields(self) -> None:
    """Jamf HTTP 필드 파싱 / Parse Jamf transport and URL from settings dict."""
    from local_pixel_office.constants import (
      DEFAULT_MCP_JAMF_URL,
      MCP_JAMF_SERVER_ID,
      MCP_TRANSPORT_HTTP,
    )
    from local_pixel_office.mcp.config_store import parse_mcp_server_item

    parsed = parse_mcp_server_item(
      {
        "id": MCP_JAMF_SERVER_ID,
        "enabled": True,
        "label": "Jamf Platform API (docs)",
        "command": "",
        "args": [],
        "cwd": "",
        "transport": MCP_TRANSPORT_HTTP,
        "url": DEFAULT_MCP_JAMF_URL,
        "unknown": "ignored",
      }
    )
    self.assertIsNotNone(parsed)
    assert parsed is not None
    self.assertEqual(parsed.transport, MCP_TRANSPORT_HTTP)
    self.assertEqual(parsed.url, DEFAULT_MCP_JAMF_URL)
    self.assertEqual(parsed.command, "")
    self.assertTrue(validate_server_config(parsed))

  def test_build_profile_mcp_prompt_for_coding(self) -> None:
    """코딩 프로필 프롬프트 / Coding profile emphasizes workspace tools."""
    from local_pixel_office.agent_profiles import AGENT_PROFILE_CODING, build_profile_mcp_prompt
    from local_pixel_office.config import AppConfig

    prompt = build_profile_mcp_prompt(AppConfig(), AGENT_PROFILE_CODING, palette=4)
    self.assertIn("coding", prompt.lower())
    self.assertIn("VS Code", prompt)
    self.assertIn("Jamf", prompt)

  def test_format_tool_chip_includes_path(self) -> None:
    """MCP tool 칩 라벨 / Tool chip label includes file path."""
    from local_pixel_office.mcp.tool_activity import format_tool_chip, vscode_changed_path

    label = format_tool_chip(
      "vscode__write_file",
      {"file_path": "src/main.py"},
    )
    self.assertIn("write_file", label)
    self.assertIn("src/main.py", label)
    self.assertEqual(
      vscode_changed_path("vscode__write_file", {"file_path": "src/main.py"}),
      "src/main.py",
    )

  def test_format_tool_chip_includes_command(self) -> None:
    """터미널 tool 칩 라벨 / Tool chip label includes shell command."""
    from local_pixel_office.mcp.tool_activity import format_tool_chip

    label = format_tool_chip(
      "terminal__run_command",
      {"command": "pip install requests"},
    )
    self.assertIn("run_command", label)
    self.assertIn("pip install requests", label)

  def test_format_mcp_progress_status_round_and_tool_done(self) -> None:
    """MCP 진행 문구 / MCP progress status messages."""
    from local_pixel_office.mcp.tool_activity import (
      MCP_PROGRESS_CONNECT,
      MCP_PROGRESS_ROUND,
      MCP_PROGRESS_SUMMARIZE,
      MCP_PROGRESS_TOOL_DONE,
      format_mcp_progress_status,
      tool_result_success,
    )

    self.assertIn("연결", format_mcp_progress_status(MCP_PROGRESS_CONNECT))
    self.assertIn(
      "2/16",
      format_mcp_progress_status(
        MCP_PROGRESS_ROUND,
        {"round": 2, "max_rounds": 16, "step": "ollama"},
      ),
    )
    self.assertIn(
      "실행",
      format_mcp_progress_status(
        MCP_PROGRESS_ROUND,
        {"round": 2, "max_rounds": 16, "step": "tools"},
      ),
    )
    done = format_mcp_progress_status(
      MCP_PROGRESS_TOOL_DONE,
      {"round": 1, "max_rounds": 8, "tool_name": "vscode__write_file", "success": True},
    )
    self.assertIn("write_file", done)
    self.assertIn("완료", done)
    self.assertIn("최종", format_mcp_progress_status(MCP_PROGRESS_SUMMARIZE))
    self.assertFalse(tool_result_success("Error: unknown tool"))
    self.assertTrue(tool_result_success("Wrote demo.py"))

  def test_mcp_chat_result_round_limit_flag(self) -> None:
    """MCP 한도 플래그 / MCP chat result exposes round-limit flag."""
    from local_pixel_office.mcp.chat_result import McpChatResult

    result = McpChatResult(text="done", hit_tool_round_limit=True)
    self.assertTrue(result.hit_tool_round_limit)

  def test_fallback_text_from_empty_post_tool_answer(self) -> None:
    """도구 후 빈 답변 대체 / Fallback surfaces tool output when model returns blank."""
    from local_pixel_office.mcp.tool_loop import _fallback_text_from_tool_outputs

    text = _fallback_text_from_tool_outputs(
        ["categories: 1\n- id=8  Jamf", "osx_configuration_profiles: 2"]
    )
    self.assertIn("Jamf", text)
    self.assertIn("osx_configuration_profiles", text)
    self.assertIn("빈 답변", text)
    self.assertEqual(_fallback_text_from_tool_outputs([]), "")

  def test_resolve_vscode_path_blocks_traversal(self) -> None:
    """VS Code 경로 traversal 차단 / Block VS Code workspace path traversal."""
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.mcp.vscode_paths import resolve_vscode_path

    work_dir = Path("/tmp/lpo_vscode_work")
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "main.py").write_text("print('ok')\n", encoding="utf-8")
    with patch("local_pixel_office.mcp.vscode_paths.get_vscode_workspace", return_value=work_dir.resolve()):
      path = resolve_vscode_path("main.py")
      self.assertEqual(path.name, "main.py")
      with self.assertRaises(ValueError):
        resolve_vscode_path("../etc/passwd", must_exist=False)

  def test_resolve_vscode_path_blocks_symlink_escape(self) -> None:
    """심볼릭 링크 워크스페이스 탈출 차단 / Block symlink escape from workspace."""
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.mcp.vscode_paths import resolve_vscode_path

    with tempfile.TemporaryDirectory() as tmp_dir:
      root = Path(tmp_dir)
      workspace = root / "workspace"
      outside = root / "outside"
      workspace.mkdir()
      outside.mkdir()
      (outside / "secret.txt").write_text("secret\n", encoding="utf-8")
      (workspace / "escape").symlink_to(outside, target_is_directory=True)
      workspace = workspace.resolve()
      with patch(
        "local_pixel_office.mcp.vscode_paths.get_vscode_workspace",
        return_value=workspace,
      ):
        with self.assertRaises(ValueError):
          resolve_vscode_path("escape/secret.txt")

  def test_vscode_write_uses_atomic_tmp_file(self) -> None:
    """VS Code 파일 원자적 저장 / VS Code writes use temp file + replace."""
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.mcp.vscode_paths import write_text_atomic

    with tempfile.TemporaryDirectory() as tmp_dir:
      workspace = Path(tmp_dir) / "workspace"
      workspace.mkdir()
      target = workspace / "demo.py"
      with patch(
        "local_pixel_office.mcp.vscode_paths.get_vscode_workspace",
        return_value=workspace.resolve(),
      ):
        write_text_atomic(target, "print('ok')\n")
      self.assertTrue(target.is_file())
      self.assertFalse(target.with_suffix(".py.tmp").exists())

  def test_vscode_write_and_edit_file(self) -> None:
    """VS Code MCP 파일 쓰기·편집 / VS Code MCP write and edit tools."""
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.config import AppConfig
    from local_pixel_office.mcp.servers import vscode_server

    work_dir = Path("/tmp/lpo_vscode_edit")
    work_dir.mkdir(parents=True, exist_ok=True)
    config = AppConfig(vscode_workspace=str(work_dir), vscode_open_after_write=False)
    with patch("local_pixel_office.mcp.servers.vscode_server.get_vscode_workspace", return_value=work_dir.resolve()):
      with patch("local_pixel_office.mcp.vscode_paths.get_vscode_workspace", return_value=work_dir.resolve()):
        with patch("local_pixel_office.mcp.servers.vscode_server.AppConfig.load", return_value=config):
          write_result = vscode_server.write_file("demo.py", "print('hello')\n", open_in_editor_after=False)
          self.assertIn("Wrote demo.py", write_result)
          edit_result = vscode_server.edit_file(
            "demo.py",
            "hello",
            "world",
            open_in_editor_after=False,
          )
          self.assertIn("Edited demo.py", edit_result)
          open_result = vscode_server.open_in_editor("demo.py")
          self.assertIn("demo.py", open_result)
          content = (work_dir / "demo.py").read_text(encoding="utf-8")
          self.assertIn("world", content)

  def test_mcp_timeout_error_message(self) -> None:
    """MCP 타임아웃 안내 문구 / MCP timeout user message."""
    from local_pixel_office.mcp.errors import format_mcp_timeout_error

    message = format_mcp_timeout_error(600, 16)
    self.assertIn("10분", message)
    self.assertIn("16회", message)

  def test_vscode_cli_excludes_cursor(self) -> None:
    """VS Code CLI만 허용 / VS Code MCP uses VS Code CLI only, not Cursor."""

    from local_pixel_office.constants import VSCODE_CLI_COMMANDS
    from local_pixel_office.vscode_cli import find_vscode_cli, is_blocked_cli_path

    self.assertNotIn("cursor", VSCODE_CLI_COMMANDS)
    self.assertIn("code", VSCODE_CLI_COMMANDS)
    self.assertTrue(
      is_blocked_cli_path("/Applications/Cursor.app/Contents/Resources/app/bin/code")
    )
    self.assertFalse(
      is_blocked_cli_path(
        "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"
      )
    )
    cli = find_vscode_cli()
    if cli:
      self.assertFalse(is_blocked_cli_path(cli))

  def test_open_in_editor_reports_missing_file(self) -> None:
    """없는 파일 오류 / open_in_editor reports missing files."""
    from local_pixel_office.vscode_cli import open_in_editor

    result = open_in_editor(Path("/tmp/lpo_missing_vscode_file_12345.py"))
    self.assertTrue(result.startswith("Error:"))

  def test_open_in_editor_uses_vscode_cli_first(self) -> None:
    """VS Code CLI 우선 사용 / open_in_editor prefers VS Code CLI over open -a."""
    from pathlib import Path
    from unittest.mock import patch

    from local_pixel_office.vscode_cli import open_in_editor

    target = Path("/tmp/lpo_vscode_open_test.py")
    target.write_text("print('ok')\n", encoding="utf-8")
    try:
      with patch(
        "local_pixel_office.vscode_cli.find_vscode_cli",
        return_value="/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code",
      ):
        with patch(
          "local_pixel_office.vscode_cli._run_vscode_cli",
          return_value=True,
        ) as mock_cli:
          with patch(
            "local_pixel_office.vscode_cli._open_with_macos_app",
          ) as mock_open_app:
            result = open_in_editor(target)
      self.assertIn("Opened in VS Code", result)
      mock_cli.assert_called_once()
      mock_open_app.assert_not_called()
    finally:
      target.unlink(missing_ok=True)


if __name__ == "__main__":
  unittest.main()
