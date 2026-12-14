"""에이전트 메타 영속화 믹스인 / Agent metadata persistence mixin."""

from __future__ import annotations

from typing import Any

from local_pixel_office.agent_history_store import (
    delete_agent_history,
    load_agent_history,
    messages_from_meta,
    meta_without_messages,
    save_agent_history,
)
from local_pixel_office.agent_memory_store import delete_agent_memory
from local_pixel_office.agent_notices import agent_name_for_palette, pick_diverse_palette
from local_pixel_office.agent_profiles import normalize_agent_profile
from local_pixel_office.constants import AGENT_PERSIST_DEBOUNCE_MS, MAX_AGENTS
from local_pixel_office.draft_store import delete_draft
from local_pixel_office.models import Agent, AgentStatus, ChatMessage


class AgentManagerPersistMixin:
    """복원·저장·CRUD / Restore, persist, and agent CRUD helpers."""

    def restore_from_config(self) -> None:
        """저장된 에이전트 복원 / Restore agents from persisted metadata."""
        restored_ids: list[int] = []
        entries = sorted(
            (
                (int(key), value)
                for key, value in self.config.agent_meta.items()
                if str(key).isdigit() and isinstance(value, dict)
            ),
            key=lambda pair: pair[0],
        )
        for agent_id, meta in entries[:MAX_AGENTS]:
            inline_messages = messages_from_meta(meta)
            agent = Agent.from_meta(
                agent_id,
                meta_without_messages(meta),
                self.config.ollama_model,
            )
            if inline_messages:
                save_agent_history(
                    agent_id,
                    [
                        ChatMessage(role=item["role"], content=item["content"])
                        for item in inline_messages
                    ],
                )
            stored_messages = load_agent_history(agent_id)
            if stored_messages:
                agent.messages = stored_messages
            self.agents[agent_id] = agent
            restored_ids.append(agent_id)
        wanted = set(restored_ids)
        extra_ids = [agent_id for agent_id in list(self.agents) if agent_id not in wanted]
        for extra_id in extra_ids:
            self.remove_agent(extra_id)
        if restored_ids:
            self._next_id = max(self._next_id, max(restored_ids) + 1)
            self.agents_restored.emit(restored_ids)

    def persist_all(self) -> None:
        """전체 에이전트 상태 저장 / Persist all agent metadata."""
        self._flush_persist()

    def _sync_next_id_from_meta(self) -> None:
        """기존 메타 ID와 충돌 방지 / Advance next agent id past stored metadata."""
        ids = [int(key) for key in self.config.agent_meta if str(key).isdigit()]
        if ids:
            self._next_id = max(ids) + 1

    def persist_seat_assignments(self, agent_ids: set[int]) -> None:
        """자동 좌석 할당 저장 / Persist auto-assigned seats."""
        if not agent_ids:
            return
        if not any(agent_id in self.agents for agent_id in agent_ids):
            return
        self._persist()

    def update_agent_model(self, agent_id: int, model: str) -> None:
        """에이전트 모델 변경 저장 / Update and persist agent model."""
        agent = self.agents.get(agent_id)
        if not agent or not model or agent.model == model:
            return
        agent.model = model
        self._persist()

    def _persist(self) -> None:
        """에이전트 메타 지연 저장 / Schedule debounced agent metadata persist."""
        self._persist_timer.start(AGENT_PERSIST_DEBOUNCE_MS)

    def _flush_persist(self) -> None:
        """에이전트 메타 즉시 저장 / Flush pending debounced persist immediately."""
        if self._persist_timer.isActive():
            self._persist_timer.stop()
        self._persist_now()

    def _persist_now(self) -> None:
        """에이전트 메타 저장 / Persist agent metadata."""
        meta_payload: dict[str, dict[str, Any]] = {}
        for agent in self.agents.values():
            save_agent_history(agent.id, agent.messages)
            meta_payload[str(agent.id)] = agent.to_meta(include_messages=False)
        self.config.agent_meta = meta_payload
        self.config.save()

    def create_agent(
        self,
        model: str | None = None,
        palette: int | None = None,
        hue_shift: int | None = None,
        profile: str | None = None,
    ) -> Agent | None:
        """새 에이전트 생성 / Create a new agent."""
        if len(self.agents) >= MAX_AGENTS:
            return None
        agent_id = self._next_id
        self._next_id += 1
        if palette is None:
            chosen_palette, chosen_hue = pick_diverse_palette(list(self.agents.values()))
        else:
            chosen_palette = max(0, min(5, palette))
            chosen_hue = 0 if hue_shift is None else hue_shift
        agent = Agent(
            id=agent_id,
            name=agent_name_for_palette(chosen_palette, list(self.agents.values())),
            model=model or self.config.ollama_model,
            palette=chosen_palette,
            hue_shift=chosen_hue,
            profile=normalize_agent_profile(profile, chosen_palette),
            status=AgentStatus.IDLE,
        )
        self.agents[agent_id] = agent
        self._persist()
        self.agent_created.emit(agent_id)
        return agent

    def remove_agent(self, agent_id: int) -> None:
        """에이전트 제거 / Remove agent."""
        self._stop_worker(agent_id)
        self._last_model_prompts.pop(agent_id, None)
        if agent_id in self.agents:
            del self.agents[agent_id]
            delete_agent_history(agent_id)
            delete_agent_memory(agent_id)
            delete_draft(agent_id)
            self._flush_persist()
            self.agent_removed.emit(agent_id)

    def clear_agent_history(self, agent_id: int) -> None:
        """대화 히스토리만 초기화 / Clear chat history without removing the agent."""
        agent = self.agents.get(agent_id)
        if not agent:
            return
        if agent.is_streaming:
            self._stop_worker(agent_id)
        agent.messages.clear()
        agent.is_streaming = False
        agent.error_message = None
        # 프롬프트 스냅샷도 함께 제거 / Drop last model prompt with history
        self._last_model_prompts.pop(agent_id, None)
        self._set_status(agent_id, AgentStatus.IDLE)
        self._flush_persist()

    def get_agent(self, agent_id: int) -> Agent | None:
        """에이전트 조회 / Get agent by ID."""
        return self.agents.get(agent_id)

    def set_agent_seat(self, agent_id: int, seat_id: str | None) -> None:
        """좌석 할당 / Assign seat to agent."""
        agent = self.agents.get(agent_id)
        if not agent:
            return
        agent.seat_id = seat_id
        self._persist()

    def _set_status(self, agent_id: int, status: AgentStatus) -> None:
        """상태 변경 알림 / Set status and notify."""
        agent = self.agents.get(agent_id)
        if not agent:
            return
        agent.status = status
        self.agent_status_changed.emit(agent_id, status.value)

    def clear_waiting(self, agent_id: int) -> None:
        """대기 상태 해제 / Clear waiting status after user acknowledges."""
        agent = self.agents.get(agent_id)
        if agent and agent.status == AgentStatus.WAITING:
            self._set_status(agent_id, AgentStatus.IDLE)
