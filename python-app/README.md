# Local Pixel Office — macOS Python GUI (Ollama)

macOS용 **픽셀 아트 가상 오피스** GUI 앱입니다.  
로컬 LLM **Ollama**와 연동하여 에이전트를 생성하고, 오피스 캔버스에서 캐릭터 애니메이션으로 상태를 시각화합니다.

GitHub 저장소 소개·스크린샷: [../README.md](../README.md) · [../docs/GITHUB.md](../docs/GITHUB.md)

## 주요 기능

| 기능 | 설명 |
|------|------|
| **Ollama 연동** | 로컬 Ollama 서버 연결, 모델 선택, 스트리밍 채팅 |
| **로컬 RAG** | 로컬 문서 인덱싱 + 검색 증강 생성 (Ollama 임베딩) |
| **픽셀 오피스** | 캐릭터 타이핑/배회, 응답 완료 말풍선, 가구 스프라이트 |
| **레이아웃 에디터** | 바닥/벽/지우기 페인트, Undo/Redo, 저장 |
| **에셋 로딩** | PNG 스프라이트 (`assets/`, `~/.local-pixel-office/assets/`) |
| **macOS .app** | py2app으로 네이티브 앱 번들 빌드 |
| **macOS Terminal MCP** | 워크스페이스 셸/Terminal.app (고위험·동의 필요) |
| **Jamf Platform API MCP** | 원격 문서 MCP (`developer.jamf.com`, 기본 꺼짐) |
| **Jamf Pro MCP** | 내 Jamf Pro 인스턴스 읽기 전용 Search/Explain/Inventory |
| **에이전트 역할 프로필** | 코딩/문서/메일 등 역할별 MCP 프롬프트 |
| **설정 보내기/가져오기** | config + MCP + 레이아웃 백업 |
| **알림음** | 응답 완료 시 macOS 시스템 사운드 |

## 요구 사항

- macOS 12+
- Python 3.11+
- [Ollama](https://ollama.com/) 설치 및 실행

```bash
ollama pull llama3.2
ollama pull nomic-embed-text
ollama serve
```

## 빠른 시작

```bash
cd python-app
chmod +x run.sh
./run.sh
```

## macOS .app 빌드

```bash
cd python-app
chmod +x build_macos_app.sh
./build_macos_app.sh
open "dist/Local Pixel Office.app"
```

公證(notarization) 및 배포 절차: [docs/BUILD_AND_NOTARIZE.md](docs/BUILD_AND_NOTARIZE.md)

## 사용자 가이드

Ollama·MCP·VS Code·터미널·RAG 시나리오별 설정: [docs/USER_GUIDE.md](docs/USER_GUIDE.md)

## 개발·CI

```bash
cd python-app
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check local_pixel_office tests
pytest
```

GitHub Actions: `.github/workflows/ci.yml` (push/PR 시 pytest + ruff)

## 사용 방법

1. **Ollama 실행** — `ollama serve`
2. **앱 실행** — `./run.sh`
3. **+ Agent** — 새 에이전트 생성
4. **Layout** — 오피스 편집 모드 (바닥/벽/지우기)
5. **설정** — Ollama 호스트, 모델, 알림음, **VS Code 워크스페이스**
6. **RAG** — 로컬 문서/폴더 인덱싱 (지식 베이스)

### 로컬 RAG (지식 베이스)

1. 상단 **RAG** 버튼 또는 메뉴 **파일 → 지식 베이스 (RAG)** 열기
2. 임베딩 모델 선택 (기본: `nomic-embed-text`)
3. **파일 추가** 또는 **폴더 추가**로 문서 인덱싱  
   지원 형식: `.txt`, `.md`, `.py`, `.json`, `.yaml`, 코드 파일, **`.pdf`**, **`.docx`**, **`.xlsx`**, **`.pptx`**
4. 에이전트 채팅 시 관련 문서가 자동 검색되어 컨텍스트로 전달됨

인덱스 저장 위치: `~/.local-pixel-office/rag/index.json`

### VS Code 코드 연동

앱에서 에이전트에게 내린 **코드 작성·수정** 명령을 **Visual Studio Code** 워크스페이스 파일에 반영할 수 있습니다. (Cursor는 지원하지 않습니다.)

1. **VS Code**에서 작업할 프로젝트 폴더를 엽니다.
2. Local Pixel Office **설정** → **VS Code 워크스페이스**에 같은 폴더 경로를 지정합니다.
3. **MCP**가 켜져 있는지 확인합니다 (기본값: 켜짐).
4. 에이전트에게 예: `src/main.py에 hello 함수 추가해줘` 처럼 요청합니다.

에이전트는 `vscode` MCP 서버 도구(`read_file`, `write_file`, `edit_file`, `list_files`)로 워크스페이스 안의 파일을 수정합니다.  
**코드 저장 후 VS Code에서 파일 열기** 옵션이 켜져 있으면 `code` CLI로 해당 파일이 VS Code에 열립니다.

터미널에서 CLI 등록 (한 번만):

```bash
# VS Code Command Palette → "Shell Command: Install 'code' command in PATH"
```

로컬 테스트:

```bash
cd python-app
.venv/bin/python scripts/test_mcp_client.py vscode get_workspace_info
.venv/bin/python scripts/test_mcp_client.py vscode write_file --args '{"file_path":"demo.py","content":"print(1)\\n","open_in_editor_after":false}'
```

### 로컬 MCP 서버 개발 (macOS)

프로젝트에 **직접 개발한 MCP 서버**가 포함되어 있습니다.

| 서버 | 실행 | 제공 기능 |
|------|------|-----------|
| `echo_server` | `./scripts/run_mcp_echo.sh` | 학습용 `echo`, `add` |
| `office_server` | `./scripts/run_mcp_office.sh` | RAG 검색, 인덱스 통계, Ollama 상태 |
| `excel_server` | `./scripts/run_mcp_excel.sh` | 엑셀 읽기/쓰기 (`~/Documents/local-pixel-office/`) |
| `vscode_server` | `./scripts/run_mcp_vscode.sh` | VS Code 워크스페이스 파일 읽기/쓰기 |
| `terminal_server` | `python -m local_pixel_office.mcp.servers.terminal_server` | macOS 터미널/셸 명령 |
| `mail_server` | (앱 내장) | macOS Mail mailto 연동 |
| Jamf Platform API (원격) | MCP 설정에서 활성화 | [Jamf 개발자 문서](https://developer.jamf.com/platform-api/docs/start-building-with-ai) 검색 (기기 관리 아님) |
| `jamf_pro_server` | MCP 설정에서 URL·계정 입력 후 활성화 | 내 Jamf Pro Classic API **읽기 전용** (정책·디바이스 검색/설명) |

로컬 테스트:

```bash
cd python-app
.venv/bin/python scripts/test_mcp_client.py echo add --args '{"a":3,"b":4}'
.venv/bin/python scripts/test_mcp_client.py office office_health
.venv/bin/python scripts/test_mcp_client.py excel create_workbook --args '{"file_name":"demo.xlsx"}'
.venv/bin/python scripts/test_mcp_client.py excel write_rows --args '{"file_name":"demo.xlsx","sheet_name":"Sheet1","start_cell":"A1","rows_json":"[[\"이름\",\"점수\"],[\"홍길동\",\"95\"]]"}'
```

### 앱 채팅 연동

- 상단 **MCP** 버튼 또는 **파일 → MCP 서버**에서 활성화
- 에이전트 채팅 시 로컬 MCP tool이 Ollama tool calling으로 자동 호출됨
- 기본 서버: `office_server`, `excel_server` (로컬 stdio)
- **Jamf Platform API (docs)** 는 원격 HTTP MCP이며 기본값은 꺼져 있습니다. 켜면 `https://developer.jamf.com/mcp` 에 연결해 공개 API 문서를 검색합니다. Jamf Pro 기기 관리 API가 아닙니다.
- **Jamf Pro (read-only)** 는 로컬 stdio MCP입니다. MCP 설정에 Jamf Pro URL과 API 계정을 넣고 동의한 뒤 켜면, 에이전트가 컴퓨터·정책·Smart Group·스크립트를 검색·설명합니다. **GET만** 사용하며 객체를 수정하지 않습니다. 비밀번호는 Keychain에 저장되고 설정보내기에 포함되지 않습니다.
- 엑셀 작업 폴더: `~/Documents/local-pixel-office/`
- 설정 파일: `~/.local-pixel-office/mcp/servers.json`

Cursor 연결 예시는 `mcp/example-cursor-mcp.json` 참고 (`command` 경로를 본인 절대경로로 변경).

새 서버 추가: `local_pixel_office/mcp/servers/my_server.py` 생성 후 `@mcp.tool()` 함수 등록.

### 조작

| 조작 | 동작 |
|------|------|
| 좌클릭 캐릭터 | 에이전트 선택 |
| Layout 버튼 | 레이아웃 편집 모드 |
| 편집: 좌클릭/드래그 | 타일 페인트 |
| 편집: 우클릭/드래그 | 타일 지우기 (VOID) |
| Cmd+Z / Cmd+Y | Undo / Redo |
| 휠 | 줌 |
| 가운데 버튼 드래그 | 패닝 |
| Cmd+Enter | 메시지 전송 |

## 에셋 추가 (선택)

전체 가구/캐릭터 스프라이트를 사용하려면 PNG 에셋을 다음 경로에 배치하세요:

```
assets/
├── characters/char_0.png …
├── floors/floor_0.png …
├── walls/wall_0.png
├── furniture/{NAME}/manifest.json + PNG
└── default-layout-1.json
```

또는 사용자 데이터 경로:

```
~/.local-pixel-office/assets/
```

에셋이 없으면 **플레이스홀더 가구**와 **단순 픽셀 캐릭터**로 동작합니다.

## 프로젝트 구조

```
python-app/
├── main.py
├── run.sh                  # venv + (필요 시) editable install + 실행
├── requirements.lock       # 재현용 pip freeze 스냅샷
├── build_macos_app.sh
├── setup_app.py
├── docs/
│   ├── USER_GUIDE.md
│   └── BUILD_AND_NOTARIZE.md
├── scripts/                # MCP runners, floors, notarize
├── assets/
├── tests/
└── local_pixel_office/
    ├── agent_manager.py    # 에이전트·채팅 QThread·직급 선택
    ├── ollama_client.py
    ├── secure_store.py     # macOS Keychain 우선 비밀 저장
    ├── config.py
    ├── rag/                # ingest, store, retrieve, folder_watcher
    ├── mcp/                # pool, tool_loop, servers/*
    ├── mail/               # AppleScript + Outlook Graph
    ├── office/             # canvas, assets, editor
    └── gui/                # MainWindow, dialogs, chat
```

### 감시 폴더(RAG) 핸드오프

1. 감시 폴더에 **새 파일**이 추가되어 인덱싱되면 `watch_files_indexed` 발행
2. **최고 직급** idle 에이전트가 인지 안내(notice)를 받음 (채팅 포커스 유지)
3. RAG 설정의 **자동 분석**이 켜져 있고 쿨다운이 아니면, 확인자를 제외한 idle 중 **최하위 직급** 에이전트에게 자동 분석 요청 (`allow_mcp=False`)

앱은 **단일 인스턴스**로만 실행됩니다 (`~/.local-pixel-office/app.lock`).

## 설정 파일

- `~/.local-pixel-office/config.json` — Ollama, RAG, MCP, 알림음, 윈도우 크기, **에이전트 메타**, `mcp_terminal_risk_ack`, `rag_watch_auto_analyze`, `rag_watch_auto_analyze_cooldown_sec`
- `~/.local-pixel-office/agents/{id}.json` — 에이전트별 채팅 히스토리
- `~/.local-pixel-office/layout.json` — 오피스 레이아웃
- `~/.local-pixel-office/mcp/servers.json` — MCP 서버 설정
- Outlook Graph 토큰 — macOS Keychain(`local-pixel-office.outlook_graph_token`) 우선, 실패 시 `outlook_graph_token.json`(0600)

앱 재시작 시 `agent_meta`에 저장된 에이전트(최대 6명)가 자동 복원됩니다.  
**파일 → 설정보내기/가져오기**로 설정·레이아웃·MCP를 백업할 수 있습니다.

`run.sh`는 editable 패키지가 이미 있으면 `pip install`을 건너뜁니다.  
단, `requirements.lock`의 SHA-256이 `.venv/.requirements.lock.sha256`과 다르면 **자동으로 재설치**합니다.  
재설치 시 `pip install -e .` 후 **`pip install -r requirements.lock`으로 버전을 핀**합니다.  
강제 재설치: `FORCE_REINSTALL=1 ./run.sh` · 개발 의존성: `INSTALL_DEV=1 ./run.sh`  
대형 RAG 검색 가속(선택): `pip install -e ".[rag]"` (`numpy`)
  
`requirements.lock`은 재현용 `pip freeze` 스냅샷이며, 머신별 editable(`-e …`) 경로는 포함하지 않습니다.

### 터미널 MCP 위험 안내

동의(`mcp_terminal_risk_ack`) 전에는 터미널 도구가 완전히 차단됩니다.  
동의 후에는 allowlist에 `brew`·`npm`·`pip` 등이 포함되어 워크스페이스에서 패키지 설치·스크립트 실행이 가능합니다.
`rm`/`find` 등 파괴적 명령, 셸 메타문자·인라인 인터프리터 플래그(`python -c` 등)·앱 데이터 경로는 차단됩니다.

## 라이선스

MIT
