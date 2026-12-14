"""쿼리 의도 분류 / Lightweight local query intent classification."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from local_pixel_office.constants import (
    MCP_CODE_FILE_KEYWORDS,
    MCP_EXCEL_KEYWORDS,
    MCP_JAMF_KEYWORDS,
    MCP_MAIL_KEYWORDS,
    MCP_MIN_QUERY_CHARS,
    MCP_TERMINAL_KEYWORDS,
    MCP_TOOL_EXPLICIT_KEYWORDS,
    WEB_SEARCH_MIN_QUERY_CHARS,
)

# 프로필 ID N / profile 42 상세 등 → Jamf Configuration Profile
# Korean/English "profile (+ optional id) + digits" implies Jamf Pro config profile
_JAMF_PROFILE_ID_QUERY_RE = re.compile(
    r"(?:"
    r"구성\s*프로필|구성\s*프로파일|configuration\s+profiles?"
    r"|(?:프로필|프로파일|profile)"
    r")"
    r"(?:\s*(?:의)?\s*(?:id|ID|#))?"
    r"\s*[:=]?\s*"
    r"\d+",
    re.IGNORECASE,
)

# 카테고리 + 프로필 / 카테고리 목록 → Jamf
# Category+profile or category-list phrasing targets Jamf Pro
_JAMF_CATEGORY_QUERY_RE = re.compile(
    r"(?:"
    r"(?:카테고리|category).{0,32}(?:프로필|프로파일|configuration\s*profile|profile)"
    r"|(?:프로필|프로파일|configuration\s*profile|profile).{0,32}(?:카테고리|category)"
    r"|list[_\s-]?categories"
    r"|카테고리\s*목록"
    r"|categories?\s*list"
    r")",
    re.IGNORECASE,
)


def looks_like_jamf_profile_id_query(query: str) -> bool:
    """
    프로필 ID 숫자 질의 여부.
    Whether the query names a configuration profile by numeric id (KR/EN).
    """
    cleaned = str(query or "").strip()
    if not cleaned:
        return False
    return bool(_JAMF_PROFILE_ID_QUERY_RE.search(cleaned))


def looks_like_jamf_category_query(query: str) -> bool:
    """
    카테고리·프로필 목록 질의 여부.
    Whether the query asks for Jamf categories or profiles-by-category.
    """
    cleaned = str(query or "").strip()
    if not cleaned:
        return False
    return bool(_JAMF_CATEGORY_QUERY_RE.search(cleaned))

# 인사·짧은 응답은 웹 검색 생략 / Skip greetings and very short chat
WEB_SEARCH_GREETING_PHRASES = frozenset({
    "hi",
    "hello",
    "hey",
    "thanks",
    "thank you",
    "ok",
    "okay",
    "bye",
    "good morning",
    "good night",
    "안녕",
    "안녕하세요",
    "안녕하십니까",
    "감사합니다",
    "고마워",
    "고마워요",
    "네",
    "응",
    "ㅇㅇ",
    "알겠어",
    "알겠습니다",
})

WEB_SEARCH_TRIGGER_KEYWORDS = frozenset({
    "latest",
    "current",
    "today",
    "tonight",
    "news",
    "weather",
    "price",
    "stock",
    "exchange rate",
    "recent",
    "recently",
    "now",
    "update",
    "updated",
    "release",
    "announced",
    "search the web",
    "web search",
    "google",
    "duckduckgo",
    "internet",
    "online",
    "headline",
    "trending",
    "2024",
    "2025",
    "2026",
    "최신",
    "현재",
    "오늘",
    "어제",
    "내일",
    "뉴스",
    "날씨",
    "가격",
    "주가",
    "환율",
    "시세",
    "발표",
    "공식",
    "검색해",
    "검색해줘",
    "찾아줘",
    "찾아봐",
    "웹에서",
    "인터넷",
    "온라인",
    "얼마",
    "언제",
    "몇시",
})

WEB_SEARCH_LOCAL_TASK_KEYWORDS = frozenset({
    "code review",
    "refactor",
    "debug",
    "unit test",
    "stack trace",
    "traceback",
    "explain this code",
    "fix this bug",
    "코드 리뷰",
    "리팩토링",
    "리팩터",
    "디버그",
    "버그 수정",
    "테스트 코드",
    "이 함수",
    "이 코드",
    "에러 로그",
})

DOCUMENT_QUERY_KEYWORDS = frozenset({
    "견적",
    "단가",
    "수량",
    "담당자",
    "연락처",
    "문서",
    "계약",
    "릴리즈",
    "release",
    "patch",
    "패치",
    "인덱스",
    "인덱싱",
    "검색",
    "파일",
    "내용",
    "요약",
    "설명",
    "rag",
    "지식 베이스",
    "knowledge",
})

# RAG 목록·상태 질문 / Questions about the knowledge-base inventory itself
RAG_INVENTORY_QUERY_KEYWORDS = frozenset({
    "인덱싱",
    "인덱스된",
    "인덱싱된",
    "인덱스 목록",
    "문서 목록",
    "파일 목록",
    "연결된 파일",
    "지식 베이스",
    "knowledge base",
    "indexed",
    "indexing",
    "rag",
    "sources",
    "source list",
    "어떤 파일",
    "무슨 파일",
    "뭐가 있어",
    "뭐가 들어",
})


def normalize_phrase(text: str) -> str:
    """비교용 문구 정규화 / Normalize phrase for greeting checks."""
    return " ".join(text.strip().lower().rstrip("!.?…~ ").split())


class QueryIntent(str, Enum):
    """질의 의도 / Query intent categories."""

    CASUAL = "casual"
    DOCUMENT = "document"
    WEB = "web"
    MCP_CODE = "mcp_code"
    MCP_MAIL = "mcp_mail"
    MCP_EXCEL = "mcp_excel"
    MCP_TERMINAL = "mcp_terminal"
    MCP_GENERAL = "mcp_general"
    MCP_JAMF = "mcp_jamf"
    GENERAL = "general"


@dataclass(frozen=True)
class QueryClassification:
    """분류 결과 / Classification result with scores."""

    primary: QueryIntent
    scores: dict[QueryIntent, int]
    query: str


_CODE_HINTS = (
    "def ",
    "class ",
    "import ",
    "function ",
    "error:",
    "```",
    "Traceback",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".java",
    ".go",
    ".rs",
)

_KNOWLEDGE_QUESTION_MARKERS = (
    "뭐야",
    "무엇",
    "what is",
    "what are",
    "란?",
    "이란",
    "설명해",
    "알려줘",
)


def _score_keywords(text: str, lowered: str, keywords: frozenset[str]) -> int:
    """키워드 매칭 점수 / Score keyword matches."""
    score = 0
    for keyword in keywords:
        if keyword in lowered or keyword in text:
            score += 2 if len(keyword) >= 6 else 1
    return score


def classify_query(query: str) -> QueryClassification:
    """로컬 휴리스틱 분류 / Classify query intent using weighted local heuristics."""
    cleaned = query.strip()
    if not cleaned:
        return QueryClassification(
            primary=QueryIntent.CASUAL,
            scores={QueryIntent.CASUAL: 10},
            query=cleaned,
        )

    normalized = normalize_phrase(cleaned)
    if normalized in WEB_SEARCH_GREETING_PHRASES:
        return QueryClassification(
            primary=QueryIntent.CASUAL,
            scores={QueryIntent.CASUAL: 10},
            query=cleaned,
        )

    lowered = cleaned.lower()
    scores: dict[QueryIntent, int] = {intent: 0 for intent in QueryIntent}

    scores[QueryIntent.DOCUMENT] = _score_keywords(
        cleaned, lowered, DOCUMENT_QUERY_KEYWORDS
    )
    scores[QueryIntent.WEB] = _score_keywords(
        cleaned, lowered, WEB_SEARCH_TRIGGER_KEYWORDS
    )
    scores[QueryIntent.MCP_CODE] = _score_keywords(
        cleaned, lowered, MCP_CODE_FILE_KEYWORDS
    )
    scores[QueryIntent.MCP_MAIL] = _score_keywords(
        cleaned, lowered, MCP_MAIL_KEYWORDS
    )
    scores[QueryIntent.MCP_EXCEL] = _score_keywords(
        cleaned, lowered, MCP_EXCEL_KEYWORDS
    )
    scores[QueryIntent.MCP_TERMINAL] = _score_keywords(
        cleaned, lowered, MCP_TERMINAL_KEYWORDS
    )
    scores[QueryIntent.MCP_GENERAL] = _score_keywords(
        cleaned, lowered, MCP_TOOL_EXPLICIT_KEYWORDS
    )
    scores[QueryIntent.MCP_JAMF] = _score_keywords(
        cleaned, lowered, MCP_JAMF_KEYWORDS
    )

    if any(hint in cleaned for hint in _CODE_HINTS):
        scores[QueryIntent.MCP_CODE] += 3

    if "http://" in lowered or "https://" in lowered or "www." in lowered:
        scores[QueryIntent.WEB] += 5

    local_task_score = _score_keywords(
        cleaned, lowered, WEB_SEARCH_LOCAL_TASK_KEYWORDS
    )
    if local_task_score:
        scores[QueryIntent.MCP_CODE] += local_task_score
        scores[QueryIntent.WEB] -= local_task_score

    knowledge_question = any(
        marker in cleaned or marker in lowered for marker in _KNOWLEDGE_QUESTION_MARKERS
    )
    # Jamf 질문은 MCP 유지 / Keep MCP routing for Jamf Pro instance questions
    if knowledge_question and scores[QueryIntent.MCP_CODE] <= 2:
        if scores[QueryIntent.MCP_JAMF] <= 0:
            scores[QueryIntent.MCP_CODE] -= 2
            scores[QueryIntent.GENERAL] += 2

    if scores[QueryIntent.DOCUMENT] >= 2:
        scores[QueryIntent.CASUAL] = 0

    if len(cleaned) <= 16 and scores[QueryIntent.WEB] == 0 and scores[QueryIntent.DOCUMENT] == 0:
        scores[QueryIntent.CASUAL] += 2

    if len(cleaned) < MCP_MIN_QUERY_CHARS:
        scores[QueryIntent.CASUAL] += 1
        scores[QueryIntent.MCP_GENERAL] -= 1

    if len(cleaned) < WEB_SEARCH_MIN_QUERY_CHARS:
        scores[QueryIntent.WEB] -= 3

    # 프로필 ID 숫자는 Jamf MCP 강제 / Force Jamf MCP for "프로필 ID N" style asks
    if looks_like_jamf_profile_id_query(cleaned):
        scores[QueryIntent.MCP_JAMF] = max(scores[QueryIntent.MCP_JAMF], 5)
        scores[QueryIntent.CASUAL] = 0
        scores[QueryIntent.GENERAL] = 0

    # 카테고리·프로필 목록도 Jamf MCP / Category/profile list asks are Jamf MCP
    if looks_like_jamf_category_query(cleaned):
        scores[QueryIntent.MCP_JAMF] = max(scores[QueryIntent.MCP_JAMF], 5)
        scores[QueryIntent.CASUAL] = 0
        scores[QueryIntent.GENERAL] = 0
        scores[QueryIntent.DOCUMENT] = 0

    mcp_total = (
        scores[QueryIntent.MCP_CODE]
        + scores[QueryIntent.MCP_MAIL]
        + scores[QueryIntent.MCP_EXCEL]
        + scores[QueryIntent.MCP_TERMINAL]
        + scores[QueryIntent.MCP_GENERAL]
        + scores[QueryIntent.MCP_JAMF]
        + scores[QueryIntent.DOCUMENT]
    )
    if mcp_total <= 0 and scores[QueryIntent.WEB] <= 0 and scores[QueryIntent.CASUAL] >= 2:
        primary = QueryIntent.CASUAL
    else:
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        primary = ranked[0][0]
        if ranked[0][1] <= 0:
            primary = QueryIntent.GENERAL

    return QueryClassification(primary=primary, scores=scores, query=cleaned)


def should_use_mcp_from_classification(classification: QueryClassification) -> bool:
    """MCP 사용 여부 / Whether MCP tools should run for this classification."""
    if classification.primary == QueryIntent.CASUAL:
        return False
    if classification.primary == QueryIntent.GENERAL:
        return False
    if classification.primary == QueryIntent.WEB:
        return False
    mcp_intents = {
        QueryIntent.DOCUMENT,
        QueryIntent.MCP_CODE,
        QueryIntent.MCP_MAIL,
        QueryIntent.MCP_EXCEL,
        QueryIntent.MCP_TERMINAL,
        QueryIntent.MCP_GENERAL,
        QueryIntent.MCP_JAMF,
    }
    return classification.primary in mcp_intents


def should_search_web_from_classification(classification: QueryClassification) -> bool:
    """웹 검색 여부 / Whether web search should run for this classification."""
    if classification.primary == QueryIntent.CASUAL:
        return False
    if classification.scores.get(QueryIntent.WEB, 0) >= 2:
        return True
    return classification.primary == QueryIntent.WEB
