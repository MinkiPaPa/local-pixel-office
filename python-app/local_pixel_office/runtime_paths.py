"""런타임 경로·frozen 감지 / Runtime paths and frozen (.app) detection."""

from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path

# frozen MCP 자식 실행 플래그 / Flag to launch an MCP server inside the frozen binary
MCP_FROZEN_SERVER_FLAG = "--mcp-server"

# py2app가 MacOS에 넣는 인터프리터 스텁 이름 / py2app helper stubs (do not accept --mcp-server)
_PY2APP_STUB_NAMES = frozenset({"python", "python3"})


def is_frozen() -> bool:
    """py2app/pyinstaller 번들 여부 / Whether running inside a frozen app bundle."""
    return bool(getattr(sys, "frozen", False)) or hasattr(sys, "_MEIPASS")


def _bundle_executable_name(plist_path: Path) -> str | None:
    """Info.plist의 CFBundleExecutable / Read CFBundleExecutable from Info.plist."""
    if not plist_path.is_file():
        return None
    try:
        with plist_path.open("rb") as handle:
            data = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None
    name = data.get("CFBundleExecutable")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return None


def frozen_app_executable() -> Path:
    """
    frozen .app의 실제 GUI/MCP 실행 파일.
    Prefer the app binary over py2app's ``MacOS/python`` stub.

    ``sys.executable`` is often ``.../Contents/MacOS/python``, which is a normal
    CPython launcher and rejects ``--mcp-server``. MCP stdio children must use
    ``Local Pixel Office`` (CFBundleExecutable) instead.
    """
    exe = Path(sys.executable).resolve()
    if not is_frozen():
        return exe
    macos = exe.parent
    if exe.name not in _PY2APP_STUB_NAMES and exe.is_file():
        return exe
    bundle_name = _bundle_executable_name(macos.parent / "Info.plist")
    if bundle_name:
        candidate = macos / bundle_name
        if candidate.is_file():
            return candidate.resolve()
    for candidate in sorted(macos.iterdir()):
        if not candidate.is_file():
            continue
        if candidate.name in _PY2APP_STUB_NAMES:
            continue
        if os.access(candidate, os.X_OK):
            return candidate.resolve()
    return exe


def python_app_root() -> Path:
    """
    python-app 루트 (개발) 또는 .app Resources (frozen).
    Dev: python-app root. Frozen: Contents/Resources.
    """
    if is_frozen():
        # .../Local Pixel Office.app/Contents/MacOS/<exe>
        # → Contents/Resources
        macos_dir = frozen_app_executable().parent
        resources = macos_dir.parent / "Resources"
        if resources.is_dir():
            return resources
        return macos_dir
    # local_pixel_office/runtime_paths.py → python-app/
    return Path(__file__).resolve().parent.parent


def mcp_stdio_command() -> str:
    """MCP stdio 실행 커맨드 / Command used to spawn local MCP servers."""
    if is_frozen():
        # py2app python 스텁이 아닌 앱 본체 사용 / Use app binary, not MacOS/python
        return str(frozen_app_executable())
    return sys.executable


def mcp_stdio_args(module_name: str) -> list[str]:
    """
    MCP 모듈 실행 인자.
    Dev: ``-m package.module``. Frozen: ``--mcp-server package.module``.
    """
    name = str(module_name or "").strip()
    if is_frozen():
        return [MCP_FROZEN_SERVER_FLAG, name]
    return ["-m", name]


def docs_dir() -> Path:
    """문서 디렉터리 / Documentation directory (dev docs/ or bundled Resources/docs)."""
    root = python_app_root()
    bundled = root / "docs"
    if bundled.is_dir():
        return bundled
    # 개발 트리: python-app/docs
    return root / "docs"
