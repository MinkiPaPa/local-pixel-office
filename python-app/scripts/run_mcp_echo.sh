#!/bin/bash
# 학습용 Echo MCP 서버 실행 / Run tutorial Echo MCP server
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
pip install -q -e .

exec python -m local_pixel_office.mcp.servers.echo_server
