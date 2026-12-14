"""
macOS Mail MCP 서버 / macOS Mail MCP server (compose + inbox read).

태그 형식 / Tagged draft format:
    TO :
    user@example.com

    내용 :
    메일 본문

macOS 실행 / Run on macOS:
    python -m local_pixel_office.mcp.servers.mail_server

도구 / Tools:
    get_mail_template, parse_email_draft, open_mail_compose,
    open_mail_compose_fields, get_latest_inbox_message
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from local_pixel_office.mail.compose import (
    MAIL_TAG_TEMPLATE,
    format_mail_template,
    open_in_mail_app,
    parse_mail_tags,
    preview_mail_draft,
)

mcp = FastMCP("local-mail")


@mcp.tool()
def get_mail_template() -> str:
    """메일 작성 태그 템플릿을 반환합니다 / Return the tagged mail draft template."""
    return MAIL_TAG_TEMPLATE.format(to="", body="")


@mcp.tool()
def parse_email_draft(draft_text: str) -> str:
    """TO/내용 태그 메일 초안을 파싱하고 검증합니다 / Parse and validate a tagged mail draft."""
    draft = parse_mail_tags(draft_text)
    return preview_mail_draft(draft)


@mcp.tool()
def open_mail_compose(draft_text: str) -> str:
    """태그 형식 초안으로 기본 메일 앱(mailto) 작성 창을 엽니다 / Open default mail client with a tagged draft."""
    draft = parse_mail_tags(draft_text)
    ok, message = open_in_mail_app(draft)
    if not ok:
        return f"Error: {message}"
    return message


@mcp.tool()
def open_mail_compose_fields(to: str, body: str, subject: str = "") -> str:
    """수신자·본문으로 기본 메일 앱(mailto) 작성 창을 엽니다 / Open default mail client with explicit fields."""
    draft_text = format_mail_template(to=to, body=body, subject=subject)
    draft = parse_mail_tags(draft_text)
    ok, message = open_in_mail_app(draft)
    if not ok:
        return f"Error: {message}"
    return message


@mcp.tool()
def get_latest_inbox_message() -> str:
    """설정에서 선택한 메일 앱의 받은편지함 최신 메일을 반환합니다 / Read latest inbox message from configured mail client."""
    from local_pixel_office.config import AppConfig
    from local_pixel_office.mail.inbox import (
        fetch_latest_inbox_message,
        format_inbox_message_for_chat,
    )
    from local_pixel_office.mail.watch_state import mark_mail_seen

    config = AppConfig.load()
    message, error = fetch_latest_inbox_message(config.mail_client)
    if error or message is None:
        return f"Error: {error or 'No inbox message found.'}"
    # MCP 읽기도 last-seen 갱신 → 자동 감시와 중복 알림 방지
    # Sync last-seen cursor so inbox watch does not re-notify the same mail
    mark_mail_seen(config.mail_client, message)
    return format_inbox_message_for_chat(message)


def main() -> None:
    """stdio 전송으로 서버 실행 / Run server over stdio transport."""
    mcp.run()


if __name__ == "__main__":
    main()
