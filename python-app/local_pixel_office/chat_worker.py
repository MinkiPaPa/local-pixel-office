"""백그라운드 채팅 워커 / Background chat worker for Ollama streaming."""

from __future__ import annotations

import threading
from typing import Any

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from local_pixel_office.config import AppConfig
from local_pixel_office.mcp.tool_loop import run_chat_with_mcp
from local_pixel_office.ollama_client import OllamaClient
from local_pixel_office.prompt_snapshot import (
    ModelPromptSnapshot,
    sanitize_messages_for_storage,
)
from local_pixel_office.rag.query_classifier import QueryIntent, classify_query
from local_pixel_office.rag.query_router import (
    is_rag_inventory_query,
    looks_like_document_query,
    should_use_mcp_tools,
)
from local_pixel_office.rag.service import rag_service


class _ChatWorker(QThread):
    """백그라운드 Ollama 채팅 워커 / Background Ollama chat worker."""

    token_received = pyqtSignal(int, str)
    tool_started = pyqtSignal(int, str, object)
    mcp_progress = pyqtSignal(int, str, object)
    # 도구 승인: holder list에 True/False / Fill holder with allow bool
    # args: agent_id, server_id, tool_name, arguments, holder
    tool_confirm_requested = pyqtSignal(int, str, str, object, object)
    # 구 시그널 호환 유지 / Legacy alias used by older tests
    terminal_confirm_requested = pyqtSignal(int, str, object, object)
    # 모델에 실제로 넣을 메시지 스냅샷 / Snapshot of messages bound for the model API
    prompt_captured = pyqtSignal(int, object)
    finished_ok = pyqtSignal(int, str, bool)
    failed = pyqtSignal(int, str)

    def __init__(
        self,
        agent_id: int,
        client: OllamaClient,
        model: str,
        preamble_messages: list[dict[str, Any]],
        history_messages: list[dict[str, Any]],
        config: AppConfig,
        user_query: str,
        mcp_enabled: bool,
        cancel_event: threading.Event,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        # 빈 objectName 시 Abort 진단 어려움 / Name thread for crash diagnostics
        self.setObjectName(f"ChatWorker-{agent_id}")
        self.agent_id = agent_id
        self.client = client
        self.model = model
        self.preamble_messages = preamble_messages
        self.history_messages = history_messages
        self.config = config
        self.user_query = user_query
        self.mcp_enabled = mcp_enabled
        self._cancel_event = cancel_event

    def _is_cancelled(self) -> bool:
        """취소 요청 여부 / Whether cooperative cancel was requested."""
        return self._cancel_event.is_set()

    def _on_token(self, token: str) -> None:
        """스트리밍 토큰 전달 / Forward streamed token to UI."""
        if token:
            self.token_received.emit(self.agent_id, token)

    def _on_tool(self, tool_name: str, arguments: dict[str, Any]) -> None:
        """MCP tool 실행 알림 / Notify UI that an MCP tool is running."""
        self.tool_started.emit(self.agent_id, tool_name, arguments)

    def _confirm_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> bool:
        """
        메인 스레드에서 MCP 도구 실행 확인.
        Ask the UI thread to confirm a tool call (BlockingQueuedConnection).
        """
        holder: list[bool] = []
        self.tool_confirm_requested.emit(
            self.agent_id,
            server_id,
            tool_name,
            arguments,
            holder,
        )
        return bool(holder and holder[0])

    def _confirm_terminal(self, tool_name: str, arguments: dict[str, Any]) -> bool:
        """레거시 터미널 확인 래퍼 / Legacy terminal-only confirm wrapper."""
        from local_pixel_office.constants import MCP_TERMINAL_SERVER_ID

        return self._confirm_tool(MCP_TERMINAL_SERVER_ID, tool_name, arguments)

    def _on_progress(self, phase: str, payload: dict[str, Any]) -> None:
        """MCP 진행 상태 알림 / Notify UI about MCP loop progress."""
        self.mcp_progress.emit(self.agent_id, phase, payload)

    def run(self) -> None:
        """스트리밍 응답 수신 / Receive streaming response."""
        try:
            messages = list(self.preamble_messages)
            # 문서성 질의는 MCP여도 local RAG 유지 / Keep local RAG for document-like questions
            use_mcp_now = self.mcp_enabled and should_use_mcp_tools(self.user_query)
            classification = classify_query(self.user_query)
            keep_local_rag = (
                classification.primary == QueryIntent.DOCUMENT
                or classification.scores.get(QueryIntent.DOCUMENT, 0) >= 2
                or looks_like_document_query(self.user_query)
                or is_rag_inventory_query(self.user_query)
            )
            skip_local_rag = use_mcp_now and not keep_local_rag
            # 목록 질문은 MCP여도 로컬 인벤토리 유지 / Always keep inventory for RAG list questions
            if is_rag_inventory_query(self.user_query):
                skip_local_rag = False
            rag_context = rag_service.retrieve_system_message(
                self.client,
                self.user_query,
                self.config,
                skip_local=skip_local_rag,
                should_cancel=self._is_cancelled,
            )
            if self._is_cancelled():
                return
            if rag_context:
                messages.append({"role": "system", "content": rag_context})
            messages.extend(self.history_messages)
            # 검사기용: API 직전 전체 요청 / Capture full outbound messages for inspector
            snapshot = ModelPromptSnapshot(
                agent_id=self.agent_id,
                model=self.model,
                user_query=self.user_query,
                mcp_enabled=self.mcp_enabled,
                # 이미지 blob 없이 보관 / Store without image/base64 payloads
                messages=sanitize_messages_for_storage(messages),
            )
            self.prompt_captured.emit(self.agent_id, snapshot)
            result = run_chat_with_mcp(
                self.client,
                self.model,
                messages,
                self.mcp_enabled,
                on_token=self._on_token,
                on_tool=self._on_tool,
                on_progress=self._on_progress,
                should_cancel=self._is_cancelled,
                config=self.config,
                confirm_tool=self._confirm_tool,
            )
            if self._is_cancelled():
                return
            self.finished_ok.emit(
                self.agent_id,
                result.text,
                result.hit_tool_round_limit,
            )
        except Exception as exc:  # noqa: BLE001 - surface to UI
            if self._is_cancelled():
                return
            self.failed.emit(self.agent_id, str(exc))
