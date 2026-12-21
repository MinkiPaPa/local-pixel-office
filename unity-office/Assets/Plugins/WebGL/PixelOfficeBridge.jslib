mergeInto(LibraryManager.library, {
  // Unity -> Python(PyQt6 QWebChannel) 이벤트 전송 / Send JSON event from Unity to Python
  PixelOffice_SendEvent: function (jsonPtr) {
    var payload = UTF8ToString(jsonPtr);
    if (window.pixelOfficeBridge && typeof window.pixelOfficeBridge.post_event === "function") {
      window.pixelOfficeBridge.post_event(payload);
    } else if (window.parent && window.parent.pixelOfficeBridge) {
      window.parent.pixelOfficeBridge.post_event(payload);
    } else {
      console.debug("[PixelOfficeBridge] queued/offline event:", payload);
    }
  },

  // Unity -> HTML 오버레이 말풍선 동기화 / Sync agent speech bubbles to HTML overlay
  PixelOffice_UpdateBubbles: function (jsonPtr) {
    var payload = UTF8ToString(jsonPtr);
    if (typeof window.updatePixelOfficeBubbles === "function") {
      window.updatePixelOfficeBubbles(payload);
    }
  }
});
