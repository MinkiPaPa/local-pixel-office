"""RAG/메일 감시 및 수동 메일 조회 믹스인 / Watchers and manual mail mixin."""

from __future__ import annotations

import time

from PyQt6.QtWidgets import QMessageBox

from local_pixel_office.agent_manager import build_watch_index_analysis_prompt
from local_pixel_office.mail import (
    InboxMessage,
    MailPollWorker,
    format_inbox_message_for_chat,
    mail_client_label,
    mail_inbox_unsupported_reason,
    mark_mail_seen,
)


class MainWindowWatchersMixin:
    """RAG·메일 감시 및 수동 수신함 조회 / RAG and mail watch handlers."""

    def _on_rag_watch_status(self, message: str) -> None:
        """RAG 감시 상태 표시 / Show RAG watch-folder status in status bar."""
        if message.strip():
            self.status_bar.showMessage(message, 5000)

    def _on_mail_watch_status(self, message: str) -> None:
        """메일 감시 상태 표시 / Show mail-watch status in status bar."""
        if message.strip():
            self.status_bar.showMessage(message, 5000)

    def _on_watched_mail_arrived(self, message: object) -> None:
        """자동 감지된 새 메일 → 채팅 안내 / Auto-post new mail into agent chat."""
        if not isinstance(message, InboxMessage):
            return
        agent = self.agent_manager.nth_lowest_rank_available_agent(2)
        if agent is None:
            self.status_bar.showMessage(
                "새 메일을 감지했지만 알릴 대기 가능 에이전트가 없습니다.",
                7000,
            )
            return
        notice = format_inbox_message_for_chat(message, auto_arrived=True)
        label = mail_client_label(message.client)
        if self.agent_manager.post_mail_inbox_notice(agent.id, notice):
            self._on_agent_selected(agent.id)
            self.status_bar.showMessage(
                f"{agent.name}: {label} 새 메일을 채팅에 안내했습니다.",
                7000,
            )

    def _on_watch_files_indexed(self, paths: object) -> None:
        """
        신규 인덱싱 → 최고 직급 확인 + 최하위 직급 분석 명령.
        Highest-rank checker notice, then lowest-rank idle analyst (excluding checker).
        """
        raw_paths = paths if isinstance(paths, list) else []
        file_paths = [str(path).strip() for path in raw_paths if str(path).strip()]
        if not file_paths:
            return

        # 인덱싱 인지: 현재 생성 에이전트 중 최고 직급 / Highest-rank recognizes new files
        checker = self.agent_manager.highest_rank_available_agent()
        if checker is None:
            self.status_bar.showMessage(
                f"새 파일 {len(file_paths)}개 인덱싱됨 — 확인할 대기 에이전트가 없습니다.",
                7000,
            )
            return

        noticed = self.agent_manager.post_watch_index_notice(checker.id, file_paths)
        if noticed:
            self._on_agent_selected(checker.id)

        # 분석: 확인자 제외 idle 중 최하위 직급 / Lowest-rank idle analyst excluding checker
        if not self.config.rag_watch_auto_analyze:
            self.status_bar.showMessage(
                f"{checker.name}: 인덱싱 확인 완료 — 자동 분석이 꺼져 있습니다.",
                8000,
            )
            return

        cooldown = max(0, int(self.config.rag_watch_auto_analyze_cooldown_sec))
        now = time.monotonic()
        last = getattr(self, "_last_watch_auto_analyze_at", 0.0)
        if cooldown > 0 and now - last < cooldown:
            remaining = int(cooldown - (now - last))
            self.status_bar.showMessage(
                f"{checker.name}: 인덱싱 확인 완료 — 자동 분석 쿨다운 ({remaining}s).",
                8000,
            )
            return

        analyst = self.agent_manager.next_available_agent(exclude_ids={checker.id})
        if analyst is None:
            self.status_bar.showMessage(
                f"{checker.name}: 인덱싱 확인 완료 — 분석할 다른 대기 에이전트가 없습니다.",
                8000,
            )
            return

        prompt = build_watch_index_analysis_prompt(file_paths)
        # 자동 분석은 MCP 없이 로컬 문서 검색만 / Watch auto-analyze forces RAG-only
        handed = self.agent_manager.handoff(
            checker.id,
            analyst.id,
            prompt,
            mode="chat",
            allow_mcp=False,
            remember_on_source=True,
        )
        if not handed:
            self.status_bar.showMessage(
                f"{checker.name}: 인덱싱 확인 완료 — {analyst.name} 핸드오프 실패.",
                8000,
            )
            return
        self._last_watch_auto_analyze_at = now
        # 확인 에이전트 포커스 유지 / Keep checker selected so notice stays readable
        self.status_bar.showMessage(
            f"{checker.name}: 인덱싱 확인 → {analyst.name}에게 분석 요청 "
            f"(채팅 포커스는 {checker.name} 유지)",
            9000,
        )

    def _on_schedule_job_due(self, job_id: str) -> None:
        """스케줄 작업 due → 대기 에이전트에 실행 / Run scheduled job on an idle agent."""
        from local_pixel_office.schedule.templates import build_schedule_prompt

        agent = self.agent_manager.highest_rank_available_agent()
        if agent is None:
            agent = self.agent_manager.next_available_agent()
        if agent is None:
            self.status_bar.showMessage(
                f"스케줄 `{job_id}` — 실행할 대기 에이전트가 없습니다.",
                7000,
            )
            return
        prompt = build_schedule_prompt(job_id)
        # Jamf 요약은 MCP 필요, RAG 리포트는 로컬 검색 위주
        allow_mcp = str(job_id) == "jamf_os_summary"
        self.agent_manager.send_message(agent.id, prompt, allow_mcp=allow_mcp)
        self._on_agent_selected(agent.id)
        self.status_bar.showMessage(
            f"스케줄 `{job_id}` → {agent.name} 실행",
            8000,
        )

    def _on_schedule_status(self, message: str) -> None:
        """스케줄 상태 표시 / Show schedule watcher status."""
        if message.strip():
            self.status_bar.showMessage(message, 5000)

    def _on_agent_notice_posted(self, agent_id: int) -> None:
        """비스트리밍 안내 메시지 UI 갱신 / Refresh chat after notice posts."""
        self.chat_panel.on_notice_posted(agent_id)
        self.chat_panel.artifact_panel.refresh()
        self._sync_office()

    def _shutdown_manual_mail_worker(self) -> None:
        """수동 메일 워커 안전 종료 / Wait and dispose manual mail worker."""
        worker = self._manual_mail_worker
        self._manual_mail_worker = None
        if worker is None:
            return
        if worker.isRunning():
            worker.wait(5_000)
        if worker.isRunning():
            worker.setParent(None)
            return
        worker.deleteLater()

    def _set_mail_fetch_busy(self, busy: bool) -> None:
        """MAIL 버튼 busy 상태 / Toggle MAIL button while fetch runs."""
        self.mail_inbox_btn.setEnabled(not busy)
        if hasattr(self, "mail_inbox_action"):
            self.mail_inbox_action.setEnabled(not busy)

    def _check_latest_inbox_mail(self) -> None:
        """설정한 메일 앱 수신함 최신 메일 → 백그라운드 조회 후 에이전트 안내."""
        client = self.config.mail_client
        unsupported = mail_inbox_unsupported_reason(client)
        if unsupported:
            QMessageBox.warning(self, "메일 수신함", unsupported)
            return
        if self._manual_mail_worker is not None and self._manual_mail_worker.isRunning():
            self.status_bar.showMessage("이미 메일을 읽는 중입니다...", 3000)
            return
        if self.mail_inbox_watcher.is_busy():
            self.status_bar.showMessage(
                "메일 자동 감시가 조회 중입니다. 잠시 후 다시 시도하세요.",
                4000,
            )
            return
        label = mail_client_label(client)
        self.status_bar.showMessage(f"{label} 받은편지함에서 최신 메일을 읽는 중...", 5000)
        self._set_mail_fetch_busy(True)
        worker = MailPollWorker(client, parent=self)
        self._manual_mail_worker = worker
        worker.finished_ok.connect(self._on_manual_mail_finished)
        worker.failed.connect(self._on_manual_mail_failed)
        worker.finished.connect(self._on_manual_mail_thread_finished)
        worker.start()

    def _on_manual_mail_thread_finished(self) -> None:
        """수동 메일 스레드 종료 후 정리 / Dispose manual mail worker after stop."""
        worker = self.sender()
        if isinstance(worker, MailPollWorker):
            if self._manual_mail_worker is worker:
                self._manual_mail_worker = None
            if not worker.isRunning():
                worker.deleteLater()
        self._set_mail_fetch_busy(False)

    def _on_manual_mail_failed(self, error: str) -> None:
        """수동 메일 조회 예외 / Manual mail fetch worker exception."""
        QMessageBox.warning(
            self,
            "메일 수신함",
            error or "받은편지함에서 메일을 읽지 못했습니다.",
        )

    def _on_manual_mail_finished(self, message: object, error: object) -> None:
        """수동 메일 조회 완료 / Handle manual mail fetch result on UI thread."""
        if error or not isinstance(message, InboxMessage):
            QMessageBox.warning(
                self,
                "메일 수신함",
                str(error) if error else "받은편지함에서 메일을 찾지 못했습니다.",
            )
            return
        client = self.config.mail_client
        label = mail_client_label(client)
        agent = self.agent_manager.nth_lowest_rank_available_agent(2)
        if agent is None:
            QMessageBox.information(
                self,
                "메일 수신함",
                "메일은 확인했지만 알릴 대기 가능 에이전트가 없습니다.\n에이전트를 추가해 주세요.",
            )
            return
        notice = format_inbox_message_for_chat(message)
        if self.agent_manager.post_mail_inbox_notice(agent.id, notice):
            # 수동 확인도 last-seen 갱신 → 자동 감시와 중복 알림 방지
            mark_mail_seen(client, message)
            self._on_agent_selected(agent.id)
            self.status_bar.showMessage(
                f"{agent.name}: {label} 최신 메일 내용을 안내했습니다.",
                7000,
            )
