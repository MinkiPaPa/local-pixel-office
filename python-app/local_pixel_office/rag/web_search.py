"""무료 웹 검색 (DuckDuckGo) / Free web search via DuckDuckGo."""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin

import requests

from local_pixel_office.constants import (
    WEB_FETCH_MAX_CHARS,
    WEB_FETCH_MAX_REDIRECTS,
    WEB_FETCH_TIMEOUT_SEC,
    WEB_FETCH_USER_AGENT,
    WEB_SEARCH_CACHE_MAX_ENTRIES,
    WEB_SEARCH_CACHE_TTL_SEC,
    WEB_SEARCH_SNIPPET_MAX_CHARS,
    WEB_SEARCH_TIMEOUT_SEC,
)
from local_pixel_office.url_safety import (
    extract_response_peer_ip,
    peer_ip_is_safe,
    validate_public_http_url,
)

_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+|www\.[^\s<>\"']+", re.IGNORECASE)
_STRIP_PHRASES = (
    "확인해줘",
    "확인해 주세요",
    "알려줘",
    "알려 주세요",
    "검색해줘",
    "검색해 주세요",
    "찾아줘",
    "찾아봐",
    "please",
    "tell me",
    "check",
    "search for",
)

# 웹 검색 TTL 캐시 / In-memory TTL cache for enriched web search
_web_cache_lock = threading.Lock()
_web_cache: OrderedDict[str, tuple[float, WebSearchOutcome]] = OrderedDict()


def clear_web_search_cache() -> None:
    """웹 검색 캐시 비우기 / Clear in-memory web search cache."""
    with _web_cache_lock:
        _web_cache.clear()


def _web_cache_key(user_query: str, max_results: int) -> str:
    """캐시 키 / Cache key for enriched web search."""
    return f"{max_results}|{user_query.strip().lower()}"


def _get_cached_web_outcome(key: str) -> WebSearchOutcome | None:
    """유효한 캐시 항목 조회 / Return cached outcome when still within TTL."""
    now = time.monotonic()
    with _web_cache_lock:
        entry = _web_cache.get(key)
        if entry is None:
            return None
        expires_at, outcome = entry
        if now >= expires_at:
            _web_cache.pop(key, None)
            return None
        _web_cache.move_to_end(key)
        return outcome


def _put_cached_web_outcome(key: str, outcome: WebSearchOutcome) -> None:
    """캐시 저장 (TTL·용량 제한) / Store outcome with TTL and max-entry eviction."""
    expires_at = time.monotonic() + WEB_SEARCH_CACHE_TTL_SEC
    with _web_cache_lock:
        _web_cache[key] = (expires_at, outcome)
        _web_cache.move_to_end(key)
        while len(_web_cache) > WEB_SEARCH_CACHE_MAX_ENTRIES:
            _web_cache.popitem(last=False)


@dataclass
class WebSearchResult:
    """웹 검색 결과 / Web search hit."""

    title: str
    url: str
    snippet: str


@dataclass
class WebFetchedPage:
    """URL 본문 발췌 / Fetched page text excerpt."""

    url: str
    text: str


@dataclass
class WebSearchOutcome:
    """웹 검색 결과+오류 / Web search results with optional error message."""

    results: list[WebSearchResult]
    error: str | None = None
    fetched_pages: list[WebFetchedPage] = field(default_factory=list)
    search_queries: list[str] = field(default_factory=list)


class _TextExtractor(HTMLParser):
    """HTML → 텍스트 / Strip HTML to plain text."""

    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            text = data.strip()
            if text:
                self._chunks.append(text)

    def get_text(self) -> str:
        """추출된 텍스트 / Join extracted text chunks."""
        return re.sub(r"\s+", " ", " ".join(self._chunks)).strip()


def extract_urls_from_query(query: str) -> list[str]:
    """질의에서 URL 추출 / Extract URLs from user query."""
    urls: list[str] = []
    for match in _URL_PATTERN.findall(query):
        url = match if match.lower().startswith("http") else f"https://{match}"
        urls.append(url.rstrip(".,);]"))
    return urls


def refine_search_query(query: str) -> str:
    """검색용 질의 정제 / Build a focused DuckDuckGo query."""
    cleaned = query.strip()
    cleaned = _URL_PATTERN.sub(" ", cleaned)
    for phrase in _STRIP_PHRASES:
        cleaned = cleaned.replace(phrase, " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,!?")
    cleaned = re.sub(r"^(에서|에|을|를|의|from|on|at)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.strip(" .,!?")
    if not cleaned:
        return query.strip()
    return cleaned


def _secondary_search_queries(query: str) -> list[str]:
    """보조 검색 질의 / Extra queries for better snippets."""
    lowered = query.lower()
    extras: list[str] = []
    if "날씨" in query or "weather" in lowered:
        if "서울" in query or "seoul" in lowered:
            extras.append("Seoul weather today temperature humidity")
        else:
            extras.append(f"{refine_search_query(query)} temperature")
    if "www." in query.lower() or "http" in lowered:
        refined = refine_search_query(query)
        if refined and refined not in extras:
            extras.append(refined)
    return extras


def fetch_page_text(url: str, max_chars: int = WEB_FETCH_MAX_CHARS) -> tuple[str, str | None]:
    """URL 본문 발췌 / Fetch and extract readable text from a URL."""
    safe_url, safety_error = validate_public_http_url(url)
    if safety_error or not safe_url:
        return "", safety_error or "Blocked URL."
    try:
        # 리다이렉트마다 SSRF 재검증 / Re-validate each redirect hop against SSRF rules
        current = safe_url
        response: requests.Response | None = None
        for _hop in range(WEB_FETCH_MAX_REDIRECTS + 1):
            hop_url, hop_error = validate_public_http_url(current)
            if hop_error or not hop_url:
                return "", hop_error or "Blocked redirect URL."
            response = requests.get(
                hop_url,
                timeout=WEB_FETCH_TIMEOUT_SEC,
                allow_redirects=False,
                headers={
                    "User-Agent": WEB_FETCH_USER_AGENT,
                    "Accept-Language": "ko,en;q=0.9",
                },
            )
            # DNS rebinding: peer 없으면 차단 / Fail closed when the peer cannot be verified
            peer_ip = extract_response_peer_ip(response)
            if peer_ip is None:
                response.close()
                return "", "Blocked: connection peer could not be verified."
            if not peer_ip_is_safe(peer_ip):
                response.close()
                return "", f"Blocked peer IP after connect: {peer_ip}"
            if response.is_redirect or response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("Location", "").strip()
                response.close()
                response = None
                if not location:
                    return "", "Redirect without Location header."
                if _hop >= WEB_FETCH_MAX_REDIRECTS:
                    return "", "Too many redirects."
                # 상대·protocol-relative Location 해석 / Resolve relative redirect targets
                current = urljoin(hop_url, location)
                continue
            break
        if response is None:
            return "", "Empty fetch response."
        try:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").lower()
            if "html" not in content_type and "text" not in content_type:
                return "", f"Unsupported content type: {content_type or 'unknown'}"
            parser = _TextExtractor()
            parser.feed(response.text)
            text = parser.get_text()
            if not text:
                return "", "No readable text extracted from page."
            if len(text) > max_chars:
                text = text[: max_chars - 1] + "…"
            return text, None
        finally:
            response.close()
    except requests.RequestException as exc:
        return "", str(exc)


def _merge_results(primary: list[WebSearchResult], extra: list[WebSearchResult]) -> list[WebSearchResult]:
    """검색 결과 병합 / Merge search results without duplicate URLs."""
    merged: list[WebSearchResult] = []
    seen: set[str] = set()
    for item in [*primary, *extra]:
        key = item.url.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(item)
    return merged


def search_web(query: str, max_results: int) -> WebSearchOutcome:
    """DuckDuckGo 텍스트 검색 / Run free DuckDuckGo text search."""
    cleaned = query.strip()
    if not cleaned or max_results <= 0:
        return WebSearchOutcome(results=[])

    try:
        from ddgs import DDGS
    except ImportError:
        return WebSearchOutcome(
            results=[],
            error="Web search package `ddgs` is not installed. Run: pip install ddgs",
        )

    hits: list[WebSearchResult] = []
    try:
        raw_results = DDGS(timeout=WEB_SEARCH_TIMEOUT_SEC).text(
            cleaned,
            max_results=max(1, min(max_results, 10)),
        )
        for item in raw_results:
            title = str(item.get("title", "")).strip()
            url = str(item.get("href", "")).strip()
            snippet = str(item.get("body", "")).strip()
            if not title and not snippet:
                continue
            if len(snippet) > WEB_SEARCH_SNIPPET_MAX_CHARS:
                snippet = snippet[: WEB_SEARCH_SNIPPET_MAX_CHARS - 1] + "…"
            hits.append(WebSearchResult(title=title or url, url=url, snippet=snippet))
        if not hits:
            return WebSearchOutcome(
                results=[],
                error="No web search results were returned for this query.",
                search_queries=[cleaned],
            )
    except Exception as exc:  # noqa: BLE001 - surface search failure to caller
        return WebSearchOutcome(results=[], error=str(exc), search_queries=[cleaned])
    return WebSearchOutcome(results=hits, search_queries=[cleaned])


def search_web_enriched(
    user_query: str,
    max_results: int,
    *,
    should_cancel: Callable[[], bool] | None = None,
) -> WebSearchOutcome:
    """정제·보조 검색·URL fetch / Enriched web search for chat pre-injection."""
    if should_cancel and should_cancel():
        return WebSearchOutcome(results=[])
    cache_key = _web_cache_key(user_query, max_results)
    cached = _get_cached_web_outcome(cache_key)
    if cached is not None:
        return cached
    primary_query = refine_search_query(user_query)
    outcome = search_web(primary_query, max_results)
    if should_cancel and should_cancel():
        return WebSearchOutcome(results=[])
    queries = [primary_query]

    for extra_query in _secondary_search_queries(user_query):
        if should_cancel and should_cancel():
            break
        if extra_query in queries:
            continue
        queries.append(extra_query)
        extra_outcome = search_web(extra_query, max(3, max_results // 2 or 1))
        outcome.results = _merge_results(outcome.results, extra_outcome.results)
        if extra_outcome.error and not outcome.error and not outcome.results:
            outcome.error = extra_outcome.error

    outcome.search_queries = queries
    outcome.results = outcome.results[: max(1, min(max_results, 10))]

    fetched_pages: list[WebFetchedPage] = []
    fetch_urls: list[str] = list(extract_urls_from_query(user_query))
    for result in outcome.results[:2]:
        if result.url and result.url not in fetch_urls:
            if any(keyword in user_query for keyword in ("날씨", "weather", "www.", "http")):
                fetch_urls.append(result.url)

    seen_fetch: set[str] = set()
    for url in fetch_urls[:2]:
        if should_cancel and should_cancel():
            break
        key = url.lower()
        if key in seen_fetch:
            continue
        seen_fetch.add(key)
        text, _error = fetch_page_text(url)
        if text:
            fetched_pages.append(WebFetchedPage(url=url, text=text))

    outcome.fetched_pages = fetched_pages
    if not outcome.results and not fetched_pages and not outcome.error:
        outcome.error = "No web search results were returned for this query."
    # 취소된 부분 결과는 캐시하지 않음 / Do not cache cancelled partial results
    if not (should_cancel and should_cancel()):
        _put_cached_web_outcome(cache_key, outcome)
    return outcome
