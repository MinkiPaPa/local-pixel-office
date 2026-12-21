using System;

namespace LocalPixelOffice.Unity
{
    /// <summary>
    /// Python protocol.py의 에이전트 상태 DTO / Agent state DTO matching Python protocol.py.
    /// </summary>
    [Serializable]
    public class AgentStateDto
    {
        public int agent_id;
        public float x;
        public float y;
        public int tile_col;
        public int tile_row;
        public string state;
        public string dir;
        public int palette;
        public int hue_shift;
        public bool is_active;
        public bool is_selected;
        public string seat_id;
        public string bubble_type;
        public string bubble_text;
    }

    /// <summary>
    /// 좌석 정보 DTO / Seat info DTO.
    /// </summary>
    [Serializable]
    public class SeatDto
    {
        public string uid;
        public int col;
        public int row;
        public string facing;
        public bool assigned;
    }

    /// <summary>
    /// 레이아웃 가구 DTO (footprint 포함) / Layout furniture DTO including footprint.
    /// </summary>
    [Serializable]
    public class FurnitureDto
    {
        public string uid;
        public string type;
        public int col;
        public int row;
        public int w;
        public int h;
        public string category;
        public bool on_surface;
    }

    /// <summary>
    /// 오피스 전체 스냅샷 DTO / Full office snapshot DTO.
    /// </summary>
    [Serializable]
    public class OfficeSnapshotDto
    {
        public string type;
        public int cols;
        public int rows;
        public int zoom;
        public int selected_agent_id;
        public AgentStateDto[] agents;
        public SeatDto[] seats;
        // 행 우선 타일맵 (0=벽, 255=빈공간, 그 외=바닥) / Row-major tiles (0=wall, 255=void, else floor)
        public int[] tiles;
        public FurnitureDto[] furniture;
        public string layout_key;
        // 좌석 변경 모드 (좌석 클릭 허용) / Seat-assign mode (accept seat clicks)
        public bool seat_assign_mode;
    }

    /// <summary>
    /// NEON 프롭 규격표 항목 (neon_props.json) / NEON prop spec entry from neon_props.json.
    /// </summary>
    [Serializable]
    public class NeonPropSpec
    {
        public string key;
        public int w;
        public int h;
        public int pivot_x;
        public int pivot_y;
        public bool shadow;
        public bool glow;
    }

    [Serializable]
    public class NeonPropTable
    {
        public NeonPropSpec[] props;
    }
}
