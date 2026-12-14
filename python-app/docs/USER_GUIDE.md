# Local Pixel Office 사용자 가이드
# User Guide — Ollama, MCP, VS Code Workspace

이 문서는 **처음 설치한 사용자**가 Local Pixel Office를 설정하고, 일반적인 작업 시나리오를 수행하는 방법을 단계별로 설명합니다.

관련 문서 / Related docs: [INSTALL.md](INSTALL.md) · [PRIVACY.md](PRIVACY.md) · [NOTICE.md](NOTICE.md) · [BUILD_AND_NOTARIZE.md](BUILD_AND_NOTARIZE.md)

---

## 목차

1. [초기 설정](#1-초기-설정)
2. [Ollama 모델 설정](#2-ollama-모델-설정)
3. [에이전트 만들기](#3-에이전트-만들기)
4. [시나리오 A: 문서 질의 (RAG)](#4-시나리오-a-문서-질의-rag)
5. [시나리오 B: VS Code 코드 수정](#5-시나리오-b-vs-code-코드-수정)
6. [시나리오 C: 터미널 명령 실행](#6-시나리오-c-터미널-명령-실행)
7. [시나리오 D: 엑셀 작업](#7-시나리오-d-엑셀-작업)
8. [시나리오 E: macOS 메일 작성](#8-시나리오-e-macos-메일-작성)
9. [시나리오 F: 웹 검색](#9-시나리오-f-웹-검색)
10. [시나리오 G: Jamf API 문서 MCP](#10-시나리오-g-jamf-api-문서-mcp)
11. [시나리오 H: Jamf Pro 어시스턴트](#11-시나리오-h-jamf-pro-어시스턴트)
12. [생산성 기능 (팔레트·아티팩트·초안·진단·스킬)](#12-생산성-기능-팔레트아티팩트초안진단스킬)
13. [설정 백업·이전](#13-설정-백업이전)
14. [문제 해결](#14-문제-해결)

---

## 1. 초기 설정

### Ollama 설치 및 실행

```bash
# https://ollama.com 에서 macOS 앱 설치 후
ollama serve
```

### 앱 실행

```bash
cd python-app
./run.sh
```

또는 빌드된 `.app` 실행: `dist/Local Pixel Office.app`

### 첫 실행 체크리스트

- [ ] Ollama 연결 상태 (상단 상태 표시)
- [ ] **설정** → Ollama 호스트 (`http://127.0.0.1:11434`)
- [ ] **설정** → **에이전트 사용 모델** 체크 (채팅에 쓸 모델만 선택)
- [ ] **MCP** 메뉴에서 서버 활성화 확인

---

## 2. Ollama 모델 설정

### 권장 모델

| 용도 | 모델 예시 | 설치 |
|------|-----------|------|
| 일반 채팅 | `llama3.2`, `qwen2.5` | `ollama pull llama3.2` |
| RAG 임베딩 | `nomic-embed-text` | `ollama pull nomic-embed-text` |
| 비전(이미지 첨부) | `llava`, `llama3.2-vision` | `ollama pull llava` |

### 앱에서 설정

1. **설정** → **기본 모델** 선택
2. **에이전트 사용 모델** — 드롭다운에 노출할 모델만 체크
3. 에이전트 추가 시 개별 모델 선택 가능

---

## 3. 에이전트 만들기

1. **+ Agent** 클릭
2. **모델** 선택
3. **역할** 선택 (일반 / 코딩 / 문서 / 메일)
4. 캐릭터(팔레트) 선택 → **추가**

| 역할 | 적합한 작업 |
|------|-------------|
| 일반 | 잡담, 혼합 업무 |
| 코딩 | VS Code 파일 수정, 터미널 명령 |
| 문서 | RAG 검색, 엑셀 |
| 메일 | macOS 메일 작성 |

오피스 캐릭터는 **생각 중 / 응답 중 / MCP 도구 실행** 상태를 말풍선으로 표시합니다.

---

## 4. 시나리오 A: 문서 질의 (RAG)

**목표:** 회사 문서·PDF·엑셀을 인덱싱하고 채팅으로 질의

### 단계

1. **RAG** → **파일 추가** 또는 **폴더 추가**
2. 임베딩 모델 확인 (`nomic-embed-text` 등)
3. 에이전트 **역할: 문서** 선택
4. 채팅 예시:
   - `견적서에서 단가 항목 요약해줘`
   - `릴리즈 노트에서 CVE 관련 내용 찾아줘`

### 동작

- 앱이 로컬 인덱스(`~/.local-pixel-office/rag/`)에서 관련 청크 검색
- MCP `office_server`의 `search_knowledge` 도구도 사용 가능

---

## 5. 시나리오 B: VS Code 코드 수정

**목표:** 에이전트가 VS Code 워크스페이스 파일을 읽고 수정

### 사전 설정

1. VS Code에서 프로젝트 폴더 열기
2. Command Palette → **Shell Command: Install 'code' command in PATH**
3. Local Pixel Office **설정** → **VS Code 워크스페이스**에 동일 경로 입력
   - 예: `/Users/you/projects/my-app`
4. **코드 저장 후 VS Code에서 파일 열기** 옵션 ON (선택)

### 채팅 예시

```
src/utils.py에 format_date 함수 추가해줘
main.py의 버그 수정해줘
tests/test_api.py 읽고 테스트 케이스 제안해줘
```

### MCP 도구

- `read_file`, `write_file`, `edit_file`, `list_files` (vscode 서버)

### 주의

- **Cursor는 공식 지원하지 않습니다.** VS Code 전용입니다.
- 워크스페이스 밖 경로는 보안상 차단됩니다.

---

## 6. 시나리오 C: 터미널 명령 실행

**목표:** 워크스페이스에서 셸 명령 실행

### 사전 설정

- VS Code 워크스페이스 경로 설정 (작업 디렉터리 기준)
- MCP **macOS Terminal** 서버 활성화

### 채팅 예시

```
워크스페이스에서 pytest 실행해줘
터미널에서 pip install requests 해줘
git status 확인해줘
```

### MCP 도구

| 도구 | 설명 |
|------|------|
| `run_command` | 출력을 캡처해 채팅에 반환 |
| `run_in_terminal` | Terminal.app을 열어 명령 표시 |
| `get_terminal_info` | 허용 작업 디렉터리 조회 |

### 보안·신뢰 모델

터미널 MCP는 다음 계층으로 막습니다.

1. **위험 고지 동의** (`mcp_terminal_risk_ack`) — 동의 전에는 도구가 스키마·호출에서 제외
2. **명령마다 Confirm** (`mcp_terminal_confirm_each`, 기본 ON) — Yes/No 다이얼로그
3. **명령 allowlist + 경로 jail** — `rm`/`sudo`/파이프/`python -c` 등 차단
4. **인터프리터 옵트인** — python/node/ruby는 기본 차단, 별도 체크 시에만 허용
5. **감사 로그** — Confirm 결과(`allowed`/`denied`)와 실행(`run`/`completed`/`timeout`) 기록

감사 UX (MCP 설정 → 보안 동의):

- **터미널 신뢰:** 동의 / 매번 확인 / 인터프리터 상태가 한 줄로 표시됩니다.
- **감사 로그 보기…** — 앱 안에서 최근 기록을 미리보고 필요 시 비울 수 있습니다.
- **파일로 열기** — `~/.local-pixel-office/mcp/terminal_audit.jsonl`을 외부 에디터로 엽니다.

로그에는 명령·cwd·종료코드·Confirm 결과만 남고 **stdout/stderr는 저장하지 않습니다.**

- 확인 후에도 allowlist에 `git`·`brew`·`npm`·`pip` 등이 포함되어 워크스페이스 내 설치·실행이 가능합니다. 신뢰할 수 있는 환경에서만 사용하세요.
- 차단 예: `rm`/`find`, `sudo`, 셸 파이프/리다이렉트, `python -c` / `node -e`(env·xcrun 래퍼 포함), 앱 데이터 경로(`~/.local-pixel-office`)
- 허용 경로: 워크스페이스, `~/Documents/local-pixel-office` 등 설정된 작업 루트

---

## 7. 시나리오 D: 엑셀 작업

**목표:** 로컬 엑셀 파일 생성·수정

### 작업 폴더

`~/Documents/local-pixel-office/`

### 채팅 예시

```
demo.xlsx에 이름·점수 시트 만들어줘
견적.xlsx A열에 품목 목록 넣어줘
```

### MCP 도구 (excel 서버)

- `create_workbook`, `read_sheet`, `write_rows` 등

---

## 8. 시나리오 E: macOS 메일 작성

**목표:** 메일 초안 작성 후 Mail.app에서 열기

### 채팅 예시

```
TO: user@example.com
내용: 회의 일정 안내 메일 작성해줘
```

### MCP 도구 (mail 서버)

- `parse_mail_tags`, `open_mail_compose`

---

## 9. 시나리오 F: 웹 검색

**목표:** 최신 뉴스·시세 등 공개 웹 정보 반영

### 설정

- **설정** → 웹 검색 활성화
- 모드: `auto` (권장)

### 채팅 예시

```
오늘 주요 IT 뉴스 요약해줘
2026년 Python 최신 릴리즈 정보 찾아줘
```

앱이 DuckDuckGo 등으로 검색 후 결과를 시스템 컨텍스트에 주입합니다.

---

## 10. 시나리오 G: Jamf API 문서 MCP

**목표:** 에이전트가 [Jamf Platform API](https://developer.jamf.com/platform-api/docs/start-building-with-ai) 공개 문서를 MCP로 검색하게 합니다.

이 연결은 **문서 검색·코드 생성 보조**용입니다. Jamf Pro에 로그인하거나 기기를 제어하지 않습니다.

### 사전 설정

1. 인터넷이 `developer.jamf.com`에 연결되는지 확인합니다.
2. **MCP** 대화상자에서 **Jamf Platform API (docs)** 서버를 켭니다. (기본값: 꺼짐)
3. **연결 테스트**로 tool 목록이 보이는지 확인합니다.
4. 코딩 역할 에이전트에게 Jamf API 사용 방법을 물어봅니다.

### 채팅 예시

```
Jamf Platform API에서 디바이스 인벤토리를 조회하는 방법을 알려줘
Bearer Token 인증 예제를 Jamf 문서 기준으로 설명해줘
```

### 주의

- 원격 URL은 `https://developer.jamf.com/mcp` 만 허용됩니다.
- 오프라인 환경에서는 이 서버를 끈 채로 로컬 MCP만 사용하세요.
- 연결이 실패해도 로컬 office/excel/vscode MCP는 계속 동작합니다.

---

## 11. 시나리오 H: Jamf Pro 어시스턴트

**목표:** [Jamf AI Assistant](https://www.jamf.com/solutions/ai-assistant/)의 Search / Explain / Inventory에 가까운 읽기 전용 질의를 Local LLM Office에서 수행합니다.

이 기능은 **사용자 Jamf Pro 인스턴스**에 Classic API로 연결합니다. 정책·디바이스를 변경하지 않습니다.

### 사전 설정

1. Jamf Pro에서 **읽기 권한**이 있는 API 계정을 준비합니다. (Administrator가 아니어도 조회 권한이면 됩니다.)
2. **MCP** 대화상자에서:
   - Jamf Pro 연결 동의 체크
   - URL 예: `https://company.jamfcloud.com` 또는 `https://jamf.example.com:8443`
   - 사용자 이름·비밀번호 입력 (비밀번호는 Keychain)
   - **Jamf Pro 로그인 테스트**
   - 서버 목록에서 **Jamf Pro (read-only)** 켜기
3. 에이전트 역할을 **Jamf** 로 만듭니다. (코딩 역할도 정책/디바이스 질문에 jamf_pro 도구를 씁니다.)
4. 공개 API 사용법만 필요하면 **Jamf Platform API (docs)** 도 함께 켜세요.

### 채팅 예시

```
Mac Lab 그룹에 있는 컴퓨터 찾아줘
Install Chrome 정책이 무엇을 하는지 설명해줘
시리얼 ABC123 디바이스 인벤토리 요약해줘
VPN 관련 스크립트 찾아줘
macOS 26 기기는 몇 대야?
관리 중인 Mac OS 버전 분포 알려줘
macOS Configuration Profile 목록 보여줘
Wi-Fi 구성 프로필 찾아줘
```

### MCP 도구 (jamf_pro 서버)

| 도구 | 설명 |
|------|------|
| `search_computers` / `get_computer` | 컴퓨터 검색·인벤토리 요약 |
| `search_mobile_devices` / `get_mobile_device` | 모바일 기기 검색·요약 |
| `search_policies` / `explain_policy` | 정책 검색, 범위·패키지·스크립트 설명 |
| `search_computer_groups` / `get_computer_group` | 컴퓨터 그룹/Smart Group |
| `search_scripts` / `get_script` | 스크립트 검색 (내용은 잘림) |
| `list_categories` | Jamf Pro 카테고리 목록 (정책·프로필·스크립트용). 카테고리명 없이 “카테고리 프로필 목록”을 물으면 먼저 이 도구를 씀 |
| `search_osx_configuration_profiles` / `get_osx_configuration_profile` | macOS Configuration Profile 목록·상세 (빈 query 시 최대 200개; **`category`에 Jamf 카테고리명**을 넣으면 해당 카테고리 프로필만 반환·최대 200개 스캔; 숫자 ID·`id:N` query는 search도 상세+payload 반환; get은 payload 설정 요약 포함, 비밀값 마스킹) |
| `search_mobile_configuration_profiles` / `get_mobile_configuration_profile` | iOS/iPadOS Configuration Profile 목록·상세 (카테고리·숫자 ID query 동작은 macOS와 동일; get은 payload 설정 요약 포함) |
| `jamf_pro_health` | 연결 상태 |
| `count_computers_by_os` | OS 버전별 Mac 대수 (예: `26`, `15.2`, `macOS 26`) |
| `summarize_computer_os_versions` | 전체 Mac OS 버전 분포 |

### 보안

- HTTPS origin만 허용합니다. URL에 계정정보를 넣지 마세요.
- 도구는 GET과 토큰 발급 POST만 사용합니다.
- 동의 전에는 도구가 스키마에서 제외됩니다.
- 비밀번호는 Keychain에 저장되며 **설정보내기 JSON에 포함되지 않습니다.**

---

## 12. 생산성 기능 (팔레트·아티팩트·초안·진단·스킬)

OpenWork에서 선별해 이식한 **P0/P1** 기능입니다. 픽셀 오피스 + 로컬 Ollama 정체성을 유지한 채 일상 작업을 빠르게 만듭니다.

### 명령 팔레트 (⌘K)

- 단축키: **⌘K** (Meta+K)
- 메뉴: **도움말 → 명령 팔레트… (⌘K)**
- 검색 후 Enter로 실행: 설정, RAG, MCP, Ollama Logs, 수신함 메일, 에이전트 추가, 진단 번들, About, 앱 로그 폴더

### 아티팩트 패널

- 채팅 영역 아래 **아티팩트** 목록에 MCP 도구 성공 미리보기·에이전트 핸드오프 요약이 고정됩니다.
- 세션 메모리입니다(앱을 종료하면 비움). **비우기**로 즉시 삭제할 수 있습니다.
- 긴 도구 결과를 채팅 스크롤만으로 찾지 않아도 됩니다.

### 음성 입력 (macOS)

1. 채팅 입력창에 커서를 둡니다.
2. **음성** 버튼을 누르면 안내가 표시됩니다.
3. **Fn 키를 두 번** 눌러 시스템 받아쓰기를 시작합니다.
4. **시스템 설정 → 키보드 → 받아쓰기**가 켜져 있어야 합니다.

앱은 키입력을 강제로 보내지 않습니다(Accessibility 권한·보안). PATH에 `whisper` CLI가 있으면 선택적으로 로컬 변환 헬퍼를 쓸 수 있습니다.

### 채팅 초안 복구

- 입력 중 텍스트는 약 0.8초 디바운스 후 `~/.local-pixel-office/agents/{id}.draft.txt`에 저장됩니다.
- 앱이 비정상 종료되어도 같은 에이전트를 다시 선택하면 초안이 복원됩니다.
- **전송**하거나 에이전트를 **제거**하면 초안 파일이 삭제됩니다.

### 진단 번들 (지원용 zip)

**도움말 → 진단 번들 만들기…** (또는 ⌘K에서 「진단」 검색)

포함 내용:
- 앱 버전·플랫폼·Python (`meta.json`)
- **비밀 제외** 설정 스냅샷 (`config_redacted.json`)
- MCP 서버 요약(명령 전체 경로·비밀번호 없음)
- 앱 로그 꼬리

**포함되지 않음:** Keychain 비밀번호, Outlook 토큰, Jamf 비밀번호.

### 스킬 / 프롬프트 팩

역할(프로필)별 마크다운 스킬이 system 프롬프트에 자동 주입됩니다.

| 위치 | 설명 |
|------|------|
| 번들 | 앱/`python-app/skills/` — `common.md`, `coding.md`, `jamf_pro.md` |
| 사용자 (우선) | `~/.local-pixel-office/skills/*.md` |

규칙:
- `common.md`는 모든 프로필에 포함
- `{profile}.md`, `{profile}-*.md`는 해당 역할에만 포함 (예: `coding-extra.md`)
- ` ```python ` / ` ```bash ` / `os.system` 이 들어 있는 스킬은 **로드하지 않습니다** (임의 코드 실행 방지)
- 프로필당 최대 5개, 파일당 약 4,000자까지

### 도구 쓰기 확인 · 장기 메모리 · 스케줄 · 핸드오프 (P0)

| 기능 | 사용법 |
|------|--------|
| 쓰기 도구 Confirm | MCP 설정의 **쓰기 도구 확인** — Excel/VS Code 등 변경 전 Yes/No |
| 장기 메모리 | 채팅 **더보기 → 장기 메모리에 저장…** — 에이전트별 짧은 노트 (채팅 캡·RAG과 분리) |
| 스케줄 | MCP/설정에서 예약 작업(interval) — 도래 시 에이전트에 안내·프롬프트 |
| 핸드오프 | **더보기 → 다른 에이전트에게 위임…** — 대기 중인 에이전트로 작업 전달 (아티팩트에도 고정) |

---

## 13. 설정 백업·이전

### 보내기

**파일 → 설정보내기...** → JSON 저장

포함 항목:
- Ollama·RAG·MCP·웹 검색 설정
- 허용 모델 목록
- VS Code 워크스페이스 경로
- 오피스 레이아웃
- 에이전트 메타 (채팅 히스토리 제외)

### 가져오기

**파일 → 설정 가져오기...** → JSON 선택

> 채팅 히스토리는 `~/.local-pixel-office/agents/`에 별도 저장됩니다.  
> 초안(`.draft.txt`)·장기 메모리·사용자 스킬(`skills/`)도 같은 앱 데이터 아래에 있습니다.  
> 전체 이전 시 해당 폴더도 함께 복사하세요.

---

## 14. 문제 해결

| 문제 | 해결 |
|------|------|
| Ollama 연결 실패 | `ollama serve` 실행, 호스트 URL 확인 |
| 모델 목록 비어 있음 | `ollama pull <model>` 후 앱 재시작 |
| MCP 도구 호출 안 됨 | MCP 활성화, 쿼리가 도구 의도인지 확인 |
| Jamf MCP 연결 실패 | 서버가 켜져 있는지, 인터넷·`developer.jamf.com` 접근 가능 여부 확인 |
| Jamf Pro 로그인 실패 | URL이 origin만인지, API 계정·비밀번호, 읽기 권한, 동의 체크 확인 |
| VS Code 파일 안 열림 | `code` CLI PATH 등록 |
| 터미널 명령 실패 | 워크스페이스 경로·위험 고지 동의·Confirm 거부 여부 확인. MCP → **감사 로그 보기** |
| RAG 결과 없음 | RAG 대화상자에서 인덱스·파일 확인 |
| ⌘K가 안 열림 | 다른 앱이 Meta+K를 가로채는지 확인. **도움말 → 명령 팔레트**로도 열 수 있음 |
| 음성 버튼만 안내 | macOS 받아쓰기를 켜고, 입력창 포커스 후 Fn 두 번 |
| 초안이 안 복원됨 | 같은 에이전트 ID인지 확인. 전송 후에는 초안이 삭제됨 |
| 스킬이 안 먹힘 | 파일명·프로필 매칭, 코드블록 금지 규칙, `~/.local-pixel-office/skills/` 우선순위 확인 |
| 진단 zip에 비밀번호? | 포함하지 않습니다. Keychain·토큰은 별도입니다 |

### 로그 확인

- **파일 → Ollama Logs...** — Ollama 서버 로그 tail
- **도움말 → 앱 로그 폴더 열기** / **진단 번들 만들기…**
- MCP 상태: **MCP** 대화상자 하단 로그

---

## 관련 문서

- [README.md](../README.md) — 프로젝트 개요
- [BUILD_AND_NOTARIZE.md](BUILD_AND_NOTARIZE.md) — .app 빌드·공증

### 개발자 참고 (구조)

유지보수를 위해 UI·에이전트·Jamf 클라이언트는 다음처럼 나뉘어 있습니다.

| 영역 | 구성 |
|------|------|
| MainWindow | `main_window.py` + mixins (`agents` / `dialogs` / `watchers` / `ollama` / `layout`) |
| AgentManager | `agent_manager.py` + mixins (`persist` / `workers` / `chat`) |
| Jamf Pro | `jamf_pro/client.py` 파사드 + `auth`/`http`/`profiles`/`resources` 등 |
| Terminal 감사 | `mcp/terminal_audit.py` + MCP 설정의 **감사 로그 보기** |
