"""오피스 게임 상태 / Office game state."""

from __future__ import annotations

import random
from typing import Any

from local_pixel_office.constants import ZOOM_DEFAULT
from local_pixel_office.mcp.tool_activity import (
    MCP_PROGRESS_ROUND,
    MCP_PROGRESS_SUMMARIZE,
    MCP_PROGRESS_TOOL_DONE,
    short_tool_name,
)
from local_pixel_office.models import AgentStatus
from local_pixel_office.office.characters import (
    Character,
    CharacterState,
    _go_to_seat,
    create_character,
    set_character_active,
    update_character,
)
from local_pixel_office.office.constants import (
    AGENT_WORKSTATION_HOLD_SEC,
    IDLE_BUBBLE_COOLDOWN_MAX_SEC,
    IDLE_BUBBLE_COOLDOWN_MIN_SEC,
    IDLE_BUBBLE_DISPLAY_SEC,
    WANDER_PAUSE_MAX_SEC,
    WANDER_PAUSE_MIN_SEC,
)
from local_pixel_office.office.furniture_blocks import get_furniture_blocked_tiles
from local_pixel_office.office.idle_bubbles import format_bubble_text, pick_idle_message
from local_pixel_office.office.layout import (
    Seat,
    assign_seats_to_agents,
    find_free_seat,
    find_workstation_seat,
    layout_to_seats,
)
from local_pixel_office.office.tile_map import get_walkable_tiles, layout_to_tile_map


class OfficeState:
    """오피스 월드 상태 / Office world state."""

    def __init__(self) -> None:
        self.layout: dict[str, Any] = {}
        self.tile_map: list[list[int]] = []
        self.blocked_tiles: set[str] = set()
        self.seats: dict[str, Seat] = {}
        self.characters: dict[int, Character] = {}
        self.selected_agent_id: int | None = None
        self.camera_col: float = 5.0
        self.camera_row: float = 5.0
        self.zoom: int = ZOOM_DEFAULT

    def load_layout(self, layout: dict[str, Any]) -> None:
        """레이아웃 로드 / Load office layout."""
        self.layout = layout
        self.tile_map = layout_to_tile_map(layout)
        self.blocked_tiles = get_furniture_blocked_tiles(layout)
        self.seats = layout_to_seats(layout)

    @property
    def cols(self) -> int:
        return int(self.layout.get("cols", 20))

    @property
    def rows(self) -> int:
        return int(self.layout.get("rows", 11))

    def sync_agents(
        self,
        agents: dict[int, Any],
        agent_meta: dict[int, dict[str, Any]] | None = None,
    ) -> set[int]:
        """에이전트 목록과 캐릭터 동기화 / Sync characters with agent list."""
        agent_meta = agent_meta or {}
        seat_assignments_changed: set[int] = set()
        agent_seats: dict[int, str | None] = {}
        for aid, agent in agents.items():
            meta = agent_meta.get(aid, {})
            seat_id = getattr(agent, "seat_id", None) or meta.get("seat_id")
            agent_seats[aid] = seat_id

        assign_seats_to_agents(self.seats, agent_seats)

        existing = set(self.characters.keys())
        current = set(agents.keys())

        for removed in existing - current:
            del self.characters[removed]

        for aid in current:
            agent = agents[aid]
            palette = getattr(agent, "palette", 0)
            hue_shift = getattr(agent, "hue_shift", 0)
            seat_id = getattr(agent, "seat_id", None)
            seat = self.seats.get(seat_id) if seat_id else None
            if seat is None:
                seat = find_free_seat(self.seats, prefer_workstation=True)
                if seat:
                    seat.assigned = True
                    if hasattr(agent, "seat_id"):
                        previous_seat = agent.seat_id
                        agent.seat_id = seat.uid
                        if previous_seat != seat.uid:
                            seat_assignments_changed.add(aid)

            if aid not in self.characters:
                self.characters[aid] = create_character(aid, palette, seat, hue_shift)
            else:
                ch = self.characters[aid]
                ch.palette = palette
                ch.hue_shift = hue_shift
                ch.seat_id = seat.uid if seat else None

            self._apply_agent_status(aid, getattr(agent, "status", None))

        return seat_assignments_changed

    def _apply_agent_status(self, agent_id: int, status: Any) -> None:
        """에이전트 상태 → 캐릭터 애니메이션 / Map agent status to character animation."""
        ch = self.characters.get(agent_id)
        if not ch:
            return
        home_seat = self.seats.get(ch.seat_id) if ch.seat_id else None
        status_val = status.value if hasattr(status, "value") else str(status)

        if status_val in (AgentStatus.THINKING.value, AgentStatus.RESPONDING.value):
            ch.workstation_hold_timer = 0.0
            reserved = {
                other.work_seat_id
                for oid, other in self.characters.items()
                if oid != agent_id and other.is_active and other.work_seat_id
            }
            work_seat = find_workstation_seat(
                self.seats,
                ch.tile_col,
                ch.tile_row,
                reserved,
                prefer_uid=ch.seat_id if home_seat and home_seat.is_workstation else None,
            )
            if work_seat is None and home_seat and home_seat.is_workstation:
                work_seat = home_seat
            ch.work_seat_id = work_seat.uid if work_seat else None
            target = work_seat or home_seat
            set_character_active(
                ch,
                True,
                target,
                self.tile_map,
                self.blocked_tiles,
            )
            if status_val == AgentStatus.RESPONDING.value:
                ch.activity_phase = "responding"
                ch.bubble_type = "working"
                ch.bubble_text = None
            else:
                ch.activity_phase = "thinking"
                ch.bubble_type = "thinking"
                ch.bubble_text = None
        elif status_val == AgentStatus.WAITING.value:
            self._begin_workstation_hold(ch)
            set_character_active(ch, False, home_seat)
            ch.bubble_type = "waiting"
            ch.bubble_text = None
        elif status_val == AgentStatus.ERROR.value:
            self._begin_workstation_hold(ch)
            set_character_active(ch, False, home_seat)
            ch.bubble_type = "permission"
            ch.bubble_text = None
        else:
            set_character_active(ch, False, home_seat)
            ch.activity_phase = None
            if ch.bubble_type in ("waiting", "permission"):
                ch.bubble_type = None
                ch.bubble_text = None
            elif ch.workstation_hold_timer <= 0 and ch.bubble_type in (
                "thinking",
                "working",
            ):
                ch.bubble_type = None
                ch.bubble_text = None

    def _begin_workstation_hold(self, ch: Character) -> None:
        """작업 좌석 고정 시작 / Keep character at workstation after task completion."""
        if ch.work_seat_id:
            ch.workstation_hold_timer = AGENT_WORKSTATION_HOLD_SEC

    def _release_workstation_hold(self, ch: Character) -> None:
        """작업 좌석 고정 해제 / Release workstation anchor and return home."""
        home_seat = self.seats.get(ch.seat_id) if ch.seat_id else None
        ch.workstation_hold_timer = 0.0
        ch.work_seat_id = None
        if home_seat and (
            ch.tile_col != home_seat.seat_col or ch.tile_row != home_seat.seat_row
        ):
            _go_to_seat(ch, self.tile_map, home_seat, self.blocked_tiles)
        else:
            ch.state = CharacterState.IDLE
            ch.wander_timer = random.uniform(WANDER_PAUSE_MIN_SEC, WANDER_PAUSE_MAX_SEC)

    def set_agent_mcp_progress(
        self,
        agent_id: int,
        phase: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        """MCP 진행 상태를 캐릭터 애니메이션에 반영 / Reflect MCP progress on character animation only."""
        ch = self.characters.get(agent_id)
        if not ch or not ch.is_active:
            return
        data = payload or {}
        if phase == MCP_PROGRESS_TOOL_DONE:
            tool_name = str(data.get("tool_name", ""))
            if tool_name:
                ch.current_tool = short_tool_name(tool_name)
        elif phase in (MCP_PROGRESS_ROUND, MCP_PROGRESS_SUMMARIZE):
            ch.bubble_type = "thinking"
            ch.bubble_text = None
        self.characters[agent_id] = ch

    def _update_idle_bubble(self, ch: Character, dt: float) -> None:
        """유휴 시 명언·유머 말풍선 / Show quotes or humor when agent is idle."""
        if ch.is_active:
            if ch.bubble_type == "idle":
                ch.bubble_type = None
                ch.bubble_text = None
            return
        if ch.bubble_type in ("waiting", "permission"):
            return

        ch.idle_bubble_timer -= dt
        if ch.bubble_type == "idle":
            if ch.idle_bubble_timer <= 0:
                ch.bubble_type = None
                ch.bubble_text = None
                ch.idle_bubble_timer = random.uniform(
                    IDLE_BUBBLE_COOLDOWN_MIN_SEC,
                    IDLE_BUBBLE_COOLDOWN_MAX_SEC,
                )
            return

        if ch.idle_bubble_timer <= 0:
            ch.bubble_type = "idle"
            ch.bubble_text = format_bubble_text(pick_idle_message())
            ch.idle_bubble_timer = IDLE_BUBBLE_DISPLAY_SEC

    def needs_animation(self) -> bool:
        """활성 애니메이션 필요 여부 / Whether the office needs a fast animation tick."""
        if not self.characters:
            return False
        for ch in self.characters.values():
            if ch.is_active:
                return True
            if ch.state == CharacterState.WALK:
                return True
            if ch.workstation_hold_timer > 0:
                return True
            if ch.bubble_type in ("thinking", "working", "waiting", "permission"):
                return True
            if ch.state == CharacterState.TYPE and ch.is_active:
                return True
        return False

    def update(self, dt: float) -> bool:
        """게임 루프 틱 / Game loop tick. Returns True when visuals changed."""
        before = [
            (
                ch.id,
                ch.x,
                ch.y,
                ch.frame,
                ch.state.value,
                ch.bubble_type,
                ch.bubble_text,
                round(ch.workstation_hold_timer, 2),
            )
            for ch in self.characters.values()
        ]
        walkable = get_walkable_tiles(self.tile_map, self.blocked_tiles)
        for ch in self.characters.values():
            home_seat = self.seats.get(ch.seat_id) if ch.seat_id else None
            work_seat = self.seats.get(ch.work_seat_id) if ch.work_seat_id else None
            if ch.workstation_hold_timer > 0:
                ch.workstation_hold_timer = max(0.0, ch.workstation_hold_timer - dt)
                if ch.workstation_hold_timer <= 0:
                    self._release_workstation_hold(ch)
                    work_seat = None
            anchor_seat = work_seat if (ch.is_active or ch.workstation_hold_timer > 0) else None
            update_character(
                ch,
                dt,
                self.tile_map,
                walkable,
                home_seat,
                self.blocked_tiles,
                anchor_seat,
            )
            self._update_idle_bubble(ch, dt)
        after = [
            (
                ch.id,
                ch.x,
                ch.y,
                ch.frame,
                ch.state.value,
                ch.bubble_type,
                ch.bubble_text,
                round(ch.workstation_hold_timer, 2),
            )
            for ch in self.characters.values()
        ]
        return before != after

    def select_agent(self, agent_id: int | None) -> None:
        """에이전트 선택 / Select agent."""
        self.selected_agent_id = agent_id

    def hit_test_agent(self, world_x: float, world_y: float) -> int | None:
        """클릭 위치의 에이전트 / Hit-test agent at world coordinates."""
        from local_pixel_office.office.constants import TILE_SIZE

        hit_radius = TILE_SIZE * 0.6
        best_id: int | None = None
        best_dist = hit_radius
        for aid, ch in self.characters.items():
            dist = ((ch.x - world_x) ** 2 + (ch.y - world_y) ** 2) ** 0.5
            if dist < best_dist:
                best_dist = dist
                best_id = aid
        return best_id

    def assign_seat(self, agent_id: int, seat_uid: str) -> bool:
        """좌석 재할당 / Reassign agent to seat."""
        seat = self.seats.get(seat_uid)
        if not seat or seat.assigned:
            return False
        ch = self.characters.get(agent_id)
        if not ch:
            return False
        if ch.seat_id and ch.seat_id in self.seats:
            self.seats[ch.seat_id].assigned = False
        seat.assigned = True
        ch.seat_id = seat_uid
        return True

    def hit_test_seat(self, col: int, row: int) -> str | None:
        """타일 위치의 좌석 / Hit-test seat at tile."""
        for uid, seat in self.seats.items():
            if seat.seat_col == col and seat.seat_row == row:
                return uid
        return None

    def set_agent_tool(self, agent_id: int, tool_name: str | None) -> None:
        """에이전트 MCP tool 표시 / Show active MCP tool on character."""
        ch = self.characters.get(agent_id)
        if not ch:
            return
        if tool_name:
            short_name = tool_name.split("__", 1)[-1]
            ch.current_tool = short_name
            if ch.is_active:
                ch.bubble_type = "thinking" if ch.activity_phase != "responding" else "working"
                ch.bubble_text = None
        elif ch.is_active:
            ch.current_tool = "Chat"
            ch.bubble_type = "working" if ch.activity_phase == "responding" else "thinking"
            ch.bubble_text = None
        else:
            ch.current_tool = None
