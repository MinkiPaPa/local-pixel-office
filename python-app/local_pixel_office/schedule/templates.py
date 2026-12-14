"""스케줄 작업 템플릿 / Scheduled job prompt templates."""

from __future__ import annotations

# 지원 작업 ID / Supported schedule job identifiers
SCHEDULE_JOB_JAMF_OS_SUMMARY = "jamf_os_summary"
SCHEDULE_JOB_RAG_REPORT = "rag_report"
SCHEDULE_JOB_IDS = (
    SCHEDULE_JOB_JAMF_OS_SUMMARY,
    SCHEDULE_JOB_RAG_REPORT,
)


def build_schedule_prompt(job_id: str) -> str:
    """작업 ID → 에이전트 user 프롬프트 / Map job id to agent user prompt."""
    key = str(job_id or "").strip()
    if key == SCHEDULE_JOB_JAMF_OS_SUMMARY:
        return (
            "예약된 자동화 작업입니다. Jamf Pro에서 컴퓨터 OS 버전 현황을 요약해 주세요.\n"
            "가능하면 summarize_computer_os_versions 또는 count_computers_by_os 도구를 사용하고,\n"
            "주요 버전 분포와 주의할 점을 한국어로 짧게 정리하세요."
        )
    if key == SCHEDULE_JOB_RAG_REPORT:
        return (
            "예약된 자동화 작업입니다. 로컬 문서 저장소(RAG)에 어떤 종류·주제가 있는지 "
            "목록/인벤토리 관점으로 요약해 주세요.\n"
            "가능하면 로컬 문서 검색을 활용하고, 최근 유용해 보이는 주제 3가지를 한국어로 제안하세요."
        )
    return f"예약된 자동화 작업 `{key}`를 수행해 주세요."
