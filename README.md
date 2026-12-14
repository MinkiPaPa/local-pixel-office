# Local Pixel Office

[![CI](https://github.com/MinkiPaPa/local-pixel-office/actions/workflows/ci.yml/badge.svg)](https://github.com/MinkiPaPa/local-pixel-office/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/MinkiPaPa/local-pixel-office)](https://github.com/MinkiPaPa/local-pixel-office/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

macOS용 **픽셀 아트 가상 오피스**에서 로컬 LLM([Ollama](https://ollama.com/)) 에이전트와 협업하는 데스크톱 앱입니다.  
채팅 · RAG · MCP(터미널/엑셀/메일/VS Code/Jamf)를 한 화면에 모았습니다.

<p align="center">
  <img src="docs/images/screenshot-main.png" alt="Local Pixel Office 메인 화면 (실기기 캡처)" width="900" />
</p>

<p align="center">
  <img src="docs/images/office-canvas.png" alt="픽셀 오피스 캔버스" width="520" />
  &nbsp;
  <img src="docs/images/app-icon.png" alt="앱 아이콘" width="96" />
</p>

## 주요 기능

| 영역 | 내용 |
|------|------|
| **픽셀 오피스** | 에이전트 캐릭터 · 좌석 · 레이아웃 편집 · 상태 말풍선 |
| **Ollama 채팅** | 스트리밍 응답 · 모델 allowlist · 첨부/비전 |
| **RAG** | 로컬 문서 인덱싱 · 폴더 감시 · 웹 검색(옵션) |
| **MCP** | office / excel / mail / vscode / terminal / Jamf docs / Jamf Pro(읽기) |
| **생산성** | ⌘K 팔레트 · 아티팩트 · 초안 복구 · 진단 zip · 스킬 팩 · 받아쓰기 안내 |
| **보안** | Terminal risk-ack · 명령 Confirm · 감사 로그 · Keychain 비밀 |

<p align="center">
  <img src="docs/images/screenshot-chat.png" alt="채팅·MCP·아티팩트 패널" width="900" />
</p>

## 요구 사항

- **macOS** 13+ 권장 (최소 12+)
- **Python** 3.11+ (소스 실행 시)
- **[Ollama](https://ollama.com/)** (`ollama serve`)

```bash
ollama pull llama3.2          # 또는 사용 중인 채팅 모델
ollama pull nomic-embed-text  # RAG 임베딩
ollama serve
```

## 빠른 시작 (소스)

```bash
git clone https://github.com/MinkiPaPa/local-pixel-office.git
cd local-pixel-office/python-app
chmod +x run.sh
./run.sh
```

## 릴리즈 앱 (.app)

[Releases](https://github.com/MinkiPaPa/local-pixel-office/releases)에서 `Local-Pixel-Office-*-macos-unsigned.zip`을 받으세요.

- **서명·공증 없는 내부 테스트 빌드**입니다.
- Gatekeeper: 앱을 **우클릭 → 열기**.
- 공증 배포: [python-app/docs/BUILD_AND_NOTARIZE.md](python-app/docs/BUILD_AND_NOTARIZE.md)

로컬에서 다시 빌드:

```bash
cd python-app
./build_macos_app.sh
open "dist/Local Pixel Office.app"
```

## 사용 흐름

1. Ollama 실행 후 앱 기동  
2. **+ Agent**로 역할(일반/코딩/문서/메일) 선택  
3. 채팅으로 질문 · MCP 도구는 설정에서 동의/Confirm 후 사용  
4. **⌘K**로 설정·RAG·MCP·진단 번들 빠른 실행  

자세한 시나리오(RAG / VS Code / Terminal / Excel / Mail / Jamf):  
**[python-app/docs/USER_GUIDE.md](python-app/docs/USER_GUIDE.md)**

## 프로젝트 구조

```text
local-pixel-office/
├── docs/images/           # GitHub README 스크린샷·미리보기
├── python-app/            # 메인 앱 (PyQt6)
│   ├── assets/            # 스프라이트·레이아웃
│   ├── docs/              # USER_GUIDE, INSTALL, PRIVACY, 빌드
│   ├── local_pixel_office/
│   ├── skills/            # 역할별 프롬프트 팩
│   ├── tests/
│   ├── run.sh
│   └── build_macos_app.sh
├── .github/workflows/ci.yml
├── LICENSE
└── README.md
```

## 개발 · CI

```bash
cd python-app
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check local_pixel_office tests
pytest
```

GitHub Actions: push/PR 시 `pytest` + `ruff` ([ci.yml](.github/workflows/ci.yml))

## 문서

| 문서 | 설명 |
|------|------|
| [USER_GUIDE](python-app/docs/USER_GUIDE.md) | 시나리오·보안·생산성 기능 |
| [INSTALL](python-app/docs/INSTALL.md) | 설치 |
| [PRIVACY](python-app/docs/PRIVACY.md) | 개인정보·로컬 데이터 |
| [BUILD_AND_NOTARIZE](python-app/docs/BUILD_AND_NOTARIZE.md) | .app 빌드·공증 |
| [python-app/README](python-app/README.md) | 개발자용 상세 |

## 라이선스

[MIT](LICENSE)
