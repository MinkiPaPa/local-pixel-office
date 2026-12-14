"""PNG 스프라이트 로더 / PNG sprite loader."""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import md5

from PyQt6.QtGui import QColor, QImage

from local_pixel_office.office.asset_paths import find_asset_file, get_asset_roots
from local_pixel_office.office.constants import CHAR_ROW_HEIGHT_PX, SURFACE_Z_SORT_OFFSET, TILE_SIZE
from local_pixel_office.office.furniture_loader import furniture_loader
from local_pixel_office.office.wall_tiles import wall_tile_store

CHAR_FRAME_COUNT = 7
CHAR_DIRECTION_ROWS = 3


@dataclass
class CatalogEntry:
    """가구 카탈로그 항목 / Furniture catalog entry."""

    id: str
    file: str
    footprint_w: int = 1
    footprint_h: int = 1
    is_desk: bool = False
    category: str = "misc"
    can_place_on_surfaces: bool = False


@dataclass
class SpriteInstance:
    """렌더용 스프라이트 인스턴스 / Sprite instance for rendering."""

    image: QImage
    col: int
    row: int
    z_y: float
    uid: str
    is_placeholder: bool = False
    offset_y: int = 0


class AssetStore:
    """에셋 캐시 / Asset cache singleton."""

    def __init__(self) -> None:
        self._sprites: dict[str, QImage] = {}
        self._catalog: dict[str, CatalogEntry] = {}
        self._floor_tiles: list[QImage] = []
        self._character_sprites: list[list[list[QImage]]] = []
        self._char_frame_w = TILE_SIZE
        self._char_frame_h = CHAR_ROW_HEIGHT_PX
        self._draw_cache: dict[tuple[int, int, bool], QImage] = {}
        self._scaled_cache: dict[tuple[int, int, int], QImage] = {}
        self._loaded = False

    def ensure_loaded(self) -> None:
        """에셋 로드 (1회) / Load assets once."""
        if self._loaded:
            return
        self._load_catalog()
        self._ensure_floors_png()
        self._load_floor_tiles()
        self._load_wall_tiles()
        self._load_character_sprites()
        furniture_loader.ensure_loaded(_png_to_qimage)
        self._merge_furniture_manifest()
        self._loaded = True

    def _merge_furniture_manifest(self) -> None:
        """manifest 가구를 카탈로그에 병합 / Merge manifest furniture into catalog."""
        for asset_id, entry in furniture_loader._entries.items():
            sprite = furniture_loader.get_sprite(asset_id)
            if sprite is None:
                continue
            self._sprites[asset_id] = sprite
            self._catalog[asset_id] = CatalogEntry(
                id=asset_id,
                file=entry.file,
                footprint_w=entry.footprint_w,
                footprint_h=entry.footprint_h,
                is_desk=entry.is_desk,
                category=entry.category,
                can_place_on_surfaces=entry.can_place_on_surfaces,
            )

    def _ensure_floors_png(self) -> None:
        """floors.png 없으면 생성 / Generate floors.png if missing."""
        if find_asset_file("floors.png"):
            return
        try:
            from pathlib import Path

            script = Path(__file__).resolve().parent.parent.parent / "scripts" / "generate_floors.py"
            if script.exists():
                import importlib.util

                spec = importlib.util.spec_from_file_location("generate_floors", script)
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    for root in get_asset_roots():
                        mod.generate_floors_png(root / "floors.png")
                    return
        except (OSError, ImportError, AttributeError):
            pass

    def _load_catalog(self) -> None:
        """가구 카탈로그 로드 / Load furniture catalog."""
        catalog_path = find_asset_file("furniture", "furniture-catalog.json")
        if not catalog_path:
            return
        try:
            data = json.loads(catalog_path.read_text(encoding="utf-8"))
            for item in data.get("assets", []):
                asset_id = str(item.get("id", ""))
                if not asset_id:
                    continue
                self._catalog[asset_id] = CatalogEntry(
                    id=asset_id,
                    file=str(item.get("file", "")),
                    footprint_w=int(item.get("footprintW", 1)),
                    footprint_h=int(item.get("footprintH", 1)),
                    is_desk=bool(item.get("isDesk", False)),
                    category=str(item.get("category", "misc")),
                )
                sprite = self._load_png_file(item.get("file", ""))
                if sprite:
                    self._sprites[asset_id] = sprite
        except (json.JSONDecodeError, OSError):
            pass

    def _load_png_file(self, file_path: str) -> QImage | None:
        """PNG → QImage / Load PNG as QImage."""
        if not file_path:
            return None
        parts = file_path.replace("\\", "/").split("/")
        if parts[0] == "assets":
            parts = parts[1:]
        path = find_asset_file(*parts)
        if not path:
            path = find_asset_file(file_path)
        if not path:
            return None
        return _png_to_qimage(path)

    def _load_wall_tiles(self) -> None:
        """벽 타일시트 로드 (walls.png 우선) / Load wall sheet; prefer full walls.png atlas."""
        # 16x32 x 4x4 시트가 필요 — 개별 wall_0.png(16x16)는 오토타일에 부적합
        # Prefer walls.png (64x128 atlas); skip tiny single-tile PNGs
        path = find_asset_file("walls.png")
        if not path:
            path = find_asset_file("walls", "wall_0.png")
        if not path:
            return
        sheet = _png_to_qimage(path)
        if sheet:
            wall_tile_store.load_from_sheet(sheet)

    def _load_floor_tiles(self) -> None:
        """바닥 타일 로드 (개별 PNG 우선) / Load floor tiles (individual PNGs preferred)."""
        self._floor_tiles = []
        for i in range(9):
            path = find_asset_file("floors", f"floor_{i}.png")
            if path:
                tile = _png_to_qimage(path)
                if tile:
                    self._floor_tiles.append(tile)
        if self._floor_tiles:
            return
        path = find_asset_file("floors.png")
        if not path:
            return
        sheet = _png_to_qimage(path)
        if sheet is None:
            return
        count = max(1, sheet.width() // TILE_SIZE)
        for i in range(min(9, count)):
            tile = sheet.copy(i * TILE_SIZE, 0, TILE_SIZE, TILE_SIZE)
            self._floor_tiles.append(tile)

    def _load_character_sprites(self) -> None:
        """캐릭터 스프라이트 로드 / Load character sprite sheets."""
        for i in range(6):
            path = find_asset_file("characters", f"char_{i}.png")
            directions: list[list[QImage]] = []
            if path:
                sheet = _png_to_qimage(path)
                if sheet:
                    frame_w = max(1, sheet.width() // CHAR_FRAME_COUNT)
                    frame_h = max(1, sheet.height() // CHAR_DIRECTION_ROWS)
                    if i == 0:
                        self._char_frame_w = frame_w
                        self._char_frame_h = frame_h
                    for dir_row in range(CHAR_DIRECTION_ROWS):
                        frames: list[QImage] = []
                        for f in range(CHAR_FRAME_COUNT):
                            x0 = f * frame_w
                            y0 = dir_row * frame_h
                            if x0 + frame_w > sheet.width() or y0 + frame_h > sheet.height():
                                continue
                            frame = sheet.copy(x0, y0, frame_w, frame_h)
                            frames.append(frame)
                        directions.append(frames)
            self._character_sprites.append(directions)

    def get_sprite(self, asset_type: str) -> QImage | None:
        """에셋 타입별 스프라이트 / Get sprite by asset type."""
        self.ensure_loaded()
        if asset_type in self._sprites:
            return self._sprites[asset_type]
        sprite = self._load_png_file(f"furniture/{asset_type}.png")
        if sprite:
            self._sprites[asset_type] = sprite
            return sprite
        return None

    def get_catalog_entry(self, asset_type: str) -> CatalogEntry | None:
        """카탈로그 조회 / Get catalog entry."""
        self.ensure_loaded()
        return self._catalog.get(asset_type)

    def get_floor_tile(self, pattern: int) -> QImage | None:
        """바닥 패턴 타일 / Get floor pattern tile."""
        self.ensure_loaded()
        if pattern < 1:
            return None
        idx = pattern - 1
        if idx < len(self._floor_tiles):
            return self._floor_tiles[idx]
        return None

    def get_character_frame(self, palette: int, frame: int, direction: int) -> QImage | None:
        """캐릭터 프레임 / Get character animation frame."""
        self.ensure_loaded()
        if palette < 0 or palette >= len(self._character_sprites):
            return None
        directions = self._character_sprites[palette]
        if not directions:
            return None
        dir_row = max(0, min(len(directions) - 1, direction))
        frames = directions[dir_row]
        if not frames:
            return None
        frame_idx = max(0, min(len(frames) - 1, frame))
        return frames[frame_idx]

    def scale_pixel_art(self, image: QImage, width: int, height: int) -> QImage:
        """정수 배율 우선 픽셀 스케일 / Pixel-perfect scale (integer upscale preferred)."""
        sw, sh = image.width(), image.height()
        if sw > 0 and sh > 0 and width % sw == 0 and height % sh == 0:
            scale = width // sw
            if scale == height // sh:
                return self.scale_integer(image, scale)
        width = max(1, width)
        height = max(1, height)
        key = (id(image), width, height)
        cached = self._scaled_cache.get(key)
        if cached is not None:
            return cached
        scaled = _scale_manual(image, width, height)
        self._scaled_cache[key] = scaled
        return scaled

    def scale_integer(self, image: QImage, scale: int) -> QImage:
        """정수 배율 확대 (캔버스 fillRect 방식) / Integer upscale like canvas fillRect."""
        if scale <= 1:
            return image
        key = (id(image), scale, -1)
        cached = self._scaled_cache.get(key)
        if cached is not None:
            return cached
        scaled = _scale_integer(image, scale)
        self._scaled_cache[key] = scaled
        return scaled

    def get_character_draw_image(self, frame: QImage, zoom: int, flip: bool) -> QImage:
        """캐릭터 드로우용 스케일+플립 캐시 / Cached scaled character for drawing."""
        key = (id(frame), zoom, flip)
        cached = self._draw_cache.get(key)
        if cached is not None:
            return cached
        scaled = self.scale_integer(frame, zoom)
        if flip:
            scaled = scaled.mirrored(horizontal=True, vertical=False)
        self._draw_cache[key] = scaled
        return scaled

    def make_placeholder(self, asset_type: str, w: int, h: int) -> QImage:
        """플레이스홀더 스프라이트 생성 / Create procedural placeholder sprite."""
        digest = md5(asset_type.encode()).hexdigest()
        hue = int(digest[:2], 16) % 360
        color = QColor.fromHsv(hue, 120, 180)
        img = QImage(w * TILE_SIZE, h * TILE_SIZE, QImage.Format.Format_ARGB32)
        img.fill(color)
        # 테두리 / Border
        for x in range(img.width()):
            img.setPixelColor(x, 0, QColor(0, 0, 0, 180))
            img.setPixelColor(x, img.height() - 1, QColor(0, 0, 0, 180))
        for y in range(img.height()):
            img.setPixelColor(0, y, QColor(0, 0, 0, 180))
            img.setPixelColor(img.width() - 1, y, QColor(0, 0, 0, 180))
        return img

    def build_furniture_instances(self, layout: dict) -> list[SpriteInstance]:
        """레이아웃 가구 → 렌더 인스턴스 / Build furniture render instances."""
        self.ensure_loaded()
        desk_z_by_tile: dict[str, float] = {}
        pending: list[tuple[dict, str, int, int, int, int, bool, bool]] = []

        for item in layout.get("furniture", []):
            asset_type = str(item.get("type", ""))
            col = int(item.get("col", 0))
            row = int(item.get("row", 0))
            fw, fh = 1, 1
            is_desk = False
            on_surface = False
            entry = self.get_catalog_entry(asset_type)
            if entry:
                fw = entry.footprint_w
                fh = entry.footprint_h
                is_desk = entry.is_desk
                on_surface = entry.can_place_on_surfaces
            if self.get_sprite(asset_type) is None:
                continue
            pending.append((item, asset_type, col, row, fw, fh, is_desk, on_surface))
            if is_desk and not on_surface:
                z_y = (row + fh) * TILE_SIZE
                for dr in range(fh):
                    for dc in range(fw):
                        key = f"{col + dc},{row + dr}"
                        desk_z_by_tile[key] = max(desk_z_by_tile.get(key, 0.0), float(z_y))

        instances: list[SpriteInstance] = []
        for item, asset_type, col, row, fw, fh, _is_desk, on_surface in pending:
            sprite = self.get_sprite(asset_type)
            if sprite is None:
                continue
            uid = str(item.get("uid", ""))
            z_y = float((row + fh) * TILE_SIZE)
            if on_surface:
                host_z = 0.0
                for dr in range(fh):
                    for dc in range(fw):
                        host_z = max(host_z, desk_z_by_tile.get(f"{col + dc},{row + dr}", 0.0))
                if host_z > 0:
                    z_y = max(z_y, host_z + SURFACE_Z_SORT_OFFSET)
            instances.append(
                SpriteInstance(image=sprite, col=col, row=row, z_y=z_y, uid=uid, is_placeholder=False)
            )
        instances.sort(key=lambda i: i.z_y)
        return instances

    def build_wall_instances(self, tile_map: list[list[int]]) -> list[SpriteInstance]:
        """벽 오토타일 인스턴스 / Build wall auto-tile instances."""
        self.ensure_loaded()
        walls = wall_tile_store.build_instances(tile_map)
        instances: list[SpriteInstance] = []
        for w in walls:
            instances.append(
                SpriteInstance(
                    image=w.image,
                    col=w.col,
                    row=w.row,
                    z_y=w.z_y,
                    uid=f"wall-{w.col}-{w.row}",
                    offset_y=w.offset_y,
                )
            )
        return instances

    def has_assets(self) -> bool:
        """에셋 존재 여부 / Whether PNG assets were loaded."""
        self.ensure_loaded()
        has_chars = any(
            frames for directions in self._character_sprites for frames in directions if frames
        )
        return bool(
            self._sprites
            or self._floor_tiles
            or wall_tile_store.has_pieces()
            or furniture_loader.has_sprites()
            or has_chars
        )


def _scale_integer(image: QImage, scale: int) -> QImage:
    """픽셀 단위 정수 배율 확대 / Manual integer nearest-neighbor upscale."""
    sw, sh = image.width(), image.height()
    out = QImage(sw * scale, sh * scale, QImage.Format.Format_ARGB32)
    out.fill(QColor(0, 0, 0, 0))
    for y in range(sh):
        for x in range(sw):
            color = image.pixelColor(x, y)
            for dy in range(scale):
                py = y * scale + dy
                for dx in range(scale):
                    out.setPixelColor(x * scale + dx, py, color)
    return out


def _scale_manual(image: QImage, width: int, height: int) -> QImage:
    """임의 크기 최근접 스케일 / Manual nearest-neighbor scale to arbitrary size."""
    sw, sh = image.width(), image.height()
    if sw == 0 or sh == 0:
        return image
    out = QImage(width, height, QImage.Format.Format_ARGB32)
    out.fill(QColor(0, 0, 0, 0))
    for ty in range(height):
        sy = ty * sh // height
        for tx in range(width):
            sx = tx * sw // width
            out.setPixelColor(tx, ty, image.pixelColor(sx, sy))
    return out


def _png_to_qimage(path) -> QImage | None:
    """Pillow로 PNG 로드 / Load PNG via Pillow into QImage."""
    try:
        from PIL import Image

        pil_img = Image.open(path).convert("RGBA")
        data = pil_img.tobytes("raw", "RGBA")
        qimg = QImage(data, pil_img.width, pil_img.height, QImage.Format.Format_RGBA8888)
        return qimg.copy()
    except (OSError, ImportError):
        return None


# 전역 스토어 / Global store
asset_store = AssetStore()
