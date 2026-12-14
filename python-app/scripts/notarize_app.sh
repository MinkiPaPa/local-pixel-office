#!/bin/bash
# macOS .app 빌드·서명·公證 자동화 / Build, sign, and notarize the app bundle
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT_DIR"

APP_NAME="Local Pixel Office"
APP_PATH="dist/${APP_NAME}.app"
ZIP_PATH="dist/${APP_NAME}.zip"

require_env() {
  local name="$1"
  if [ -z "${!name:-}" ]; then
    echo "환경 변수가 필요합니다 / Required env var: $name" >&2
    exit 1
  fi
}

echo "[1/5] py2app 빌드 / Building .app"
chmod +x build_macos_app.sh
./build_macos_app.sh

if [ ! -d "$APP_PATH" ]; then
  echo "앱 번들을 찾을 수 없습니다 / App bundle not found: $APP_PATH" >&2
  exit 1
fi

require_env CODESIGN_IDENTITY
echo "[2/5] 코드 서명 / Code signing"
codesign --deep --force --verify --verbose \
  --sign "$CODESIGN_IDENTITY" \
  --options runtime \
  --entitlements "$SCRIPT_DIR/entitlements.plist" \
  "$APP_PATH"

require_env NOTARY_KEY_PATH
require_env NOTARY_KEY_ID
require_env NOTARY_ISSUER

echo "[3/5] ZIP 생성 / Creating notarization archive"
rm -f "$ZIP_PATH"
ditto -c -k --keepParent "$APP_PATH" "$ZIP_PATH"

echo "[4/5] Apple 公證 제출 / Submitting for notarization"
xcrun notarytool submit "$ZIP_PATH" \
  --key "$NOTARY_KEY_PATH" \
  --key-id "$NOTARY_KEY_ID" \
  --issuer "$NOTARY_ISSUER" \
  --wait

echo "[5/5] 스테이플 / Stapling notarization ticket"
xcrun stapler staple "$APP_PATH"
xcrun stapler validate "$APP_PATH"

echo ""
echo "완료 / Done: $APP_PATH"
