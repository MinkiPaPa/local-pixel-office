"""MCP 세션 풀 수명 관리 / MCP session pool lifecycle management."""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any

from local_pixel_office.constants import (
    MCP_INFLIGHT_CANCEL_GRACE_SEC,
    MCP_INFLIGHT_DRAIN_TIMEOUT_SEC,
    MCP_JAMF_PRO_SERVER_ID,
    MCP_POOL_MUTATE_TIMEOUT_SEC,
    MCP_TERMINAL_SERVER_ID,
)
from local_pixel_office.mcp.async_runner import mcp_async_runner
from local_pixel_office.mcp.config_store import McpServerConfig, validate_server_config
from local_pixel_office.mcp.registry import (
    McpSessionPool,
    McpToolRoute,
    connect_and_list_tools,
    safe_close_pool,
)

logger = logging.getLogger(__name__)


async def drain_inflight_tasks(
    inflight: set[asyncio.Task[Any]],
    *,
    timeout: float = MCP_INFLIGHT_DRAIN_TIMEOUT_SEC,
    cancel_grace: float = MCP_INFLIGHT_CANCEL_GRACE_SEC,
) -> None:
    """
    진행 중 tool 호출을 제한 시간 내 대기한 뒤 잔여 Task를 취소한다.
    Wait up to timeout for inflight tool tasks, then cancel leftovers.
    """
    if not inflight:
        return
    pending: set[asyncio.Task[Any]] = set(inflight)
    _done, leftover = await asyncio.wait(pending, timeout=timeout)
    for task in leftover:
        task.cancel()
    if leftover:
        await asyncio.wait(leftover, timeout=cancel_grace)
    inflight.clear()


def reconnect_required(
    pool: McpSessionPool | None,
    fingerprint: tuple[Any, ...] | None,
    next_fingerprint: tuple[Any, ...],
) -> bool:
    """
    캐시 히트면 inflight drain/재연결이 필요 없다.
    Skip drain/reconnect when the connected pool fingerprint is unchanged.
    """
    return pool is None or fingerprint != next_fingerprint


def _server_fingerprint(servers: list[McpServerConfig]) -> tuple[Any, ...]:
    """서버 설정·Jamf 자격증명 지문 / Fingerprint MCP servers and Jamf credentials."""
    from local_pixel_office.jamf_pro.credentials import jamf_pro_credential_fingerprint

    return (
        tuple(
            (
                server.id,
                server.command,
                tuple(server.args),
                server.cwd,
                server.enabled,
                server.transport,
                server.url,
            )
            for server in servers
        ),
        jamf_pro_credential_fingerprint(),
    )


class McpPoolManager:
    """앱 수명 MCP 세션 풀 / App-scoped MCP session pool."""

    def __init__(self) -> None:
        self._bootstrap_lock = threading.Lock()
        self._async_bootstrap_lock: asyncio.Lock | None = None
        self._bootstrapped = False
        self._shutdown_requested = False
        self._queue: asyncio.Queue[tuple[str, Any, asyncio.Future[Any]]] | None = None

    async def _ensure_bootstrapped_async(self) -> None:
        """이벤트 루프에서 워커 시작 / Bootstrap worker without nested runner deadlock."""
        if self._shutdown_requested:
            # 루프가 살아 있으면 두 번째 워커를 만들지 않음 / Do not spawn a second worker
            if mcp_async_runner.is_loop_alive():
                raise RuntimeError("MCP pool has been shut down.")
            self._shutdown_requested = False
        if self._bootstrapped and self._queue is not None:
            return
        if self._async_bootstrap_lock is None:
            self._async_bootstrap_lock = asyncio.Lock()
        async with self._async_bootstrap_lock:
            if self._shutdown_requested:
                if mcp_async_runner.is_loop_alive():
                    raise RuntimeError("MCP pool has been shut down.")
                self._shutdown_requested = False
            if self._bootstrapped and self._queue is not None:
                return
            await self._setup_worker()
            with self._bootstrap_lock:
                self._bootstrapped = True

    async def _setup_worker(self) -> None:
        """워커 큐·태스크 생성 / Create worker queue and task on asyncio loop."""
        self._queue = asyncio.Queue()
        asyncio.create_task(self._worker_main(), name="mcp-pool-worker")

    async def _dispatch(self, op: str, payload: Any = None) -> Any:
        """워커에 작업 위임 / Dispatch operation to worker task."""
        await self._ensure_bootstrapped_async()
        if self._queue is None:
            raise RuntimeError("MCP worker queue is not available.")
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Any] = loop.create_future()
        await self._queue.put((op, payload, future))
        return await future

    def _submit_sync(
        self,
        op: str,
        payload: Any = None,
        timeout: float | None = None,
    ) -> Any:
        """동기 스레드에서 워커 호출 / Submit operation from sync thread."""
        return mcp_async_runner.run(self._dispatch(op, payload), timeout=timeout)

    async def ensure_connected(
        self,
        servers: list[McpServerConfig],
    ) -> tuple[McpSessionPool, list[dict[str, Any]], dict[str, McpToolRoute]]:
        """필요 시 서버 연결 / Connect servers when config changed."""
        result = await self._dispatch("ensure_connected", servers)
        return result

    async def call_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> str:
        """MCP tool 실행 (워커 큐 경유) / Execute MCP tool via worker queue."""
        return await self._dispatch(
            "call_tool",
            {
                "server_id": server_id,
                "tool_name": tool_name,
                "arguments": arguments,
            },
        )

    async def _worker_main(self) -> None:
        """단일 태스크에서 MCP 세션 수명 관리 / Own MCP sessions in one asyncio task."""
        pool: McpSessionPool | None = None
        ollama_tools: list[dict[str, Any]] = []
        routes: dict[str, McpToolRoute] = {}
        fingerprint: tuple[Any, ...] | None = None
        inflight: set[asyncio.Task[Any]] = set()
        server_locks: dict[str, asyncio.Lock] = {}

        async def drain_inflight() -> None:
            """진행 중 tool 호출 제한 대기 / Bound-wait then cancel leftover inflight tools."""
            await drain_inflight_tasks(inflight)

        async def run_call_tool(
            active_pool: McpSessionPool,
            server_id: str,
            tool_name: str,
            arguments: dict[str, Any],
            result_future: asyncio.Future[Any],
        ) -> None:
            """서버별 잠금으로 tool 실행 / Run a tool call under a per-server lock."""
            lock = server_locks.setdefault(server_id, asyncio.Lock())
            try:
                async with lock:
                    tool_text = await active_pool.call_tool(server_id, tool_name, arguments)
                if not result_future.done():
                    result_future.set_result(tool_text)
            except Exception as exc:
                if not result_future.done():
                    result_future.set_exception(exc)

        while True:
            op, payload, future = await self._queue.get()
            try:
                if op == "shutdown":
                    await drain_inflight()
                    if pool is not None:
                        await safe_close_pool(pool)
                    pool = None
                    if not future.done():
                        future.set_result(None)
                    return

                if op == "invalidate":
                    await drain_inflight()
                    if pool is not None:
                        await safe_close_pool(pool)
                    pool = None
                    ollama_tools = []
                    routes = {}
                    fingerprint = None
                    if not future.done():
                        future.set_result(None)
                    continue

                if op == "ensure_connected":
                    servers = payload
                    safe_servers = [
                        server for server in servers if validate_server_config(server)
                    ]
                    next_fingerprint = _server_fingerprint(safe_servers)
                    # 동일 지문은 inflight tool을 유지 / Keep in-flight tools on cache hit
                    if not reconnect_required(pool, fingerprint, next_fingerprint):
                        if not future.done():
                            future.set_result((pool, ollama_tools, routes))
                        continue

                    await drain_inflight()
                    if pool is not None:
                        await safe_close_pool(pool)
                        pool = None

                    if not safe_servers:
                        ollama_tools = []
                        routes = {}
                        fingerprint = next_fingerprint
                        if not future.done():
                            future.set_result((McpSessionPool(), [], {}))
                        continue

                    pool, ollama_tools, routes = await connect_and_list_tools(safe_servers)
                    fingerprint = next_fingerprint
                    if not future.done():
                        future.set_result((pool, ollama_tools, routes))
                    continue

                if op == "call_tool":
                    if pool is None:
                        raise RuntimeError("MCP pool is not connected.")
                    tool_payload = payload if isinstance(payload, dict) else {}
                    server_id = str(tool_payload.get("server_id", ""))
                    # 터미널은 호출 시점에도 ack 재검증 / Re-check risk ack at invoke time
                    if server_id == MCP_TERMINAL_SERVER_ID:
                        from local_pixel_office.config import AppConfig

                        if not AppConfig.load().mcp_terminal_risk_ack:
                            if not future.done():
                                future.set_result(
                                    "Error: Terminal MCP is blocked until you "
                                    "acknowledge the high-risk warning in MCP settings."
                                )
                            continue
                    if server_id == MCP_JAMF_PRO_SERVER_ID:
                        from local_pixel_office.config import AppConfig

                        if not AppConfig.load().jamf_pro_ack:
                            if not future.done():
                                future.set_result(
                                    "Error: Jamf Pro MCP is blocked until you "
                                    "acknowledge the read-only connection warning "
                                    "in MCP settings."
                                )
                            continue
                    task = asyncio.create_task(
                        run_call_tool(
                            pool,
                            server_id,
                            str(tool_payload.get("tool_name", "")),
                            dict(tool_payload.get("arguments", {})),
                            future,
                        )
                    )
                    inflight.add(task)
                    task.add_done_callback(inflight.discard)
                    continue

                if not future.done():
                    future.set_exception(RuntimeError(f"Unknown MCP pool operation: {op}"))
            except Exception as exc:
                if not future.done():
                    future.set_exception(exc)

    def invalidate(self, *, wait: bool = True) -> None:
        """설정 변경 시 풀 무효화 / Drop cached pool after config change."""
        if not self._bootstrapped:
            return
        if wait:
            try:
                self._submit_sync("invalidate", timeout=MCP_POOL_MUTATE_TIMEOUT_SEC)
            except Exception:
                logger.exception("MCP pool invalidate failed")
            return
        # UI 스레드를 막지 않고 워커 큐에만 넣음 / Enqueue without blocking the UI thread
        try:
            mcp_async_runner.submit(self._dispatch("invalidate"))
        except Exception:
            logger.exception("MCP pool invalidate (async) failed")

    def shutdown(self) -> None:
        """앱 종료 시 풀 정리 / Close pool on application shutdown."""
        if self._bootstrapped:
            try:
                self._submit_sync("shutdown", timeout=MCP_POOL_MUTATE_TIMEOUT_SEC)
            except Exception:
                logger.exception("MCP pool shutdown failed")
        # shutdown 요청을 먼저 기록해 재부트스트랩을 막는다
        # Mark shutdown before clearing state so a timed-out worker is not replaced
        self._shutdown_requested = True
        mcp_async_runner.shutdown()
        if mcp_async_runner.is_loop_alive():
            # join 실패 시 기존 워커 참조를 유지 / Keep the live worker; never spawn a second one
            return
        self._bootstrapped = False
        self._queue = None
        self._async_bootstrap_lock = None


mcp_pool_manager = McpPoolManager()
