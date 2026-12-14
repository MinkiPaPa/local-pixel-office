"""
학습용 최소 MCP 서버 / Minimal MCP server for learning.

macOS 실행 / Run on macOS:
    cd python-app
    source .venv/bin/activate
    python -m local_pixel_office.mcp.servers.echo_server

Cursor 연결 예시 / Cursor mcp.json example:
    "local-echo": {
      "command": "/ABS/PATH/python-app/.venv/bin/python",
      "args": ["-m", "local_pixel_office.mcp.servers.echo_server"]
    }
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

# MCP 서버 인스턴스 / MCP server instance
mcp = FastMCP("local-pixel-office-echo")


@mcp.tool()
def echo(message: str) -> str:
    """입력 문자열을 그대로 반환합니다 / Return the input message unchanged."""
    return message


@mcp.tool()
def add(a: int, b: int) -> int:
    """두 정수를 더합니다 / Add two integers."""
    return a + b


@mcp.resource("echo://config")
def get_config() -> dict[str, str]:
    """서버 메타 정보 / Server metadata resource."""
    return {
        "name": "local-pixel-office-echo",
        "platform": "macOS",
        "transport": "stdio",
    }


@mcp.resource("greeting://{name}")
def greeting(name: str) -> str:
    """이름으로 인사말 생성 / Build a greeting for the given name."""
    return f"Hello, {name}! Local Pixel Office MCP is running."


def main() -> None:
    """stdio 전송으로 서버 실행 / Run server over stdio transport."""
    mcp.run()


if __name__ == "__main__":
    main()
