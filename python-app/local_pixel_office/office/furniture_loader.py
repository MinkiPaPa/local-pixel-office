"""manifest.json 기반 가구 로더 / Furniture loader from manifest.json folders."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtGui import QImage

from local_pixel_office.office.asset_paths import get_asset_roots


@dataclass
class FurnitureEntry:
    """가구 카탈로그 항목 / Furniture catalog entry."""

    id: str
    folder: Path
    file: str
    footprint_w: int
    footprint_h: int
    is_desk: bool
    category: str
    background_tiles: int = 0
    can_place_on_surfaces: bool = False
    mirror: bool = False
    orientation: str | None = None


class FurnitureManifestLoader:
    """furniture/*/manifest.json 스캔 / Scan furniture manifest folders."""

    def __init__(self) -> None:
        self._entries: dict[str, FurnitureEntry] = {}
        self._sprites: dict[str, QImage] = {}
        self._loaded = False

    def ensure_loaded(self, png_to_qimage) -> None:
        """모든 manifest 로드 / Load all manifests."""
        if self._loaded:
            return
        for root in get_asset_roots():
            furniture_dir = root / "furniture"
            if not furniture_dir.is_dir():
                continue
            for manifest_path in furniture_dir.glob("*/manifest.json"):
                self._load_manifest_file(manifest_path, png_to_qimage)
        self._loaded = True

    def _load_manifest_file(self, manifest_path: Path, png_to_qimage) -> None:
        """단일 manifest 파싱 / Parse one manifest file."""
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        folder = manifest_path.parent
        bg = int(data.get("backgroundTiles", 0))
        on_surface = bool(data.get("canPlaceOnSurfaces", False))
        self._parse_node(
            data, folder, png_to_qimage,
            is_desk=data.get("category") == "desks",
            background_tiles=bg,
            can_place_on_surfaces=on_surface,
        )

    def _parse_node(
        self,
        node: dict,
        folder: Path,
        png_to_qimage,
        is_desk: bool = False,
        background_tiles: int = 0,
        can_place_on_surfaces: bool = False,
    ) -> None:
        """manifest 노드 재귀 파싱 / Recursively parse manifest node."""
        node_type = node.get("type", "asset")
        category = str(node.get("category", "misc"))
        bg = int(node.get("backgroundTiles", background_tiles))
        on_surface = bool(node.get("canPlaceOnSurfaces", can_place_on_surfaces))
        if node_type == "asset":
            asset_id = str(node.get("id", folder.name))
            file_name = str(node.get("file", f"{asset_id}.png"))
            entry = FurnitureEntry(
                id=asset_id,
                folder=folder,
                file=file_name,
                footprint_w=int(node.get("footprintW", 1)),
                footprint_h=int(node.get("footprintH", 1)),
                is_desk=is_desk or category == "desks",
                category=category,
                background_tiles=bg,
                can_place_on_surfaces=on_surface,
                orientation=node.get("orientation"),
            )
            self._entries[asset_id] = entry
            self._load_sprite(entry, png_to_qimage)
            mirror_id = f"{asset_id}:left"
            if node.get("mirrorSide"):
                self._entries[mirror_id] = FurnitureEntry(
                    id=mirror_id,
                    folder=folder,
                    file=file_name,
                    footprint_w=entry.footprint_w,
                    footprint_h=entry.footprint_h,
                    is_desk=entry.is_desk,
                    category=category,
                    background_tiles=entry.background_tiles,
                    can_place_on_surfaces=entry.can_place_on_surfaces,
                    mirror=True,
                    orientation=entry.orientation,
                )
                self._load_sprite(self._entries[mirror_id], png_to_qimage, mirror=True)
            return

        for member in node.get("members", []):
            child_desk = is_desk or member.get("category") == "desks"
            self._parse_node(
                member, folder, png_to_qimage,
                is_desk=child_desk,
                background_tiles=bg,
                can_place_on_surfaces=on_surface,
            )

    def _load_sprite(
        self,
        entry: FurnitureEntry,
        png_to_qimage,
        mirror: bool = False,
    ) -> None:
        """PNG 스프라이트 로드 / Load PNG sprite."""
        path = entry.folder / entry.file
        if not path.exists():
            alt = entry.folder / f"{entry.id}.png"
            path = alt if alt.exists() else path
        if not path.exists():
            return
        image = png_to_qimage(path)
        if image is None:
            return
        if mirror or entry.mirror:
            image = image.mirrored(horizontal=True, vertical=False)
        self._sprites[entry.id] = image

    def get_sprite(self, asset_id: str) -> QImage | None:
        """에셋 ID로 스프라이트 / Get sprite by asset id."""
        return self._sprites.get(asset_id)

    def get_entry(self, asset_id: str) -> FurnitureEntry | None:
        """에셋 메타데이터 / Get entry metadata."""
        return self._entries.get(asset_id)

    def has_sprites(self) -> bool:
        return bool(self._sprites)

    def sprite_count(self) -> int:
        return len(self._sprites)


furniture_loader = FurnitureManifestLoader()
