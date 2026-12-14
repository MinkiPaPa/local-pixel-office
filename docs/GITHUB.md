# GitHub 저장소 안내

이 문서는 [local-pixel-office](https://github.com/MinkiPaPa/local-pixel-office) 저장소를 방문한 기여자·사용자를 위한 짧은 가이드입니다.

## 스크린샷

| 파일 | 설명 |
|------|------|
| [images/screenshot-main.png](images/screenshot-main.png) | 메인 윈도우 (오피스 + 채팅) |
| [images/screenshot-chat.png](images/screenshot-chat.png) | 채팅 · MCP · 아티팩트 |
| [images/office-canvas.png](images/office-canvas.png) | 번들 스프라이트로 합성한 오피스 미리보기 |
| [images/app-icon.png](images/app-icon.png) | 앱 아이콘 |

> `screenshot-main.png` / `screenshot-chat.png`는 실행 중인 `.app` 창을 캡처한 실기기 스크린샷입니다.  
> `office-canvas.png`는 번들 스프라이트 합성 미리보기입니다.

## 릴리즈

- 태그: `vX.Y.Z` (앱 버전은 `python-app/local_pixel_office/version.py`의 `APP_VERSION`)
- 에셋: `Local-Pixel-Office-*-macos-unsigned.zip` (서명 없음)
- CI: `.github/workflows/ci.yml`

## 이슈 · PR

- 버그: 재현 단계, macOS 버전, Ollama 모델, **도움말 → 진단 번들** zip(비밀 제외)을 첨부해 주세요.
- 보안(Terminal/Jamf): 감사 로그·risk-ack 상태를 함께 적어 주세요.
- PR: `python-app`에서 `ruff` + `pytest` 통과를 권장합니다.

## 관련 링크

- [README](../README.md)
- [USER_GUIDE](../python-app/docs/USER_GUIDE.md)
- [Releases](https://github.com/MinkiPaPa/local-pixel-office/releases)
