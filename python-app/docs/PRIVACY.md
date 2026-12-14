# 개인정보 처리방침 / Privacy Policy

**Local Pixel Office** (이하 “앱”)은 로컬 macOS에서 동작하는 데스크톱 애플리케이션입니다.  
This app runs locally on macOS and is designed to keep most data on your machine.

최종 업데이트 / Last updated: 2026-09-07

## 1. 수집·저장하는 데이터 / Data we store

앱은 주로 **사용자 Mac의 로컬 디스크**에 데이터를 저장합니다.

| 항목 | 위치 | 용도 |
|------|------|------|
| 설정·에이전트 메타 | `~/.local-pixel-office/config.json` | 앱 설정 |
| 레이아웃 | `~/.local-pixel-office/layout.json` | 오피스 UI |
| 채팅 기록 | `~/.local-pixel-office/agents/` | 에이전트 대화 |
| RAG 인덱스 | `~/.local-pixel-office/rag/` | 문서 검색 |
| MCP 설정 | `~/.local-pixel-office/mcp/` | MCP 서버 목록·터미널 감사 로그 |
| 앱 로그 | `~/.local-pixel-office/logs/app.log` | 오류·진단 |
| Jamf/Outlook 비밀 | macOS Keychain (실패 시 로컬 0600 파일 폴백) | API 자격증명 |

앱은 **자체 클라우드 계정으로 채팅·문서를 업로드하지 않습니다.**  
The app does **not** upload chats or documents to a Local Pixel Office cloud service.

## 2. 네트워크로 전송될 수 있는 데이터 / Data that may leave the device

사용자가 기능을 켠 경우에만 외부로 요청이 나갑니다.

- **Ollama**: 사용자가 지정한 Ollama 호스트(기본 로컬)로 프롬프트·첨부 내용이 전송됩니다.
- **Jamf Pro (읽기 전용 MCP)**: 사용자가 동의·설정한 Jamf Pro URL로 Classic API GET이 전송됩니다. 비밀번호는 Keychain에 저장되며 MCP 자식 환경변수로 전달되지 않습니다.
- **Jamf 문서 MCP**: `developer.jamf.com` 공개 문서 검색용입니다.
- **웹 검색/가져오기**: 사용자가 해당 기능을 사용할 때 검색어·URL이 외부로 전송될 수 있습니다.
- **Microsoft Graph (Outlook)**: 사용자가 연결한 경우 Microsoft 계정 토큰·메일 메타데이터가 Graph API로 오갑니다.

## 3. 고위험 로컬 기능 / High-risk local features

- **터미널 MCP**: 사용자가 보안 동의 후에만 활성화됩니다. 명령·cwd·종료코드가 로컬 감사 로그에 남을 수 있습니다(stdout/stderr는 저장하지 않음).
- **VS Code / Excel MCP**: 사용자가 지정한 워크스페이스·파일에 접근합니다.

## 4. 보관·삭제 / Retention and deletion

- 로컬 데이터는 사용자가 `~/.local-pixel-office/` 및 Keychain 항목을 삭제할 때까지 유지됩니다.
- 앱 메뉴 **설정보내기**는 Jamf 비밀번호 등 시크릿을 포함하지 않도록 설계되어 있습니다.

## 5. 문의 / Contact

제품 배포 조직의 지원 채널로 문의해 주세요.  
Contact your distributing organization’s support channel.
