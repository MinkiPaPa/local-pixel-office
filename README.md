# Local Pixel Office

[![CI](https://github.com/MinkiPaPa/local-pixel-office/actions/workflows/ci.yml/badge.svg)](https://github.com/MinkiPaPa/local-pixel-office/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/MinkiPaPa/local-pixel-office)](https://github.com/MinkiPaPa/local-pixel-office/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

macOS용 **픽셀 아트 가상 오피스**에서 로컬 LLM([Ollama](https://ollama.com/)) 에이전트와 협업하는 데스크톱 애플리케이션입니다.
PyQt6 기반 데스크톱 UI에 **Unity WebGL 2.5D 아이소메트릭 오피스 뷰어**, **Ollama 채팅**, **로컬 RAG**, **MCP 도구(터미널·엑셀·메일·VS Code·Jamf)**를 통합했습니다.

<p align="center">
  <img src="docs/images/screenshot-main.png" alt="Local Pixel Office 메인 화면" width="900" />
</p>

<p align="center">
  <img src="docs/images/office-canvas.png" alt="Unity 2.5D 아이소메트릭 픽셀 오피스" width="440" />
  &nbsp;
  <img src="docs/images/screenshot-chat.png" alt="채팅·아티팩트 패널" width="440" />
</p>

---

## 주요 기능

| 영역 | 설명 |
|---|---|
| **2.5D Unity 픽셀 오피스** | NEON OFFICE 에셋 기반 아이소메트릭 2.5D 오피스, 캐릭터 클릭 선택, 좌석 변경, 한글 HTML 말풍선 오버레이, 2D 캔버스 폴백 전환 |
| **Ollama 채팅** | 스트리밍 응답, 모델 체크박스 선택 및 기본 모델 설정, 파일/이미지 첨부 및 비전 지원, 아바타 클릭 에이전트 빠른 전환, macOS 한글 IME 조합 안정화 |
| **로컬 RAG** | 로컬 문서 인덱싱(임베딩), 감시 폴더 자동 반영, 옵션 웹 검색 |
| **MCP 연동** | `office`, `excel`, `mail`, `vscode`, `terminal`, `Jamf docs`, `Jamf Pro(읽기)` 로컬 도구 지원 |
| **생산성 기능** | 커맨드 팔레트(`Cmd+K`), 아티팩트 고정 패널, 작성 중 초안 자동 복구, 진단 번들(`.zip`) 내보내기, 역할별 스킬 팩(`python-app/skills/`) |
| **보안 및 개인정보** | 터미널 위험 동의(risk-ack), 명령 실행 전 확인(Confirm), 감사 로그, macOS Keychain 비밀 저장, 모든 대화·인덱스 데이터 로컬 저장 |

---

## 요구 사항

- **macOS** 13+ 권장 (최소 12+)
- **Python** 3.11+ (가상환경 `.venv` 사용 권장)
- **[Ollama](https://ollama.com/)** (`ollama serve`)
- (선택) **Unity 6.7 LTS** (`unity-office/` WebGL 재빌드 시)

```bash
ollama pull llama3.2          # 또는 사용 중인 채팅 모델 (예: gemma4:latest)
ollama pull nomic-embed-text  # RAG 임베딩 모델
ollama serve
```

---

## 설치 및 실행

### 1. 소스 코드로 실행

```bash
git clone https://github.com/MinkiPaPa/local-pixel-office.git
cd local-pixel-office/python-app
chmod +x run.sh
./run.sh
```

### 2. macOS 앱 번들(`.app`) 빌드 및 실행

```bash
cd python-app
./build_macos_app.sh
open "dist/Local Pixel Office.app"
```

- GitHub [Releases](https://github.com/MinkiPaPa/local-pixel-office/releases)의 `Local-Pixel-Office-*-macos-unsigned.zip`은 서명·공증이 없는 테스트 빌드입니다.
- Gatekeeper 경고가 표시되면 앱을 **우클릭 -> 열기**로 실행합니다.
- 공증 배포가 필요한 경우 Apple Developer ID 인증서로 `codesign` 후 `xcrun notarytool submit`으로 공증을 진행합니다.

---

## 기본 사용 흐름

1. `ollama serve` 실행 후 앱을 시작합니다.
2. 상단 메뉴(**에이전트, 레이아웃, 좌석변경, RAG, MCP, MAIL, 환경설정, 로그**)에서 기능을 선택합니다.
   - **에이전트**: 새 Ollama 에이전트 추가
   - **레이아웃**: 오피스 가구·타일 편집 모드 전환
   - **좌석변경**: 선택한 에이전트의 좌석을 클릭으로 재배치
   - **환경설정**: 사용할 Ollama 모델 체크 및 기본 모델, 메일 클라이언트, 사운드 등 설정
3. 좌측 오피스에서 캐릭터를 클릭하거나, 우측 채팅 패널 상단의 **에이전트 아바타**를 클릭해 대화할 에이전트를 전환합니다.
4. 하단 입력창에 메시지를 입력하고 `Cmd+Enter` 또는 **전송** 버튼으로 대화합니다.

---

## Unity WebGL 오피스 빌드 (선택)

`unity-office/`의 C# 스크립트나 씬을 수정한 경우 Unity 에디터에서 WebGL 빌드를 갱신합니다.

1. Unity 에디터에서 `unity-office/` 프로젝트를 엽니다.
2. 스크립트 컴파일이 완료된 뒤 상단 메뉴에서 **`LocalPixelOffice > Build WebGL to python-app`**을 실행합니다.
3. 빌드 산출물이 `python-app/local_pixel_office/unity_bridge/webgl_build/`에 반영되며, 앱 재시작 시 PyQt6의 `QWebEngineView`와 `QWebChannel`을 통해 자동 로드됩니다.

---

## 프로젝트 구조

```text
local-pixel-office/
├── docs/images/                      # README 미리보기 이미지
├── python-app/                       # 메인 데스크톱 앱 (PyQt6)
│   ├── assets/                       # 2D 스프라이트 및 오피스 레이아웃 JSON
│   ├── local_pixel_office/           # 핵심 패키지
│   │   ├── gui/                      # 메인 윈도우, 채팅, 아티팩트, 설정, Unity 뷰어
│   │   ├── unity_bridge/             # 로컬 HTTP 서버 및 QWebChannel 프로토콜
│   │   ├── mcp/                      # 로컬 MCP 서버 및 도구 어댑터
│   │   ├── rag/                      # 문서 인덱서 및 폴더 감시
│   │   └── schedule/                 # 예약 작업 상태 관리
│   ├── skills/                       # 에이전트 역할별 런타임 스킬 프롬프트 (.md)
│   ├── tests/                        # 단위·통합 테스트
│   ├── run.sh                        # 개발 실행 스크립트
│   └── build_macos_app.sh            # macOS .app 빌드 스크립트
├── unity-office/                     # Unity 2.5D 아이소메트릭 오피스 프로젝트
├── .github/workflows/ci.yml          # GitHub Actions CI
├── LICENSE                           # MIT License
└── README.md                         # 프로젝트 통합 문서
```

---

## 개인정보 및 로컬 데이터

- 설정, 대화 기록, RAG 인덱스, 감사 로그는 모두 사용자 로컬 디렉터리(`~/.local-pixel-office/`)에만 저장됩니다.
- 민감한 자격 증명(Jamf Pro 등)은 macOS Keychain에 저장하며 평문 설정 파일에 기록하지 않습니다.
- 웹 검색 옵션을 명시적으로 활성화하지 않는 한 외부 서버로 대화 내용을 전송하지 않습니다.

---

## 개발 및 테스트

```bash
cd python-app
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 정적 검사
python3 -m pyflakes local_pixel_office tests

# 테스트 실행 (macOS 헤드리스 환경)
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest
```

---

## 라이선스

MIT License — 자세한 내용은 [LICENSE](LICENSE)를 참고하세요.
