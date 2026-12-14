#!/bin/bash
# Frozen .app MCP smoke test / 번들 MCP 기동 검증
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
APP_PATH="${1:-$APP_ROOT/dist/Local Pixel Office.app}"

if [[ ! -d "$APP_PATH" ]]; then
  echo "ERROR: .app not found: $APP_PATH" >&2
  echo "Build first: ./build_macos_app.sh" >&2
  exit 1
fi

BIN="$APP_PATH/Contents/MacOS/Local Pixel Office"
if [[ ! -x "$BIN" ]]; then
  # py2app 실행 파일 이름 탐색 / Discover py2app executable name
  BIN="$(find "$APP_PATH/Contents/MacOS" -type f -perm +111 | head -n 1 || true)"
fi
if [[ -z "${BIN:-}" || ! -x "$BIN" ]]; then
  echo "ERROR: no executable in $APP_PATH/Contents/MacOS" >&2
  exit 1
fi

MODULE="local_pixel_office.mcp.servers.echo_server"
echo "Smoke: $BIN --mcp-server $MODULE"
# 짧은 타임아웃으로 기동만 확인 / Start briefly to verify the frozen MCP entrypoint
set +e
OUTPUT="$( ( "$BIN" --mcp-server "$MODULE" & pid=$!; sleep 2; kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null ) 2>&1 )"
STATUS=$?
set -e
echo "$OUTPUT" | head -n 40
if echo "$OUTPUT" | grep -qiE 'Error: MCP module is not allowlisted|Traceback \(most recent call last\)|No module named'; then
  echo "FAIL: frozen MCP server did not start cleanly" >&2
  exit 1
fi
echo "OK: frozen MCP entrypoint accepted --mcp-server ($MODULE)"
exit 0
