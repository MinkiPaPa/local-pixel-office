using System.Collections.Generic;
using System.Globalization;
using System.Text;
using UnityEngine;
using UnityEngine.InputSystem;

namespace LocalPixelOffice.Unity
{
    /// <summary>
    /// 아이소메트릭 2.5D 픽셀 오피스 매니저
    /// - Python 타일맵 기반 바닥/벽 생성, 레이아웃 가구를 NEON 프롭으로 매핑, 캐릭터 동기화
    /// Isometric 2.5D pixel office manager:
    /// builds floor/walls from the Python tile map, maps layout furniture to NEON props, syncs agents.
    /// </summary>
    public class IsometricOfficeManager : MonoBehaviour
    {
        [Header("References")]
        public UnityBridgeClient bridgeClient;
        public IsometricCameraController cameraController;

        [Header("Isometric Grid Settings")]
        public float tileWidth = 1.0f;
        public float tileHeight = 0.5f;
        public float moveLerpSpeed = 10.0f;

        // 소품·캐릭터 공통 픽셀 밀도 (1타일 약 0.9m) / Shared pixel density for props and characters (~0.9 m per tile)
        private const float PixelPpu = 30f;
        // 절차적 바닥·벽 텍스처 규격 / Procedural floor & wall texture spec
        private const int TileTexW = 32;
        private const int TileTexH = 16;
        private const float TileTexPpu = 32f;

        private const int WallTallPx = 48;
        private const int WallShortPx = 7;
        private const int FloorSlabPx = 5;
        private const float SurfaceLift = 0.52f;

        private const int TileWall = 0;
        private const int TileVoid = 255;

        private const int OrderFloorBase = -30000;
        private const int OrderBackWall = -20000;
        private const int OrderShadow = -9000;
        private const int OrderMarker = -8000;

        private const int CharFrameCols = 7;
        private const int CharDirRows = 3;

        private Transform _worldRoot;
        private Transform _floorRoot;
        private Transform _furnitureRoot;
        private Transform _agentsRoot;

        private string _builtLayoutKey = "";

        private readonly Dictionary<string, NeonPropSpec> _propSpecs = new Dictionary<string, NeonPropSpec>();
        private readonly Dictionary<string, Sprite> _propSpriteCache = new Dictionary<string, Sprite>();
        private readonly Dictionary<int, Sprite[]> _floorSprites = new Dictionary<int, Sprite[]>();
        private Sprite _wallTallSprite;
        private Sprite _wallShortSprite;
        private Sprite _markerSprite;
        private Sprite _seatMarkerSprite;
        private string _lastBubbleOverlayJson = "";

        // 클릭 판정용 상태 / State used for click hit-testing
        private Transform _seatMarkerRoot;
        private SeatDto[] _seats = new SeatDto[0];
        private bool _seatAssignMode;
        private string _seatMarkerKey = "";
        private Vector2 _pressScreenPos;
        private bool _pressActive;
        private const float ClickMaxDragPixels = 6f;

        private readonly Dictionary<int, Texture2D> _charTextures = new Dictionary<int, Texture2D>();
        private readonly Dictionary<string, Sprite> _charFrameCache = new Dictionary<string, Sprite>();

        private readonly Dictionary<int, AgentVisual> _agents = new Dictionary<int, AgentVisual>();
        private readonly Dictionary<int, Vector3> _targetPositions = new Dictionary<int, Vector3>();

        private class AgentVisual
        {
            public GameObject Root;
            public SpriteRenderer BodyRenderer;
            public SpriteRenderer MarkerRenderer;
            public string BubbleType;
            public string BubbleText;
        }

        /// <summary>
        /// 가구 배치 기준점 종류 / Furniture anchor modes.
        /// </summary>
        private enum AnchorMode
        {
            BottomRow,   // footprint 맨 아래 행 중앙 (의자·화분 등) / Center of footprint's bottom row
            Center,      // footprint 중앙 (책상·테이블) / Footprint center (desks, tables)
            WallFront,   // 북쪽 벽 바로 앞 바닥 / Floor right in front of the north wall
            Surface,     // 테이블 위 (모니터 등) / On top of a table (monitors)
        }

        private struct PropChoice
        {
            public string Key;
            public bool Flip;
            public AnchorMode Mode;
        }

        // -------------------------------------------------------------------
        // 공통 좌표 변환 / Common coordinate helpers
        // -------------------------------------------------------------------

        /// <summary>
        /// 타일 모서리 좌표(col,row)를 아이소메트릭 월드 좌표로 변환
        /// Convert tile-corner coordinates (col, row) to isometric world coordinates.
        /// </summary>
        public Vector3 GridToIso(float col, float row)
        {
            float isoX = (col - row) * (tileWidth * 0.5f);
            float isoY = -(col + row) * (tileHeight * 0.5f);
            return new Vector3(isoX, isoY, 0f);
        }

        /// <summary>
        /// 깊이 정렬 순서 (col+row가 클수록 앞) / Depth sorting order (larger col+row is closer).
        /// </summary>
        private static int DepthOrder(float col, float row)
        {
            return Mathf.RoundToInt((col + row) * 100f);
        }

        private static int TileAt(int[] tiles, int cols, int rows, int c, int r)
        {
            if (tiles == null || c < 0 || r < 0 || c >= cols || r >= rows)
            {
                return TileVoid;
            }
            int idx = r * cols + c;
            return idx < tiles.Length ? tiles[idx] : TileVoid;
        }

        private static bool IsFloor(int tile)
        {
            return tile != TileWall && tile != TileVoid;
        }

        private static Color Hex(string hex)
        {
            return ColorUtility.TryParseHtmlString(hex, out Color c) ? c : Color.magenta;
        }

        // -------------------------------------------------------------------
        // 공통 절차적 스프라이트 생성 / Common procedural sprite builders
        // -------------------------------------------------------------------

        /// <summary>
        /// 아이소 블록(윗면 마름모 + 좌/우 측면) 스프라이트 생성
        /// Build an isometric block sprite (top diamond + left/right faces).
        /// pivotOnTop=true면 윗면 중심이 기준(바닥용), false면 밑면 중심(벽용)
        /// pivotOnTop: top-face center as pivot (floors), else bottom center (walls).
        /// </summary>
        private static Sprite CreateBlockSprite(
            int heightPx, Color top, Color topEdge, Color left, Color right, Color trim, bool pivotOnTop)
        {
            int w = TileTexW;
            int cellH = TileTexH;
            int texH = cellH + heightPx;
            var tex = new Texture2D(w, texH, TextureFormat.RGBA32, false)
            {
                filterMode = FilterMode.Point,
                wrapMode = TextureWrapMode.Clamp,
            };
            float halfW = w * 0.5f;
            float halfH = cellH * 0.5f;
            float topCy = halfH + heightPx;
            var pixels = new Color[w * texH];

            for (int py = 0; py < texH; py++)
            {
                for (int px = 0; px < w; px++)
                {
                    float x = px + 0.5f;
                    float y = py + 0.5f;
                    Color col = Color.clear;

                    // 측면: 아래 모서리선부터 heightPx 만큼 / Side faces: from bottom edge up to heightPx
                    float bottomEdge = x <= halfW ? halfH - x * 0.5f : (x - halfW) * 0.5f;
                    if (heightPx > 0 && y >= bottomEdge && y <= bottomEdge + heightPx)
                    {
                        col = x <= halfW ? left : right;
                        if (trim.a > 0f && y > bottomEdge + heightPx - 1.5f)
                        {
                            col = trim;
                        }
                    }

                    // 윗면 마름모 (이음새 방지용 약간 확장) / Top diamond, slightly enlarged to hide seams
                    float d = Mathf.Abs(x - halfW) / halfW + Mathf.Abs(y - topCy) / halfH;
                    if (d <= 1.04f)
                    {
                        bool upperEdge = y > topCy && d > 0.86f;
                        col = upperEdge ? topEdge : top;
                    }
                    pixels[py * w + px] = col;
                }
            }
            tex.SetPixels(pixels);
            tex.Apply();

            float pivotY = pivotOnTop ? topCy / texH : halfH / texH;
            return Sprite.Create(tex, new Rect(0, 0, w, texH), new Vector2(0.5f, pivotY), TileTexPpu);
        }

        /// <summary>
        /// 선택 표시용 바닥 마름모 테두리 / Floor diamond outline used as a selection marker.
        /// </summary>
        private static Sprite CreateDiamondRingSprite(Color ring)
        {
            var tex = new Texture2D(TileTexW, TileTexH, TextureFormat.RGBA32, false)
            {
                filterMode = FilterMode.Point,
            };
            float halfW = TileTexW * 0.5f;
            float halfH = TileTexH * 0.5f;
            for (int py = 0; py < TileTexH; py++)
            {
                for (int px = 0; px < TileTexW; px++)
                {
                    float d = Mathf.Abs(px + 0.5f - halfW) / halfW + Mathf.Abs(py + 0.5f - halfH) / halfH;
                    tex.SetPixel(px, py, (d <= 0.98f && d >= 0.80f) ? ring : Color.clear);
                }
            }
            tex.Apply();
            return Sprite.Create(tex, new Rect(0, 0, TileTexW, TileTexH), new Vector2(0.5f, 0.5f), TileTexPpu);
        }

        /// <summary>
        /// 타일 종류별 바닥 색 (Tokyo Night 팔레트) / Floor colors per tile type (Tokyo Night palette).
        /// </summary>
        private static void FloorColors(int tileType, out Color a, out Color b)
        {
            switch (tileType)
            {
                case 1: // 라운지 / Lounge
                    a = Hex("#232338"); b = Hex("#26263d"); break;
                case 9: // 카펫 존 / Carpet zone
                    a = Hex("#2b2244"); b = Hex("#2e2549"); break;
                case 7: // 업무 공간 / Work area
                    a = Hex("#1d2131"); b = Hex("#202436"); break;
                default:
                    a = Hex("#1f2233"); b = Hex("#222538"); break;
            }
        }

        private Sprite GetFloorSprite(int tileType, int c, int r)
        {
            if (!_floorSprites.TryGetValue(tileType, out Sprite[] pair))
            {
                FloorColors(tileType, out Color a, out Color b);
                Color sideL = Hex("#13151e");
                Color sideR = Hex("#181a26");
                pair = new Sprite[2];
                pair[0] = CreateBlockSprite(FloorSlabPx, a, Color.Lerp(a, Color.white, 0.06f), sideL, sideR, Color.clear, true);
                pair[1] = CreateBlockSprite(FloorSlabPx, b, Color.Lerp(b, Color.white, 0.06f), sideL, sideR, Color.clear, true);
                _floorSprites[tileType] = pair;
            }
            return pair[(c + r) & 1];
        }

        // -------------------------------------------------------------------
        // 공통 리소스 로더 / Common resource loaders
        // -------------------------------------------------------------------

        private void LoadPropSpecs()
        {
            var json = Resources.Load<TextAsset>("PixelOffice/neon_props/neon_props");
            if (json == null)
            {
                Debug.LogWarning("[IsometricOfficeManager] neon_props.json not found");
                return;
            }
            var table = JsonUtility.FromJson<NeonPropTable>(json.text);
            if (table?.props == null)
            {
                return;
            }
            foreach (var spec in table.props)
            {
                _propSpecs[spec.key] = spec;
            }
        }

        /// <summary>
        /// NEON 프롭 스프라이트 로드 (manifest 피벗 = 바닥 접지점)
        /// Load a NEON prop sprite using the manifest pivot (floor contact point).
        /// suffix: "" | "_shadow" | "_glow"
        /// </summary>
        private Sprite GetPropSprite(string key, string suffix)
        {
            string cacheKey = key + suffix;
            if (_propSpriteCache.TryGetValue(cacheKey, out Sprite cached))
            {
                return cached;
            }
            Sprite sprite = null;
            if (_propSpecs.TryGetValue(key, out NeonPropSpec spec))
            {
                var tex = Resources.Load<Texture2D>("PixelOffice/neon_props/" + cacheKey);
                if (tex != null)
                {
                    tex.filterMode = FilterMode.Point;
                    // manifest 피벗은 좌상단 기준 픽셀 / Manifest pivot is in top-left pixel space
                    var pivot = new Vector2(
                        (spec.pivot_x + 0.5f) / tex.width,
                        1f - (spec.pivot_y + 0.5f) / tex.height
                    );
                    sprite = Sprite.Create(tex, new Rect(0, 0, tex.width, tex.height), pivot, PixelPpu);
                }
            }
            _propSpriteCache[cacheKey] = sprite;
            return sprite;
        }

        private Sprite GetCharacterFrameSprite(int palette, int frameIndex, int dirRow)
        {
            int p = Mathf.Abs(palette) % 6;
            int f = Mathf.Clamp(frameIndex, 0, CharFrameCols - 1);
            int d = Mathf.Clamp(dirRow, 0, CharDirRows - 1);
            string key = p + "_" + f + "_" + d;
            if (_charFrameCache.TryGetValue(key, out Sprite cached))
            {
                return cached;
            }

            if (!_charTextures.TryGetValue(p, out Texture2D tex) || tex == null)
            {
                tex = Resources.Load<Texture2D>("PixelOffice/characters/char_" + p);
                if (tex == null)
                {
                    return null;
                }
                tex.filterMode = FilterMode.Point;
                _charTextures[p] = tex;
            }

            int fw = tex.width / CharFrameCols;
            int fh = tex.height / CharDirRows;
            // Unity Texture2D의 Y=0은 하단이므로 행 인덱스 반전 / Flip row for Unity bottom-left origin
            int y = (CharDirRows - 1 - d) * fh;
            // 캐릭터도 소품과 같은 픽셀 밀도 / Characters share the prop pixel density
            Sprite sp = Sprite.Create(tex, new Rect(f * fw, y, fw, fh), new Vector2(0.5f, 0.0f), PixelPpu);
            _charFrameCache[key] = sp;
            return sp;
        }

        // -------------------------------------------------------------------
        // 공통 가구 타입 매핑 / Common furniture type mapping
        // -------------------------------------------------------------------

        /// <summary>
        /// Python 가구 타입 → NEON 프롭 키·좌우반전·기준점 결정.
        /// NEON 스프라이트는 기본이 남쪽(+row, 화면 좌하단)을 향하고, 반전 시 동쪽(+col)을 향함.
        /// Map a Python furniture type to a NEON prop key, flip and anchor.
        /// NEON sprites face south (+row) by default; flipped they face east (+col).
        /// </summary>
        private static bool ResolveProp(FurnitureDto f, out PropChoice choice)
        {
            string upper = (f.type ?? "").ToUpperInvariant();
            bool isLeft = upper.Contains(":LEFT");
            string baseType = upper.Split(':')[0];
            bool isSide = baseType.Contains("SIDE");
            bool isWall = f.category == "wall";
            choice = new PropChoice { Key = null, Flip = false, Mode = AnchorMode.BottomRow };

            if (baseType == "COFFEE")
            {
                return false; // 머그컵은 생략 / Skip tiny mug
            }
            if (baseType.StartsWith("PC"))
            {
                choice.Key = "monitor";
                choice.Flip = isSide && isLeft;
                choice.Mode = AnchorMode.Surface;
            }
            else if (baseType.StartsWith("DESK"))
            {
                choice.Key = "workstation";
                choice.Flip = isSide;
                choice.Mode = AnchorMode.Center;
            }
            else if (baseType == "COFFEE_TABLE" || baseType == "SMALL_TABLE_FRONT")
            {
                choice.Key = "coffee_table";
                choice.Mode = AnchorMode.Center;
            }
            else if (baseType == "SMALL_TABLE_SIDE")
            {
                choice.Key = "side_table";
                choice.Mode = AnchorMode.Center;
            }
            else if (baseType.StartsWith("TABLE"))
            {
                choice.Key = "meeting_table";
                choice.Flip = f.h > f.w;
                choice.Mode = AnchorMode.Center;
            }
            else if (baseType.Contains("CHAIR"))
            {
                choice.Key = baseType.Contains("ARMCHAIR") ? "armchair" : "office_chair";
                choice.Flip = (isSide && !isLeft) || baseType.Contains("BACK");
            }
            else if (baseType.Contains("BENCH") || baseType.Contains("STOOL"))
            {
                choice.Key = "pouf";
            }
            else if (baseType.StartsWith("SOFA"))
            {
                // 측면 소파는 1인용 암체어로 footprint 일치 / Side sofas use armchairs to match footprint
                choice.Key = isSide ? "armchair" : "lounge_sofa";
                choice.Flip = isSide && !isLeft;
            }
            else if (baseType.Contains("BOOKSHELF"))
            {
                choice.Key = "data_shelf";
                choice.Mode = isWall ? AnchorMode.WallFront : AnchorMode.BottomRow;
            }
            else if (baseType.Contains("PLANT") || baseType.Contains("CACTUS") || baseType.Contains("POT"))
            {
                choice.Key = "planter_box";
                choice.Mode = isWall ? AnchorMode.WallFront : AnchorMode.BottomRow;
            }
            else if (baseType.Contains("LARGE_PAINTING") || baseType.Contains("WHITEBOARD"))
            {
                choice.Key = "glass_board";
                choice.Mode = AnchorMode.WallFront;
            }
            else if (baseType == "SMALL_PAINTING_2")
            {
                choice.Key = "neon_sign_amber";
                choice.Mode = AnchorMode.WallFront;
            }
            else if (baseType.Contains("PAINTING"))
            {
                choice.Key = "neon_sign";
                choice.Mode = AnchorMode.WallFront;
            }
            else if (baseType.Contains("CLOCK"))
            {
                choice.Key = "holo_display";
                choice.Mode = AnchorMode.WallFront;
            }
            else if (baseType.Contains("BIN"))
            {
                choice.Key = "smart_bin";
            }
            else if (baseType.Contains("LAMP"))
            {
                choice.Key = "neon_lamp";
            }
            else if (isWall)
            {
                choice.Key = "neon_sign";
                choice.Mode = AnchorMode.WallFront;
            }
            return choice.Key != null;
        }

        /// <summary>
        /// 기준점 모드에 따른 앵커 좌표(타일 모서리 좌표계) / Anchor point in tile-corner coordinates.
        /// </summary>
        private static Vector2 ComputeAnchor(FurnitureDto f, AnchorMode mode)
        {
            float cx = f.col + f.w * 0.5f;
            switch (mode)
            {
                case AnchorMode.Center:
                    return new Vector2(cx, f.row + f.h * 0.5f);
                case AnchorMode.WallFront:
                    // 벽 타일 바로 아래 행의 안쪽 / Just inside the row below the wall tile
                    return new Vector2(cx, f.row + f.h + 0.3f);
                default:
                    return new Vector2(cx, f.row + f.h - 0.5f);
            }
        }

        // -------------------------------------------------------------------
        // 라이프사이클 / Unity lifecycle
        // -------------------------------------------------------------------

        private void Awake()
        {
            _worldRoot = new GameObject("IsoWorld").transform;
            _worldRoot.SetParent(transform, false);
            _floorRoot = new GameObject("Floors").transform;
            _floorRoot.SetParent(_worldRoot, false);
            _furnitureRoot = new GameObject("Furniture").transform;
            _furnitureRoot.SetParent(_worldRoot, false);
            _agentsRoot = new GameObject("Agents").transform;
            _agentsRoot.SetParent(_worldRoot, false);

            LoadPropSpecs();

            // 벽: 윗면 진한 남색, 측면 2톤, 높은 벽은 시안 네온 몰딩
            // Walls: dark navy top, two-tone faces, cyan neon trim on tall walls
            _wallTallSprite = CreateBlockSprite(
                WallTallPx, Hex("#2f3550"), Hex("#3b4261"), Hex("#1a1d2b"), Hex("#232739"),
                new Color(0.49f, 0.81f, 1f, 0.85f), false);
            _wallShortSprite = CreateBlockSprite(
                WallShortPx, Hex("#2f3550"), Hex("#3b4261"), Hex("#1a1d2b"), Hex("#232739"),
                Color.clear, false);
            _markerSprite = CreateDiamondRingSprite(Hex("#7dcfff"));
            _seatMarkerSprite = CreateDiamondRingSprite(Hex("#73daca"));
            _seatMarkerRoot = new GameObject("SeatMarkers").transform;
            _seatMarkerRoot.SetParent(_worldRoot, false);

#if UNITY_WEBGL && !UNITY_EDITOR
            // 키 입력을 Unity가 가로채지 않게 해서 Qt 채팅 입력창이 받도록 함
            // Don't capture all keyboard input so the Qt chat input keeps receiving keys
            WebGLInput.captureAllKeyboardInput = false;
#endif
        }

        private void OnEnable()
        {
            if (bridgeClient != null)
            {
                bridgeClient.SnapshotReceived += HandleSnapshot;
            }
        }

        private void OnDisable()
        {
            if (bridgeClient != null)
            {
                bridgeClient.SnapshotReceived -= HandleSnapshot;
            }
        }

        private void Update()
        {
            foreach (var kv in _agents)
            {
                if (_targetPositions.TryGetValue(kv.Key, out Vector3 target) && kv.Value.Root != null)
                {
                    kv.Value.Root.transform.position = Vector3.Lerp(
                        kv.Value.Root.transform.position,
                        target,
                        Time.deltaTime * moveLerpSpeed
                    );
                }
            }
            HandlePointerClick();
        }

        private void LateUpdate()
        {
            PushBubblesOverlay();
        }

        // -------------------------------------------------------------------
        // 레이아웃(바닥·벽·가구) 구성 / Layout (floor, walls, furniture) construction
        // -------------------------------------------------------------------

        private static void ClearChildren(Transform root)
        {
            for (int i = root.childCount - 1; i >= 0; i--)
            {
                Destroy(root.GetChild(i).gameObject);
            }
        }

        private SpriteRenderer SpawnSprite(Transform parent, string objName, Sprite sprite, Vector3 pos, int order, bool flip)
        {
            var go = new GameObject(objName);
            go.transform.SetParent(parent, false);
            go.transform.position = pos;
            var sr = go.AddComponent<SpriteRenderer>();
            sr.sprite = sprite;
            sr.sortingOrder = order;
            sr.flipX = flip;
            return sr;
        }

        /// <summary>
        /// 바닥/벽 생성 후 카메라 맞춤용 경계 반환 / Build floor & walls and return bounds for camera fit.
        /// </summary>
        private Bounds BuildTiles(int[] tiles, int cols, int rows)
        {
            ClearChildren(_floorRoot);
            bool hasBounds = false;
            var bounds = new Bounds();

            for (int r = 0; r < rows; r++)
            {
                for (int c = 0; c < cols; c++)
                {
                    int t = TileAt(tiles, cols, rows, c, r);
                    if (t == TileVoid)
                    {
                        continue;
                    }
                    Vector3 center = GridToIso(c + 0.5f, r + 0.5f);
                    float topExtra = 0f;

                    if (t == TileWall)
                    {
                        // 앞쪽(북/서에 바닥이 있는) 벽은 낮게 잘라 내부를 가리지 않음
                        // Walls with floor to the north/west are cut low so they don't hide the room
                        bool front = IsFloor(TileAt(tiles, cols, rows, c - 1, r))
                                     || IsFloor(TileAt(tiles, cols, rows, c, r - 1));
                        Sprite wall = front ? _wallShortSprite : _wallTallSprite;
                        // 뒤쪽 높은 벽은 항상 모든 소품 뒤, 낮은 벽은 깊이 정렬
                        // Tall back walls always sit behind props; low walls use depth sorting
                        int wallOrder = front
                            ? DepthOrder(c + 0.5f, r + 0.5f) + 50
                            : OrderBackWall + c + r;
                        SpawnSprite(_floorRoot, "Wall_" + c + "_" + r, wall, center, wallOrder, false);
                        topExtra = (front ? WallShortPx : WallTallPx) / TileTexPpu;
                    }
                    else
                    {
                        SpawnSprite(_floorRoot, "Floor_" + c + "_" + r, GetFloorSprite(t, c, r), center,
                            OrderFloorBase + c + r, false);
                    }

                    // 타일 네 모서리 + 벽 높이를 경계에 포함 / Include tile corners and wall height in bounds
                    Vector3 n = GridToIso(c, r);
                    Vector3 s = GridToIso(c + 1, r + 1);
                    Vector3 e = GridToIso(c + 1, r);
                    Vector3 w = GridToIso(c, r + 1);
                    var tileBounds = new Bounds(center, Vector3.zero);
                    tileBounds.Encapsulate(n + Vector3.up * topExtra);
                    tileBounds.Encapsulate(s + Vector3.down * (FloorSlabPx / TileTexPpu));
                    tileBounds.Encapsulate(e);
                    tileBounds.Encapsulate(w);
                    if (!hasBounds)
                    {
                        bounds = tileBounds;
                        hasBounds = true;
                    }
                    else
                    {
                        bounds.Encapsulate(tileBounds);
                    }
                }
            }
            return bounds;
        }

        /// <summary>
        /// 레이아웃 가구를 NEON 프롭(본체·그림자·네온광)으로 배치
        /// Place layout furniture as NEON props (body, floor shadow, neon glow).
        /// </summary>
        private void BuildFurniture(FurnitureDto[] furniture)
        {
            ClearChildren(_furnitureRoot);
            if (furniture == null)
            {
                return;
            }

            // 1단계: 테이블류 점유 타일과 정렬 순서 기록 (모니터를 그 위에 올리기 위함)
            // Pass 1: record table tiles and their order so monitors can sit on top
            var surfaceOrder = new Dictionary<long, int>();
            var surfaceKey = new Dictionary<long, string>();
            foreach (var f in furniture)
            {
                if (!ResolveProp(f, out PropChoice ch) || ch.Mode != AnchorMode.Center)
                {
                    continue;
                }
                Vector2 a = ComputeAnchor(f, ch.Mode);
                int order = DepthOrder(a.x, a.y);
                for (int dc = 0; dc < f.w; dc++)
                {
                    for (int dr = 0; dr < f.h; dr++)
                    {
                        long tileKey = ((long)(f.col + dc) << 32) | (uint)(f.row + dr);
                        surfaceOrder[tileKey] = order;
                        surfaceKey[tileKey] = ch.Key;
                    }
                }
            }

            // 2단계: 실제 배치 / Pass 2: spawn props
            foreach (var f in furniture)
            {
                if (!ResolveProp(f, out PropChoice ch))
                {
                    continue;
                }
                Sprite body = GetPropSprite(ch.Key, "");
                if (body == null)
                {
                    continue;
                }

                Vector2 anchor;
                int order;
                float lift = 0f;
                if (ch.Mode == AnchorMode.Surface)
                {
                    long tileKey = ((long)f.col << 32) | (uint)(f.row + f.h - 1);
                    if (surfaceKey.TryGetValue(tileKey, out string under) && under == "workstation")
                    {
                        continue; // 워크스테이션은 모니터 내장 / Workstation already has screens
                    }
                    anchor = ComputeAnchor(f, AnchorMode.BottomRow);
                    order = surfaceOrder.TryGetValue(tileKey, out int tableOrder)
                        ? tableOrder + 10
                        : DepthOrder(anchor.x, anchor.y);
                    lift = surfaceOrder.ContainsKey(tileKey) ? SurfaceLift : 0f;
                }
                else
                {
                    anchor = ComputeAnchor(f, ch.Mode);
                    order = DepthOrder(anchor.x, anchor.y);
                }

                Vector3 pos = GridToIso(anchor.x, anchor.y) + Vector3.up * lift;
                string name = f.type + "_" + f.uid;

                if (lift <= 0f && _propSpecs.TryGetValue(ch.Key, out NeonPropSpec spec))
                {
                    if (spec.shadow)
                    {
                        var shadow = GetPropSprite(ch.Key, "_shadow");
                        if (shadow != null)
                        {
                            SpawnSprite(_furnitureRoot, name + "_shadow", shadow, pos, OrderShadow, ch.Flip);
                        }
                    }
                    if (spec.glow)
                    {
                        var glow = GetPropSprite(ch.Key, "_glow");
                        if (glow != null)
                        {
                            var g = SpawnSprite(_furnitureRoot, name + "_glow", glow, pos, order - 1, ch.Flip);
                            g.color = new Color(1f, 1f, 1f, 0.75f);
                        }
                    }
                }
                SpawnSprite(_furnitureRoot, name, body, pos, order, ch.Flip);
            }
        }

        private void RebuildLayoutIfNeeded(OfficeSnapshotDto snapshot)
        {
            string key = string.IsNullOrEmpty(snapshot.layout_key)
                ? snapshot.cols + "x" + snapshot.rows
                : snapshot.layout_key;
            if (key == _builtLayoutKey || snapshot.cols <= 0 || snapshot.rows <= 0)
            {
                return;
            }
            _builtLayoutKey = key;

            Bounds bounds = BuildTiles(snapshot.tiles, snapshot.cols, snapshot.rows);
            BuildFurniture(snapshot.furniture);

            if (cameraController != null && bounds.size.sqrMagnitude > 0f)
            {
                cameraController.FitToBounds(bounds);
            }
        }

        // -------------------------------------------------------------------
        // 스냅샷·에이전트 동기화 / Snapshot & agent synchronization
        // -------------------------------------------------------------------

        // -------------------------------------------------------------------
        // 클릭 판정 (캐릭터 선택·좌석 지정) / Click hit-testing (agent select, seat assign)
        // -------------------------------------------------------------------

        /// <summary>
        /// 월드 좌표를 타일 모서리 좌표로 역변환 (GridToIso의 역함수)
        /// Inverse of GridToIso: world position to tile-corner coordinates.
        /// </summary>
        private Vector2 IsoToGrid(Vector3 world)
        {
            float a = world.x / (tileWidth * 0.5f);    // col - row
            float b = -world.y / (tileHeight * 0.5f);  // col + row
            return new Vector2((a + b) * 0.5f, (b - a) * 0.5f);
        }

        /// <summary>
        /// 클릭 지점의 캐릭터 중 가장 앞(정렬 순서 최대)인 에이전트 ID / Frontmost agent under the point.
        /// </summary>
        private int HitTestAgent(Vector3 world)
        {
            int bestId = -1;
            int bestOrder = int.MinValue;
            foreach (var kv in _agents)
            {
                SpriteRenderer sr = kv.Value.BodyRenderer;
                if (sr == null || sr.sprite == null)
                {
                    continue;
                }
                Bounds b = sr.bounds;
                // 스프라이트 여백을 감안해 가로 판정을 약간 넓힘 / Slightly widen horizontally for thin sprites
                bool inside = world.x >= b.min.x - 0.08f && world.x <= b.max.x + 0.08f
                              && world.y >= b.min.y && world.y <= b.max.y;
                if (inside && sr.sortingOrder > bestOrder)
                {
                    bestOrder = sr.sortingOrder;
                    bestId = kv.Key;
                }
            }
            return bestId;
        }

        private string HitTestSeat(Vector3 world)
        {
            Vector2 g = IsoToGrid(world);
            int col = Mathf.FloorToInt(g.x);
            int row = Mathf.FloorToInt(g.y);
            foreach (var seat in _seats)
            {
                if (seat != null && seat.col == col && seat.row == row)
                {
                    return seat.uid;
                }
            }
            return null;
        }

        /// <summary>
        /// 왼쪽 버튼을 누른 뒤 거의 움직이지 않고 떼면 클릭으로 판정
        /// Treat a left press-release with minimal movement as a click.
        /// </summary>
        private void HandlePointerClick()
        {
            Mouse mouse = Mouse.current;
            Camera cam = cameraController != null ? cameraController.GetComponent<Camera>() : Camera.main;
            if (mouse == null || cam == null || bridgeClient == null)
            {
                return;
            }

            Vector2 screen = mouse.position.ReadValue();
            if (mouse.leftButton.wasPressedThisFrame)
            {
                _pressScreenPos = screen;
                _pressActive = true;
            }
            if (!mouse.leftButton.wasReleasedThisFrame || !_pressActive)
            {
                return;
            }
            _pressActive = false;
            if ((screen - _pressScreenPos).sqrMagnitude > ClickMaxDragPixels * ClickMaxDragPixels)
            {
                return;
            }

            Vector3 world = cam.ScreenToWorldPoint(new Vector3(screen.x, screen.y, -cam.transform.position.z));

            // 좌석 변경 모드에서는 좌석 클릭을 우선 처리 / In seat-assign mode, seats take priority
            if (_seatAssignMode)
            {
                string seatUid = HitTestSeat(world);
                if (!string.IsNullOrEmpty(seatUid))
                {
                    bridgeClient.NotifySeatAssigned(seatUid);
                    return;
                }
            }

            int agentId = HitTestAgent(world);
            if (agentId >= 0)
            {
                bridgeClient.NotifyAgentClicked(agentId);
            }
        }

        /// <summary>
        /// 좌석 변경 모드일 때 빈 좌석에 민트색 링 표시 / Show mint rings on free seats in seat-assign mode.
        /// </summary>
        private void SyncSeatMarkers()
        {
            var sb = new StringBuilder();
            sb.Append(_seatAssignMode ? '1' : '0');
            foreach (var seat in _seats)
            {
                if (seat != null && !seat.assigned)
                {
                    sb.Append('|').Append(seat.col).Append(',').Append(seat.row);
                }
            }
            string key = sb.ToString();
            if (key == _seatMarkerKey)
            {
                return;
            }
            _seatMarkerKey = key;
            ClearChildren(_seatMarkerRoot);
            if (!_seatAssignMode)
            {
                return;
            }
            foreach (var seat in _seats)
            {
                if (seat == null || seat.assigned)
                {
                    continue;
                }
                var sr = SpawnSprite(_seatMarkerRoot, "SeatMarker_" + seat.uid, _seatMarkerSprite,
                    GridToIso(seat.col + 0.5f, seat.row + 0.5f), OrderMarker - 1, false);
                sr.transform.localScale = new Vector3(0.95f, 0.95f, 1f);
            }
        }

        private void HandleSnapshot(OfficeSnapshotDto snapshot)
        {
            RebuildLayoutIfNeeded(snapshot);
            _seats = snapshot.seats ?? new SeatDto[0];
            _seatAssignMode = snapshot.seat_assign_mode;
            SyncSeatMarkers();

            if (cameraController != null)
            {
                cameraController.ApplyExternalZoom(snapshot.zoom);
            }

            var activeIds = new HashSet<int>();
            if (snapshot.agents != null)
            {
                foreach (var dto in snapshot.agents)
                {
                    activeIds.Add(dto.agent_id);
                    SyncAgent(dto);
                }
            }

            var toRemove = new List<int>();
            foreach (var id in _agents.Keys)
            {
                if (!activeIds.Contains(id))
                {
                    toRemove.Add(id);
                }
            }
            foreach (var id in toRemove)
            {
                if (_agents[id].Root != null)
                {
                    Destroy(_agents[id].Root);
                }
                _agents.Remove(id);
                _targetPositions.Remove(id);
            }
        }

        /// <summary>
        /// JSON 문자열 이스케이프 / Escape a string for JSON serialization.
        /// </summary>
        private static string EscapeJson(string s)
        {
            if (string.IsNullOrEmpty(s))
            {
                return "";
            }
            var sb = new StringBuilder(s.Length + 8);
            foreach (char c in s)
            {
                switch (c)
                {
                    case '\\': sb.Append("\\\\"); break;
                    case '"': sb.Append("\\\""); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default: sb.Append(c); break;
                }
            }
            return sb.ToString();
        }

        /// <summary>
        /// 각 에이전트 머리 위 뷰포트 좌표와 말풍선 텍스트를 HTML 오버레이로 전송
        /// Push each agent's head viewport coords and bubble text to the HTML overlay.
        /// </summary>
        private void PushBubblesOverlay()
        {
            if (bridgeClient == null)
            {
                return;
            }
            Camera cam = cameraController != null ? cameraController.GetComponent<Camera>() : Camera.main;
            if (cam == null)
            {
                return;
            }

            var sb = new StringBuilder(128);
            sb.Append('[');
            bool first = true;
            float headOffset = 32f / PixelPpu + 0.14f;
            var inv = CultureInfo.InvariantCulture;

            foreach (var kv in _agents)
            {
                AgentVisual v = kv.Value;
                if (v.Root == null)
                {
                    continue;
                }
                bool hasText = !string.IsNullOrEmpty(v.BubbleText);
                bool hasType = !string.IsNullOrEmpty(v.BubbleType);
                if (!hasText && !hasType)
                {
                    continue;
                }

                Vector3 vp = cam.WorldToViewportPoint(v.Root.transform.position + Vector3.up * headOffset);
                if (vp.z < 0f || vp.x < -0.1f || vp.x > 1.1f || vp.y < -0.1f || vp.y > 1.15f)
                {
                    continue;
                }

                if (!first)
                {
                    sb.Append(',');
                }
                first = false;
                sb.Append("{\"id\":");
                sb.Append(kv.Key);
                sb.Append(",\"vx\":");
                sb.Append(vp.x.ToString("0.000", inv));
                sb.Append(",\"vy\":");
                sb.Append(vp.y.ToString("0.000", inv));
                sb.Append(",\"type\":\"");
                sb.Append(EscapeJson(v.BubbleType));
                sb.Append("\",\"text\":\"");
                sb.Append(EscapeJson(v.BubbleText));
                sb.Append("\"}");
            }
            sb.Append(']');

            string json = sb.ToString();
            if (json != _lastBubbleOverlayJson)
            {
                _lastBubbleOverlayJson = json;
                bridgeClient.UpdateBubblesOverlay(json);
            }
        }

        private void SyncAgent(AgentStateDto dto)
        {
            // Python 픽셀 좌표(16px/타일, 타일 중심) → 타일 좌표 / Python pixels (16 px per tile) to tile coords
            float col = dto.x / 16.0f;
            float row = dto.y / 16.0f;
            Vector3 isoPos = GridToIso(col, row);

            if (!_agents.TryGetValue(dto.agent_id, out AgentVisual visual) || visual.Root == null)
            {
                visual = CreateAgentVisual(dto.agent_id, dto.palette, isoPos);
                _agents[dto.agent_id] = visual;
            }

            // 방향·프레임 매핑 (0=down,1=left,2=right,3=up) / Direction & frame mapping
            int dirRow = 0;
            bool flipX = false;
            if (dto.dir == "3" || dto.dir == "UP")
            {
                dirRow = 1;
            }
            else if (dto.dir == "1" || dto.dir == "2" || dto.dir == "LEFT" || dto.dir == "RIGHT")
            {
                dirRow = 2;
                flipX = (dto.dir == "1" || dto.dir == "LEFT");
            }
            int frame = (dto.state == "type") ? 3 : 1;

            Sprite sp = GetCharacterFrameSprite(dto.palette, frame, dirRow);
            if (sp != null)
            {
                visual.BodyRenderer.sprite = sp;
                visual.BodyRenderer.flipX = flipX;
            }
            int order = DepthOrder(col, row) + 5;
            visual.BodyRenderer.sortingOrder = order;

            if (visual.MarkerRenderer != null)
            {
                visual.MarkerRenderer.enabled = dto.is_selected;
            }
            visual.BubbleType = dto.bubble_type ?? "";
            visual.BubbleText = dto.bubble_text ?? "";

            _targetPositions[dto.agent_id] = isoPos;
        }

        private AgentVisual CreateAgentVisual(int agentId, int palette, Vector3 isoPos)
        {
            var root = new GameObject("Agent_" + agentId);
            root.transform.SetParent(_agentsRoot, false);
            root.transform.position = isoPos;

            var bodySr = root.AddComponent<SpriteRenderer>();
            bodySr.sprite = GetCharacterFrameSprite(palette, 1, 0);

            // 발밑 선택 링 / Selection ring under the feet
            var markerObj = new GameObject("SelectionRing");
            markerObj.transform.SetParent(root.transform, false);
            markerObj.transform.localPosition = Vector3.zero;
            markerObj.transform.localScale = new Vector3(0.9f, 0.9f, 1f);
            var markerSr = markerObj.AddComponent<SpriteRenderer>();
            markerSr.sprite = _markerSprite;
            markerSr.sortingOrder = OrderMarker;
            markerSr.enabled = false;

            return new AgentVisual
            {
                Root = root,
                BodyRenderer = bodySr,
                MarkerRenderer = markerSr,
                BubbleType = "",
                BubbleText = "",
            };
        }
    }
}
