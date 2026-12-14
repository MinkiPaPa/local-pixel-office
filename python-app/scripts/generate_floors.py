#!/usr/bin/env python3
"""floors.png 생성 (7패턴 x 16px) / Generate floors.png for office floor tiles."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

TILE = 16
PATTERNS = 7


def _pattern_pixels(index: int) -> list[list[tuple[int, int, int, int]]]:
    """패턴별 16x16 RGBA 픽셀 / Build 16x16 RGBA pixels per pattern."""
    base = 140 + index * 6
    grid: list[list[tuple[int, int, int, int]]] = []
    for y in range(TILE):
        row: list[tuple[int, int, int, int]] = []
        for x in range(TILE):
            if index == 0:
                v = base
            elif index == 1:
                v = base + (8 if (x + y) % 2 == 0 else -8)
            elif index == 2:
                v = base + (6 if x % 4 == 0 else -4)
            elif index == 3:
                v = base + (6 if y % 4 == 0 else -4)
            elif index == 4:
                v = base + (10 if (x // 4 + y // 4) % 2 == 0 else -6)
            elif index == 5:
                v = base + (4 if (x * y) % 5 == 0 else 0)
            else:
                v = base + (8 if x in (0, 15) or y in (0, 15) else 0)
            v = max(60, min(220, v))
            row.append((v, v + 4, v + 8, 255))
        grid.append(row)
    return grid


def generate_floors_png(target: Path) -> None:
    """floors.png 저장 / Write floors.png strip."""
    img = Image.new("RGBA", (TILE * PATTERNS, TILE), (0, 0, 0, 0))
    for i in range(PATTERNS):
        pattern = _pattern_pixels(i)
        for y in range(TILE):
            for x in range(TILE):
                img.putpixel((i * TILE + x, y), pattern[y][x])
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target)
    print(f"Wrote {target} ({img.size[0]}x{img.size[1]})")


def main() -> None:
    assets = Path(__file__).resolve().parent.parent / "assets" / "floors.png"
    if not assets.exists():
        generate_floors_png(assets)


if __name__ == "__main__":
    main()
