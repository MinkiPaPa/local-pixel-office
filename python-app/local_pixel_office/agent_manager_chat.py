"""채팅·핸드오프·랭킹 믹스인 / Chat send, callbacks, ranking, and handoff mixin."""

from __future__ import annotations

import threading
from typing import Any

from PyQt6.QtCore import Qt

from local_pixel_office.agent_memory_store import (
    append_agent_memory,
    format_memory_system_prompt,
    load_agent_memory,
)
from local_pixel_office.agent_notices import (
    build_handoff_notice_message,
    build_mail_inbox_notice_message,
    build_watch_index_notice_message,
    resolve_user_query,
)
from local_pixel_office.agent_profiles import build_profile_mcp_prompt
from local_pixel_office.artifact_store import artifact_store
from local_pixel_office.chat_attachments import (
    ChatAttachment,
    apply_attachments_to_api_messages,
    build_attachment_system_message,
    format_user_display_text,
    image_attachments,
)
from local_pixel_office.chat_context import trim_messages_for_context
from local_pixel_office.chat_worker import _ChatWorker
from local_pixel_office.constants import CHAT_CONTINUE_USER_MESSAGE
from local_pixel_office.mcp.tool_activity import MCP_PROGRESS_TOOL_DONE
from local_pixel_office.models import Agent, AgentStatus, ChatMessage
from local_pixel_office.ollama_vision import image_attachment_validation_error
from local_pixel_office.prompt_snapshot import ModelPromptSnapshot
from local_pixel_office.rag.query_router import should_search_web, should_use_mcp_tools


class AgentManagerChatMixin:
    """메시지 전송·콜백·랭킹·공지 / Send, worker callbacks, ranking, notices."""

    def lowest_rank_available_agent(self) -> Agent | None:
        """최하위 직급·대기 가능 에이전트 / Lowest-rank agent that can receive a notice."""
        return self.nth_lowest_rank_available_agent(1)

    def highest_rank_available_agent(self) -> Agent | None:
        """
        최상위 직급·대기 가능 에이전트.
        Highest-rank idle agent (watch-folder index checker).
        """
        candidates = self._available_agents()
        if not candidates:
            return None
        # palette 값이 작을수록 높은 직급 / Lower palette = higher rank (리더=0)
        return min(candidates, key=lambda agent: (agent.palette, agent.id))

    def nth_lowest_rank_available_agent(self, n: int = 1) -> Agent | None:
        """
        n번째로 낮은 직급 에이전트.
        Nth-lowest rank available agent (1=lowest/인턴, 2=second-lowest/사원…).
        """
        candidates = self._available_agents()
        if not candidates or n < 1:
            return None
        # palette 값이 클수록 낮은 직급 / Higher palette = lower rank
        palettes = sorted({agent.palette for agent in candidates}, reverse=True)
        target_palette = palettes[min(n - 1, len(palettes) - 1)]
        same_rank = [agent for agent in candidates if agent.palette == target_palette]
        return min(same_rank, key=lambda agent: agent.id)

    def _available_agents(
        self,
        *,
        exclude_ids: set[int] | frozenset[int] | None = None,
    ) -> list[Agent]:
        """대기 가능 에이전트 목록 / Agents that can receive notice or a new chat."""
        excluded = exclude_ids or set()
        return [
            agent
            for agent in self.agents.values()
            if agent.id not in excluded
            and not agent.is_streaming
            and agent.status not in (AgentStatus.THINKING, AgentStatus.RESPONDING)
        ]

    def next_available_agent(
        self,
        *,
        exclude_ids: set[int] | frozenset[int] | None = None,
    ) -> Agent | None:
        """
        제외 목록을 뺀 최하위 직급 idle 에이전트.
        Lowest-rank available agent excluding the given ids (for analyst handoff).
        """
        candidates = self._available_agents(exclude_ids=exclude_ids)
        if not candidates:
            return None
        return min(candidates, key=lambda agent: (-agent.palette, agent.id))

    def post_watch_index_notice(self, agent_id: int, file_paths: list[str]) -> bool:
        """감시 인덱싱 확인 안내 게시 / Post watch-folder index confirmation to checker."""
        agent = self.agents.get(agent_id)
        if not agent or agent.is_streaming:
            return False
        cleaned = [str(path).strip() for path in file_paths if str(path).strip()]
        if not cleaned:
            return False
        agent.messages.append(
            ChatMessage(
                role="assistant",
                content=build_watch_index_notice_message(cleaned),
            )
        )
        agent.error_message = None
        self._set_status(agent_id, AgentStatus.WAITING)
        self._flush_persist()
        self.agent_notice_posted.emit(agent_id)
        return True

    def post_mail_inbox_notice(self, agent_id: int, notice_text: str) -> bool:
        """수신함 메일 안내 메시지 게시 / Post latest-inbox email notice to chat."""
        agent = self.agents.get(agent_id)
        if not agent or agent.is_streaming:
            return False
        text = notice_text.strip()
        if not text:
            return False
        agent.messages.append(
            ChatMessage(role="assistant", content=build_mail_inbox_notice_message(text))
        )
        agent.error_message = None
        self._set_status(agent_id, AgentStatus.WAITING)
        self._flush_persist()
        self.agent_notice_posted.emit(agent_id)
        return True

    def send_message(
        self,
        agent_id: int,
        user_text: str,
        attachments: list[ChatAttachment] | None = None,
        *,
        allow_mcp: bool = True,
    ) -> None:
        """사용자 메시지 전송 및 Ollama 스트리밍 / Send user message to Ollama."""
        agent = self.agents.get(agent_id)
        if not agent or agent.is_streaming:
            return
        loaded: list[ChatAttachment] = list(attachments or [])
        vision_error = image_attachment_validation_error(
            self.client,
            agent.model,
            bool(image_attachments(loaded)),
        )
        if vision_error:
            agent.error_message = vision_error
            self._set_status(agent_id, AgentStatus.ERROR)
            self.agent_error.emit(agent_id, vision_error)
            return

        display_text = format_user_display_text(user_text, loaded)
        if not display_text.strip():
            return

        agent.messages.append(ChatMessage(role="user", content=display_text))
        agent.is_streaming = True
        agent.error_message = None
        self._set_status(agent_id, AgentStatus.THINKING)
        self._flush_persist()

        preamble_messages: list[dict[str, Any]] = []
        if loaded:
            attachment_prompt = build_attachment_system_message(loaded)
            if attachment_prompt.strip():
                preamble_messages.append(
                    {
                        "role": "system",
                        "content": attachment_prompt,
                    }
                )
        user_query = resolve_user_query(user_text, display_text)
        # allow_mcp=False: 감시 자동 분석 등 MCP 억제 / Force-disable MCP tool loop
        use_mcp_query = bool(allow_mcp) and (
            should_use_mcp_tools(user_query) or user_query == CHAT_CONTINUE_USER_MESSAGE
        )
        if self.config.mcp_enabled and use_mcp_query:
            mcp_prompt = build_profile_mcp_prompt(
                self.config,
                agent.profile,
                agent.palette,
                user_query=user_query,
            )
            preamble_messages.append(
                {
                    "role": "system",
                    "content": mcp_prompt,
                }
            )
        if should_search_web(user_query) and self.config.web_search_enabled:
            preamble_messages.append(
                {
                    "role": "system",
                    "content": (
                        "The app already ran a web search for this question. "
                        "Use the web search results in the following system context to answer. "
                        "Do not refuse or claim you cannot access the internet. "
                        "Answer in the user's language and cite URLs when helpful."
                    ),
                }
            )
        # 장기 메모리 노트 주입 / Inject long-term memory notes into preamble
        memory_prompt = format_memory_system_prompt(load_agent_memory(agent_id))
        if memory_prompt.strip():
            preamble_messages.append({"role": "system", "content": memory_prompt})
        history_messages = [
            {"role": m.role, "content": m.content}
            for m in trim_messages_for_context(agent.messages)
            if m.role in ("user", "assistant", "system")
        ]
        history_messages = apply_attachments_to_api_messages(history_messages, loaded)

        generation = self._worker_generation.get(agent_id, 0) + 1
        self._worker_generation[agent_id] = generation
        cancel_event = threading.Event()
        self._cancel_events[agent_id] = cancel_event
        use_mcp = self.config.mcp_enabled and use_mcp_query
        worker_client = self._make_ollama_client()
        # 이전 워커가 finished 전이면 참조 유지 / Keep prior thread until its finished
        previous = self._workers.pop(agent_id, None)
        if previous is not None:
            self._retained_workers.add(previous)
        worker = _ChatWorker(
            agent_id,
            worker_client,
            agent.model,
            preamble_messages,
            history_messages,
            self.config,
            user_query,
            use_mcp,
            cancel_event,
            parent=self,
        )
        worker.token_received.connect(
            lambda aid, token, gen=generation: self._on_token(aid, token, gen)
        )
        worker.tool_started.connect(
            lambda aid, tool, args, gen=generation: self._on_tool_started(aid, tool, args, gen)
        )
        # 워커 스레드에서 메인 UI로 동기 확인 / Block worker until UI answers Yes/No
        worker.tool_confirm_requested.connect(
            self._on_tool_confirm_requested,
            Qt.ConnectionType.BlockingQueuedConnection,
        )
        # 레거시 시그널도 연결 (구 테스트/경로) / Also wire legacy terminal signal
        worker.terminal_confirm_requested.connect(
            self._on_terminal_confirm_requested,
            Qt.ConnectionType.BlockingQueuedConnection,
        )
        worker.mcp_progress.connect(
            lambda aid, phase, payload, gen=generation: self._on_mcp_progress(
                aid, phase, payload, gen
            )
        )
        worker.prompt_captured.connect(
            lambda aid, snapshot, gen=generation: self._on_prompt_captured(
                aid, snapshot, gen
            )
        )
        worker.finished_ok.connect(
            lambda aid, text, hit_limit, gen=generation: self._on_finished(
                aid, text, hit_limit, gen
            )
        )
        worker.failed.connect(
            lambda aid, error, gen=generation: self._on_failed(aid, error, gen)
        )
        worker.finished.connect(self._on_chat_worker_thread_finished)
        self._workers[agent_id] = worker
        worker.start()

    def get_last_model_prompt(self, agent_id: int) -> ModelPromptSnapshot | None:
        """에이전트 마지막 모델 요청 스냅샷 / Last outbound model prompt for agent."""
        return self._last_model_prompts.get(agent_id)

    def _on_prompt_captured(
        self,
        agent_id: int,
        snapshot: object,
        generation: int,
    ) -> None:
        """모델 요청 스냅샷 저장 / Store outbound prompt snapshot for inspector."""
        if self._is_stale_worker(agent_id, generation):
            return
        if not isinstance(snapshot, ModelPromptSnapshot):
            return
        self._last_model_prompts[agent_id] = snapshot
        self.model_prompt_captured.emit(agent_id)

    def _on_token(self, agent_id: int, token: str, generation: int) -> None:
        """스트리밍 토큰 수신 / Handle streaming token."""
        if self._is_stale_worker(agent_id, generation):
            return
        agent = self.agents.get(agent_id)
        if not agent or not agent.is_streaming:
            return
        if agent.status != AgentStatus.RESPONDING:
            self._set_status(agent_id, AgentStatus.RESPONDING)
        self.agent_token_received.emit(agent_id, token)

    def _on_tool_started(
        self,
        agent_id: int,
        tool_name: str,
        arguments: dict[str, Any],
        generation: int,
    ) -> None:
        """MCP tool 실행 시작 / Handle MCP tool execution."""
        if self._is_stale_worker(agent_id, generation):
            return
        self._set_status(agent_id, AgentStatus.THINKING)
        self.agent_tool_started.emit(agent_id, tool_name, arguments)

    def _on_tool_confirm_requested(
        self,
        agent_id: int,
        server_id: str,
        tool_name: str,
        arguments: object,
        holder: object,
    ) -> None:
        """
        MCP 도구 실행 전 확인 다이얼로그 (메인 스레드).
        Show Yes/No for gated MCP tools; append result into holder list.
        """
        from PyQt6.QtWidgets import QApplication, QMessageBox

        from local_pixel_office.mcp.tool_approval import (
            approval_dialog_title,
            summarize_tool_call,
        )

        args = arguments if isinstance(arguments, dict) else {}
        summary = summarize_tool_call(server_id, tool_name, args)
        parent = QApplication.activeWindow()
        reply = QMessageBox.question(
            parent,
            approval_dialog_title(server_id),
            (
                f"에이전트 #{agent_id}가 MCP 도구를 실행하려 합니다.\n\n"
                f"{summary}\n\n실행을 허용할까요?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        allowed = reply == QMessageBox.StandardButton.Yes
        if isinstance(holder, list):
            holder.append(allowed)

    def _on_terminal_confirm_requested(
        self,
        agent_id: int,
        tool_name: str,
        arguments: object,
        holder: object,
    ) -> None:
        """레거시 터미널 Confirm / Legacy terminal-only confirm handler."""
        from local_pixel_office.constants import MCP_TERMINAL_SERVER_ID

        self._on_tool_confirm_requested(
            agent_id,
            MCP_TERMINAL_SERVER_ID,
            tool_name,
            arguments,
            holder,
        )

    def remember(self, agent_id: int, note: str) -> bool:
        """장기 메모리에 노트 추가 / Append a long-term memory note."""
        if agent_id not in self.agents:
            return False
        return append_agent_memory(agent_id, note)

    def handoff(
        self,
        from_agent_id: int,
        to_agent_id: int,
        message: str,
        *,
        mode: str = "chat",
        allow_mcp: bool = False,
        remember_on_source: bool = True,
    ) -> bool:
        """
        에이전트 간 핸드오프.
        Hand off work from one agent to another (notice and/or chat).
        mode: ``notice`` | ``chat`` (chat also posts a notice on the target).
        """
        source = self.agents.get(from_agent_id)
        target = self.agents.get(to_agent_id)
        if source is None or target is None or from_agent_id == to_agent_id:
            return False
        body = str(message or "").strip()
        if not body:
            return False
        notice = build_handoff_notice_message(
            from_name=source.name,
            to_name=target.name,
            summary=body,
        )
        if remember_on_source:
            append_agent_memory(
                from_agent_id,
                f"Handed off to {target.name}: {body[:200]}",
            )
        # 수신 에이전트에 안내 메시지 / Always leave a notice on the target
        if target.is_streaming:
            return False
        target.messages.append(ChatMessage(role="assistant", content=notice))
        target.error_message = None
        self._set_status(to_agent_id, AgentStatus.WAITING)
        self._flush_persist()
        self.agent_notice_posted.emit(to_agent_id)
        artifact_store.add(
            f"핸드오프 {source.name}→{target.name}",
            body,
            kind="handoff",
            agent_id=to_agent_id,
        )
        if mode == "chat":
            # 분석/작업 실행 / Run a chat turn on the target
            prompt = f"[핸드오프 from {source.name}]\n{body}"
            self.send_message(to_agent_id, prompt, allow_mcp=allow_mcp)
        return True

    def _on_mcp_progress(
        self,
        agent_id: int,
        phase: str,
        payload: object,
        generation: int,
    ) -> None:
        """MCP 진행 상태 전달 / Forward MCP loop progress to UI."""
        if self._is_stale_worker(agent_id, generation):
            return
        data = payload if isinstance(payload, dict) else {}
        # 성공한 도구 결과를 아티팩트로 고정 / Pin successful tool previews as artifacts
        if phase == MCP_PROGRESS_TOOL_DONE and bool(data.get("success")):
            preview = str(data.get("preview") or "").strip()
            tool_name = str(data.get("tool_name") or "tool").strip()
            if preview:
                artifact_store.add(
                    tool_name,
                    preview,
                    kind="tool",
                    agent_id=agent_id,
                )
        self.agent_mcp_progress.emit(agent_id, phase, data)

    def _on_finished(
        self,
        agent_id: int,
        full_text: str,
        hit_tool_round_limit: bool,
        generation: int,
    ) -> None:
        """응답 완료 / Handle completed response."""
        if self._is_stale_worker(agent_id, generation):
            return
        agent = self.agents.get(agent_id)
        if not agent or not agent.is_streaming:
            return
        agent.messages.append(ChatMessage(role="assistant", content=full_text))
        agent.is_streaming = False
        self._release_worker(agent_id)
        self._set_status(agent_id, AgentStatus.WAITING)
        self._flush_persist()
        self.agent_response_finished.emit(agent_id, full_text)
        if hit_tool_round_limit:
            self.agent_continue_available.emit(agent_id)

    def _on_failed(self, agent_id: int, error: str, generation: int) -> None:
        """오류 처리 / Handle chat error."""
        if self._is_stale_worker(agent_id, generation):
            return
        agent = self.agents.get(agent_id)
        if not agent or not agent.is_streaming:
            return
        agent.is_streaming = False
        agent.error_message = error
        self._release_worker(agent_id)
        self._set_status(agent_id, AgentStatus.ERROR)
        self._flush_persist()
        self.agent_error.emit(agent_id, error)

    def is_ollama_available(self) -> bool:
        """Ollama 연결 가능 여부 / Check Ollama availability."""
        return self.client.is_available()

    def list_models(self) -> list[str]:
        """모델 이름 목록 / List model names."""
        return [m.name for m in self.client.list_models()]

    def configured_chat_models(self) -> set[str]:
        """에이전트가 사용할 수 있는 채팅 모델 / Chat models agents are allowed to use."""
        configured = [model.strip() for model in self.config.allowed_agent_models if model.strip()]
        if configured:
            return set(configured)
        models = {self.config.ollama_model.strip()}
        for agent in self.agents.values():
            model = agent.model.strip()
            if model:
                models.add(model)
        return {model for model in models if model}

    def filter_chat_models(
        self,
        models: list[str],
        ensure_model: str | None = None,
        *,
        only_configured: bool = False,
    ) -> list[str]:
        """HTTP 없이 채팅 모델 필터 / Filter chat models without a network call."""
        filtered = list(models)
        if only_configured:
            allowed = self.configured_chat_models()
            filtered = [model for model in filtered if model in allowed]
        selected = ensure_model.strip() if ensure_model else ""
        if selected and selected not in filtered:
            filtered = [selected, *filtered]
        return filtered

    def list_chat_models(
        self,
        ensure_model: str | None = None,
        *,
        only_configured: bool = False,
    ) -> list[str]:
        """채팅용 모델 목록 / List chat models, keeping the agent model if missing."""
        models = self.client.list_chat_models()
        return self.filter_chat_models(
            models,
            ensure_model,
            only_configured=only_configured,
        )
