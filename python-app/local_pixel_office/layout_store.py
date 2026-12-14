"""레이아웃 저장/로드 / Layout persistence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from local_pixel_office.constants import APP_DATA_DIR, LAYOUT_FILE, LAYOUT_MAX_COLS, LAYOUT_MAX_ROWS
from local_pixel_office.runtime_paths import python_app_root

CURRENT_LAYOUT_REVISION = 2


def _bundled_assets_dir() -> Path:
    """번들 에셋 디렉터리 / Bundled assets (dev tree or .app Resources)."""
    return python_app_root() / "assets"


def _migrate_layout(layout: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """레이아웃 마이그레이션 / Apply layout migrations, return (layout, changed)."""
    revision = int(layout.get("layoutRevision", 0))
    changed = False

    if revision < 2:
        # 회의 테이블 의자 1타일 하단 이동 / Move table chairs down one tile
        for item in layout.get("furniture", []):
            ftype = str(item.get("type", "")).upper()
            if "WOODEN_CHAIR" not in ftype:
                continue
            row = int(item.get("row", 0))
            if row in (15, 17):
                item["row"] = row + 1
                changed = True
        layout["layoutRevision"] = 2
        changed = True

    return layout, changed


def get_bundled_layout_path() -> Path:
    """번들 기본 레이아웃 경로 / Path to bundled default layout."""
    assets = _bundled_assets_dir()
    for name in ("default-layout-1.json", "default-layout.json"):
        bundled = assets / name
        if bundled.exists():
            return bundled
    return assets / "default-layout-1.json"


def load_bundled_layout() -> dict[str, Any] | None:
    """번들 기본 레이아웃 로드 / Load bundled default layout JSON."""
    bundled = get_bundled_layout_path()
    if not bundled.exists():
        return None
    try:
        data = json.loads(bundled.read_text(encoding="utf-8"))
        layout, _ = _migrate_layout(data)
        return layout
    except (json.JSONDecodeError, OSError):
        return None


def is_degenerate_layout(layout: dict[str, Any]) -> bool:
    """빈 스텁 레이아웃 여부 / True when layout is a uniform grid without furniture."""
    furniture = layout.get("furniture")
    if isinstance(furniture, list) and furniture:
        return False
    tiles = layout.get("tiles", [])
    if not tiles:
        return True
    values = {int(t) for t in tiles}
    # 가구 없이 단일 타일만 반복되면 실제 오피스가 아님 / Uniform tiles without furniture
    return len(values) == 1


def read_layout() -> dict[str, Any]:
    """레이아웃 파일 읽기 / Read layout from disk."""
    layout: dict[str, Any] | None = None
    if LAYOUT_FILE.exists():
        try:
            layout = json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            layout = None
    if layout is None:
        bundled = load_bundled_layout()
        if bundled is not None:
            return bundled
        return create_default_layout()

    if is_degenerate_layout(layout):
        healed = load_bundled_layout()
        if healed is not None:
            write_layout(healed)
            return healed

    layout, migrated = _migrate_layout(layout)
    if migrated and LAYOUT_FILE.exists():
        write_layout(layout)
    return layout


def write_layout(layout: dict[str, Any]) -> None:
    """레이아웃 원자적 저장 / Atomically write layout to disk."""
    from local_pixel_office.persistence import ensure_private_dir, write_text_atomically

    ensure_private_dir(APP_DATA_DIR, mode=0o700)
    write_text_atomically(
        LAYOUT_FILE,
        json.dumps(layout, indent=2),
        mode=0o600,
    )


def create_default_layout() -> dict[str, Any]:
    """기본 레이아웃 생성 / Create default layout from bundled assets."""
    bundled = load_bundled_layout()
    if bundled is not None:
        return bundled
    cols, rows = 20, 11
    tiles = [1] * (cols * rows)
    return {
        "version": 1,
        "cols": cols,
        "rows": rows,
        "tiles": tiles,
        "furniture": [],
    }


def export_layout(target: Path, layout: dict[str, Any]) -> None:
    """레이아웃보내기 / Export layout to file."""
    target.write_text(json.dumps(layout, indent=2), encoding="utf-8")


def validate_layout(data: dict[str, Any]) -> None:
    """레이아웃 구조 검증 / Validate layout structure."""
    if data.get("version") != 1:
        raise ValueError("Invalid layout file: version must be 1")
    if "tiles" not in data:
        raise ValueError("Invalid layout file: missing tiles array")
    cols = int(data.get("cols", 0))
    rows = int(data.get("rows", 0))
    if cols <= 0 or rows <= 0:
        raise ValueError("Invalid layout file: cols and rows must be positive")
    if cols > LAYOUT_MAX_COLS or rows > LAYOUT_MAX_ROWS:
        raise ValueError(
            f"Invalid layout file: grid exceeds {LAYOUT_MAX_COLS}x{LAYOUT_MAX_ROWS}"
        )
    tiles = data.get("tiles", [])
    if not isinstance(tiles, list) or len(tiles) != cols * rows:
        raise ValueError("Invalid layout file: tiles length must equal cols * rows")
    furniture = data.get("furniture", [])
    if furniture is not None and not isinstance(furniture, list):
        raise ValueError("Invalid layout file: furniture must be a list")


def import_layout(source: Path) -> dict[str, Any]:
    """레이아웃 가져오기 / Import layout from file."""
    data = json.loads(source.read_text(encoding="utf-8"))
    validate_layout(data)
    layout, _ = _migrate_layout(data)
    write_layout(layout)
    return layout


def reset_to_bundled() -> dict[str, Any]:
    """번들 레이아웃으로 초기화 / Reset to bundled layout."""
    layout = load_bundled_layout()
    if layout is not None:
        write_layout(layout)
        return layout
    layout = create_default_layout()
    write_layout(layout)
    return layout
