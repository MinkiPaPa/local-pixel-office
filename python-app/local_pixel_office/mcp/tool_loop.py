"""Ollama + MCP tool loop / Chat loop with MCP tool execution."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any

from local_pixel_office.config import AppConfig
from local_pixel_office.constants import (
    MCP_CHAT_LOOP_TIMEOUT_SEC,
    MCP_JAMF_PRO_SERVER_ID,
    MCP_MAX_TOOL_ROUNDS,
    MCP_TERMINAL_SERVER_ID,
    MCP_TOOL_CALL_TIMEOUT_SEC,
)
from local_pixel_office.mcp.tool_approval import requires_user_confirm
from local_pixel_office.mcp.async_runner import mcp_async_runner
from local_pixel_office.mcp.chat_result import McpChatResult
from local_pixel_office.mcp.config_store import enabled_servers
from local_pixel_office.mcp.errors import (
    clamp_mcp_chat_timeout_sec,
    clamp_mcp_max_tool_rounds,
    format_mcp_timeout_error,
)
from local_pixel_office.mcp.pool_manager import mcp_pool_manager
from local_pixel_office.mcp.tool_activity import (
    MCP_PROGRESS_CONNECT,
    MCP_PROGRESS_ROUND,
    MCP_PROGRESS_SUMMARIZE,
    MCP_PROGRESS_TOOL_DONE,
    tool_result_success,
)
from local_pixel_office.ollama_client import OllamaClient


def _fallback_text_from_tool_outputs(tool_outputs: list[str]) -> str:
    """
    도구 결과 후 빈 모델 답변 대체.
    Some models return empty content after tools; surface recent tool outputs.
    """
    chunks = [text.strip() for text in tool_outputs if str(text or "").strip()]
    if not chunks:
        return ""
    body = "\n\n---\n\n".join(chunks[-3:])
    return (
        "(모델이 도구 실행 후 빈 답변을 반환해, 최근 도구 결과를 그대로 표시합니다.)\n\n"
        f"{body}"
    )


def _emit_progress(
    on_progress: Callable[[str, dict[str, Any]], None] | None,
    phase: str,
    payload: dict[str, Any] | None = None,
) -> None:
    """MCP 진행 콜백 호출 / Invoke MCP progress callback if registered."""
    if on_progress is not None:
        on_progress(phase, payload or {})


def _parse_tool_arguments(raw: Any) -> dict[str, Any]:
    """tool 인자 파싱 / Parse tool call arguments."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    return {}


def _extract_tool_calls(message: dict[str, Any]) -> list[dict[str, Any]]:
    """assistant 메시지에서 tool_calls 추출 / Extract tool calls from assistant message."""
    tool_calls = message.get("tool_calls") or []
    normalized: list[dict[str, Any]] = []
    for call in tool_calls:
        function = call.get("function") or {}
        name = function.get("name", "")
        if not name:
            continue
        normalized.append(
            {
                "id": str(call.get("id", "") or ""),
                "name": name,
                "arguments": _parse_tool_arguments(function.get("arguments", {})),
            }
        )
    return normalized


def _stream_text_response(
    client: OllamaClient,
    model: str,
    messages: list[dict[str, Any]],
    on_token: Callable[[str], None] | None,
    should_cancel: Callable[[], bool] | None = None,
) -> str:
    """최종 텍스트 스트리밍 / Stream a plain-text assistant response."""
    chunks: list[str] = []
    for token in client.chat_stream(model, messages, should_cancel=should_cancel):
        chunks.append(token)
        if on_token:
            on_token(token)
    return "".join(chunks)


async def _call_ollama_message(
    client: OllamaClient,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    should_cancel: Callable[[], bool] | None,
    on_token: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Ollama 단일 응답 (스레드 오프로드) / Ollama chat message off the asyncio loop."""
    return await asyncio.to_thread(
        client.chat_message,
        model,
        messages,
        tools,
        should_cancel,
        on_token,
    )


async def _call_ollama_chat(
    client: OllamaClient,
    model: str,
    messages: list[dict[str, Any]],
    on_token: Callable[[str], None] | None,
    should_cancel: Callable[[], bool] | None,
) -> str:
    """Ollama 스트리밍 채팅 (스레드 오프로드) / Ollama chat off the asyncio loop."""
    return await asyncio.to_thread(
        client.chat,
        model,
        messages,
        on_token,
        should_cancel,
    )


def resolve_tool_route(
    namespaced: str,
    routes: dict[str, Any],
) -> tuple[str, str] | None:
    """
    광고된 route만 허용한다 (이름 분할 폴백 없음).
    Resolve only advertised tool routes; do not split unknown names.
    """
    route = routes.get(namespaced)
    if route is None:
        return None
    return route.server_id, route.tool_name


async def _invoke_mcp_tool(
    server_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    allowed_server_ids: set[str],
) -> str:
    """MCP tool 호출 / Invoke MCP tool through the pool worker queue."""
    if server_id not in allowed_server_ids:
        return f"Error: MCP server `{server_id}` is not enabled."
    if server_id == MCP_JAMF_PRO_SERVER_ID:
        # GUI Keychain과 동일 프로세스에서 Jamf API 호출 / Avoid subprocess credential isolation
        from local_pixel_office.jamf_pro.tool_dispatch import invoke_jamf_pro_tool

        return await asyncio.wait_for(
            asyncio.to_thread(invoke_jamf_pro_tool, tool_name, arguments),
            timeout=MCP_TOOL_CALL_TIMEOUT_SEC,
        )
    return await asyncio.wait_for(
        mcp_pool_manager.call_tool(server_id, tool_name, arguments),
        timeout=MCP_TOOL_CALL_TIMEOUT_SEC,
    )


async def _run_async_loop(
    client: OllamaClient,
    model: str,
    messages: list[dict[str, Any]],
    on_token: Callable[[str], None] | None,
    on_tool: Callable[[str, dict[str, Any]], None] | None,
    should_cancel: Callable[[], bool] | None = None,
    max_tool_rounds: int = MCP_MAX_TOOL_ROUNDS,
    on_progress: Callable[[str, dict[str, Any]], None] | None = None,
    *,
    terminal_risk_ack: bool = False,
    jamf_pro_ack: bool = False,
    terminal_confirm_each: bool = False,
    tool_confirm_writes: bool = False,
    confirm_tool: Callable[[str, str, dict[str, Any]], bool] | None = None,
) -> McpChatResult:
    """비동기 MCP tool loop / Async MCP-enabled chat loop."""
    _emit_progress(on_progress, MCP_PROGRESS_CONNECT)
    servers = enabled_servers()
    # ack 없으면 터미널 서버를 schema에서도 제외 / Hide terminal tools until risk ack
    if not terminal_risk_ack:
        servers = [server for server in servers if server.id != MCP_TERMINAL_SERVER_ID]
    if not jamf_pro_ack:
        servers = [server for server in servers if server.id != MCP_JAMF_PRO_SERVER_ID]
    _pool, ollama_tools, routes = await mcp_pool_manager.ensure_connected(servers)
    allowed_server_ids = {server.id for server in servers}
    if not ollama_tools:
        text = await _call_ollama_chat(client, model, messages, on_token, should_cancel)
        return McpChatResult(text=text)

    working_messages = list(messages)
    tool_outputs: list[str] = []
    for round_idx in range(max_tool_rounds):
        round_num = round_idx + 1
        if should_cancel and should_cancel():
            return McpChatResult(text="")
        _emit_progress(
            on_progress,
            MCP_PROGRESS_ROUND,
            {"round": round_num, "max_rounds": max_tool_rounds, "step": "ollama"},
        )
        response = await _call_ollama_message(
            client,
            model,
            working_messages,
            ollama_tools,
            should_cancel,
            None,  # tool round에서는 UI 토큰 억제 / Suppress mid-round tokens
        )
        tool_calls = _extract_tool_calls(response)
        content = str(response.get("content", "") or "")

        if not tool_calls:
            text = content.strip()
            # gemma 등: 도구 후 빈 content → 도구 결과로 대체
            # Empty post-tool answers: surface recent tool outputs instead of blank chat
            if not text and tool_outputs:
                text = _fallback_text_from_tool_outputs(tool_outputs)
            if on_token and text:
                on_token(text)
            return McpChatResult(text=text)

        assistant_message = {
            "role": "assistant",
            "content": content,
            "tool_calls": response.get("tool_calls", []),
        }
        working_messages.append(assistant_message)

        _emit_progress(
            on_progress,
            MCP_PROGRESS_ROUND,
            {"round": round_num, "max_rounds": max_tool_rounds, "step": "tools"},
        )
        for call in tool_calls:
            if should_cancel and should_cancel():
                return McpChatResult(text="")
            namespaced = call["name"]
            arguments = call.get("arguments", {})
            if on_tool:
                on_tool(namespaced, arguments)
            resolved = resolve_tool_route(namespaced, routes)
            if resolved is None:
                tool_text = f"Error: unknown tool `{namespaced}`."
                route_server, route_tool = "", ""
            else:
                route_server, route_tool = resolved

            # 터미널 MCP는 설정에서 위험 고지 확인 필요 / Require terminal risk ack
            if (
                route_server == MCP_TERMINAL_SERVER_ID
                and not terminal_risk_ack
            ):
                tool_text = (
                    "Error: Terminal MCP is blocked until you acknowledge the "
                    "high-risk warning in MCP settings "
                    "(터미널 MCP 고위험 기능 이해 확인)."
                )
            elif route_server == MCP_JAMF_PRO_SERVER_ID and not jamf_pro_ack:
                tool_text = (
                    "Error: Jamf Pro MCP is blocked until you acknowledge the "
                    "read-only connection warning in MCP settings."
                )
            elif (
                requires_user_confirm(
                    route_server,
                    route_tool,
                    terminal_confirm_each=terminal_confirm_each,
                    tool_confirm_writes=tool_confirm_writes,
                )
                and confirm_tool is not None
            ):
                confirm_args = arguments if isinstance(arguments, dict) else {}
                allowed = bool(
                    confirm_tool(
                        route_server,
                        route_tool,
                        confirm_args,
                    )
                )
                if route_server == MCP_TERMINAL_SERVER_ID:
                    from local_pixel_office.mcp.terminal_audit import append_terminal_audit

                    # Confirm 결과도 감사에 남김 / Audit allow/deny at confirmation gate
                    append_terminal_audit(
                        event="allowed" if allowed else "denied",
                        tool=route_tool,
                        command=str(confirm_args.get("command") or ""),
                        cwd=str(confirm_args.get("working_directory") or ""),
                        detail="user_confirm",
                    )
                if not allowed:
                    tool_text = (
                        f"Error: MCP tool `{route_server}/{route_tool}` was denied "
                        "by the user in the confirmation dialog."
                    )
                elif route_server and route_tool:
                    tool_text = await _invoke_mcp_tool(
                        route_server,
                        route_tool,
                        arguments,
                        allowed_server_ids=allowed_server_ids,
                    )
                else:
                    tool_text = f"Error: unknown tool `{namespaced}`."
            elif route_server and route_tool:
                tool_text = await _invoke_mcp_tool(
                    route_server,
                    route_tool,
                    arguments,
                    allowed_server_ids=allowed_server_ids,
                )
            else:
                tool_text = f"Error: unknown tool `{namespaced}`."
            tool_outputs.append(tool_text)
            _emit_progress(
                on_progress,
                MCP_PROGRESS_TOOL_DONE,
                {
                    "round": round_num,
                    "max_rounds": max_tool_rounds,
                    "tool_name": namespaced,
                    "success": tool_result_success(tool_text),
                    "preview": tool_text[:120],
                },
            )
            tool_message: dict[str, Any] = {
                "role": "tool",
                "content": tool_text,
            }
            tool_id = call.get("id", "")
            if tool_id:
                tool_message["tool_call_id"] = tool_id
            tool_message["name"] = namespaced
            working_messages.append(tool_message)

    if should_cancel and should_cancel():
        return McpChatResult(text="")
    _emit_progress(on_progress, MCP_PROGRESS_SUMMARIZE)
    working_messages.append(
        {
            "role": "system",
            "content": (
                f"MCP tool round limit ({max_tool_rounds}) reached. "
                "Summarize completed work and list remaining steps. "
                "Tell the user they can send 'continue' to proceed."
            ),
        }
    )
    text = await asyncio.to_thread(
        _stream_text_response,
        client,
        model,
        working_messages,
        on_token,
        should_cancel,
    )
    cleaned = str(text or "").strip()
    if not cleaned and tool_outputs:
        cleaned = _fallback_text_from_tool_outputs(tool_outputs)
        if on_token and cleaned:
            on_token(cleaned)
    return McpChatResult(text=cleaned, hit_tool_round_limit=True)


def run_chat_with_mcp(
    client: OllamaClient,
    model: str,
    messages: list[dict[str, Any]],
    mcp_enabled: bool,
    on_token: Callable[[str], None] | None = None,
    on_tool: Callable[[str, dict[str, Any]], None] | None = None,
    on_progress: Callable[[str, dict[str, Any]], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    config: AppConfig | None = None,
    confirm_tool: Callable[[str, str, dict[str, Any]], bool] | None = None,
    # 구 API 호환 / Legacy alias (tool_name, args) — wraps as terminal confirm
    confirm_terminal: Callable[[str, dict[str, Any]], bool] | None = None,
) -> McpChatResult:
    """MCP tool loop 동기 진입점 / Sync entrypoint for MCP-enabled chat."""
    servers = enabled_servers()
    max_tool_rounds = clamp_mcp_max_tool_rounds(
        config.mcp_max_tool_rounds if config else MCP_MAX_TOOL_ROUNDS
    )
    chat_timeout_sec = clamp_mcp_chat_timeout_sec(
        config.mcp_chat_timeout_sec if config else MCP_CHAT_LOOP_TIMEOUT_SEC
    )
    if not mcp_enabled or not servers:
        if on_token:
            chunks: list[str] = []
            for token in client.chat_stream(
                model, messages, should_cancel=should_cancel
            ):
                chunks.append(token)
                on_token(token)
            return McpChatResult(text="".join(chunks))
        text = client.chat(model, messages, should_cancel=should_cancel)
        return McpChatResult(text=text)

    # confirm_tool 우선, 없으면 legacy confirm_terminal 래핑
    # Prefer confirm_tool; wrap legacy confirm_terminal when needed
    active_confirm = confirm_tool
    if active_confirm is None and confirm_terminal is not None:

        def _legacy_confirm(
            server_id: str, tool_name: str, arguments: dict[str, Any]
        ) -> bool:
            if server_id != MCP_TERMINAL_SERVER_ID:
                return True
            return bool(confirm_terminal(tool_name, arguments))

        active_confirm = _legacy_confirm

    try:
        return mcp_async_runner.run(
            _run_async_loop(
                client,
                model,
                messages,
                on_token,
                on_tool,
                should_cancel,
                max_tool_rounds=max_tool_rounds,
                on_progress=on_progress,
                terminal_risk_ack=bool(
                    config.mcp_terminal_risk_ack if config else False
                ),
                jamf_pro_ack=bool(config.jamf_pro_ack if config else False),
                terminal_confirm_each=bool(
                    config.mcp_terminal_confirm_each if config else False
                ),
                tool_confirm_writes=bool(
                    config.mcp_tool_confirm_writes if config else False
                ),
                confirm_tool=active_confirm,
            ),
            timeout=chat_timeout_sec,
        )
    except FuturesTimeoutError as exc:
        raise TimeoutError(
            format_mcp_timeout_error(chat_timeout_sec, max_tool_rounds)
        ) from exc
