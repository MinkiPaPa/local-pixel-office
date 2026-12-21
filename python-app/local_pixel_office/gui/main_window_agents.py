"""메인 윈도우 에이전트·좌석 믹스인 / Main window agent and seat mixin."""

from __future__ import annotations

from PyQt6.QtWidgets import QDialog, QMessageBox

from local_pixel_office.constants import MAX_AGENTS
from local_pixel_office.gui.add_agent_dialog import AddAgentDialog
from local_pixel_office.notification_sound import play_chime


class MainWindowAgentsMixin:
    """에이전트 선택·상태·좌석 / Agent selection, status, and seat assignment."""

    def _show_config_load_warning(self) -> None:
        """손상된 설정 파일 경고 / Warn when config file could not be parsed."""
        if not self._config_load_warning:
            return
        message = self._config_load_warning
        self._config_load_warning = None
        if not getattr(self.config, "_disk_corrupt", False):
            QMessageBox.warning(self, "설정 파일", message)
            return
        reply = QMessageBox.question(
            self,
            "설정 파일",
            message + "\n\n손상된 파일을 백업하고, 이번 세션부터 설정 저장을 허용할까요?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.config.save(recover_from_corrupt=True)

    def _on_add_agent(self) -> None:
        """에이전트 추가 / Add new agent."""
        if self._ollama_available is True:
            self._open_add_agent_dialog()
            return
        self._open_add_agent_after_probe = True
        self.status_bar.showMessage("Ollama 연결 확인 중...")
        self._start_ollama_status_probe()

    def _open_add_agent_dialog(self) -> None:
        """에이전트 추가 대화상자 / Open add-agent dialog after connectivity is known."""
        dialog = AddAgentDialog(self.agent_manager, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        agent = self.agent_manager.create_agent(
            model=dialog.get_selected_model(),
            palette=dialog.get_selected_palette(),
            profile=dialog.get_selected_profile(),
        )
        if agent is None:
            QMessageBox.information(
                self,
                "에이전트 제한",
                f"최대 {MAX_AGENTS}명까지 추가할 수 있습니다.",
            )
            return
        self._on_agent_selected(agent.id)

    def _on_agent_created(self, agent_id: int) -> None:
        """에이전트 생성 후 동기화 / Sync after agent created."""
        self._sync_office()
        self._on_agent_selected(agent_id)

    def _on_agent_removed(self, agent_id: int) -> None:
        """에이전트 제거 후 동기화 / Sync after agent removed."""
        if self._selected_agent_id == agent_id:
            self._selected_agent_id = None
            self.chat_panel.set_agent(None)
            self.seat_btn.setEnabled(False)
        self._sync_office()

    def _on_agents_restored(self, agent_ids: list) -> None:
        """복원된 에이전트 동기화 / Sync restored agents."""
        self._sync_office()
        if agent_ids and self._selected_agent_id is None:
            self._on_agent_selected(int(agent_ids[0]))

    def _on_agent_selected(self, agent_id: int) -> None:
        """에이전트 선택 / Select agent."""
        if self.layout_editor.active:
            return
        self._selected_agent_id = agent_id
        self.office_state.select_agent(agent_id)
        self.chat_panel.set_agent(agent_id)
        self.seat_btn.setEnabled(True)
        self.office_widget.update()

    def _on_unity_agent_selected(self, agent_id: int) -> None:
        """
        Unity 뷰에서 캐릭터 선택 후 채팅 입력창으로 포커스 이동 (웹뷰가 키 입력을 잡지 않도록).
        Select an agent from the Unity view, then move focus to the chat input
        so keystrokes are not left in the web view.
        """
        self._on_agent_selected(agent_id)
        if self.layout_editor.active:
            return
        self.chat_panel.input_box.setFocus()
        # Unity에 선택 표시 즉시 반영 / Push the selection ring to Unity immediately
        self.unity_office_widget.push_office_state()

    def _on_status_changed(self, agent_id: int, status: str) -> None:
        """상태 변경 / Handle status change."""
        self.chat_panel.on_status_changed(agent_id, status)
        self._sync_office()

    def _on_tool_started(self, agent_id: int, tool_name: str, _arguments: object) -> None:
        """MCP tool 실행 / Handle MCP tool execution."""
        self.office_state.set_agent_tool(agent_id, tool_name)
        self.office_widget.update()

    def _on_mcp_progress(self, agent_id: int, phase: str, payload: object) -> None:
        """MCP 진행 상태를 오피스 캐릭터에 반영 / Mirror MCP progress on office characters."""
        data = payload if isinstance(payload, dict) else {}
        self.office_state.set_agent_mcp_progress(agent_id, phase, data)
        self.office_widget.update()

    def _on_response_finished(self, agent_id: int, full_text: str) -> None:
        """응답 완료 + 알림음 / Response finished with optional chime."""
        self.office_state.set_agent_tool(agent_id, None)
        self.chat_panel.on_response_finished(agent_id, full_text)
        self.office_widget.update()
        play_chime(self.config.sound_enabled)

    def _on_message_sent(self, agent_id: int, text: str, attachments: list | None = None) -> None:
        """메시지 전송 / Send message to Ollama."""
        self.agent_manager.send_message(agent_id, text, attachments)

    def _on_seat_assign(self) -> None:
        """좌석 변경 모드 / Start seat assignment."""
        if self._selected_agent_id is not None:
            self.office_widget.start_seat_assign(self._selected_agent_id)
            # Unity 뷰에도 좌석 변경 모드 전달 / Mirror seat-assign mode to the Unity view
            self.unity_office_widget.start_seat_assign(self._selected_agent_id)
            self.status_bar.showMessage("빈 좌석(민트색)을 클릭하여 할당하세요.", 5000)

    def _on_seat_clicked(self, seat_uid: str) -> None:
        """좌석 클릭 / Handle seat click."""
        if self._selected_agent_id is None:
            return
        if self.office_state.assign_seat(self._selected_agent_id, seat_uid):
            agent = self.agent_manager.get_agent(self._selected_agent_id)
            if agent:
                agent.seat_id = seat_uid
                self.agent_manager.set_agent_seat(self._selected_agent_id, seat_uid)
            self._sync_office()
            self.status_bar.showMessage("좌석이 변경되었습니다.", 3000)
        self.office_widget.clear_seat_assign()
        self.unity_office_widget.clear_seat_assign()

    def _on_zoom_changed(self, zoom: int) -> None:
        """줌 변경 / Handle zoom change."""
        self.zoom_label.setText(f"Zoom: {zoom}x")
        if hasattr(self, "zoom_percent_label"):
            self.zoom_percent_label.setText(f"{int(zoom) * 100}%")
        self.config.zoom = zoom

    def _nudge_zoom(self, delta: int) -> None:
        """오피스 줌 ±1 / Nudge office zoom by one step."""
        self.office_widget.set_zoom(self.office_state.zoom + int(delta))

    def _reset_office_zoom(self) -> None:
        """오피스 뷰 자동 맞춤 / Reset office view to fit panel."""
        self.office_widget.fit_to_content()
        self._on_zoom_changed(self.office_state.zoom)

