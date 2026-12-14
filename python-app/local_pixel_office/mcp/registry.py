"""MCP 서버 연결 및 tool 호출 / MCP server connections and tool calls."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any

from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

from local_pixel_office.constants import (
    MCP_CONNECT_TIMEOUT_SEC,
    MCP_JAMF_PRO_SERVER_ID,
    MCP_TOOL_CALL_TIMEOUT_SEC,
)
from local_pixel_office.mcp.config_store import (
    McpServerConfig,
    server_to_http_url,
    server_to_stdio_params,
)
from local_pixel_office.mcp.ollama_tools import (
    mcp_tool_to_ollama,
    namespaced_tool_name,
    tool_result_text,
)
from local_pixel_office.url_safety import extract_httpx_response_peer_ip, peer_ip_is_safe
from mcp import ClientSession, StdioServerParameters

logger = logging.getLogger(__name__)


class RemoteMcpPeerError(RuntimeError):
    """원격 MCP peer 검증 실패 / Raised when a remote MCP peer is missing or blocked."""


async def _assert_httpx_peer(response: Any) -> None:
    """연결 후 peer IP 검사 / Fail closed when the MCP HTTP peer is missing or unsafe."""
    peer = extract_httpx_response_peer_ip(response)
    if peer is None or not peer_ip_is_safe(peer):
        close = getattr(response, "aclose", None)
        if callable(close):
            await close()
        if peer is None:
            raise RemoteMcpPeerError("Blocked: MCP connection peer could not be verified.")
        raise RemoteMcpPeerError(f"Blocked MCP peer IP after connect: {peer}")


def build_remote_mcp_http_client(
    headers: dict[str, str] | None = None,
    timeout: Any = None,
    auth: Any = None,
) -> Any:
    """peer 검사 훅이 있는 MCP httpx 클라이언트 / MCP httpx client with post-connect peer checks."""
    client = create_mcp_http_client(headers=headers, timeout=timeout, auth=auth)
    hooks = list(client.event_hooks.get("response") or [])
    hooks.append(_assert_httpx_peer)
    client.event_hooks["response"] = hooks
    return client


@dataclass
class McpToolRoute:
    """Ollama tool 이름 → MCP 서버 라우팅 / Route namespaced tool to MCP server."""

    server_id: str
    tool_name: str


class McpSessionPool:
    """활성 MCP 세션 풀 / Pool of active MCP client sessions."""

    def __init__(self) -> None:
        self._stack = AsyncExitStack()
        self._sessions: dict[str, ClientSession] = {}

    async def connect(self, servers: list[McpServerConfig]) -> dict[str, list[Any]]:
        """서버 연결 / Connect to all configured MCP servers."""
        # 원격 서버가 있어도 로컬 연결이 한 번에 실패하지 않도록 서버별 제한을 둔다
        # Per-server timeout so one remote hang cannot block every local MCP server
        overall = MCP_CONNECT_TIMEOUT_SEC * max(1, len(servers))
        return await asyncio.wait_for(
            self._connect_servers(servers),
            timeout=overall,
        )

    async def _connect_stdio_session(self, server: McpServerConfig) -> ClientSession:
        """로컬 stdio MCP 세션 연결 / Connect a local stdio MCP session."""
        params = dict(server_to_stdio_params(server))
        if server.id == MCP_JAMF_PRO_SERVER_ID:
            # GUI 프로세스 Keychain → MCP 자식 (비밀번호는 env에 넣지 않음)
            # Parent supplies URL/user only; child reads password from Keychain
            from local_pixel_office.constants import JAMF_PRO_ENV_PASSWORD
            from local_pixel_office.jamf_pro.credentials import build_jamf_pro_subprocess_env

            merged = dict(os.environ)
            merged.pop(JAMF_PRO_ENV_PASSWORD, None)
            jamf_env = build_jamf_pro_subprocess_env()
            if jamf_env:
                merged.update(jamf_env)
            params["env"] = merged
        session_params = StdioServerParameters(**params)
        read, write = await self._stack.enter_async_context(stdio_client(session_params))
        session = await self._stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        return session

    async def _initialize_remote_session(self, url: str, *, use_sse: bool) -> ClientSession:
        """원격 스트림으로 ClientSession 생성 / Open ClientSession over HTTP or SSE."""
        if use_sse:
            from mcp.client.sse import sse_client

            read, write = await self._stack.enter_async_context(
                sse_client(url, httpx_client_factory=build_remote_mcp_http_client)
            )
        else:
            client = build_remote_mcp_http_client()
            await self._stack.enter_async_context(client)
            read, write, _session_id = await self._stack.enter_async_context(
                streamable_http_client(url, http_client=client)
            )
        session = await self._stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        return session

    async def _connect_http_session(self, server: McpServerConfig) -> ClientSession:
        """원격 HTTP MCP 세션 연결 / Connect a remote Streamable HTTP MCP session."""
        url = server_to_http_url(server, resolve_dns=True)
        try:
            return await self._initialize_remote_session(url, use_sse=False)
        except Exception:
            logger.warning(
                "Streamable HTTP failed for `%s`; trying SSE",
                server.id,
                exc_info=True,
            )
            return await self._initialize_remote_session(url, use_sse=True)

    async def _connect_one_server(self, server: McpServerConfig) -> list[Any]:
        """단일 MCP 서버 연결 / Connect one MCP server and list its tools."""
        if server.is_remote():
            session = await self._connect_http_session(server)
        else:
            session = await self._connect_stdio_session(server)
        self._sessions[server.id] = session
        listed = await session.list_tools()
        return list(listed.tools)

    async def _connect_servers(self, servers: list[McpServerConfig]) -> dict[str, list[Any]]:
        """MCP 서버 순차 연결 / Connect MCP servers sequentially."""
        tools_by_server: dict[str, list[Any]] = {}
        for server in servers:
            try:
                tools_by_server[server.id] = await asyncio.wait_for(
                    self._connect_one_server(server),
                    timeout=MCP_CONNECT_TIMEOUT_SEC,
                )
            except Exception:
                logger.exception("MCP server `%s` connection failed", server.id)
        return tools_by_server

    async def close(self) -> None:
        """세션 종료 / Close all MCP sessions."""
        await safe_close_pool(self)

    async def call_tool(self, server_id: str, tool_name: str, arguments: dict[str, Any]) -> str:
        """MCP tool 실행 / Execute MCP tool and return text."""
        session = self._sessions.get(server_id)
        if session is None:
            return f"Error: MCP server `{server_id}` is not connected."
        result = await asyncio.wait_for(
            session.call_tool(tool_name, arguments),
            timeout=MCP_TOOL_CALL_TIMEOUT_SEC,
        )
        text = tool_result_text(result)
        if text:
            return text
        if getattr(result, "isError", False):
            return f"Error: tool `{tool_name}` failed."
        return ""


async def safe_close_pool(pool: McpSessionPool | None) -> None:
    """안전한 세션 종료 / Close MCP pool without raising on anyio task errors."""
    if pool is None:
        return
    try:
        await pool._stack.aclose()
    except RuntimeError:
        pass
    except Exception:
        pass
    finally:
        pool._sessions.clear()
        pool._stack = AsyncExitStack()


def build_ollama_tools(tools_by_server: dict[str, list[Any]]) -> tuple[list[dict[str, Any]], dict[str, McpToolRoute]]:
    """Ollama tools 스키마와 라우팅 맵 생성 / Build Ollama tools and routing map."""
    ollama_tools: list[dict[str, Any]] = []
    routes: dict[str, McpToolRoute] = {}
    for server_id, tools in tools_by_server.items():
        for tool in tools:
            ollama_name = namespaced_tool_name(server_id, tool.name)
            ollama_tools.append(mcp_tool_to_ollama(server_id, tool))
            routes[ollama_name] = McpToolRoute(server_id=server_id, tool_name=tool.name)
    return ollama_tools, routes


async def connect_and_list_tools(
    servers: list[McpServerConfig],
) -> tuple[McpSessionPool, list[dict[str, Any]], dict[str, McpToolRoute]]:
    """서버 연결 후 tool 목록 반환 / Connect servers and return Ollama tool definitions."""
    pool = McpSessionPool()
    tools_by_server = await pool.connect(servers)
    ollama_tools, routes = build_ollama_tools(tools_by_server)
    return pool, ollama_tools, routes
