"""Office tile_map 단위 테스트 / Unit tests for office tile map helpers."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from local_pixel_office.office.tile_map import (
    TileType,
    find_path,
    get_walkable_tiles,
    is_walkable,
    layout_to_tile_map,
    normalize_tile,
    uses_extended_tiles,
)


class OfficeTileMapTests(unittest.TestCase):
    """타일맵·경로 탐색 / Tile map and pathfinding."""

    def test_normalize_tile_legacy_void(self) -> None:
        """구형 8은 VOID로 정규화 / Legacy 8 becomes VOID when not extended."""
        self.assertEqual(normalize_tile(8, extended=False), int(TileType.VOID))
        self.assertEqual(normalize_tile(8, extended=True), 8)

    def test_uses_extended_tiles_by_revision_or_255(self) -> None:
        """확장 타일셋 감지 / Detect extended tiles via revision or 255."""
        self.assertTrue(uses_extended_tiles({"layoutRevision": 1, "tiles": [1, 1]}))
        self.assertTrue(uses_extended_tiles({"layoutRevision": 0, "tiles": [1, 255]}))
        self.assertFalse(uses_extended_tiles({"layoutRevision": 0, "tiles": [1, 2]}))

    def test_layout_to_tile_map_and_walkable(self) -> None:
        """레이아웃 → 맵·이동 가능 / Layout converts and walkability filters walls."""
        layout = {
            "cols": 3,
            "rows": 2,
            "layoutRevision": 1,
            "tiles": [
                int(TileType.WALL),
                int(TileType.FLOOR_1),
                int(TileType.FLOOR_1),
                int(TileType.FLOOR_1),
                int(TileType.VOID),
                int(TileType.FLOOR_2),
            ],
        }
        tile_map = layout_to_tile_map(layout)
        self.assertEqual(len(tile_map), 2)
        self.assertEqual(len(tile_map[0]), 3)
        self.assertFalse(is_walkable(tile_map[0][0]))
        self.assertTrue(is_walkable(tile_map[0][1]))
        self.assertFalse(is_walkable(tile_map[1][1]))
        walkable = get_walkable_tiles(tile_map)
        self.assertIn((1, 0), walkable)
        self.assertNotIn((0, 0), walkable)

    def test_find_path_around_wall(self) -> None:
        """벽에 막히면 우회 경로 / Pathfinding routes around a wall tile."""
        tile_map = [
            [1, 0, 1],
            [1, 1, 1],
            [1, 1, 1],
        ]
        path = find_path(tile_map, (0, 0), (2, 0))
        self.assertTrue(path)
        self.assertEqual(path[-1], (2, 0))
        self.assertNotIn((1, 0), path)
        self.assertIn((0, 1), path)  # 아래로 우회 / Detour below the wall


if __name__ == "__main__":
    unittest.main()
