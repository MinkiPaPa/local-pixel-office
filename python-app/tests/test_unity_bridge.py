"""Unity WebGL 브릿지 및 위젯 단위 테스트 / Unit tests for Unity WebGL bridge and widget."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from local_pixel_office.office.characters import Character
from local_pixel_office.office.layout import Seat
from local_pixel_office.office.office_state import OfficeState
from local_pixel_office.unity_bridge.protocol import (
    build_office_snapshot,
    parse_unity_event,
)
from local_pixel_office.unity_bridge.server import UnityWebGLServer


def test_build_office_snapshot_contains_agents_and_seats() -> None:
    """오피스 스냅샷 직렬화 검증 / Verify office snapshot serialization."""
    office = OfficeState()
    office.characters[1] = Character(
        id=1,
        x=32.0,
        y=48.0,
        tile_col=2,
        tile_row=3,
        palette=2,
    )
    office.seats["seat-1"] = Seat(
        uid="seat-1",
        seat_col=4,
        seat_row=5,
        facing_dir=2,
        assigned=True,
    )
    office.selected_agent_id = 1
    snap = build_office_snapshot(office)

    assert snap["type"] == "office_snapshot"
    assert snap["selected_agent_id"] == 1
    assert len(snap["agents"]) == 1
    agent = snap["agents"][0]
    assert agent["agent_id"] == 1
    assert agent["palette"] == 2
    assert agent["is_selected"] is True
    assert snap["seats"] == [
        {"uid": "seat-1", "col": 4, "row": 5, "facing": "2", "assigned": True}
    ]


def test_build_office_snapshot_contains_tiles_and_furniture() -> None:
    """타일맵·가구 footprint·레이아웃 키 직렬화 검증 / Verify tile map, furniture footprint and layout key."""
    office = OfficeState()
    layout = {
        "version": 1,
        "cols": 3,
        "rows": 2,
        "tiles": [0, 0, 0, 7, 7, 255],
        "furniture": [
            {"uid": "d1", "type": "DESK_FRONT", "col": 0, "row": 1},
            {"uid": "c1", "type": "WOODEN_CHAIR_SIDE:left", "col": 1, "row": 0},
        ],
    }
    office.load_layout(layout)
    snap = build_office_snapshot(office)

    assert snap["tiles"] == [0, 0, 0, 7, 7, 255]
    by_uid = {f["uid"]: f for f in snap["furniture"]}
    assert (by_uid["d1"]["w"], by_uid["d1"]["h"]) == (3, 2)
    assert by_uid["c1"]["type"] == "WOODEN_CHAIR_SIDE:left"
    assert (by_uid["c1"]["w"], by_uid["c1"]["h"]) == (1, 2)
    assert len(snap["layout_key"]) == 16

    # 좌석 변경 모드 플래그 전달 / Seat-assign mode flag is serialized
    assert snap["seat_assign_mode"] is False
    assert build_office_snapshot(office, seat_assign_mode=True)["seat_assign_mode"] is True

    # 에이전트만 바뀌면 레이아웃 키는 유지 / Layout key is stable when only agents change
    office.characters[1] = Character(id=1, x=8.0, y=8.0, tile_col=0, tile_row=0)
    assert build_office_snapshot(office)["layout_key"] == snap["layout_key"]


def test_parse_unity_event_valid_and_invalid() -> None:
    """Unity 이벤트 JSON 파싱 검증 / Verify safe Unity event JSON parsing."""
    ev = parse_unity_event(json.dumps({"type": "agent_clicked", "agent_id": 3}))
    assert ev == {"type": "agent_clicked", "agent_id": 3}

    assert parse_unity_event("") is None
    assert parse_unity_event("not-json") is None
    assert parse_unity_event("{}") is None
    assert parse_unity_event("[]") is None


def test_unity_webgl_server_serves_index_and_br_headers(tmp_path: Path) -> None:
    """로컬 WebGL 서버 정적 서빙 및 압축 헤더 검증 / Verify static serving and .br headers."""
    (tmp_path / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    (tmp_path / "game.wasm.br").write_bytes(b"fake-brotli-wasm")

    server = UnityWebGLServer(tmp_path)
    url = server.start()
    try:
        assert url.startswith("http://127.0.0.1:")
        with urllib.request.urlopen(url, timeout=3) as resp:
            assert resp.status == 200
            assert resp.read().decode("utf-8") == "<html>ok</html>"

        wasm_url = f"http://127.0.0.1:{server.port}/game.wasm.br"
        with urllib.request.urlopen(wasm_url, timeout=3) as resp:
            assert resp.status == 200
            assert resp.headers.get("Content-Encoding") == "br"
            assert resp.headers.get("Content-Type") == "application/wasm"
    finally:
        server.stop()


def test_unity_webgl_server_serves_extra_in_memory_file(tmp_path: Path) -> None:
    """메모리 파일(qwebchannel.js) 서빙 검증 / Verify in-memory extra file serving."""
    (tmp_path / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    server = UnityWebGLServer(
        tmp_path,
        extra_files={"/qwebchannel.js": ("application/javascript", b"var QWebChannel;")},
    )
    server.start()
    try:
        js_url = f"http://127.0.0.1:{server.port}/qwebchannel.js?v=1"
        with urllib.request.urlopen(js_url, timeout=3) as resp:
            assert resp.status == 200
            assert resp.headers.get("Content-Type") == "application/javascript"
            assert resp.read() == b"var QWebChannel;"
    finally:
        server.stop()
