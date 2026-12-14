"""Configuration Profile payload plist 파싱 / Parse mobileconfig plist payloads."""

from __future__ import annotations

import html
import plistlib
import re
from typing import Any

from local_pixel_office.constants import (
    JAMF_PRO_PAYLOAD_KEYS_PER_ITEM,
    JAMF_PRO_PAYLOAD_MAX_ITEMS,
    JAMF_PRO_PAYLOAD_NEST_DEPTH,
    JAMF_PRO_PAYLOAD_VALUE_MAX_CHARS,
)

# Classic API payloads 문자열에서 plist 추출 / Extract plist XML from Classic payloads field
_PLIST_RE = re.compile(
    r"(<\?xml\b[\s\S]*?</plist>|<plist\b[\s\S]*?</plist>)",
    re.IGNORECASE,
)

# 비밀 키 마스킹 / Redact secret-looking keys
_SECRET_KEY_RE = re.compile(
    r"(password|passwd|secret|token|private.?key|shared.?secret|"
    r"certificate|payloadcertificate|credential|apikey|api.?key)",
    re.IGNORECASE,
)

# 메타 키는 설정 본문에서 제외 / Skip Apple payload metadata keys in settings dump
# PayloadContent(dict)는 Custom Settings 본문이므로 제외하지 않음
# Dict PayloadContent holds ManagedClient preference XML and must be expanded
_META_KEYS = frozenset(
    {
        "payloadtype",
        "payloaddisplayname",
        "payloadidentifier",
        "payloaduuid",
        "payloadversion",
        "payloadenabled",
        "payloaddescription",
        "payloadorganization",
        "payloadremovaldisallowed",
        "payloadscope",
    }
)


def _as_dict(value: Any) -> dict[str, Any]:
    """dict 보장 / Return value if it is a dict."""
    return value if isinstance(value, dict) else {}


def extract_payload_plist_bytes(raw: Any) -> bytes | None:
    """
    Classic general.payloads 필드에서 plist 바이트 추출.
    Extract plist bytes from Classic API general.payloads (string / CDATA / entities).
    """
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray)):
        text = bytes(raw).decode("utf-8", errors="replace")
    elif isinstance(raw, str):
        text = raw
    else:
        return None
    cleaned = html.unescape(text).strip()
    if not cleaned:
        return None
    match = _PLIST_RE.search(cleaned)
    if match:
        cleaned = match.group(1)
    if "<plist" not in cleaned.lower():
        return None
    return cleaned.encode("utf-8")


def parse_payload_content_items(raw: Any) -> list[dict[str, Any]]:
    """
    mobileconfig PayloadContent 배열 파싱.
    Parse PayloadContent dicts from a mobileconfig plist blob.
    """
    data = extract_payload_plist_bytes(raw)
    if not data:
        return []
    try:
        root = plistlib.loads(data)
    except Exception:  # noqa: BLE001 - malformed Jamf payloads should not crash tools
        return []
    root_dict = _as_dict(root)
    content = root_dict.get("PayloadContent")
    if isinstance(content, list):
        return [item for item in content if isinstance(item, dict)]
    # 단일 payload dict만 있는 경우 / Some profiles are a single payload dict
    if root_dict.get("PayloadType") and "PayloadContent" not in root_dict:
        return [root_dict]
    return []


def _format_scalar(value: Any) -> str:
    """스칼라 값 문자열화 / Format a scalar plist value for display."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (bytes, bytearray)):
        return f"<binary {len(value)} bytes>"
    text = str(value)
    limit = JAMF_PRO_PAYLOAD_VALUE_MAX_CHARS
    if len(text) > limit:
        return text[: max(0, limit - 3)].rstrip() + "..."
    return text


def _is_secret_key(key: str) -> bool:
    """비밀 키 여부 / Whether a payload key should be redacted."""
    return bool(_SECRET_KEY_RE.search(str(key or "")))


def _join_path(prefix: str, key: str) -> str:
    """중첩 경로 결합 / Join nested setting path segments."""
    key_text = str(key)
    if not prefix:
        return key_text
    return f"{prefix}.{key_text}"


def _expand_mcx_preference_domain(domain: str, body: Any) -> list[tuple[str, str]]:
    """
    ManagedClient Forced/Set-Once/mcx_preference_settings 펼침.
    Expand one preference-domain MCX block into flat key/value pairs.
    """
    lines: list[tuple[str, str]] = []
    domain_text = str(domain or "").strip() or "(domain)"
    if not isinstance(body, dict):
        lines.append((domain_text, _format_scalar(body)))
        return lines

    # Forced / Set-Once 정책 배열 / Preference application arrays
    policy_arrays: list[tuple[str, Any]] = []
    for policy_name in ("Forced", "forced", "Set-Once", "SetOnce", "set-once"):
        raw = body.get(policy_name)
        if isinstance(raw, list):
            label = "Forced" if policy_name.lower().startswith("forced") else "Set-Once"
            policy_arrays.append((label, raw))

    if policy_arrays:
        setting_count = 0
        for label, entries in policy_arrays:
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                settings = entry.get("mcx_preference_settings")
                if settings is None:
                    settings = entry.get("mcx_data")
                if isinstance(settings, dict):
                    for key, value in settings.items():
                        setting_count += 1
                        path = _join_path(domain_text, str(key))
                        lines.extend(_flatten_value(path, value, depth=0))
                else:
                    # 정책 항목에 mcx 키가 없으면 항목 전체 펼침 / Expand raw policy entry
                    lines.extend(
                        _flatten_value(f"{domain_text}.{label}", entry, depth=0)
                    )
        if setting_count == 0 and not lines:
            lines.append((domain_text, "<preference policy arrays empty>"))
        return lines

    # Forced/Set-Once가 없으면 domain dict 전체를 펼침 / Expand non-MCX preference dict as-is
    lines.extend(_flatten_value(domain_text, body, depth=0))
    return lines


def _flatten_value(path: str, value: Any, *, depth: int) -> list[tuple[str, str]]:
    """
    중첩 dict/array를 평탄화.
    Flatten nested plist values into dotted path lines (secrets redacted).
    """
    leaf = path.rsplit(".", 1)[-1] if path else ""
    if _is_secret_key(leaf) or _is_secret_key(path):
        return [(path, "(redacted)")]

    if isinstance(value, dict):
        if depth >= JAMF_PRO_PAYLOAD_NEST_DEPTH:
            return [(path, f"<object len={len(value)}>")]
        if not value:
            return [(path, "<object len=0>")]
        lines: list[tuple[str, str]] = []
        for key, child in value.items():
            lines.extend(
                _flatten_value(_join_path(path, str(key)), child, depth=depth + 1)
            )
        return lines

    if isinstance(value, list):
        if depth >= JAMF_PRO_PAYLOAD_NEST_DEPTH:
            return [(path, f"<array len={len(value)}>")]
        if not value:
            return [(path, "<array len=0>")]
        # 스칼라 배열은 한 줄로 / Compact scalar arrays onto one line
        if all(not isinstance(item, (dict, list)) for item in value):
            rendered = ", ".join(_format_scalar(item) for item in value[:20])
            if len(value) > 20:
                rendered += f", ... (+{len(value) - 20})"
            return [(path, f"[{rendered}]")]
        lines = []
        for index, child in enumerate(value):
            lines.extend(
                _flatten_value(f"{path}[{index}]", child, depth=depth + 1)
            )
        return lines

    if isinstance(value, (bytes, bytearray)):
        return [(path, f"<binary {len(value)} bytes>")]

    # 중첩 plist XML 문자열이 있으면 재파싱 / Re-parse embedded plist XML strings
    if isinstance(value, str) and "<plist" in value.lower():
        nested_items = parse_payload_content_items(value)
        if nested_items:
            lines: list[tuple[str, str]] = []
            for nested in nested_items:
                nested_settings = _settings_from_payload_item(nested)
                for key_text, rendered in nested_settings:
                    lines.append((_join_path(path, key_text), rendered))
            if lines:
                return lines
        nested_root = extract_payload_plist_bytes(value)
        if nested_root:
            try:
                loaded = plistlib.loads(nested_root)
            except Exception:  # noqa: BLE001
                loaded = None
            if isinstance(loaded, dict):
                return _flatten_value(path, loaded, depth=depth + 1)

    return [(path, _format_scalar(value))]


def _settings_from_payload_item(item: dict[str, Any]) -> list[tuple[str, str]]:
    """
    payload 항목에서 설정 키/값 추출.
    Extract setting pairs from one PayloadContent item, expanding Custom Settings XML.
    """
    payload_type = str(item.get("PayloadType") or "").strip().lower()
    is_custom_prefs = payload_type in {
        "com.apple.managedclient.preferences",
        "com.apple.mcx",
    }
    settings: list[tuple[str, str]] = []

    for key, value in item.items():
        key_text = str(key)
        key_lower = key_text.lower()
        if key_lower in _META_KEYS:
            continue

        # Custom Settings: PayloadContent(dict) = preference domain XML 본문
        # ManagedClient stores preference domains under nested PayloadContent dict
        if key_lower == "payloadcontent" and isinstance(value, dict):
            if is_custom_prefs or any(
                isinstance(child, dict)
                and ("Forced" in child or "forced" in child or "mcx_preference_settings" in child)
                for child in value.values()
            ):
                for domain, body in value.items():
                    settings.extend(_expand_mcx_preference_domain(str(domain), body))
                continue
            settings.extend(_flatten_value("PayloadContent", value, depth=0))
            continue

        if key_lower == "payloadcontent" and isinstance(value, list):
            # 중첩 payload 배열은 타입만 요약 / Nested payload arrays summarized by type
            settings.append((key_text, f"<array len={len(value)}>"))
            continue

        settings.extend(_flatten_value(key_text, value, depth=0))

    # 경로 기준 정렬 / Stable sort by setting path
    settings.sort(key=lambda pair: pair[0].lower())
    return settings


def summarize_payload_item(item: dict[str, Any]) -> list[str]:
    """
    단일 payload 요약 줄 목록.
    Build summary lines for one PayloadContent dict (type, name, settings).
    """
    payload_type = str(item.get("PayloadType") or item.get("payload_type") or "").strip()
    display_name = str(
        item.get("PayloadDisplayName") or item.get("name") or payload_type or "(unnamed)"
    ).strip()
    identifier = str(
        item.get("PayloadIdentifier")
        or item.get("PayloadUUID")
        or item.get("identifier")
        or item.get("uuid")
        or ""
    ).strip()
    header = f"- {display_name}"
    if payload_type:
        header += f" [{payload_type}]"
    if identifier:
        header += f" ({identifier})"
    lines = [header]

    settings = _settings_from_payload_item(item)
    is_custom = payload_type.lower() in {
        "com.apple.managedclient.preferences",
        "com.apple.mcx",
    }
    # Custom Settings는 별도 블록으로 강조 / Call out preference XML keys explicitly
    if is_custom and settings:
        lines.append("    custom_settings:")
        for key_text, rendered in settings[:JAMF_PRO_PAYLOAD_KEYS_PER_ITEM]:
            lines.append(f"      {key_text}: {rendered}")
    else:
        for key_text, rendered in settings[:JAMF_PRO_PAYLOAD_KEYS_PER_ITEM]:
            lines.append(f"    {key_text}: {rendered}")
    omitted = len(settings) - JAMF_PRO_PAYLOAD_KEYS_PER_ITEM
    if omitted > 0:
        lines.append(f"    ... ({omitted} more keys)")
    elif is_custom and not settings:
        lines.append("    custom_settings: (no preference keys parsed from PayloadContent)")
    return lines


def format_payload_settings_block(raw_payloads: Any) -> list[str]:
    """
    payload 설정 블록 생성.
    Build a settings block from Classic general.payloads or structured payloads.
    """
    items = parse_payload_content_items(raw_payloads)
    source = "plist"
    if not items and isinstance(raw_payloads, dict):
        maybe = raw_payloads.get("payload")
        if isinstance(maybe, list):
            items = [item for item in maybe if isinstance(item, dict)]
        elif isinstance(maybe, dict):
            items = [maybe]
        source = "structured"
    elif not items and isinstance(raw_payloads, list):
        items = [item for item in raw_payloads if isinstance(item, dict)]
        source = "structured"

    if not items:
        return [
            "payload_settings: (none parsed)",
            "payload_settings_note: Classic API general.payloads was empty or not a valid plist.",
        ]

    lines = [f"payload_settings: {min(len(items), JAMF_PRO_PAYLOAD_MAX_ITEMS)} of {len(items)} ({source})"]
    for item in items[:JAMF_PRO_PAYLOAD_MAX_ITEMS]:
        lines.extend(summarize_payload_item(item))
    omitted = len(items) - JAMF_PRO_PAYLOAD_MAX_ITEMS
    if omitted > 0:
        lines.append(f"... ({omitted} more payloads omitted)")
    has_custom = any(
        str(item.get("PayloadType") or "").strip().lower()
        in {"com.apple.managedclient.preferences", "com.apple.mcx"}
        for item in items
    )
    if has_custom:
        lines.append(
            "custom_settings_note: Lines under custom_settings: are preference domain keys "
            "from the Custom Settings XML (Forced/Set-Once/mcx_preference_settings)."
        )
    lines.append(
        "payload_settings_note: Secrets (passwords/certificates) are redacted; "
        "Custom Settings preference domains are expanded under custom_settings:."
    )
    lines.append(
        "assistant_instruction: When answering the user, quote every custom_settings / "
        "payload_settings key:value line verbatim. Do not replace Custom Settings with a "
        "one-sentence paraphrase. If the user asks for custom/detail settings, list those keys."
    )
    return lines
