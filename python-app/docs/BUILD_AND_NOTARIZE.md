# macOS .app 빌드 및 Notarization 가이드
# Build and Notarize Local Pixel Office for macOS

이 문서는 **Local Pixel Office**를 macOS `.app` 번들로 빌드하고, 배포용으로 **公證(notarization)** 하는 절차를 설명합니다.

---

## 1. 사전 준비

| 항목 | 설명 |
|------|------|
| macOS | 빌드·公證은 macOS에서만 가능 |
| Xcode Command Line Tools | `xcode-select --install` |
| Apple Developer Program | 公證·配布용 ($99/년) |
| Python 3.11+ | **Homebrew `python@3.12` 권장** (`brew install python@3.12`). Anaconda Python으로 빌드하면 `libffi` 등 동적 라이브러리 누락으로 `.app` 기동이 실패할 수 있음 |
| Ollama | 앱 실행 시 별도 설치 필요 (번들에 포함되지 않음) |

### Developer ID 인증서

1. [Apple Developer](https://developer.apple.com/account) → **Certificates, Identifiers & Profiles**
2. **Developer ID Application** 인증서 생성
3. Keychain에 `Developer ID Application: Your Name (TEAMID)` 설치

```bash
security find-identity -v -p codesigning
```

---

## 2. .app 빌드

```bash
cd python-app
chmod +x build_macos_app.sh
./build_macos_app.sh
```

결과물: `python-app/dist/Local Pixel Office.app`  
서명·공증 없이 내부 테스트만 할 때는 여기까지면 충분합니다.

`build_macos_app.sh`는 Homebrew Python 3.12를 우선 사용하고, py2app 0.28+와 `pyproject.toml` dependencies 충돌을 `setup_app.py`에서 우회합니다. MCP는 FastMCP(v1) API를 쓰므로 `mcp>=1.7.0,<2`로 고정되어 있습니다.

### 수동 빌드

```bash
cd python-app
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[build]"
python setup_app.py py2app
```

### 빌드 설정 (`setup_app.py`)

- **Bundle ID:** `com.localpixeloffice.app`
- **포함 패키지:** `local_pixel_office`, `mcp`, `PyQt6`, 문서 파서 등
- **에셋:** `assets/` 하위 파일 자동 번들

아이콘을 사용하려면 `assets/AppIcon.icns`(권장) 또는 `assets/icon.png`(1024×1024)를 준비하세요.  
Frozen MCP 검증: `./scripts/smoke_frozen_mcp.sh "dist/Local Pixel Office.app"`  
설치·개인정보·오픈소스 고지: `docs/INSTALL.md`, `docs/PRIVACY.md`, `docs/NOTICE.md`

---

## 3. 코드 서명 (Code Signing)

公證 전에 **Developer ID**로 서명해야 합니다.

```bash
APP="python-app/dist/Local Pixel Office.app"
IDENTITY="Developer ID Application: Your Name (TEAMID)"

codesign --deep --force --verify --verbose \
  --sign "$IDENTITY" \
  --options runtime \
  --entitlements "python-app/scripts/entitlements.plist" \
  "$APP"
```

`scripts/entitlements.plist`에는 Hardened Runtime용
`com.apple.security.cs.allow-unsigned-executable-memory`와 Mail/Outlook 자동화용
`com.apple.security.automation.apple-events`가 포함됩니다.  
`setup_app.py` plist에는 `NSAppleEventsUsageDescription`이 설정됩니다.

서명 확인:

```bash
codesign --verify --deep --strict --verbose=2 "$APP"
spctl -a -vv "$APP"
```

---

## 4. Notarization (公證)

### 4.1 App Store Connect API 키 (권장)

1. App Store Connect → **Users and Access** → **Integrations** → **App Store Connect API**
2. **Team Key** 생성 후 `.p8` 파일 다운로드
3. Key ID, Issuer ID 기록

환경 변수:

```bash
export NOTARY_KEY_PATH="$HOME/private_keys/AuthKey_XXXXXXXXXX.p8"
export NOTARY_KEY_ID="XXXXXXXXXX"
export NOTARY_ISSUER="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
```

### 4.2 ZIP 생성 및 제출

```bash
cd python-app/dist
ditto -c -k --keepParent "Local Pixel Office.app" "Local Pixel Office.zip"

xcrun notarytool submit "Local Pixel Office.zip" \
  --key "$NOTARY_KEY_PATH" \
  --key-id "$NOTARY_KEY_ID" \
  --issuer "$NOTARY_ISSUER" \
  --wait
```

### 4.3 스테이플 (Staple)

公證 완료 후 티켓을 앱에 부착:

```bash
xcrun stapler staple "python-app/dist/Local Pixel Office.app"
xcrun stapler validate "python-app/dist/Local Pixel Office.app"
```

---

## 5. 자동화 스크립트

프로젝트에 템플릿 스크립트가 포함되어 있습니다:

```bash
cd python-app
export CODESIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
export NOTARY_KEY_PATH="$HOME/private_keys/AuthKey_XXX.p8"
export NOTARY_KEY_ID="XXXXXXXXXX"
export NOTARY_ISSUER="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"

chmod +x scripts/notarize_app.sh
./scripts/notarize_app.sh
```

스크립트 순서: **빌드 → 서명 → ZIP → notarytool submit → staple**

---

## 6. 배포 시 주의사항

1. **Ollama는 별도 설치** — 앱은 Ollama API(`http://127.0.0.1:11434`)에 연결합니다.
2. **Gatekeeper** — 公證·스테이플 없이 배포하면 “손상됨” 경고가 날 수 있습니다.
3. **MCP 서버** — 번들된 앱도 내부 Python으로 MCP stdio 서버를 실행합니다. 샌드박스 배포 시 파일·터미널 권한을 검토하세요.
4. **사용자 데이터** — `~/.local-pixel-office/`에 설정·RAG·채팅 히스토리가 저장됩니다.

---

## 7. 문제 해결

| 증상 | 확인 |
|------|------|
| `py2app` 모듈 누락 | `setup_app.py`의 `packages`/`includes`에 모듈 추가 |
| 서명 실패 | Keychain에 인증서·개인키 존재 여부 |
| 公證 거절 | `xcrun notarytool log <submission-id>` 로 로그 확인 |
| 앱이 Ollama에 연결 안 됨 | 사용자 PC에서 `ollama serve` 실행 안내 |

---

## 8. DMG 패키징 (선택)

```bash
hdiutil create -volname "Local Pixel Office" \
  -srcfolder "python-app/dist/Local Pixel Office.app" \
  -ov -format UDZO "Local-Pixel-Office.dmg"
```

DMG도 동일한 Developer ID로 서명·公證할 수 있습니다.
