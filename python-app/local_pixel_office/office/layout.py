"""레이아웃 파싱 및 좌석 / Layout parsing and seats."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_pixel_office.office.constants import (
    PC_WORKSTATION_MAX_DISTANCE,
    PC_WORKSTATION_MIN_DISTANCE,
)
from local_pixel_office.office.furniture_loader import FurnitureEntry, furniture_loader


def _is_workstation_seat_furniture(ftype: str) -> bool:
    """작업 좌석으로 연결할 가구 / Furniture types that can pair with a PC."""
    upper = ftype.upper()
    return "CHAIR" in upper or "BENCH" in upper


@dataclass
class Seat:
    """좌석 정보 / Seat assignment."""

    uid: str
    seat_col: int
    seat_row: int
    facing_dir: int = 0  # 0=down, 1=left, 2=right, 3=up
    assigned: bool = False
    is_workstation: bool = False


def _lookup_furniture_entry(ftype: str) -> FurnitureEntry | None:
    """가구 카탈로그 조회 / Look up furniture catalog entry."""
    from local_pixel_office.office.asset_loader import asset_store

    asset_store.ensure_loaded()
    return furniture_loader.get_entry(ftype)


def _resolve_seat_tile(
    ftype: str,
    col: int,
    row: int,
    entry: FurnitureEntry | None,
) -> tuple[int, int]:
    """의자 footprint 기준 좌석 타일 / Seat tile aligned to chair footprint."""
    fw = entry.footprint_w if entry else 1
    fh = entry.footprint_h if entry else 1

    if fh > 1:
        seat_row = row + fh - 1
        seat_col = col + (fw // 2 if fw > 1 else 0)
        return seat_col, seat_row

    if fw > 1:
        return col + fw // 2, row

    return col, row


def _facing_from_furniture(ftype: str, entry: FurnitureEntry | None) -> int:
    """가구 방향 → 좌석 바라보는 방향 / Map furniture orientation to seat facing."""
    upper = ftype.upper()
    if entry and entry.orientation:
        if entry.orientation == "front":
            return 0
        if entry.orientation == "back":
            return 3
        if entry.orientation == "left":
            return 1
        if entry.orientation == "right":
            return 2
        if entry.orientation == "side":
            if ":LEFT" in upper or entry.mirror:
                return 1
            return 2
    if "BACK" in upper:
        return 3
    if "LEFT" in upper or ":LEFT" in upper:
        return 1
    if "RIGHT" in upper:
        return 2
    return 0


def _facing_toward(from_col: int, from_row: int, to_col: int, to_row: int) -> int:
    """대상 타일 방향 / Facing direction toward a target tile."""
    dc = to_col - from_col
    dr = to_row - from_row
    if abs(dc) >= abs(dr):
        if dc < 0:
            return 1
        if dc > 0:
            return 2
        return 3 if dr < 0 else 0
    if dr < 0:
        return 3
    return 0


def _collect_pc_positions(layout: dict[str, Any]) -> list[tuple[int, int, str]]:
    """PC 가구 좌표 목록 / List PC furniture tile positions."""
    positions: list[tuple[int, int, str]] = []
    for item in layout.get("furniture", []):
        ftype = str(item.get("type", "")).upper()
        if "PC" not in ftype:
            continue
        positions.append((int(item.get("col", 0)), int(item.get("row", 0)), ftype))
    return positions


def _score_pc_for_chair(
    seat: Seat,
    pc_col: int,
    pc_row: int,
    pc_type: str,
) -> int | None:
    """의자-PC 적합도 (낮을수록 좋음) / Score chair-to-PC fit (lower is better)."""
    col_diff = abs(seat.seat_col - pc_col)
    row_diff = abs(seat.seat_row - pc_row)
    dist = col_diff + row_diff
    if dist < PC_WORKSTATION_MIN_DISTANCE or dist > PC_WORKSTATION_MAX_DISTANCE:
        return None
    if "PC_SIDE" in pc_type:
        if col_diff != 1 or row_diff > 1:
            return None
    if "PC_FRONT" in pc_type:
        if seat.seat_col != pc_col or seat.seat_row <= pc_row or row_diff > 3:
            return None
    score = dist
    if seat.seat_col == pc_col:
        score -= 4
    if seat.seat_row > pc_row:
        score -= 3
    if "PC_FRONT" in pc_type:
        score -= 3
    if "PC_FRONT" in pc_type and seat.seat_col == pc_col and seat.seat_row > pc_row:
        score -= 5
    if "PC_SIDE" in pc_type and seat.seat_col != pc_col:
        score -= 4
    if "PC_SIDE" in pc_type and row_diff <= 1:
        score -= 6
    if dist == 1 and row_diff <= 1:
        score -= 2
    return score


def _link_seats_to_workstations(layout: dict[str, Any], seats: dict[str, Seat]) -> None:
    """의자 좌석을 가까운 PC와 연결 / Link chair seats to nearby PCs."""
    pcs = _collect_pc_positions(layout)
    if not pcs:
        return
    seat_furniture: dict[str, str] = {}
    for item in layout.get("furniture", []):
        ftype = str(item.get("type", ""))
        if not _is_workstation_seat_furniture(ftype):
            continue
        seat_furniture[str(item.get("uid", ""))] = ftype

    for uid, seat in seats.items():
        if uid not in seat_furniture:
            continue
        best_pc: tuple[int, int] | None = None
        best_score = PC_WORKSTATION_MAX_DISTANCE + 10
        for pc_col, pc_row, pc_type in pcs:
            score = _score_pc_for_chair(seat, pc_col, pc_row, pc_type)
            if score is None or score >= best_score:
                continue
            best_score = score
            best_pc = (pc_col, pc_row)
        if best_pc is not None:
            seat.is_workstation = True
            seat.facing_dir = _facing_toward(seat.seat_col, seat.seat_row, best_pc[0], best_pc[1])


def layout_to_seats(layout: dict[str, Any]) -> dict[str, Seat]:
    """가구에서 좌석 추출 (의자 타입) / Extract seats from chair furniture."""
    seats: dict[str, Seat] = {}
    for item in layout.get("furniture", []):
        ftype_raw = str(item.get("type", ""))
        ftype = ftype_raw.upper()
        is_chair = (
            "CHAIR" in ftype
            or "COUCH" in ftype
            or "SOFA" in ftype
            or "BENCH" in ftype
        )
        if not is_chair:
            continue
        uid = str(item.get("uid", ""))
        col = int(item.get("col", 0))
        row = int(item.get("row", 0))
        entry = _lookup_furniture_entry(ftype_raw)
        seat_col, seat_row = _resolve_seat_tile(ftype_raw, col, row, entry)
        facing = _facing_from_furniture(ftype_raw, entry)
        seats[uid] = Seat(
            uid=uid,
            seat_col=seat_col,
            seat_row=seat_row,
            facing_dir=facing,
        )

    if not seats:
        seats = _create_default_seats(layout)
    _link_seats_to_workstations(layout, seats)
    return seats


def _create_default_seats(layout: dict[str, Any]) -> dict[str, Seat]:
    """카탈로그 없을 때 기본 좌석 생성 / Create fallback seats when no chairs in layout."""
    from local_pixel_office.office.tile_map import is_walkable, layout_to_tile_map

    cols = int(layout.get("cols", 20))
    rows = int(layout.get("rows", 11))
    tile_map = layout_to_tile_map(layout)
    seats: dict[str, Seat] = {}
    # 중앙 영역에 기본 좌석 배치 / Place default seats in center area
    candidates = [
        (cols // 2 - 2, rows // 2),
        (cols // 2, rows // 2),
        (cols // 2 + 2, rows // 2),
        (cols // 2 - 2, rows // 2 + 2),
        (cols // 2, rows // 2 + 2),
        (cols // 2 + 2, rows // 2 + 2),
    ]
    for i, (c, r) in enumerate(candidates):
        if 0 <= r < rows and 0 <= c < cols and is_walkable(tile_map[r][c], None, c, r):
            uid = f"default-seat-{i}"
            seats[uid] = Seat(uid=uid, seat_col=c, seat_row=r, facing_dir=0)
    return seats


def assign_seats_to_agents(
    seats: dict[str, Seat],
    agent_seats: dict[int, str | None],
) -> None:
    """에이전트별 좌석 할당 반영 / Apply agent seat assignments."""
    for seat in seats.values():
        seat.assigned = False
    for seat_id in agent_seats.values():
        if seat_id and seat_id in seats:
            seats[seat_id].assigned = True


def find_free_seat(
    seats: dict[str, Seat],
    near_col: int | None = None,
    near_row: int | None = None,
    prefer_workstation: bool = False,
) -> Seat | None:
    """빈 좌석 찾기 / Find first unassigned seat."""
    free = [s for s in seats.values() if not s.assigned]
    if not free:
        return None
    if prefer_workstation:
        workstations = [s for s in free if s.is_workstation]
        if workstations:
            free = workstations
    if near_col is None or near_row is None:
        return free[0]
    free.sort(key=lambda s: abs(s.seat_col - near_col) + abs(s.seat_row - near_row))
    return free[0]


def find_workstation_seat(
    seats: dict[str, Seat],
    near_col: int,
    near_row: int,
    reserved: set[str] | None = None,
    prefer_uid: str | None = None,
) -> Seat | None:
    """PC 앞 작업 좌석 찾기 / Find workstation seat in front of a PC."""
    reserved = reserved or set()
    if prefer_uid and prefer_uid in seats:
        seat = seats[prefer_uid]
        if seat.is_workstation and prefer_uid not in reserved:
            return seat
    candidates = [
        s
        for s in seats.values()
        if s.is_workstation and s.uid not in reserved
    ]
    if not candidates:
        return None
    candidates.sort(
        key=lambda s: abs(s.seat_col - near_col) + abs(s.seat_row - near_row)
    )
    return candidates[0]
