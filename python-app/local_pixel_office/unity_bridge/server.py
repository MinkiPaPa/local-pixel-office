"""Unity WebGL 로컬 정적 서버 / Local static HTTP server for Unity WebGL builds."""

from __future__ import annotations

import logging
import mimetypes
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 공통 MIME / 압축 헤더 유틸 / Common MIME and compression header helpers
# ---------------------------------------------------------------------------


def _detect_content_encoding(path_str: str) -> str | None:
    """Unity WebGL 압축 확장자 판별 / Detect Content-Encoding for Unity WebGL assets."""
    lower = path_str.lower()
    if lower.endswith(".br"):
        return "br"
    if lower.endswith(".gz"):
        return "gzip"
    return None


def _guess_unity_mime(path_str: str) -> str:
    """압축 확장자를 제외한 원본 MIME 추정 / Guess underlying MIME type."""
    clean = path_str
    for suffix in (".br", ".gz"):
        if clean.lower().endswith(suffix):
            clean = clean[: -len(suffix)]
            break
    if clean.lower().endswith(".wasm"):
        return "application/wasm"
    if clean.lower().endswith(".js"):
        return "application/javascript"
    if clean.lower().endswith(".data"):
        return "application/octet-stream"
    guessed, _ = mimetypes.guess_type(clean)
    return guessed or "application/octet-stream"


class _UnityWebGLHandler(SimpleHTTPRequestHandler):
    """Unity WebGL 빌드 파일 서빙 핸들러 / HTTP handler for Unity WebGL assets."""

    # 메모리 서빙 파일 (경로 -> (MIME, 바이트)) / In-memory files keyed by URL path
    extra_files: dict[str, tuple[str, bytes]] = {}

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        path = self.path.split("?", 1)[0]
        extra = self.extra_files.get(path)
        if extra is None:
            super().do_GET()
            return
        mime, body = extra
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def guess_type(self, path: str) -> str:
        return _guess_unity_mime(path)

    def end_headers(self) -> None:
        # Unity WebGL .br/.gz 파일에 Content-Encoding 헤더 자동 부여
        # Attach Content-Encoding header for compressed Unity WebGL builds
        encoding = _detect_content_encoding(self.path)
        if encoding:
            self.send_header("Content-Encoding", encoding)
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        logger.debug("UnityWebGLServer: " + format, *args)


# ---------------------------------------------------------------------------
# 메인 서버 클래스 / Main server class
# ---------------------------------------------------------------------------


class UnityWebGLServer:
    """127.0.0.1 로컬 포트에서 Unity WebGL 빌드를 서빙 / Local loopback WebGL server."""

    def __init__(
        self,
        root_dir: Path,
        extra_files: dict[str, tuple[str, bytes]] | None = None,
    ) -> None:
        self.root_dir = Path(root_dir)
        self.extra_files = dict(extra_files or {})
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int = 0

    @property
    def port(self) -> int:
        """바인딩된 로컬 포트 / Bound local port."""
        return self._port

    @property
    def index_url(self) -> str:
        """Unity WebGL 진입 URL / Entry URL for Unity WebGL index.html."""
        if not self._port:
            return ""
        return f"http://127.0.0.1:{self._port}/index.html"

    def start(self) -> str:
        """백그라운드 스레드에서 서버 시작 / Start static server on a daemon thread."""
        if self._httpd is not None:
            return self.index_url
        # 인스턴스별 메모리 파일을 가진 핸들러 서브클래스 / Per-server handler with extra files
        bound_handler = type(
            "_BoundUnityWebGLHandler",
            (_UnityWebGLHandler,),
            {"extra_files": self.extra_files},
        )
        handler_cls = partial(bound_handler, directory=str(self.root_dir))
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        self._port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="UnityWebGLServer",
            daemon=True,
        )
        self._thread.start()
        logger.info("Unity WebGL server started at %s", self.index_url)
        return self.index_url

    def stop(self) -> None:
        """서버 종료 및 정리 / Shut down server cleanly."""
        httpd = self._httpd
        self._httpd = None
        self._port = 0
        if httpd is not None:
            try:
                httpd.shutdown()
                httpd.server_close()
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
