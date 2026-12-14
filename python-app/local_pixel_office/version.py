"""앱 버전·번들 신원 (단일 소스) / App version and bundle identity (single source of truth)."""

from __future__ import annotations

# pyproject.toml / setup_app.py / About UI가 이 값을 공유합니다.
# Shared by pyproject.toml, setup_app.py, and About UI.
APP_NAME = "Local Pixel Office"
APP_VERSION = "1.0.0"
BUNDLE_IDENTIFIER = "com.localpixeloffice.app"
# macOS 최소 버전 / Minimum macOS version for Info.plist
LS_MINIMUM_SYSTEM_VERSION = "13.0"
# 저작권 표시 / Human-readable copyright for About and Info.plist
APP_COPYRIGHT = "Copyright © 2026 Local Pixel Office contributors. All rights reserved."
# App Store / Finder 카테고리 / LSApplicationCategoryType
APP_CATEGORY = "public.app-category.productivity"
# 지원·문서 상대 경로 안내 / Doc filenames shipped with the app
PRIVACY_DOC_NAME = "PRIVACY.md"
INSTALL_DOC_NAME = "INSTALL.md"
NOTICE_DOC_NAME = "NOTICE.md"
