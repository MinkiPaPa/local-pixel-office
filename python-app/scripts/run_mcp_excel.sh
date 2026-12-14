#!/bin/bash
# Excel MCP 서버 실행 / Run Excel read-write MCP server
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
pip install -q -e .
mkdir -p "$HOME/Documents/local-pixel-office"

exec python -m local_pixel_office.mcp.servers.excel_server
