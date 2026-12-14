#!/usr/bin/env python3
"""MCP 서버 로컬 테스트 클라이언트 / Local MCP server test client."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent


def _build_params(server: str) -> StdioServerParameters:
    """서버 모듈에 맞는 stdio 파라미터 생성 / Build stdio params for server module."""
    module = {
        "echo": "local_pixel_office.mcp.servers.echo_server",
        "office": "local_pixel_office.mcp.servers.office_server",
        "excel": "local_pixel_office.mcp.servers.excel_server",
        "vscode": "local_pixel_office.mcp.servers.vscode_server",
    }.get(server)
    if module is None:
        raise ValueError(f"Unknown server: {server}")
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", module],
        cwd=str(ROOT),
    )


async def _run(server: str, tool: str, args_json: str) -> None:
    """서버 연결 후 tool 호출 / Connect and call one tool."""
    import json

    arguments = json.loads(args_json) if args_json else {}
    params = _build_params(server)

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = [item.name for item in tools.tools]
            print("tools:", ", ".join(names))
            result = await session.call_tool(tool, arguments)
            for block in result.content:
                text = getattr(block, "text", None)
                if text:
                    print(text)


def main() -> None:
    """CLI 엔트리포인트 / CLI entrypoint."""
    parser = argparse.ArgumentParser(description="Test a local MCP server")
    parser.add_argument("server", choices=["echo", "office", "excel", "vscode"])
    parser.add_argument("tool")
    parser.add_argument("--args", default="{}", help='JSON object, e.g. \'{"a":1,"b":2}\'')
    args = parser.parse_args()
    asyncio.run(_run(args.server, args.tool, args.args))


if __name__ == "__main__":
    main()
