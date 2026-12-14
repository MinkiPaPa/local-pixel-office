"""메일·OAuth 도메인 (Graph / AppleScript / 감시 / compose) / Mail domain layer."""

from local_pixel_office.mail.compose import (
    MAIL_TAG_TEMPLATE,
    ParsedMailDraft,
    format_mail_template,
    open_in_mail_app,
    parse_mail_tags,
    preview_mail_draft,
)
from local_pixel_office.mail.inbox import (
    InboxMessage,
    enrich_inbox_message_body,
    fetch_latest_inbox_message,
    fetch_recent_inbox_messages,
    format_inbox_message_for_chat,
    inbox_message_key,
    is_mail_inbox_supported,
    mail_client_label,
    mail_inbox_unsupported_reason,
    normalize_mail_client,
)
from local_pixel_office.mail.inbox_watcher import (
    MailInboxWatcher,
    MailPollWorker,
    MailWatchPollWorker,
)
from local_pixel_office.mail.outlook_graph import (
    clear_outlook_graph_token,
    get_outlook_graph_client_id,
    has_outlook_graph_token,
    is_outlook_graph_connected,
    set_outlook_graph_client_id,
)
from local_pixel_office.mail.watch_state import (
    evaluate_new_mail,
    evaluate_new_mails,
    mark_mail_seen,
)

__all__ = [
    "InboxMessage",
    "MAIL_TAG_TEMPLATE",
    "MailInboxWatcher",
    "MailPollWorker",
    "MailWatchPollWorker",
    "ParsedMailDraft",
    "clear_outlook_graph_token",
    "enrich_inbox_message_body",
    "evaluate_new_mail",
    "evaluate_new_mails",
    "fetch_latest_inbox_message",
    "fetch_recent_inbox_messages",
    "format_inbox_message_for_chat",
    "format_mail_template",
    "get_outlook_graph_client_id",
    "has_outlook_graph_token",
    "inbox_message_key",
    "is_mail_inbox_supported",
    "is_outlook_graph_connected",
    "mail_client_label",
    "mail_inbox_unsupported_reason",
    "mark_mail_seen",
    "normalize_mail_client",
    "open_in_mail_app",
    "parse_mail_tags",
    "preview_mail_draft",
    "set_outlook_graph_client_id",
]
