"""에셋 경로 탐색 / Asset path discovery."""

from __future__ import annotations

from pathlib import Path

from local_pixel_office.constants import APP_DATA_DIR
from local_pixel_office.runtime_paths import python_app_root

PNG_ALPHA_THRESHOLD = 128


def get_asset_roots() -> list[Path]:
    """에셋 검색 경로 목록 / Ordered asset search roots.

    frozen(.app)에서는 ``Contents/Resources/assets`` 를 사용한다.
    In frozen apps, assets live under Contents/Resources/assets (not beside __file__).
    """
    roots: list[Path] = []
    # 개발: python-app/assets, frozen: Resources/assets
    bundled = python_app_root() / "assets"
    user_assets = APP_DATA_DIR / "assets"
    for candidate in (user_assets, bundled):
        if candidate.exists() and candidate not in roots:
            roots.append(candidate)
    return roots


def find_asset_file(*relative_parts: str) -> Path | None:
    """상대 경로로 에셋 파일 찾기 / Find asset file across roots."""
    for root in get_asset_roots():
        path = root.joinpath(*relative_parts)
        if path.exists():
            return path
    return None
