"""
macOS .app 번들 빌드 설정 / py2app build configuration.

사용법 / Usage:
    pip install -e ".[build]"
    python setup_app.py py2app
"""

from __future__ import annotations

from pathlib import Path

from py2app.build_app import py2app as _Py2AppCommand
from setuptools import setup

from local_pixel_office.version import (
    APP_CATEGORY,
    APP_COPYRIGHT,
    APP_NAME,
    APP_VERSION,
    BUNDLE_IDENTIFIER,
    LS_MINIMUM_SYSTEM_VERSION,
)

APP = ["main.py"]


class py2app(_Py2AppCommand):
    """pyproject.toml dependencies 충돌 우회 / Clear install_requires for py2app 0.28+.

    setuptools 61+ fills install_requires from [project].dependencies, but
    py2app 0.28.9+ rejects any truthy install_requires. Runtime deps are
    already installed via `pip install -e ".[build]"` before this runs.
    """

    def finalize_options(self) -> None:
        # 런타임 의존성은 사전 pip 설치 / Runtime deps pre-installed by build script
        self.distribution.install_requires = []
        super().finalize_options()


def _collect_data_files() -> list[tuple[str, list[str]]]:
    """assets·docs 번들 수집 (하위 폴더 구조 유지) / Preserve nested asset/docs layout.

    setuptools ``data_files`` flattens all files into the destination directory.
    Group by each file's parent path so ``assets/furniture/DESK/...`` survives
    and duplicate names like ``manifest.json`` do not overwrite each other.
    """
    groups: dict[str, list[str]] = {}
    for folder_name in ("assets", "docs", "skills"):
        root = Path(folder_name)
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            # dest 예: assets, assets/characters, skills
            dest_dir = str(path.parent.as_posix())
            groups.setdefault(dest_dir, []).append(str(path))
    return sorted(groups.items(), key=lambda item: item[0])


icon_icns = Path("assets/AppIcon.icns")
icon_png = Path("assets/icon.png")
iconfile = str(icon_icns) if icon_icns.exists() else (str(icon_png) if icon_png.exists() else None)

OPTIONS = {
    "argv_emulation": False,
    "iconfile": iconfile,
    "plist": {
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleIdentifier": BUNDLE_IDENTIFIER,
        "CFBundleVersion": APP_VERSION,
        "CFBundleShortVersionString": APP_VERSION,
        "CFBundlePackageType": "APPL",
        "NSHumanReadableCopyright": APP_COPYRIGHT,
        "LSMinimumSystemVersion": LS_MINIMUM_SYSTEM_VERSION,
        "LSApplicationCategoryType": APP_CATEGORY,
        "NSHighResolutionCapable": True,
        "NSSupportsAutomaticGraphicsSwitching": True,
        "NSAppleEventsUsageDescription": (
            "Local Pixel Office uses Apple Events to automate Mail and Outlook "
            "for inbox features. "
            "메일·Outlook 수신함 기능을 위해 Apple Events를 사용합니다."
        ),
    },
    "packages": [
        "local_pixel_office",
        "mcp",
        "cffi",
        "cryptography",
        "pycparser",
        # MCP / FastMCP 런타임 의존성 / MCP runtime transitive deps
        "anyio",
        "httpx",
        "httpcore",
        "h11",
        "pydantic",
        "pydantic_core",
        "starlette",
        "sse_starlette",
        "jsonschema",
        "sniffio",
        "uvicorn",
    ],
    "includes": [
        "PyQt6",
        "requests",
        "PIL",
        "pypdf",
        "docx",
        "openpyxl",
        "pptx",
        "mcp",
        "ddgs",
        # cryptography / MCP stdio 번들 필수 / Required for MCP + cryptography in frozen app
        "cffi",
        "_cffi_backend",
        "cryptography",
        "anyio",
        "anyio._backends",
        "anyio._backends._asyncio",
    ],
}

if __name__ == "__main__":
    # python setup_app.py py2app — import 시 setup() 실행 방지 / Avoid setup on import
    setup(
        name=APP_NAME,
        app=APP,
        data_files=_collect_data_files(),
        options={"py2app": OPTIONS},
        cmdclass={"py2app": py2app},
    )
