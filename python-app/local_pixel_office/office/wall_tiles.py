"""벽 오토타일 / Wall auto-tiling from walls.png."""

from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtGui import QImage

from local_pixel_office.office.constants import TILE_SIZE
from local_pixel_office.office.tile_map import TileType

WALL_PIECE_W = 16
WALL_PIECE_H = 32
WALL_GRID_COLS = 4
WALL_BITMASK_COUNT = 16


@dataclass
class WallDrawInfo:
    """벽 스프라이트 드로우 정보 / Wall sprite draw info."""

    image: QImage
    col: int
    row: int
    offset_y: int
    z_y: float


class WallTileStore:
    """walls.png 16조각 저장 / 16 wall pieces from walls.png."""

    def __init__(self) -> None:
        self._pieces: list[QImage] = []

    def load_from_sheet(self, sheet: QImage) -> None:
        """4x4 그리드에서 16조각 추출 / Extract 16 pieces from 4x4 grid."""
        self._pieces.clear()
        for mask in range(WALL_BITMASK_COUNT):
            ox = (mask % WALL_GRID_COLS) * WALL_PIECE_W
            oy = (mask // WALL_GRID_COLS) * WALL_PIECE_H
            piece = sheet.copy(ox, oy, WALL_PIECE_W, WALL_PIECE_H)
            self._pieces.append(piece)

    def has_pieces(self) -> bool:
        return len(self._pieces) == WALL_BITMASK_COUNT

    def _bitmask(self, tile_map: list[list[int]], col: int, row: int) -> int:
        """이웃 벽 타일 비트마스크 / 4-bit neighbor wall bitmask."""
        rows = len(tile_map)
        cols = len(tile_map[0]) if rows else 0
        mask = 0
        if row > 0 and tile_map[row - 1][col] == TileType.WALL:
            mask |= 1
        if col < cols - 1 and tile_map[row][col + 1] == TileType.WALL:
            mask |= 2
        if row < rows - 1 and tile_map[row + 1][col] == TileType.WALL:
            mask |= 4
        if col > 0 and tile_map[row][col - 1] == TileType.WALL:
            mask |= 8
        return mask

    def build_instances(self, tile_map: list[list[int]]) -> list[WallDrawInfo]:
        """벽 타일 렌더 인스턴스 / Build wall render instances."""
        if not self.has_pieces():
            return []
        instances: list[WallDrawInfo] = []
        for r, row in enumerate(tile_map):
            for c, tile in enumerate(row):
                if tile != TileType.WALL:
                    continue
                mask = self._bitmask(tile_map, c, r)
                sprite = self._pieces[mask]
                offset_y = TILE_SIZE - sprite.height()
                instances.append(
                    WallDrawInfo(
                        image=sprite,
                        col=c,
                        row=r,
                        offset_y=offset_y,
                        z_y=(r + 1) * TILE_SIZE,
                    )
                )
        return instances


wall_tile_store = WallTileStore()
