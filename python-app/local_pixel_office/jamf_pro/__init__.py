"""Jamf Pro read-only client / Jamf Pro 읽기 전용 클라이언트.

모듈 경계 / Module map
----------------------
- ``client``: 공개 파사드. ``unittest.mock.patch("...jamf_pro.client.requests")`` 호환을
  위해 sibling 구현을 재수출합니다.
- ``urls``: URL 검증·런타임 호스트 차단
- ``credentials``: Keychain 비밀번호 + origin 바인딩
- ``http``: origin 고정 HTTP / redirect / peer-IP 어댑터
- ``auth``: 토큰 캐시·Basic 폴백·health/login
- ``records``: 이름 필터·ID 파싱 공통 헬퍼
- ``profiles``: configuration profile 검색/상세·카테고리
- ``resources``: computers/devices/policies/scripts/groups/inventory
- ``formatters`` / ``payload_plist`` / ``prompt`` / ``tool_dispatch``: 표시·MCP 연결
"""

from local_pixel_office.jamf_pro.client import (
    JamfProError,
    jamf_pro_health,
    jamf_pro_is_ready,
)
from local_pixel_office.jamf_pro.credentials import (
    clear_jamf_pro_password,
    get_jamf_pro_password,
    has_jamf_pro_password,
    set_jamf_pro_password,
)
from local_pixel_office.jamf_pro.urls import validate_jamf_pro_url

__all__ = [
    "JamfProError",
    "clear_jamf_pro_password",
    "get_jamf_pro_password",
    "has_jamf_pro_password",
    "jamf_pro_health",
    "jamf_pro_is_ready",
    "set_jamf_pro_password",
    "validate_jamf_pro_url",
]
