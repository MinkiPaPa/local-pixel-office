"""가구 이동 차단 타일 / Furniture footprint walkability blocking."""

from __future__ import annotations

from typing import Any

from local_pixel_office.office.asset_loader import asset_store
from local_pixel_office.office.constants import (
    FURNITURE_BLOCK_CATEGORY,
    FURNITURE_BLOCK_PLANT_TYPES,
)
from local_pixel_office.office.furniture_loader import furniture_loader


def tile_key(col: int, row: int) -> str:
    """타일 좌표 키 / Tile coordinate key."""
    return f"{col},{row}"


def _is_desk_or_table(asset_type: str, category: str, is_desk: bool) -> bool:
    """책상·테이블 여부 / Whether furniture is a desk or table."""
    if is_desk or category == FURNITURE_BLOCK_CATEGORY:
        return True
    upper = asset_type.upper()
    if "DESK" in upper or "TABLE" in upper:
        return upper != "COFFEE"
    return False


def _is_plant_pot(asset_type: str) -> bool:
    """화분·식물 여부 / Whether furniture is a floor plant or pot."""
    return asset_type.upper() in FURNITURE_BLOCK_PLANT_TYPES


def _blocks_walking(asset_type: str, category: str, is_desk: bool) -> bool:
    """이동 차단 가구 여부 / Whether furniture footprint blocks walking."""
    if _is_desk_or_table(asset_type, category, is_desk):
        return True
    return _is_plant_pot(asset_type)


def _lookup_furniture_meta(
    asset_type: str,
) -> tuple[int, int, int, str, bool] | None:
    """가구 footprint·카테고리 조회 / Look up furniture footprint and category."""
    asset_store.ensure_loaded()
    entry = furniture_loader.get_entry(asset_type)
    if entry:
        return (
            entry.footprint_w,
            entry.footprint_h,
            entry.background_tiles,
            entry.category,
            entry.is_desk,
        )
    catalog = asset_store.get_catalog_entry(asset_type)
    if catalog:
        return (
            catalog.footprint_w,
            catalog.footprint_h,
            0,
            catalog.category,
            catalog.is_desk,
        )
    return None


def get_furniture_blocked_tiles(layout: dict[str, Any]) -> set[str]:
    """이동 차단 가구 footprint 타일 / Blocked tiles from desks, tables, and potted plants."""
    cols = int(layout.get("cols", 20))
    rows = int(layout.get("rows", 11))
    blocked: set[str] = set()

    for item in layout.get("furniture", []):
        asset_type = str(item.get("type", ""))
        meta = _lookup_furniture_meta(asset_type)
        if meta is None:
            continue
        fw, fh, bg_rows, category, is_desk = meta
        if not _blocks_walking(asset_type, category, is_desk):
            continue

        col = int(item.get("col", 0))
        row = int(item.get("row", 0))
        for dr in range(fh):
            if dr < bg_rows:
                continue
            for dc in range(fw):
                c, r = col + dc, row + dr
                if 0 <= c < cols and 0 <= r < rows:
                    blocked.add(tile_key(c, r))

    return blocked


def blocked_for_character(
    base_blocked: set[str],
    seat_col: int | None,
    seat_row: int | None,
) -> set[str]:
    """캐릭터별 차단 (자기 좌석은 통과) / Per-character blocked set with own seat unblocked."""
    blocked = set(base_blocked)
    if seat_col is not None and seat_row is not None:
        blocked.discard(tile_key(seat_col, seat_row))
    return blocked
