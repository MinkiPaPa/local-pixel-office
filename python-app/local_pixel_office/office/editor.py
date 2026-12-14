"""레이아웃 편집 연산 / Layout edit operations."""

from __future__ import annotations

import copy
from enum import Enum
from typing import Any

from local_pixel_office.office.constants import DEFAULT_COLS, DEFAULT_ROWS
from local_pixel_office.office.tile_map import TileType


class EditTool(str, Enum):
    """편집 도구 / Edit tools."""

    SELECT = "select"
    FLOOR = "floor"
    WALL = "wall"
    ERASE = "erase"


MAX_UNDO = 50
DEFAULT_FLOOR_PATTERN = TileType.FLOOR_1


def paint_tile(
    layout: dict[str, Any],
    col: int,
    row: int,
    tile_type: int,
) -> dict[str, Any]:
    """단일 타일 페인트 / Paint a single tile."""
    cols = int(layout.get("cols", DEFAULT_COLS))
    rows = int(layout.get("rows", DEFAULT_ROWS))
    if col < 0 or row < 0 or col >= cols or row >= rows:
        return layout
    idx = row * cols + col
    tiles = list(layout.get("tiles", []))
    if idx >= len(tiles):
        return layout
    if tiles[idx] == tile_type:
        return layout
    tiles[idx] = tile_type
    new_layout = copy.deepcopy(layout)
    new_layout["tiles"] = tiles
    return new_layout


class LayoutEditor:
    """Undo/Redo 지원 레이아웃 편집기 / Layout editor with undo/redo."""

    def __init__(self) -> None:
        self.layout: dict[str, Any] = {}
        self.tool = EditTool.SELECT
        self.floor_pattern = int(DEFAULT_FLOOR_PATTERN)
        self.active = False
        self.dirty = False
        self._undo: list[dict[str, Any]] = []
        self._redo: list[dict[str, Any]] = []

    def load(self, layout: dict[str, Any]) -> None:
        """레이아웃 로드 / Load layout."""
        self.layout = copy.deepcopy(layout)
        self._undo.clear()
        self._redo.clear()
        self.dirty = False

    def _push_undo(self) -> None:
        """Undo 스택에 저장 / Push current state to undo stack."""
        self._undo.append(copy.deepcopy(self.layout))
        if len(self._undo) > MAX_UNDO:
            self._undo.pop(0)
        self._redo.clear()

    def apply_tile(self, col: int, row: int) -> bool:
        """현재 도구로 타일 적용 / Apply current tool at tile."""
        if not self.active or self.tool == EditTool.SELECT:
            return False
        if self.tool == EditTool.FLOOR:
            new_type = self.floor_pattern
        elif self.tool == EditTool.WALL:
            new_type = int(TileType.WALL)
        else:
            new_type = int(TileType.VOID)

        updated = paint_tile(self.layout, col, row, new_type)
        if updated is self.layout:
            return False
        self._push_undo()
        self.layout = updated
        self.dirty = True
        return True

    def undo(self) -> bool:
        """실행 취소 / Undo."""
        if not self._undo:
            return False
        self._redo.append(copy.deepcopy(self.layout))
        self.layout = self._undo.pop()
        self.dirty = True
        return True

    def redo(self) -> bool:
        """다시 실행 / Redo."""
        if not self._redo:
            return False
        self._undo.append(copy.deepcopy(self.layout))
        self.layout = self._redo.pop()
        self.dirty = True
        return True

    def reset_dirty(self) -> None:
        """저장 후 dirty 해제 / Clear dirty flag after save."""
        self.dirty = False

    def can_undo(self) -> bool:
        """Undo 가능 여부 / Whether undo is available."""
        return bool(self._undo)

    def can_redo(self) -> bool:
        """Redo 가능 여부 / Whether redo is available."""
        return bool(self._redo)
