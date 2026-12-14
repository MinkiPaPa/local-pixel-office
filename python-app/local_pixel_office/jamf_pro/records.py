"""Jamf Classic 컬렉션 레코드 헬퍼 / Jamf Classic collection record helpers."""

from __future__ import annotations

import re
from typing import Any

from local_pixel_office.constants import JAMF_PRO_MATCH_QUERY_MAX_CHARS, JAMF_PRO_MAX_RESULTS
from local_pixel_office.jamf_pro.errors import JamfProError


def _parse_jamf_id(value: str | int) -> int:
    """Jamf 객체 ID 파싱 / Parse a positive integer Jamf object id."""
    text = str(value).strip()
    if not text.isdigit():
        raise JamfProError("id must be a positive integer.")
    number = int(text)
    if number <= 0:
        raise JamfProError("id must be a positive integer.")
    return number


def _extract_numeric_jamf_id(value: str | int) -> int | None:
    """
    순수 ID·id:123·#123 형태 추출.
    Extract a Jamf object id from bare digits or id:/# prefixes; else None.
    """
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        number = int(text)
        return number if number > 0 else None
    match = re.fullmatch(r"(?i)(?:id\s*[:=]?\s*|#)(\d+)", text)
    if not match:
        return None
    number = int(match.group(1))
    return number if number > 0 else None


def _safe_match_query(query: str) -> str:
    """검색어 경로 안전화 / Sanitize match query for Classic API path."""
    cleaned = " ".join(str(query or "").replace("/", " ").replace("\\", " ").split())
    if not cleaned:
        raise JamfProError("query is empty.")
    if len(cleaned) > JAMF_PRO_MATCH_QUERY_MAX_CHARS:
        cleaned = cleaned[:JAMF_PRO_MATCH_QUERY_MAX_CHARS]
    return cleaned


def _named_records(payload: Any, collection_key: str) -> list[dict[str, Any]]:
    """이름 목록 추출 / Extract id/name records from a Classic collection payload."""
    if not isinstance(payload, dict):
        return []
    items = payload.get(collection_key)
    if not isinstance(items, list):
        return []
    records: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        records.append(item)
    return records


def _filter_by_name(
    records: list[dict[str, Any]],
    query: str,
    *,
    limit: int | None = JAMF_PRO_MAX_RESULTS,
) -> list[dict[str, Any]]:
    """이름 부분 일치 필터 / Filter records by case-insensitive name substring."""
    needle = query.strip().lower()
    if not needle:
        if limit is None:
            return list(records)
        return records[:limit]
    matched: list[dict[str, Any]] = []
    for item in records:
        name = str(item.get("name") or "")
        if needle in name.lower() or needle in str(item.get("id") or ""):
            matched.append(item)
        if limit is not None and len(matched) >= limit:
            break
    return matched
