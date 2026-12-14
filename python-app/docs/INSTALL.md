# 설치 안내 / Installation Guide

**Local Pixel Office** macOS 설치·실행 안내입니다.

## 요구 사항 / Requirements

| 항목 | 설명 |
|------|------|
| macOS | 13.0 (Ventura) 이상 권장 |
| Ollama | 별도 설치 필요 ([https://ollama.com](https://ollama.com)) — 앱 번들에 포함되지 않음 |
| 디스크 | 앱 + 모델 + RAG 인덱스용 여유 공간 |

## 일반 사용자 (.app) / End users

1. 배포된 **서명·공증된** `Local Pixel Office.dmg` 또는 `.zip`을 받습니다.
2. 앱을 **응용 프로그램** 폴더로 이동합니다.
3. Ollama를 설치하고 원하는 모델을 pull 합니다. 예: `ollama pull llama3.2`
4. `Local Pixel Office`를 실행합니다.
5. **설정**에서 Ollama 호스트·모델을 확인합니다.
6. (선택) **MCP 서버**에서 Jamf Pro·터미널 등 필요한 도구만 동의 후 활성화합니다.

Gatekeeper가 “손상됨”을 표시하면, 배포본이 공증·스테이플되지 않았거나 다운로드가 변조된 것일 수 있습니다. 공식 채널에서 다시 받으세요.

## 개발자 (소스) / Developers

```bash
cd python-app
./run.sh
```

자세한 내용은 `README.md`, 빌드·공증은 `docs/BUILD_AND_NOTARIZE.md`를 참고하세요.

## Frozen .app MCP 검증 / Verify MCP inside a built .app

```bash
cd python-app
./build_macos_app.sh
./scripts/smoke_frozen_mcp.sh "dist/Local Pixel Office.app"
```

성공 시 번들 바이너리가 `--mcp-server <module>`로 로컬 MCP를 기동할 수 있습니다.

## 데이터 위치 / Data location

설정·로그·인덱스는 앱 번들이 아니라 사용자 홈에 저장됩니다.

`~/.local-pixel-office/`

도움말 → **앱 로그 폴더 열기**로 진단 로그에 접근할 수 있습니다.

## 제거 / Uninstall

1. `Local Pixel Office.app` 삭제
2. (선택) `~/.local-pixel-office/` 삭제
3. (선택) Keychain의 `local-pixel-office.*` 항목 삭제
