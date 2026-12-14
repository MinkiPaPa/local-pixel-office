"""에이전트 생명주기 관리 / Agent lifecycle management.

구현은 믹스인으로 분리:
- agent_manager_persist: 복원·저장·CRUD
- agent_manager_workers: QThread 수명주기
- agent_manager_chat: 전송·콜백·핸드오프·랭킹
"""

from __future__ import annotations

import logging
import threading

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from local_pixel_office.agent_manager_chat import AgentManagerChatMixin
from local_pixel_office.agent_manager_persist import AgentManagerPersistMixin
from local_pixel_office.agent_manager_workers import AgentManagerWorkersMixin
from local_pixel_office.agent_notices import (
    agent_name_for_palette,
    build_mail_inbox_notice_message,
    build_watch_index_analysis_prompt,
    build_watch_index_notice_message,
    pick_diverse_palette,
    resolve_user_query,
)
from local_pixel_office.chat_worker import _ChatWorker
from local_pixel_office.config import AppConfig
from local_pixel_office.models import Agent
from local_pixel_office.ollama_client import OllamaClient
from local_pixel_office.prompt_snapshot import ModelPromptSnapshot

logger = logging.getLogger(__name__)

# 기존 테스트·호출부 호환용 재수출 / Re-export for existing imports
__all__ = [
    "AgentManager",
    "_ChatWorker",
    "agent_name_for_palette",
    "build_mail_inbox_notice_message",
    "build_watch_index_analysis_prompt",
    "build_watch_index_notice_message",
    "pick_diverse_palette",
    "resolve_user_query",
]


class AgentManager(
    AgentManagerChatMixin,
    AgentManagerWorkersMixin,
    AgentManagerPersistMixin,
    QObject,
):
    """에이전트 CRUD 및 Ollama 채팅 / Agent CRUD and Ollama chat."""

    agent_created = pyqtSignal(int)
    agent_removed = pyqtSignal(int)
    agent_status_changed = pyqtSignal(int, str)
    agent_token_received = pyqtSignal(int, str)
    agent_tool_started = pyqtSignal(int, str, object)
    agent_mcp_progress = pyqtSignal(int, str, object)
    agent_response_finished = pyqtSignal(int, str)
    agent_continue_available = pyqtSignal(int)
    agent_error = pyqtSignal(int, str)
    agent_notice_posted = pyqtSignal(int)
    agents_restored = pyqtSignal(list)
    # 모델 API 직전 프롬프트 스냅샷 갱신 / Last outbound prompt available for inspector
    model_prompt_captured = pyqtSignal(int)

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self.client = self._make_ollama_client()
        self.agents: dict[int, Agent] = {}
        self._next_id = 1
        self._sync_next_id_from_meta()
        self._workers: dict[int, _ChatWorker] = {}
        # finished 전 GC 방지용 보류 집합 / Retain QThreads until finished (anti-GC abort)
        self._retained_workers: set[_ChatWorker] = set()
        self._cancel_events: dict[int, threading.Event] = {}
        self._worker_generation: dict[int, int] = {}
        self._last_model_prompts: dict[int, ModelPromptSnapshot] = {}
        self._persist_timer = QTimer(self)
        self._persist_timer.setSingleShot(True)
        self._persist_timer.timeout.connect(self._persist_now)

    def _make_ollama_client(self) -> OllamaClient:
        """Ollama 클라이언트 생성 / Create an Ollama client from current config."""
        return self.make_ollama_client()

    def make_ollama_client(self) -> OllamaClient:
        """
        설정 기반 전용 Ollama 클라이언트.
        Fresh Ollama client for workers (avoids shared inflight cancel).
        """
        return OllamaClient(
            self.config.ollama_host,
            allow_remote=self.config.ollama_allow_remote,
        )

    def update_ollama_host(self, host: str) -> None:
        """Ollama 호스트 변경 / Update Ollama host."""
        self.config.ollama_host = host
        self.client = self._make_ollama_client()
        self.config.save()

    def update_default_model(self, model: str) -> None:
        """기본 모델 변경 / Update default model."""
        self.config.ollama_model = model
        self.config.save()

    def update_allowed_agent_models(self, models: list[str]) -> None:
        """에이전트 사용 모델 목록 저장 / Persist allowed chat models for agents."""
        cleaned = [model.strip() for model in models if model.strip()]
        self.config.allowed_agent_models = cleaned
        if self.config.ollama_model not in cleaned and cleaned:
            self.config.ollama_model = cleaned[0]
        self._reconcile_agent_models()
        self.config.save()

    def _reconcile_agent_models(self) -> None:
        """허용 목록 밖 에이전트 모델을 기본값으로 맞춤 / Reset agents to default when model is disallowed."""
        allowed = self.configured_chat_models()
        if not allowed:
            return
        default_model = self.config.ollama_model
        changed = False
        for agent in self.agents.values():
            if agent.model not in allowed:
                agent.model = default_model
                changed = True
        if changed:
            self._persist()
