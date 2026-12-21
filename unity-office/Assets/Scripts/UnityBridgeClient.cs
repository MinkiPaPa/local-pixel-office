using System;
using System.Runtime.InteropServices;
using UnityEngine;

namespace LocalPixelOffice.Unity
{
    /// <summary>
    /// Python(PyQt6 QWebChannel) <-> Unity 양방향 브릿지 클라이언트
    /// Bidirectional bridge client between PyQt6 QWebChannel and Unity.
    /// </summary>
    public class UnityBridgeClient : MonoBehaviour
    {
        public event Action<OfficeSnapshotDto> SnapshotReceived;

#if UNITY_WEBGL && !UNITY_EDITOR
        [DllImport("__Internal")]
        private static extern void PixelOffice_SendEvent(string jsonPayload);

        [DllImport("__Internal")]
        private static extern void PixelOffice_UpdateBubbles(string jsonPayload);
#else
        private static void PixelOffice_SendEvent(string jsonPayload)
        {
            Debug.Log("[UnityBridgeClient] SendEvent (Editor): " + jsonPayload);
        }

        private static void PixelOffice_UpdateBubbles(string jsonPayload)
        {
            // 에디터에서는 HTML 오버레이 미사용 / HTML overlay is WebGL-only
        }
#endif

        private void Start()
        {
            // Python 측에 Unity 준비 완료 통지 / Notify Python that Unity is ready
            SendJsonEvent("{\"type\":\"unity_ready\"}");
        }

        /// <summary>
        /// index.html의 SendMessage로 호출되는 스냅샷 수신기
        /// Snapshot receiver invoked via Unity SendMessage from index.html.
        /// </summary>
        public void OnOfficeSnapshot(string jsonPayload)
        {
            if (string.IsNullOrEmpty(jsonPayload))
            {
                return;
            }
            try
            {
                var snapshot = JsonUtility.FromJson<OfficeSnapshotDto>(jsonPayload);
                if (snapshot != null)
                {
                    SnapshotReceived?.Invoke(snapshot);
                }
            }
            catch (Exception ex)
            {
                Debug.LogWarning("[UnityBridgeClient] Failed to parse snapshot: " + ex.Message);
            }
        }

        public void NotifyAgentClicked(int agentId)
        {
            SendJsonEvent("{\"type\":\"agent_clicked\",\"agent_id\":" + agentId + "}");
        }

        public void NotifySeatAssigned(string seatUid)
        {
            var safeUid = (seatUid ?? string.Empty).Replace("\"", "");
            SendJsonEvent("{\"type\":\"seat_assigned\",\"seat_uid\":\"" + safeUid + "\"}");
        }

        public void NotifyZoomChanged(int zoom)
        {
            SendJsonEvent("{\"type\":\"zoom_changed\",\"zoom\":" + zoom + "}");
        }

        /// <summary>
        /// HTML 오버레이 말풍선 좌표·텍스트 전달 / Push bubble screen coords & text to HTML overlay.
        /// </summary>
        public void UpdateBubblesOverlay(string jsonPayload)
        {
            PixelOffice_UpdateBubbles(jsonPayload ?? "[]");
        }

        private static void SendJsonEvent(string jsonPayload)
        {
            PixelOffice_SendEvent(jsonPayload);
        }
    }
}
