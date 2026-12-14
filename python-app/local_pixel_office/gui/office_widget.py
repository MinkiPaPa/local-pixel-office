"""오피스 캔버스 위젯 / Office canvas widget."""

from __future__ import annotations

import colorsys

from PyQt6.QtCore import QPoint, QPointF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPolygon,
    QWheelEvent,
)
from PyQt6.QtWidgets import QWidget

from local_pixel_office.office.asset_loader import asset_store
from local_pixel_office.office.characters import Character, CharacterState, Direction
from local_pixel_office.office.constants import (
    BUBBLE_BG_COLOR,
    BUBBLE_BORDER_COLOR,
    BUBBLE_BORDER_WIDTH_PX,
    BUBBLE_FONT_SIZE_PT,
    BUBBLE_GAP_ABOVE_HEAD_PX,
    BUBBLE_PAD_X_PX,
    BUBBLE_PAD_Y_PX,
    BUBBLE_RADIUS_PX,
    BUBBLE_TEXT_COLOR,
    CHARACTER_COLORS,
    CHARACTER_SITTING_OFFSET_PX,
    FALLBACK_FLOOR_COLOR,
    OFFICE_IDLE_TICK_MS,
    OFFICE_TICK_MS,
    SELECTION_MARKER_BASE_SIZE_PX,
    SELECTION_MARKER_BORDER_COLOR,
    SELECTION_MARKER_COLOR,
    SELECTION_MARKER_OFFSET_ABOVE_HEAD_PX,
    TILE_SIZE,
    ZOOM_MAX,
    ZOOM_MIN,
)
from local_pixel_office.office.editor import EditTool, LayoutEditor
from local_pixel_office.office.office_state import OfficeState
from local_pixel_office.office.tile_map import TileType
from local_pixel_office.office.viewport import compute_content_center_pan, compute_fit_zoom


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    hex_color = hex_color.lstrip("#")
    return int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)


def _shift_hue(hex_color: str, degrees: int) -> QColor:
    """색상 회전 / Rotate hue for character diversity."""
    r, g, b = _hex_to_rgb(hex_color)
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    h = (h + degrees / 360.0) % 1.0
    nr, ng, nb = colorsys.hsv_to_rgb(h, s, v)
    return QColor(int(nr * 255), int(ng * 255), int(nb * 255))


def _snap(value: float) -> int:
    """픽셀 정렬 좌표 / Snap to integer pixel coordinate."""
    return int(round(value))


class OfficeWidget(QWidget):
    """픽셀 오피스 렌더링 위젯 / Pixel office rendering widget."""

    agent_clicked = pyqtSignal(int)
    seat_clicked = pyqtSignal(str)
    zoom_changed = pyqtSignal(int)
    layout_edited = pyqtSignal()

    def __init__(
        self,
        office_state: OfficeState,
        editor: LayoutEditor,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.office = office_state
        self.editor = editor
        self.pan_x = 0.0
        self.pan_y = 0.0
        self._dragging = False
        self._painting = False
        self._last_mouse = QPointF()
        self._pending_seat_assign: int | None = None
        self._furniture_cache_key = ""
        self._furniture_instances: list = []
        self._wall_instances: list = []
        self._scene_drawables: list = []
        self._auto_fit_enabled = True
        self._paint_dirty = True
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(OFFICE_TICK_MS)

    def mark_dirty(self) -> None:
        """다음 틱에 강제 다시 그리기 / Request a redraw on the next tick."""
        self._paint_dirty = True
        if not self._timer.isActive():
            self._timer.start(OFFICE_TICK_MS)

    def _on_tick(self) -> None:
        """게임 루프 / Game loop tick with dirty-flag repaint."""
        dirty = self._paint_dirty
        if not self.editor.active:
            interval_sec = self._timer.interval() / 1000.0
            if self.office.update(interval_sec):
                dirty = True
            # 활성 애니메이션이면 30fps, 유휴면 저주기 / Fast tick while animating
            target_ms = (
                OFFICE_TICK_MS
                if self.office.needs_animation()
                else OFFICE_IDLE_TICK_MS
            )
            if self._timer.interval() != target_ms:
                self._timer.setInterval(target_ms)
        if dirty:
            self._paint_dirty = False
            self.update()

    def set_zoom(self, zoom: int) -> None:
        """줌 설정 / Set zoom level."""
        self._auto_fit_enabled = False
        self.office.zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        self.zoom_changed.emit(self.office.zoom)
        self.mark_dirty()
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        """마우스 휠 줌 / Mouse wheel zoom."""
        delta = event.angleDelta().y()
        if delta > 0:
            self.set_zoom(self.office.zoom + 1)
        elif delta < 0:
            self.set_zoom(self.office.zoom - 1)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """마우스 클릭 / Mouse press."""
        if event.button() == Qt.MouseButton.MiddleButton:
            self._dragging = True
            self._last_mouse = event.position()
            return

        if event.button() == Qt.MouseButton.RightButton and self.editor.active:
            self._paint_at_screen(event.position().x(), event.position().y(), EditTool.ERASE)
            self._painting = True
            return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        if self.editor.active and self.editor.tool != EditTool.SELECT:
            self._paint_at_screen(event.position().x(), event.position().y())
            self._painting = True
            return

        wx, wy = self._screen_to_world(event.position().x(), event.position().y())
        agent_id = self.office.hit_test_agent(wx, wy)

        if self._pending_seat_assign is not None:
            col = int(wx // TILE_SIZE)
            row = int(wy // TILE_SIZE)
            seat_uid = self.office.hit_test_seat(col, row)
            if seat_uid:
                self.seat_clicked.emit(seat_uid)
            self._pending_seat_assign = None
            return

        if agent_id is not None:
            self.agent_clicked.emit(agent_id)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """패닝/페인트 드래그 / Pan or paint drag."""
        if self._painting and self.editor.active:
            tool = EditTool.ERASE if event.buttons() & Qt.MouseButton.RightButton else None
            self._paint_at_screen(event.position().x(), event.position().y(), tool)
            return
        if self._dragging:
            dx = event.position().x() - self._last_mouse.x()
            dy = event.position().y() - self._last_mouse.y()
            self.pan_x += dx
            self.pan_y += dy
            self._auto_fit_enabled = False
            self._last_mouse = event.position()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """드래그 종료 / End drag."""
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self._painting = False
        if event.button() == Qt.MouseButton.MiddleButton:
            self._dragging = False

    def _paint_at_screen(
        self,
        sx: float,
        sy: float,
        force_tool: EditTool | None = None,
    ) -> None:
        """스크린 좌표에서 타일 페인트 / Paint tile at screen position."""
        wx, wy = self._screen_to_world(sx, sy)
        col = int(wx // TILE_SIZE)
        row = int(wy // TILE_SIZE)
        if force_tool:
            prev = self.editor.tool
            self.editor.tool = force_tool
            changed = self.editor.apply_tile(col, row)
            self.editor.tool = prev
        else:
            changed = self.editor.apply_tile(col, row)
        if changed:
            self.office.load_layout(self.editor.layout)
            self._furniture_cache_key = ""
            self.layout_edited.emit()
            self.update()

    def start_seat_assign(self, agent_id: int) -> None:
        """좌석 재할당 모드 / Enter seat reassignment mode."""
        self._pending_seat_assign = agent_id
        self.update()

    def clear_seat_assign(self) -> None:
        """좌석 재할당 모드 해제 / Exit seat reassignment mode."""
        self._pending_seat_assign = None
        self.update()

    def _content_bounds(self) -> tuple[int, int, int, int] | None:
        """비-VOID 타일 경계 / Bounding box of non-void tiles."""
        tile_map = self.office.tile_map
        if not tile_map:
            return None
        min_c, min_r = self.office.cols, self.office.rows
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

    def center_at_zoom(self, zoom: int | None = None) -> None:
        """지정 줌으로 콘텐츠 중앙 정렬 / Center office content at a fixed zoom level."""
        bounds = self._content_bounds()
        if bounds is None or self.width() < 50 or self.height() < 50:
            return
        min_c, min_r, max_c, max_r = bounds
        target_zoom = self.office.zoom if zoom is None else zoom
        target_zoom = max(ZOOM_MIN, min(ZOOM_MAX, int(target_zoom)))
        self.office.zoom = target_zoom
        self.pan_x, self.pan_y = compute_content_center_pan(
            self.office.cols,
            self.office.rows,
            min_c,
            min_r,
            max_c,
            max_r,
            target_zoom,
        )
        self.zoom_changed.emit(target_zoom)
        self.update()

    def fit_to_content(self) -> None:
        """패널 크기에 맞게 줌/패닝 / Fit zoom and pan to the office panel."""
        self._auto_fit_enabled = True
        self._apply_viewport_fit()

    def _apply_viewport_fit(self) -> None:
        """좌우 20px 여백 기준 자동 맞춤 / Auto-fit with horizontal viewport margins."""
        bounds = self._content_bounds()
        if bounds is None or self.width() < 50 or self.height() < 50:
            return
        min_c, min_r, max_c, max_r = bounds
        content_w = (max_c - min_c + 1) * TILE_SIZE
        content_h = (max_r - min_r + 1) * TILE_SIZE
        zoom = compute_fit_zoom(self.width(), self.height(), content_w, content_h)
        self.office.zoom = zoom
        self.pan_x, self.pan_y = compute_content_center_pan(
            self.office.cols,
            self.office.rows,
            min_c,
            min_r,
            max_c,
            max_r,
            zoom,
        )
        self.zoom_changed.emit(zoom)
        self.update()

    def _try_auto_fit(self) -> None:
        """위젯 크기 변경 시 자동 맞춤 / Refit office view when the panel is resized."""
        if not self._auto_fit_enabled or self.width() < 200 or self.height() < 150:
            return
        self._apply_viewport_fit()

    def showEvent(self, event) -> None:
        """최초 표시 시 화면 맞춤 / Fit view on first show."""
        super().showEvent(event)
        QTimer.singleShot(0, self._try_auto_fit)

    def resizeEvent(self, event) -> None:
        """리사이즈 시 자동 맞춤 / Refit on resize while auto-fit is enabled."""
        super().resizeEvent(event)
        self._try_auto_fit()

    def _screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        """스크린 → 월드 좌표 / Screen to world coordinates."""
        z = self.office.zoom
        ox = self.width() / 2 + self.pan_x - (self.office.cols * TILE_SIZE * z) / 2
        oy = self.height() / 2 + self.pan_y - (self.office.rows * TILE_SIZE * z) / 2
        wx = (sx - ox) / z
        wy = (sy - oy) / z
        return wx, wy

    def _world_offset(self) -> tuple[float, float]:
        """월드 렌더 오프셋 (픽셀 정렬) / World render offset snapped to pixels."""
        z = self.office.zoom
        ox = _snap(self.width() / 2 + self.pan_x - (self.office.cols * TILE_SIZE * z) / 2)
        oy = _snap(self.height() / 2 + self.pan_y - (self.office.rows * TILE_SIZE * z) / 2)
        return float(ox), float(oy)

    def _refresh_scene_cache(self) -> None:
        """가구/벽 캐시 갱신 / Refresh furniture and wall sprite cache."""
        key = str(id(self.office.layout)) + str(id(self.office.tile_map))
        if key == self._furniture_cache_key:
            return
        self._furniture_cache_key = key
        self._furniture_instances = asset_store.build_furniture_instances(self.office.layout)
        self._wall_instances = asset_store.build_wall_instances(self.office.tile_map)
        self._scene_drawables = sorted(
            self._wall_instances + self._furniture_instances,
            key=lambda i: i.z_y,
        )

    def paintEvent(self, _event: QPaintEvent) -> None:
        """캔버스 렌더링 / Canvas rendering."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.fillRect(self.rect(), QColor("#12131a"))

        z = self.office.zoom
        s = TILE_SIZE * z
        ox, oy = self._world_offset()
        tile_map = self.office.tile_map
        asset_store.ensure_loaded()

        for r, row in enumerate(tile_map):
            for c, tile in enumerate(row):
                if tile == TileType.VOID:
                    continue
                x, y = ox + c * s, oy + r * s
                if tile == TileType.WALL:
                    painter.fillRect(_snap(x), _snap(y), int(s), int(s), QColor("#24283b"))
                else:
                    floor_img = asset_store.get_floor_tile(int(tile))
                    if floor_img:
                        scaled_floor = asset_store.scale_integer(floor_img, z)
                        painter.drawImage(_snap(x), _snap(y), scaled_floor)
                    else:
                        shade = 0.85 + (tile % 7) * 0.02
                        base = QColor(FALLBACK_FLOOR_COLOR)
                        painter.fillRect(
                            int(x),
                            int(y),
                            int(s),
                            int(s),
                            QColor(
                                int(base.red() * shade),
                                int(base.green() * shade),
                                int(base.blue() * shade),
                            ),
                        )

        if self.editor.active:
            for r, row in enumerate(tile_map):
                for c, tile in enumerate(row):
                    if tile == TileType.VOID:
                        x, y = ox + c * s, oy + r * s
                        painter.setPen(QColor(255, 255, 255, 20))
                        painter.drawRect(int(x), int(y), int(s), int(s))

        self._refresh_scene_cache()
        for inst in self._scene_drawables:
            fx = ox + inst.col * s
            fy = oy + inst.row * s + inst.offset_y * z
            if inst.image.width() % TILE_SIZE == 0 and inst.image.height() % TILE_SIZE == 0:
                scaled = asset_store.scale_integer(inst.image, z)
            else:
                fw = max(1, inst.image.width() * z // TILE_SIZE)
                fh = max(1, inst.image.height() * z // TILE_SIZE)
                scaled = asset_store.scale_pixel_art(inst.image, fw, fh)
            painter.drawImage(_snap(fx), _snap(fy), scaled)

        # 야간 톤 오버레이 (가구·바닥을 다크 UI에 맞춤) / Night wash to match Tokyo Night chrome
        painter.fillRect(self.rect(), QColor(12, 14, 28, 72))

        if not self.editor.active and self._pending_seat_assign is not None:
            for seat in self.office.seats.values():
                x = ox + seat.seat_col * s
                y = oy + seat.seat_row * s
                if seat.assigned:
                    continue
                painter.fillRect(int(x), int(y), int(s), int(s), QColor(21, 228, 191, 90))

        for aid, ch in sorted(self.office.characters.items(), key=lambda kv: kv[1].y):
            if not self.editor.active:
                is_selected = aid == self.office.selected_agent_id
                self._draw_character(painter, ch, ox, oy, s, is_selected)

        if self.editor.active:
            painter.setPen(QColor(103, 88, 255, 180))
            painter.drawText(8, 20, "편집 모드 — 좌클릭: 페인트, 우클릭: 지우기")

        painter.end()

    def _draw_selection_marker(
        self,
        painter: QPainter,
        head_cx: int,
        anchor_y: int,
        zoom: int,
    ) -> None:
        """머리 위 선택 마커 / Draw selection chevron above character head."""
        size = max(SELECTION_MARKER_BASE_SIZE_PX, SELECTION_MARKER_BASE_SIZE_PX + zoom)
        half = size // 2
        top_y = anchor_y - size - SELECTION_MARKER_OFFSET_ABOVE_HEAD_PX

        fill = QColor(SELECTION_MARKER_COLOR)
        border = QColor(SELECTION_MARKER_BORDER_COLOR)
        points = QPolygon(
            [
                QPoint(head_cx, top_y + size),
                QPoint(head_cx - half, top_y),
                QPoint(head_cx + half, top_y),
            ]
        )
        painter.setBrush(fill)
        painter.setPen(border)
        painter.drawPolygon(points)

        stem_w = max(2, size // 4)
        stem_h = max(3, size // 3)
        painter.fillRect(
            head_cx - stem_w // 2,
            top_y + size - 1,
            stem_w,
            stem_h,
            fill,
        )

    def _draw_character(
        self,
        painter: QPainter,
        ch: Character,
        ox: float,
        oy: float,
        _s: float,
        is_selected: bool = False,
    ) -> None:
        """캐릭터 스프라이트 / Draw character sprite (bottom-center anchor)."""
        if ch.state == CharacterState.TYPE:
            frame = 3 + (ch.frame % 2)
        elif ch.state == CharacterState.WALK:
            frame = ch.frame % 3
        else:
            frame = 1

        dir_row = 0
        flip = False
        if ch.dir == Direction.UP:
            dir_row = 1
        elif ch.dir in (Direction.LEFT, Direction.RIGHT):
            dir_row = 2
            flip = ch.dir == Direction.LEFT

        sprite = asset_store.get_character_frame(ch.palette, frame, dir_row)
        z = self.office.zoom
        sitting = CHARACTER_SITTING_OFFSET_PX if ch.state == CharacterState.TYPE else 0
        # 서브픽셀 제거: 화면 정수 좌표 보장 / Snap world pos so screen coords are integers
        world_x = round(ch.x * z) / z
        world_y = round((ch.y + sitting) * z) / z

        if sprite:
            scaled = asset_store.get_character_draw_image(sprite, z, flip)
            sw, sh = scaled.width(), scaled.height()
            draw_x = round(ox + world_x * z - sw / 2)
            draw_y = round(oy + world_y * z - sh)
            painter.drawImage(draw_x, draw_y, scaled)
        else:
            sw = TILE_SIZE * z
            sh = int(TILE_SIZE * 1.5 * z)
            draw_x = round(ox + world_x * z - sw / 2)
            draw_y = round(oy + world_y * z - sh)
            self._draw_fallback_character(painter, ch, draw_x, draw_y, float(sw), is_selected)
            return

        if ch.bubble_type:
            bubble_top = self._draw_bubble(
                painter,
                draw_x + sw // 2,
                draw_y - 8,
                ch.bubble_type,
                ch.bubble_text,
                z,
            )
        else:
            bubble_top = None

        if is_selected:
            marker_anchor = draw_y - SELECTION_MARKER_OFFSET_ABOVE_HEAD_PX
            if bubble_top is not None:
                marker_anchor = bubble_top - SELECTION_MARKER_OFFSET_ABOVE_HEAD_PX
            self._draw_selection_marker(
                painter,
                draw_x + sw // 2,
                marker_anchor,
                z,
            )

    def _draw_fallback_character(
        self,
        painter: QPainter,
        ch: Character,
        cx: int,
        cy: int,
        s: float,
        is_selected: bool = False,
    ) -> None:
        """PNG 없을 때 픽셀 캐릭터 / Fallback pixel character."""
        base_color = CHARACTER_COLORS[ch.palette % len(CHARACTER_COLORS)]
        color = _shift_hue(base_color, ch.hue_shift) if ch.hue_shift else QColor(base_color)
        body_w = max(4, int(s * 0.5))
        body_h = max(6, int(s * 0.55))
        bx = cx + (int(s) - body_w) // 2
        by = cy + int(s) - body_h
        painter.fillRect(bx, by, body_w, body_h, color)
        head = max(4, int(s * 0.35))
        hx = cx + (int(s) - head) // 2
        hy = int(by - head + 2)
        painter.fillRect(hx, hy, head, head, color.lighter(115))
        if ch.state == CharacterState.TYPE and ch.is_active:
            arm_y = by + body_h // 3
            offset = 2 if ch.frame == 0 else -2
            painter.fillRect(bx - 2, arm_y + offset, 3, 4, color.darker(120))
            painter.fillRect(bx + body_w - 1, arm_y - offset, 3, 4, color.darker(120))
        bubble_top = None
        if ch.bubble_type:
            bubble_top = self._draw_bubble(
                painter,
                int(cx + s / 2),
                int(hy - 8),
                ch.bubble_type,
                ch.bubble_text,
                self.office.zoom,
            )

        if is_selected:
            marker_anchor = hy - SELECTION_MARKER_OFFSET_ABOVE_HEAD_PX
            if bubble_top is not None:
                marker_anchor = bubble_top - SELECTION_MARKER_OFFSET_ABOVE_HEAD_PX
            self._draw_selection_marker(
                painter,
                int(cx + s / 2),
                marker_anchor,
                self.office.zoom,
            )

    def _draw_bubble(
        self,
        painter: QPainter,
        cx: int,
        cy: int,
        bubble_type: str,
        bubble_text: str | None = None,
        zoom: int = 2,
    ) -> int:
        """말풍선 / Speech bubble. Returns top Y of bubble for selection marker."""
        painter.save()
        try:
            if bubble_type == "idle" and bubble_text:
                return self._draw_text_bubble(painter, cx, cy, bubble_text, zoom)
            if bubble_type == "thinking":
                painter.setBrush(QColor("#FFB347"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(cx - 10, cy - 10, 20, 14)
                painter.setPen(QColor(BUBBLE_BG_COLOR))
                painter.drawText(cx - 8, cy + 2, "...")
                return cy - 10
            if bubble_type == "working":
                painter.setBrush(QColor("#15E4BF"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(cx - 10, cy - 10, 20, 14)
                painter.setPen(QColor(BUBBLE_BG_COLOR))
                painter.drawText(cx - 8, cy + 2, "...")
                return cy - 10
            if bubble_type == "waiting":
                painter.setBrush(QColor("#15E4BF"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(cx - 10, cy - 10, 20, 14)
                painter.setPen(QColor(BUBBLE_BG_COLOR))
                painter.drawText(cx - 4, cy + 2, "OK")
            elif bubble_type == "permission":
                painter.setBrush(QColor("#FFB347"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(cx - 10, cy - 10, 20, 14)
                painter.setPen(QColor(BUBBLE_BG_COLOR))
                painter.drawText(cx - 8, cy + 2, "...")
            return cy - 10
        finally:
            painter.restore()

    def _draw_text_bubble(self, painter: QPainter, cx: int, cy: int, text: str, zoom: int) -> int:
        """텍스트 말풍선 / Text speech bubble for idle quotes and humor."""
        font = QFont("Menlo", BUBBLE_FONT_SIZE_PT)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        lines = text.split("\n")
        pad_x, pad_y = BUBBLE_PAD_X_PX, BUBBLE_PAD_Y_PX
        line_h = metrics.height()
        max_line_w = max((metrics.horizontalAdvance(line) for line in lines), default=0)
        width = max_line_w + pad_x * 2
        height = line_h * len(lines) + pad_y * 2
        left = cx - width // 2
        top = cy - height - BUBBLE_GAP_ABOVE_HEAD_PX

        bg = QColor(BUBBLE_BG_COLOR)
        border = QColor(BUBBLE_BORDER_COLOR)
        text_color = QColor(BUBBLE_TEXT_COLOR)

        # 둥근 밝은 말풍선 / Rounded light bubble (matches mock)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(left, top, width, height, BUBBLE_RADIUS_PX, BUBBLE_RADIUS_PX)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(border, BUBBLE_BORDER_WIDTH_PX))
        painter.drawRoundedRect(
            left, top, width - 1, height - 1, BUBBLE_RADIUS_PX, BUBBLE_RADIUS_PX
        )

        painter.setPen(text_color)
        y = top + pad_y + metrics.ascent()
        for line in lines:
            painter.drawText(left + pad_x, y, line)
            y += line_h
        return top
