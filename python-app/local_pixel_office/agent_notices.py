"""에이전트 안내문·팔레트 헬퍼 / Agent notice and palette helper functions."""

from __future__ import annotations

import random
from pathlib import Path

from local_pixel_office.models import Agent
from local_pixel_office.office.constants import CHARACTER_PALETTE_COUNT, CHARACTER_ROLE_NAMES


def resolve_user_query(user_text: str, display_text: str) -> str:
    """라우팅/RAG용 사용자 질의 / Effective user query for routing and retrieval."""
    return user_text.strip() or display_text.strip()


def pick_diverse_palette(agents: list[Agent]) -> tuple[int, int]:
    """다양한 팔레트 선택 / Pick least-used palette with optional hue shift."""
    palette_counts = [0, 0, 0, 0, 0, 0]
    for agent in agents:
        if 0 <= agent.palette < 6:
            palette_counts[agent.palette] += 1
    min_count = min(palette_counts)
    candidates = [i for i, c in enumerate(palette_counts) if c == min_count]
    palette = random.choice(candidates)
    hue_shift = 0
    if len(agents) >= 6:
        hue_shift = random.randint(45, 315)
    return palette, hue_shift


def agent_name_for_palette(palette: int, agents: list[Agent]) -> str:
    """팔레트별 역할 이름 / Role-based agent name for palette."""
    safe_palette = max(0, min(CHARACTER_PALETTE_COUNT - 1, palette))
    base = CHARACTER_ROLE_NAMES[safe_palette]
    duplicates = sum(1 for agent in agents if agent.palette == safe_palette)
    if duplicates == 0:
        return base
    return f"{base} #{duplicates + 1}"


def build_watch_index_notice_message(file_paths: list[str]) -> str:
    """신규 인덱싱 확인 안내문 / Checker notice for newly indexed watch files."""
    lines = [
        "감시 폴더에 새 파일이 추가되어 로컬 문서 저장(검색용)을 확인했습니다.",
        "아래 파일을 준비 완료로 표시합니다.",
        "",
    ]
    for raw in file_paths:
        name = Path(raw).name
        if name:
            lines.append(f"- 파일명: {name}")
    lines.append("")
    lines.append(
        "확인이 끝났으므로, 대기 중인 다른 에이전트에게 이 파일들에 대한 "
        "분석 작업을 자동으로 요청합니다."
    )
    return "\n".join(lines)


def build_watch_index_analysis_prompt(file_paths: list[str]) -> str:
    """
    신규 문서 분석 요청문 (inventory/MCP 오분류 트리거 단어 회피).
    Analyst user prompt; avoid inventory keywords like RAG/인덱싱.
    Absolute paths are omitted from history to limit path/PII retention.
    """
    names = [Path(raw).name for raw in file_paths if str(raw).strip()]
    listed = ", ".join(names) if names else "(파일 목록 없음)"
    lines = [
        "아래 새 문서를 요약하고 분석해 주세요.",
        "",
        f"대상 파일: {listed}",
        "",
        "요청 사항:",
        "1) 로컬에 저장된 문서 검색 결과를 우선 참고하세요.",
        "2) 문서·로그의 핵심 내용을 요약하세요.",
        "3) 오류·경고·주의·액션 아이템이 있으면 항목별로 정리하세요.",
        "4) 바로 후속 조치가 필요하면 권장 다음 단계를 제안하세요.",
    ]
    return "\n".join(lines)


def build_mail_inbox_notice_message(content: str) -> str:
    """수신함 메일 안내문 / Chat notice wrapping latest inbox email content."""
    return content.strip()


def build_handoff_notice_message(
    *,
    from_name: str,
    to_name: str,
    summary: str,
) -> str:
    """핸드오프 안내문 / Notice shown on the receiving agent after handoff."""
    body = str(summary or "").strip() or "(내용 없음)"
    return (
        f"[핸드오프] {from_name} → {to_name}\n"
        f"{body}"
    )
