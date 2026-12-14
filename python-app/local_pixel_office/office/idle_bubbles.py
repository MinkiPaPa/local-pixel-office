"""유휴 말풍선 메시지 / Idle speech bubble messages."""

from __future__ import annotations

import random

# 오늘의 명언·업무 멘트 / Quotes and work chatter (mock-aligned)
IDLE_QUOTES: tuple[str, ...] = (
    "오늘 스프린트 계획을 정리해볼까?",
    "API 문서 확인 후 MCP 도구를 테스트해보겠습니다.",
    "디자인 시안 올려볼게요!",
    "오늘의 작은 진전이 내일의 큰 성과가 된다.",
    "완벽보다 완료가 먼저다.",
    "좋은 코드는 읽기 쉬운 코드다.",
    "Done is better than perfect.",
    "오늘 할 일을 오늘 끝내자.",
    "명확한 질문이 절반의 답이다.",
    "Ollama 상태를 먼저 확인할게요.",
)

# 직장인 유머 / Workplace humor
IDLE_HUMOR: tuple[str, ...] = (
    "회의가 길어지면 커피도 식는다.",
    "금요일 오후의 나는 이미 퇴근했다.",
    "버그는 내가 아니라 어제의 내 잘못이다.",
    "이 메일은 새벽에 보내주세요.",
    "점심 메뉴 고르기가 가장 어려운 업무다.",
    "슬랙 알림은 사랑입니다. (거짓말)",
    "프로덕션은 언제나 금요일 저녁에 깨어난다.",
    "문서화는 나중에... 라고 말한 적이 있다.",
    "키보드 소리가 곧 열정이다.",
    "재택근무의 적은 냉장고다.",
    "일단 커밋하고 생각하자.",
    "오늘도 야근은 상상 속에서만.",
)

IDLE_MESSAGES: tuple[str, ...] = IDLE_QUOTES + IDLE_HUMOR


def pick_idle_message() -> str:
    """랜덤 유휴 메시지 / Pick a random idle bubble message."""
    return random.choice(IDLE_MESSAGES)


def format_bubble_text(text: str, max_lines: int = 2, max_chars_per_line: int = 16) -> str:
    """말풍선용 줄바꿈 / Wrap text for bubble display."""
    compact = " ".join(text.split())
    if len(compact) <= max_chars_per_line:
        return compact
    lines: list[str] = []
    remaining = compact
    while remaining and len(lines) < max_lines:
        if len(remaining) <= max_chars_per_line:
            lines.append(remaining)
            break
        cut = remaining[:max_chars_per_line]
        if len(lines) == max_lines - 1:
            lines.append(remaining[: max_chars_per_line - 1] + "…")
            break
        lines.append(cut)
        remaining = remaining[max_chars_per_line:].lstrip()
    return "\n".join(lines)
