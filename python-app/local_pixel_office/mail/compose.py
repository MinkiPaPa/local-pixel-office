"""메일 초안 파싱·mailto 실행 / Mail draft parsing and mailto launcher."""

from __future__ import annotations

import platform
import re
import subprocess
from dataclasses import dataclass
from urllib.parse import quote, urlencode

MAIL_TAG_TEMPLATE = """TO :
{to}

내용 :
{body}
"""

_EMAIL_RE = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")
_MAIL_BODY_MAX_CHARS = 50_000
_MAILTO_MAX_URL_CHARS = 8_000


@dataclass
class ParsedMailDraft:
    """파싱된 메일 초안 / Parsed mail draft from tagged text."""

    to: str
    body: str
    subject: str = ""


def format_mail_template(to: str = "", body: str = "", subject: str = "") -> str:
    """태그 형식 메일 템플릿 / Build tagged mail draft template."""
    lines = [f"TO :\n{to.strip()}"]
    if subject.strip():
        lines.append(f"\n제목 :\n{subject.strip()}")
    lines.append(f"\n내용 :\n{body.strip()}")
    return "\n".join(lines)


def _split_recipients(value: str) -> list[str]:
    """수신자 목록 분리 / Split comma-separated recipient addresses."""
    parts = re.split(r"[,;]", value)
    return [part.strip() for part in parts if part.strip()]


def validate_email_address(address: str) -> bool:
    """이메일 주소 형식 검증 / Validate a single email address."""
    return bool(_EMAIL_RE.match(address.strip()))


def parse_mail_tags(text: str) -> ParsedMailDraft:
    """TO/내용 태그 파싱 / Parse mail draft with TO and 내용 tags."""
    to_lines: list[str] = []
    subject_lines: list[str] = []
    body_lines: list[str] = []
    section: str | None = None

    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^TO\s*:", stripped, re.IGNORECASE):
            section = "to"
            inline = re.split(r":\s*", stripped, maxsplit=1)
            if len(inline) > 1 and inline[1].strip():
                to_lines.append(inline[1].strip())
            continue
        if re.match(r"^(SUBJECT|제목)\s*:", stripped, re.IGNORECASE):
            section = "subject"
            inline = re.split(r":\s*", stripped, maxsplit=1)
            if len(inline) > 1 and inline[1].strip():
                subject_lines.append(inline[1].strip())
            continue
        if re.match(r"^내용\s*:", stripped):
            section = "body"
            inline = re.split(r":\s*", stripped, maxsplit=1)
            if len(inline) > 1 and inline[1].strip():
                body_lines.append(inline[1].strip())
            continue

        if not stripped:
            continue
        if section == "to":
            to_lines.append(stripped)
        elif section == "subject":
            subject_lines.append(stripped)
        elif section == "body":
            body_lines.append(line.rstrip())

    to_raw = " ".join(to_lines).strip()
    body = "\n".join(body_lines).strip()
    subject = " ".join(subject_lines).strip()
    if not to_raw:
        raise ValueError("TO field is required. Use the format:\nTO :\nrecipient@example.com")
    if not body:
        raise ValueError("내용 field is required. Use the format:\n내용 :\nmessage body")
    if len(body) > _MAIL_BODY_MAX_CHARS:
        raise ValueError(f"Body is too long (max {_MAIL_BODY_MAX_CHARS} characters).")

    recipients = _split_recipients(to_raw)
    if not recipients:
        raise ValueError("At least one recipient email is required in TO.")
    invalid = [addr for addr in recipients if not validate_email_address(addr)]
    if invalid:
        raise ValueError(f"Invalid email address(es): {', '.join(invalid)}")

    return ParsedMailDraft(to=", ".join(recipients), body=body, subject=subject)


def build_mailto_url(draft: ParsedMailDraft) -> str:
    """mailto URL 생성 / Build mailto URL for the system default mail client."""
    recipients = _split_recipients(draft.to)
    to_part = ",".join(quote(addr, safe="") for addr in recipients)
    params: list[tuple[str, str]] = []
    if draft.subject.strip():
        params.append(("subject", draft.subject.strip()))
    if draft.body.strip():
        params.append(("body", draft.body.strip()))
    if params:
        return f"mailto:{to_part}?{urlencode(params, quote_via=quote)}"
    return f"mailto:{to_part}"


def _trim_body_for_mailto(draft: ParsedMailDraft, mailto_url: str) -> ParsedMailDraft:
    """mailto URL 길이 제한 맞춤 / Trim body when mailto URL exceeds safe length."""
    if len(mailto_url) <= _MAILTO_MAX_URL_CHARS:
        return draft
    trimmed_body = draft.body
    while trimmed_body and len(build_mailto_url(ParsedMailDraft(draft.to, trimmed_body, draft.subject))) > _MAILTO_MAX_URL_CHARS:
        trimmed_body = trimmed_body[:-200].rstrip()
    if not trimmed_body:
        raise ValueError("Mail draft is too long for a mailto URL. Shorten the body or subject.")
    suffix = "\n\n[본문이 mailto URL 길이 제한으로 일부 잘렸습니다.]"
    return ParsedMailDraft(to=draft.to, body=trimmed_body + suffix, subject=draft.subject)


def open_in_default_mail_client(draft: ParsedMailDraft) -> tuple[bool, str]:
    """mailto로 기본 메일 앱 실행 / Open system default mail client via mailto."""
    if platform.system() != "Darwin":
        return False, "Mail compose is only supported on macOS."
    safe_draft = _trim_body_for_mailto(draft, build_mailto_url(draft))
    mailto_url = build_mailto_url(safe_draft)
    try:
        result = subprocess.run(
            ["open", mailto_url],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Failed to open default mail client: {exc}"
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "open mailto failed").strip()
        return False, f"Failed to open default mail client: {detail}"
    return True, (
        f"Opened default mail client via mailto for: {safe_draft.to}"
        + (f" (subject: {safe_draft.subject})" if safe_draft.subject else "")
    )


def open_in_mail_app(draft: ParsedMailDraft) -> tuple[bool, str]:
    """기본 메일 클라이언트 열기 (호환 별칭) / Open default mail client (compat alias)."""
    return open_in_default_mail_client(draft)


def preview_mail_draft(draft: ParsedMailDraft) -> str:
    """초안 미리보기 텍스트 / Human-readable draft preview."""
    lines = [
        "Mail draft preview",
        f"TO: {draft.to}",
        f"mailto: {build_mailto_url(draft)}",
    ]
    if draft.subject:
        lines.append(f"Subject: {draft.subject}")
    lines.append("---")
    lines.append(draft.body)
    return "\n".join(lines)
