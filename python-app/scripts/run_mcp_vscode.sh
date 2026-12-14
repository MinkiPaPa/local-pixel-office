#!/usr/bin/env bash
# VS Code 워크스페이스 MCP 서버 실행 / Run VS Code workspace MCP server
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec "$ROOT/.venv/bin/python" -m local_pixel_office.mcp.servers.vscode_server
