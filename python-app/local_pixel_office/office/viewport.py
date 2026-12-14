"""오피스 뷰포트 맞춤 계산 / Office viewport fit helpers."""

from __future__ import annotations

from local_pixel_office.office.constants import (
    OFFICE_VIEW_HORIZONTAL_MARGIN_PX,
    TILE_SIZE,
    ZOOM_MAX,
    ZOOM_MIN,
)


def compute_fit_zoom(
    viewport_width: int,
    viewport_height: int,
    content_width: int,
    content_height: int,
    *,
    horizontal_margin_px: int = OFFICE_VIEW_HORIZONTAL_MARGIN_PX,
) -> int:
    """뷰포트에 맞는 정수 줌 / Integer zoom that fits content inside the viewport."""
    if content_width <= 0 or content_height <= 0:
        return ZOOM_MIN
    available_w = max(1, viewport_width - horizontal_margin_px * 2)
    available_h = max(1, viewport_height)
    zoom_x = available_w / content_width
    zoom_y = available_h / content_height
    zoom = int(min(zoom_x, zoom_y))
    return max(ZOOM_MIN, min(ZOOM_MAX, zoom))


def compute_content_center_pan(
    cols: int,
    rows: int,
    min_col: int,
    min_row: int,
    max_col: int,
    max_row: int,
    zoom: int,
) -> tuple[float, float]:
    """콘텐츠 중심 패닝 / Pan offsets that center content bbox in the grid."""
    cx = (min_col + max_col + 1) * TILE_SIZE / 2
    cy = (min_row + max_row + 1) * TILE_SIZE / 2
    grid_cx = cols * TILE_SIZE / 2
    grid_cy = rows * TILE_SIZE / 2
    return (grid_cx - cx) * zoom, (grid_cy - cy) * zoom
