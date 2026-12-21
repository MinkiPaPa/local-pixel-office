"""Python-Unity WebGL 동기화 프로토콜 / Python-Unity WebGL sync protocol."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from local_pixel_office.office.office_state import OfficeState


# ---------------------------------------------------------------------------
# 공통 직렬화·파싱 유틸 / Common serialization and parsing helpers
# ---------------------------------------------------------------------------


def _serialize_character(agent_id: int, ch: Any, is_selected: bool) -> dict[str, Any]:
    """캐릭터 상태를 JSON 딕셔너리로 변환 / Convert character state to JSON dict."""
    state_val = ch.state.value if hasattr(ch.state, "value") else str(ch.state)
    dir_val = ch.dir.value if hasattr(ch.dir, "value") else str(ch.dir)
    return {
        "agent_id": int(agent_id),
        "x": float(ch.x),
        "y": float(ch.y),
        "tile_col": int(ch.tile_col),
        "tile_row": int(ch.tile_row),
        "state": state_val,
        "dir": dir_val,
        "palette": int(ch.palette),
        "hue_shift": int(ch.hue_shift),
        "is_active": bool(ch.is_active),
        "is_selected": bool(is_selected),
        "seat_id": ch.seat_id,
        "bubble_type": ch.bubble_type or "",
        "bubble_text": ch.bubble_text or "",
    }


def _serialize_seat(seat_uid: str, seat: Any) -> dict[str, Any]:
    """좌석 정보를 JSON 딕셔너리로 변환 / Convert seat info to JSON dict."""
    raw_facing = getattr(seat, "facing_dir", getattr(seat, "facing", 0))
    facing_val = raw_facing.value if hasattr(raw_facing, "value") else raw_facing
    return {
        "uid": str(seat_uid),
        "col": int(seat.seat_col),
        "row": int(seat.seat_row),
        "facing": str(facing_val),
        "assigned": bool(seat.assigned),
    }


def _flatten_tile_map(office: OfficeState) -> list[int]:
    """2차원 타일맵을 행 우선 1차원 배열로 변환 / Flatten tile map row-major."""
    cols = int(office.cols)
    rows = int(office.rows)
    flat: list[int] = []
    for r in range(rows):
        row_data = office.tile_map[r] if r < len(office.tile_map) else []
        for c in range(cols):
            raw = row_data[c] if c < len(row_data) else 255
            flat.append(int(raw.value if hasattr(raw, "value") else raw))
    return flat


def _serialize_furniture(item: dict[str, Any]) -> dict[str, Any] | None:
    """
    레이아웃 가구 항목을 footprint·카테고리 포함 딕셔너리로 변환.
    Convert a layout furniture item into a dict with footprint and category.
    """
    from local_pixel_office.office.layout import _lookup_furniture_entry

    ftype = str(item.get("type", "")).strip()
    if not ftype:
        return None
    # 회전 변형(":left")은 카탈로그 키에서 제외 / Strip ":left" mirror suffix for lookup
    base_type = ftype.split(":", 1)[0]
    entry = _lookup_furniture_entry(base_type)
    return {
        "uid": str(item.get("uid", "")),
        "type": ftype,
        "col": int(item.get("col", 0)),
        "row": int(item.get("row", 0)),
        "w": int(entry.footprint_w) if entry else 1,
        "h": int(entry.footprint_h) if entry else 1,
        "category": str(entry.category) if entry else "misc",
        "on_surface": bool(entry.can_place_on_surfaces) if entry else False,
    }


def _layout_key(tiles: list[int], furniture: list[dict[str, Any]], cols: int) -> str:
    """레이아웃 변경 감지용 해시 키 / Hash key used by Unity to detect layout changes."""
    payload = json.dumps([cols, tiles, furniture], separators=(",", ":"), sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# 메인 프로토콜 함수 / Main protocol functions
# ---------------------------------------------------------------------------


def build_office_snapshot(office: OfficeState, seat_assign_mode: bool = False) -> dict[str, Any]:
    """
    현재 오피스 전체 상태를 Unity 전송용 스냅샷으로 생성.
    Build a full office state snapshot dictionary for Unity WebGL.
    seat_assign_mode: 좌석 변경 모드 여부 (Unity가 좌석 클릭을 받을지 결정)
    seat_assign_mode: whether Unity should accept seat clicks.
    """
    selected_id = office.selected_agent_id
    agents = [
        _serialize_character(aid, ch, aid == selected_id)
        for aid, ch in sorted(office.characters.items())
    ]
    seats = [
        _serialize_seat(uid, seat)
        for uid, seat in sorted(office.seats.items())
    ]
    # 타일맵과 가구 배치(레이아웃) 직렬화 / Serialize tile map and furniture layout
    tiles = _flatten_tile_map(office)
    furniture = [
        f
        for f in (
            _serialize_furniture(item)
            for item in (office.layout or {}).get("furniture", [])
            if isinstance(item, dict)
        )
        if f is not None
    ]
    return {
        "type": "office_snapshot",
        "cols": int(office.cols),
        "rows": int(office.rows),
        "zoom": int(office.zoom),
        "selected_agent_id": selected_id,
        "agents": agents,
        "seats": seats,
        "tiles": tiles,
        "furniture": furniture,
        "layout_key": _layout_key(tiles, furniture, int(office.cols)),
        "seat_assign_mode": bool(seat_assign_mode),
    }


def parse_unity_event(raw_json: str) -> dict[str, Any] | None:
    """
    Unity에서 전달된 JSON 이벤트 문자열을 안전하게 파싱.
    Safely parse a JSON event string sent from Unity WebGL.
    """
    if not raw_json or not isinstance(raw_json, str):
        return None
    try:
        data = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    event_type = str(data.get("type", "")).strip()
    if not event_type:
        return None
    data["type"] = event_type
    return data
