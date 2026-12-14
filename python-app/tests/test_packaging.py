"""상용 패키징 헬퍼 테스트 / Commercial packaging helper tests."""

from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class PackagingHelperTests(unittest.TestCase):
    """버전·frozen MCP·문서 / Version, frozen MCP args, and docs."""

    def test_pyproject_version_matches_version_module(self) -> None:
        """pyproject와 version.py 버전 일치 / Keep packaging versions in sync."""
        from local_pixel_office.version import APP_VERSION

        pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(pyproject["project"]["version"], APP_VERSION)

    def test_mcp_stdio_args_dev_uses_module_flag(self) -> None:
        """개발 모드 -m 인자 / Dev mode uses python -m."""
        from local_pixel_office.runtime_paths import mcp_stdio_args

        with patch("local_pixel_office.runtime_paths.is_frozen", return_value=False):
            self.assertEqual(
                mcp_stdio_args("local_pixel_office.mcp.servers.office_server"),
                ["-m", "local_pixel_office.mcp.servers.office_server"],
            )

    def test_mcp_stdio_args_frozen_uses_app_flag(self) -> None:
        """frozen 모드 --mcp-server 인자 / Frozen mode uses --mcp-server."""
        from local_pixel_office.runtime_paths import MCP_FROZEN_SERVER_FLAG, mcp_stdio_args

        with patch("local_pixel_office.runtime_paths.is_frozen", return_value=True):
            self.assertEqual(
                mcp_stdio_args("local_pixel_office.mcp.servers.office_server"),
                [MCP_FROZEN_SERVER_FLAG, "local_pixel_office.mcp.servers.office_server"],
            )

    def test_mcp_stdio_command_frozen_prefers_app_binary(self) -> None:
        """frozen MCP는 MacOS/python 스텁이 아닌 앱 본체 사용 / Prefer CFBundleExecutable."""
        import tempfile

        from local_pixel_office.runtime_paths import frozen_app_executable, mcp_stdio_command

        with tempfile.TemporaryDirectory() as tmp:
            contents = Path(tmp) / "Contents"
            macos = contents / "MacOS"
            macos.mkdir(parents=True)
            stub = macos / "python"
            app_bin = macos / "Local Pixel Office"
            stub.write_bytes(b"stub")
            app_bin.write_bytes(b"app")
            stub.chmod(0o755)
            app_bin.chmod(0o755)
            plist = contents / "Info.plist"
            plist.write_bytes(
                b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>Local Pixel Office</string>
</dict></plist>
"""
            )
            with patch("local_pixel_office.runtime_paths.is_frozen", return_value=True):
                with patch("local_pixel_office.runtime_paths.sys") as mock_sys:
                    mock_sys.executable = str(stub)
                    self.assertEqual(frozen_app_executable(), app_bin.resolve())
                    self.assertEqual(mcp_stdio_command(), str(app_bin.resolve()))

    def test_frozen_default_servers_use_app_binary_not_python_stub(self) -> None:
        """frozen 기본 서버 command는 앱 본체 / Frozen defaults use app binary path."""
        import tempfile

        from local_pixel_office.mcp.config_store import default_servers

        with tempfile.TemporaryDirectory() as tmp:
            contents = Path(tmp) / "Contents"
            macos = contents / "MacOS"
            resources = contents / "Resources"
            macos.mkdir(parents=True)
            resources.mkdir(parents=True)
            stub = macos / "python"
            app_bin = macos / "Local Pixel Office"
            stub.write_bytes(b"stub")
            app_bin.write_bytes(b"app")
            stub.chmod(0o755)
            app_bin.chmod(0o755)
            (contents / "Info.plist").write_bytes(
                b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>Local Pixel Office</string>
</dict></plist>
"""
            )
            with patch("local_pixel_office.mcp.config_store.is_frozen", return_value=True):
                with patch("local_pixel_office.runtime_paths.is_frozen", return_value=True):
                    with patch("local_pixel_office.runtime_paths.sys") as mock_sys:
                        mock_sys.executable = str(stub)
                        servers = default_servers()
        office = next(server for server in servers if server.id == "office")
        self.assertEqual(office.command, str(app_bin.resolve()))
        self.assertNotEqual(Path(office.command).name, "python")
        self.assertEqual(office.args[0], "--mcp-server")

    def test_default_servers_validate(self) -> None:
        """기본 서버 설정이 검증을 통과 / Default MCP servers pass validation."""
        from local_pixel_office.mcp.config_store import default_servers, validate_server_config

        with patch("local_pixel_office.mcp.config_store.is_frozen", return_value=False):
            servers = default_servers()
        for server in servers:
            with self.subTest(server=server.id):
                self.assertTrue(validate_server_config(server), server)

    def test_frozen_default_servers_use_mcp_flag(self) -> None:
        """frozen 기본 서버는 --mcp-server 사용 / Frozen defaults use --mcp-server."""
        from local_pixel_office.mcp.config_store import default_servers
        from local_pixel_office.runtime_paths import MCP_FROZEN_SERVER_FLAG

        with patch("local_pixel_office.mcp.config_store.is_frozen", return_value=True):
            with patch("local_pixel_office.runtime_paths.is_frozen", return_value=True):
                servers = default_servers()
        office = next(server for server in servers if server.id == "office")
        self.assertEqual(office.args[0], MCP_FROZEN_SERVER_FLAG)

    def test_commercial_docs_exist(self) -> None:
        """상용 문서 파일 존재 / Commercial docs are present."""
        docs = ROOT / "docs"
        for name in ("PRIVACY.md", "INSTALL.md", "NOTICE.md", "BUILD_AND_NOTARIZE.md"):
            self.assertTrue((docs / name).is_file(), name)

    def test_asset_roots_use_python_app_root(self) -> None:
        """에셋 루트는 python_app_root/assets / Asset roots resolve via python_app_root."""
        from local_pixel_office.office.asset_paths import get_asset_roots
        from local_pixel_office.runtime_paths import python_app_root

        roots = get_asset_roots()
        self.assertIn(python_app_root() / "assets", roots)
        self.assertTrue(any((root / "characters").is_dir() for root in roots))

    def test_collect_data_files_preserves_nested_dirs(self) -> None:
        """data_files가 하위 폴더를 유지 / Nested asset dirs stay grouped."""
        import setup_app

        groups = dict(setup_app._collect_data_files())
        self.assertIn("assets/characters", groups)
        self.assertIn("assets/furniture/DESK", groups)
        self.assertTrue(any(p.endswith("char_0.png") for p in groups["assets/characters"]))
        # 동일 파일명이 서로 다른 dest에 있어야 덮어쓰지 않음 / Same basename, different dest
        desk_manifests = [p for p in groups["assets/furniture/DESK"] if p.endswith("manifest.json")]
        pc_manifests = [p for p in groups["assets/furniture/PC"] if p.endswith("manifest.json")]
        self.assertEqual(len(desk_manifests), 1)
        self.assertEqual(len(pc_manifests), 1)

    def test_run_mcp_server_rejects_unknown_module(self) -> None:
        """비허용 MCP 모듈 거부 / Reject non-allowlisted MCP modules."""
        from local_pixel_office.__main__ import _run_mcp_server_if_requested

        with self.assertRaises(SystemExit) as ctx:
            _run_mcp_server_if_requested(["--mcp-server", "os.system"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
