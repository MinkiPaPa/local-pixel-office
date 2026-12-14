"""타일맵 및 경로 탐색 / Tile map and pathfinding."""

from __future__ import annotations

from collections import deque
from enum import IntEnum
from typing import Any


class TileType(IntEnum):
    """타일 유형 / Tile types."""

    WALL = 0
    FLOOR_1 = 1
    FLOOR_2 = 2
    FLOOR_3 = 3
    FLOOR_4 = 4
    FLOOR_5 = 5
    FLOOR_6 = 6
    FLOOR_7 = 7
    FLOOR_8 = 8
    FLOOR_9 = 9
    VOID = 255
    VOID_LEGACY = FLOOR_8  # 구형 레이아웃에서 8=VOID / Legacy layouts used 8 for VOID


def uses_extended_tiles(layout: dict[str, Any]) -> bool:
    """확장 타일셋(255 VOID, 9바닥) 사용 여부 / Whether layout uses extended tile set."""
    if int(layout.get("layoutRevision", 0)) >= 1:
        return True
    flat = layout.get("tiles", [])
    return any(int(t) == 255 for t in flat)


def normalize_tile(value: int, extended: bool = False) -> int:
    """레이아웃 타일값 정규화 / Normalize layout tile values."""
    if value in (255, int(TileType.VOID)):
        return int(TileType.VOID)
    if value == int(TileType.VOID_LEGACY) and not extended:
        return int(TileType.VOID)
    if value == int(TileType.WALL):
        return int(TileType.WALL)
    if 1 <= value <= 9:
        return value
    return int(TileType.FLOOR_1)


def layout_to_tile_map(layout: dict[str, Any]) -> list[list[int]]:
    """레이아웃 → 2D 타일맵 / Convert flat layout tiles to 2D map."""
    cols = int(layout.get("cols", 20))
    rows = int(layout.get("rows", 11))
    flat = layout.get("tiles", [])
    extended = uses_extended_tiles(layout)
    tile_map: list[list[int]] = []
    for r in range(rows):
        row: list[int] = []
        for c in range(cols):
            idx = r * cols + c
            raw = int(flat[idx]) if idx < len(flat) else int(TileType.FLOOR_1)
            row.append(normalize_tile(raw, extended))
        tile_map.append(row)
    return tile_map


def is_walkable(tile: int, blocked: set[str] | None = None, col: int = 0, row: int = 0) -> bool:
    """이동 가능 타일 여부 / Check if tile is walkable."""
    if tile == TileType.WALL or tile == TileType.VOID:
        return False
    if blocked and f"{col},{row}" in blocked:
        return False
    return True


def get_walkable_tiles(
    tile_map: list[list[int]],
    blocked: set[str] | None = None,
) -> list[tuple[int, int]]:
    """이동 가능 좌표 목록 / List walkable (col, row) coordinates."""
    blocked = blocked or set()
    result: list[tuple[int, int]] = []
    for r, row in enumerate(tile_map):
        for c, tile in enumerate(row):
            if is_walkable(tile, blocked, c, r):
                result.append((c, r))
    return result


def find_path(
    tile_map: list[list[int]],
    start: tuple[int, int],
    goal: tuple[int, int],
    blocked: set[str] | None = None,
) -> list[tuple[int, int]]:
    """BFS 최단 경로 / BFS shortest path between tiles."""
    blocked = blocked or set()
    sc, sr = start
    gc, gr = goal
    if (sc, sr) == (gc, gr):
        return []
    if not (0 <= sr < len(tile_map) and 0 <= sc < len(tile_map[0])):
        return []
    if not (0 <= gr < len(tile_map) and 0 <= gc < len(tile_map[0])):
        return []
    if not is_walkable(tile_map[gr][gc], blocked, gc, gr):
        return []

    key = lambda c, r: f"{c},{r}"  # noqa: E731
    if key(gc, gr) in blocked:
        return []

    queue: deque[tuple[int, int]] = deque([(sc, sr)])
    came_from: dict[str, str | None] = {key(sc, sr): None}
    directions = [(0, 1), (0, -1), (1, 0), (-1, 0)]

    while queue:
        c, r = queue.popleft()
        if (c, r) == (gc, gr):
            break
        for dc, dr in directions:
            nc, nr = c + dc, r + dr
            if not (0 <= nr < len(tile_map) and 0 <= nc < len(tile_map[0])):
                continue
            if not is_walkable(tile_map[nr][nc], blocked, nc, nr):
                continue
            nk = key(nc, nr)
            if nk in blocked or nk in came_from:
                continue
            came_from[nk] = key(c, r)
            queue.append((nc, nr))

    gk = key(gc, gr)
    if gk not in came_from:
        return []

    path: list[tuple[int, int]] = []
    cur: str | None = gk
    while cur and cur != key(sc, sr):
        parts = cur.split(",")
        path.append((int(parts[0]), int(parts[1])))
        cur = came_from[cur]
    path.reverse()
    return path
