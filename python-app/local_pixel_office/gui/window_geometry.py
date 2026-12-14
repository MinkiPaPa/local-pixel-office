"""메인 윈도우 기본 크기 계산 / Default main window geometry helpers."""

from __future__ import annotations

from typing import Any

from local_pixel_office.constants import (
    WINDOW_DEFAULT_HEIGHT,
    WINDOW_DEFAULT_WIDTH,
    WINDOW_MIN_HEIGHT,
    WINDOW_MIN_WIDTH,
    ZOOM_DEFAULT,
)
from local_pixel_office.office.constants import TILE_SIZE
from local_pixel_office.office.tile_map import TileType, layout_to_tile_map


def layout_content_tile_bounds(layout: dict[str, Any]) -> tuple[int, int, int, int] | None:
    """비-VOID 타일 경계 / Bounding box of non-void tiles in a layout."""
    tile_map = layout_to_tile_map(layout)
    if not tile_map:
        return None
    cols = len(tile_map[0]) if tile_map else 0
    rows = len(tile_map)
    min_c, min_r = cols, rows
    max_c, max_r = 0, 0
    found = False
    for r, row in enumerate(tile_map):
        for c, tile in enumerate(row):
            if tile != TileType.VOID:
                found = True
                min_c = min(min_c, c)
                min_r = min(min_r, r)
                max_c = max(max_c, c)
                max_r = max(max_r, r)
    if not found:
        return None
    return min_c, min_r, max_c, max_r


def layout_content_pixel_size(layout: dict[str, Any]) -> tuple[int, int]:
    """레이아웃 콘텐츠 픽셀 크기 / Content size in pixels at zoom 1."""
    bounds = layout_content_tile_bounds(layout)
    if bounds is None:
        cols = int(layout.get("cols", 20))
        rows = int(layout.get("rows", 11))
        return cols * TILE_SIZE, rows * TILE_SIZE
    min_c, min_r, max_c, max_r = bounds
    return (max_c - min_c + 1) * TILE_SIZE, (max_r - min_r + 1) * TILE_SIZE


def compute_default_window_size(
    layout: dict[str, Any],
    zoom: int = ZOOM_DEFAULT,
) -> tuple[int, int]:
    """기본 창 크기 / Default window size for the reference office layout."""
    _ = layout, zoom
    width = max(WINDOW_MIN_WIDTH, WINDOW_DEFAULT_WIDTH)
    height = max(WINDOW_MIN_HEIGHT, WINDOW_DEFAULT_HEIGHT)
    return width, height
