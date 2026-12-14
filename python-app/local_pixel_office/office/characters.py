"""캐릭터 FSM / Character finite state machine."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum

from local_pixel_office.office.constants import (
    IDLE_BUBBLE_INITIAL_DELAY_MAX_SEC,
    TILE_SIZE,
    TYPE_FRAME_DURATION_SEC,
    WALK_FRAME_DURATION_SEC,
    WALK_SPEED_PX_PER_SEC,
    WANDER_MOVES_BEFORE_REST_MAX,
    WANDER_MOVES_BEFORE_REST_MIN,
    WANDER_PAUSE_MAX_SEC,
    WANDER_PAUSE_MIN_SEC,
)
from local_pixel_office.office.layout import Seat
from local_pixel_office.office.tile_map import find_path


class CharacterState(str, Enum):
    """캐릭터 상태 / Character state."""

    IDLE = "idle"
    WALK = "walk"
    TYPE = "type"


class Direction(int, Enum):
    """방향 / Direction."""

    DOWN = 0
    LEFT = 1
    RIGHT = 2
    UP = 3


@dataclass
class Character:
    """오피스 캐릭터 / Office character."""

    id: int
    palette: int = 0
    hue_shift: int = 0
    seat_id: str | None = None
    work_seat_id: str | None = None
    state: CharacterState = CharacterState.TYPE
    dir: Direction = Direction.DOWN
    x: float = float(TILE_SIZE)
    y: float = float(TILE_SIZE)
    tile_col: int = 1
    tile_row: int = 1
    path: list[tuple[int, int]] = field(default_factory=list)
    move_progress: float = 0.0
    is_active: bool = False
    frame: int = 0
    frame_timer: float = 0.0
    wander_timer: float = 0.0
    wander_count: int = 0
    wander_limit: int = 3
    bubble_type: str | None = None  # "waiting" | "permission" | "idle"
    bubble_text: str | None = None
    idle_bubble_timer: float = 0.0
    current_tool: str | None = None
    activity_phase: str | None = None  # thinking | responding
    workstation_hold_timer: float = 0.0


def _tile_center(col: int, row: int) -> tuple[float, float]:
    return col * TILE_SIZE + TILE_SIZE / 2, row * TILE_SIZE + TILE_SIZE / 2


def _direction_between(fc: int, fr: int, tc: int, tr: int) -> Direction:
    dc, dr = tc - fc, tr - fr
    if dc > 0:
        return Direction.RIGHT
    if dc < 0:
        return Direction.LEFT
    if dr > 0:
        return Direction.DOWN
    return Direction.UP


def create_character(
    agent_id: int,
    palette: int,
    seat: Seat | None,
    hue_shift: int = 0,
) -> Character:
    """캐릭터 생성 / Create character at seat or default position."""
    col = seat.seat_col if seat else 1
    row = seat.seat_row if seat else 1
    cx, cy = _tile_center(col, row)
    return Character(
        id=agent_id,
        palette=palette,
        hue_shift=hue_shift,
        seat_id=seat.uid if seat else None,
        x=cx,
        y=cy,
        tile_col=col,
        tile_row=row,
        dir=Direction(seat.facing_dir) if seat else Direction.DOWN,
        wander_limit=random.randint(WANDER_MOVES_BEFORE_REST_MIN, WANDER_MOVES_BEFORE_REST_MAX),
        idle_bubble_timer=random.uniform(2.0, IDLE_BUBBLE_INITIAL_DELAY_MAX_SEC),
    )


def update_character(
    ch: Character,
    dt: float,
    tile_map: list[list[int]],
    walkable: list[tuple[int, int]],
    seat: Seat | None,
    blocked: set[str] | None = None,
    active_seat: Seat | None = None,
) -> None:
    """캐릭터 프레임 업데이트 / Update character for one frame."""
    anchored_at_work = ch.workstation_hold_timer > 0 and active_seat is not None
    target_seat = active_seat if (ch.is_active or anchored_at_work) and active_seat else seat
    ch_blocked = blocked or set()
    if target_seat:
        from local_pixel_office.office.furniture_blocks import blocked_for_character

        ch_blocked = blocked_for_character(
            ch_blocked, target_seat.seat_col, target_seat.seat_row
        )

    ch.frame_timer += dt

    if ch.state == CharacterState.TYPE:
        type_duration = TYPE_FRAME_DURATION_SEC
        if ch.activity_phase == "responding":
            type_duration *= 0.55
        elif ch.activity_phase == "thinking":
            type_duration *= 1.35
        if ch.frame_timer >= type_duration:
            ch.frame_timer -= type_duration
            ch.frame = (ch.frame + 1) % 2
        if not ch.is_active and ch.wander_timer <= 0 and ch.workstation_hold_timer <= 0:
            ch.state = CharacterState.IDLE
            ch.wander_timer = random.uniform(WANDER_PAUSE_MIN_SEC, WANDER_PAUSE_MAX_SEC)
        return

    if ch.state == CharacterState.IDLE:
        if ch.workstation_hold_timer > 0 and target_seat:
            if ch.tile_col != target_seat.seat_col or ch.tile_row != target_seat.seat_row:
                _go_to_seat(ch, tile_map, target_seat, ch_blocked)
            else:
                ch.state = CharacterState.TYPE
                ch.dir = Direction(target_seat.facing_dir)
            return
        ch.wander_timer -= dt
        if ch.wander_timer <= 0 and walkable:
            target = random.choice(walkable)
            path = find_path(tile_map, (ch.tile_col, ch.tile_row), target, ch_blocked)
            if path:
                ch.path = path
                ch.move_progress = 0.0
                ch.state = CharacterState.WALK
                ch.wander_count += 1
            ch.wander_timer = random.uniform(WANDER_PAUSE_MIN_SEC, WANDER_PAUSE_MAX_SEC)
        return

    if ch.state == CharacterState.WALK:
        if ch.frame_timer >= WALK_FRAME_DURATION_SEC:
            ch.frame_timer -= WALK_FRAME_DURATION_SEC
            ch.frame = (ch.frame + 1) % 3
        if not ch.path:
            if ch.is_active and target_seat:
                _go_to_seat(ch, tile_map, target_seat, ch_blocked)
            elif ch.wander_count >= ch.wander_limit and seat:
                ch.wander_count = 0
                ch.wander_limit = random.randint(
                    WANDER_MOVES_BEFORE_REST_MIN, WANDER_MOVES_BEFORE_REST_MAX
                )
                _go_to_seat(ch, tile_map, seat, ch_blocked)
            else:
                ch.state = CharacterState.IDLE
                ch.wander_timer = random.uniform(WANDER_PAUSE_MIN_SEC, WANDER_PAUSE_MAX_SEC)
            return

        # 타일 간 보간 이동 / Interpolate movement between tiles
        next_col, next_row = ch.path[0]
        ch.dir = _direction_between(ch.tile_col, ch.tile_row, next_col, next_row)
        ch.move_progress += (WALK_SPEED_PX_PER_SEC / TILE_SIZE) * dt

        from_x, from_y = _tile_center(ch.tile_col, ch.tile_row)
        to_x, to_y = _tile_center(next_col, next_row)
        t = min(ch.move_progress, 1.0)
        ch.x = from_x + (to_x - from_x) * t
        ch.y = from_y + (to_y - from_y) * t

        if ch.move_progress >= 1.0:
            ch.tile_col, ch.tile_row = next_col, next_row
            ch.x, ch.y = to_x, to_y
            ch.path.pop(0)
            ch.move_progress = 0.0

        if not ch.path:
            if ch.is_active and target_seat:
                ch.state = CharacterState.TYPE
                ch.dir = Direction(target_seat.facing_dir)
            else:
                ch.state = CharacterState.IDLE
                ch.wander_timer = random.uniform(WANDER_PAUSE_MIN_SEC, WANDER_PAUSE_MAX_SEC)


def _go_to_seat(
    ch: Character,
    tile_map: list[list[int]],
    seat: Seat,
    blocked: set[str] | None = None,
) -> None:
    """좌석으로 이동 경로 설정 / Set path to assigned seat."""
    path = find_path(
        tile_map,
        (ch.tile_col, ch.tile_row),
        (seat.seat_col, seat.seat_row),
        blocked,
    )
    if path:
        ch.path = path
        ch.move_progress = 0.0
        ch.state = CharacterState.WALK
    else:
        ch.state = CharacterState.TYPE
        ch.dir = Direction(seat.facing_dir)


def set_character_active(
    ch: Character,
    active: bool,
    seat: Seat | None,
    tile_map: list[list[int]] | None = None,
    blocked: set[str] | None = None,
) -> None:
    """에이전트 활동 상태 반영 / Reflect agent activity on character."""
    ch.is_active = active
    ch.current_tool = "Chat" if active else None
    if not active:
        ch.activity_phase = None
        if ch.workstation_hold_timer <= 0:
            ch.work_seat_id = None
        return
    if seat is None:
        return
    at_seat = ch.tile_col == seat.seat_col and ch.tile_row == seat.seat_row
    if at_seat:
        ch.state = CharacterState.TYPE
        ch.dir = Direction(seat.facing_dir)
        ch.path = []
        return
    if tile_map is not None:
        _go_to_seat(ch, tile_map, seat, blocked)
    elif ch.state != CharacterState.WALK:
        ch.state = CharacterState.TYPE
        ch.dir = Direction(seat.facing_dir)
