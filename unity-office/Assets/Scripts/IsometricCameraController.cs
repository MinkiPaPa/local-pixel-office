using UnityEngine;
using UnityEngine.InputSystem;

namespace LocalPixelOffice.Unity
{
    /// <summary>
    /// Tokyo Night 아이소메트릭 카메라 컨트롤러 (방 크기 자동 맞춤 + New Input System 줌/팬)
    /// Tokyo Night isometric camera controller with auto-fit to the room and Input System zoom/pan.
    /// </summary>
    [RequireComponent(typeof(Camera))]
    public class IsometricCameraController : MonoBehaviour
    {
        [Header("Fit")]
        public float fitPadding = 1.08f;
        public float minZoomFactor = 0.5f;
        public float maxZoomFactor = 3.5f;

        [Header("Input")]
        public float wheelZoomStep = 0.12f;

        private Camera _cam;
        private float _fitOrthoSize = 6.0f;
        private Vector3 _fitCenter = Vector3.zero;
        private float _zoomFactor = 1.0f;
        private int _baseExternalZoom = -1;
        private int _lastExternalZoom = -1;
        private Bounds _contentBounds;
        private bool _hasBounds;
        private float _lastAspect = -1f;

        // -------------------------------------------------------------------
        // 공통 계산 유틸 / Common calculation helpers
        // -------------------------------------------------------------------

        /// <summary>
        /// 콘텐츠 경계가 화면에 꽉 차도록 하는 직교 크기 계산
        /// Compute orthographic size so the content bounds fill the viewport.
        /// </summary>
        private static float ComputeFitSize(Bounds bounds, float aspect, float padding)
        {
            float halfH = bounds.extents.y;
            float halfWByAspect = bounds.extents.x / Mathf.Max(0.1f, aspect);
            return Mathf.Max(halfH, halfWByAspect) * padding;
        }

        private void ApplyCamera()
        {
            if (_cam == null)
            {
                return;
            }
            _cam.orthographicSize = _fitOrthoSize / Mathf.Clamp(_zoomFactor, minZoomFactor, maxZoomFactor);
        }

        // -------------------------------------------------------------------
        // 외부 API / Public API
        // -------------------------------------------------------------------

        /// <summary>
        /// 오피스 콘텐츠 경계에 카메라 위치·크기를 맞춤 (레이아웃 변경 시 호출)
        /// Fit camera position and size to office content bounds (called on layout change).
        /// </summary>
        public void FitToBounds(Bounds bounds)
        {
            if (_cam == null)
            {
                return;
            }
            _contentBounds = bounds;
            _hasBounds = true;
            _lastAspect = _cam.aspect;
            _fitOrthoSize = ComputeFitSize(bounds, _cam.aspect, fitPadding);
            _fitCenter = new Vector3(bounds.center.x, bounds.center.y, transform.position.z);
            transform.position = _fitCenter;
            ApplyCamera();
        }

        /// <summary>
        /// Python 줌 값이 바뀌었을 때만 첫 값 대비 상대 배율로 반영
        /// Apply Python zoom only when it changes, relative to the first received value.
        /// </summary>
        public void ApplyExternalZoom(int zoomLevel)
        {
            if (zoomLevel <= 0 || zoomLevel == _lastExternalZoom)
            {
                return;
            }
            if (_baseExternalZoom <= 0)
            {
                _baseExternalZoom = zoomLevel;
            }
            _lastExternalZoom = zoomLevel;
            _zoomFactor = (float)zoomLevel / _baseExternalZoom;
            ApplyCamera();
        }

        // -------------------------------------------------------------------
        // 라이프사이클 / Unity lifecycle
        // -------------------------------------------------------------------

        private void Awake()
        {
            _cam = GetComponent<Camera>();
            _cam.orthographic = true;
            _cam.clearFlags = CameraClearFlags.SolidColor;
            _cam.backgroundColor = new Color(0.067f, 0.071f, 0.098f, 1.0f); // #111219
        }

        private void Update()
        {
            if (_cam == null)
            {
                return;
            }

            // 창 크기(종횡비) 변경 시 다시 맞춤 / Refit when the viewport aspect changes
            if (_hasBounds && Mathf.Abs(_cam.aspect - _lastAspect) > 0.001f)
            {
                Vector3 keepPos = transform.position;
                FitToBounds(_contentBounds);
                transform.position = keepPos;
            }

            Mouse mouse = Mouse.current;
            if (mouse == null)
            {
                return;
            }

            // 우클릭 또는 휠클릭 드래그 팬 (화면 픽셀 → 월드 단위 환산)
            // Right/middle drag pan, converting screen pixels to world units
            if (mouse.rightButton.isPressed || mouse.middleButton.isPressed)
            {
                Vector2 delta = mouse.delta.ReadValue();
                if (delta.sqrMagnitude > 0f)
                {
                    float unitsPerPixel = (_cam.orthographicSize * 2f) / Mathf.Max(1, Screen.height);
                    transform.Translate(-delta.x * unitsPerPixel, -delta.y * unitsPerPixel, 0f);
                }
            }

            // 마우스 휠 줌 (배율 기반) / Mouse wheel zoom (factor based)
            float scrollY = mouse.scroll.ReadValue().y;
            if (Mathf.Abs(scrollY) > 0.01f)
            {
                float step = scrollY > 0f ? (1f + wheelZoomStep) : 1f / (1f + wheelZoomStep);
                _zoomFactor = Mathf.Clamp(_zoomFactor * step, minZoomFactor, maxZoomFactor);
                ApplyCamera();
            }
        }
    }
}
