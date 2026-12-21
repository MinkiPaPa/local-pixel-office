"""전역 상수 / Global constants."""

import sys
from pathlib import Path

# 앱 데이터 디렉터리 / App data directory (~/.local-pixel-office)
APP_DATA_DIR = Path.home() / ".local-pixel-office"
LAYOUT_FILE = APP_DATA_DIR / "layout.json"
CONFIG_FILE = APP_DATA_DIR / "config.json"
AGENT_HISTORY_DIR = APP_DATA_DIR / "agents"
# 에이전트 장기 메모리 / Long-term memory notes per agent
AGENT_MEMORY_MAX_NOTES = 40
AGENT_MEMORY_MAX_CHARS = 500

# Ollama 기본 설정 / Default Ollama settings
DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "llama3.2"
OLLAMA_CONNECT_TIMEOUT_SEC = 5.0
OLLAMA_STREAM_TIMEOUT_SEC = 300.0
OLLAMA_LOG_DIR = Path.home() / ".ollama" / "logs"
OLLAMA_PRIMARY_LOG_FILE = "server.log"
OLLAMA_LOG_TAIL_BYTES = 256 * 1024
OLLAMA_LOG_REFRESH_MS = 30_000
OLLAMA_LOG_DIALOG_MIN_WIDTH = 760
OLLAMA_LOG_DIALOG_MIN_HEIGHT = 480

# 에이전트 / Agent
MAX_AGENTS = 6
WORKER_CANCEL_WAIT_MS = 5000
# 앱 종료 시 retained QThread 추가 대기 / Extra drain wait on app close
WORKER_SHUTDOWN_DRAIN_MS = 15_000
AGENT_PERSIST_DEBOUNCE_MS = 1500
AGENT_PERSISTED_MESSAGE_LIMIT = 50
AGENT_PERSISTED_MESSAGE_MAX_CHARS = 8000
CHAT_CONTEXT_MESSAGE_LIMIT = 40

# UI / UI
WINDOW_DEFAULT_OFFICE_PANEL_WIDTH = 700
WINDOW_DEFAULT_CHAT_PANEL_WIDTH = 500
WINDOW_DEFAULT_WIDTH = 1200
WINDOW_DEFAULT_HEIGHT = 750
WINDOW_MIN_WIDTH = WINDOW_DEFAULT_WIDTH
WINDOW_MIN_HEIGHT = WINDOW_DEFAULT_HEIGHT
CHAT_PANEL_MIN_WIDTH = 500
CHAT_PANEL_HORIZONTAL_MARGINS_PX = 16
CHAT_BUTTON_HORIZONTAL_PADDING_PX = 22
CHAT_BUTTON_ROW_SPACING_PX = 6
OFFICE_PANEL_MIN_WIDTH = 400
WINDOW_CHROME_HEIGHT_PX = 88
WINDOW_SPLITTER_HANDLE_PX = 6
ZOOM_DEFAULT = 2
ADD_AGENT_DIALOG_MIN_WIDTH = 460
SETTINGS_DIALOG_MIN_WIDTH = 920
RAG_DIALOG_MIN_WIDTH = 920
RAG_WATCH_DEBOUNCE_MS = 800
MCP_DIALOG_MIN_WIDTH = 960
MCP_SERVER_LIST_HEIGHT_PX = 180
MCP_STATUS_LOG_MAX_HEIGHT_PX = 140
SETTINGS_DIALOG_MARGIN_PX = 20
SETTINGS_DIALOG_SPACING_PX = 12
SETTINGS_DIALOG_FORM_H_SPACING_PX = 16
SETTINGS_DIALOG_FORM_V_SPACING_PX = 10
UI_BASE_FONT_SIZE_PX = 12
UI_TITLE_FONT_SIZE_PX = 14
UI_STATUS_BAR_FONT_SIZE_PX = 12
SETTINGS_DIALOG_FONT_SIZE_PX = 12
SETTINGS_DIALOG_HINT_FONT_SIZE_PT = 12
SETTINGS_STEPPER_BTN_SIZE_PX = 38
SETTINGS_STEPPER_MAX_WIDTH_PX = 168
SETTINGS_STEPPER_VALUE_FONT_SIZE_PT = 14
LAYOUT_MAX_COLS = 64
LAYOUT_MAX_ROWS = 64

# 채팅 입력 / Chat input
# macOS에는 기본 한글 폰트만 지정 (없는 폰트는 Qt가 별칭 탐색으로 지연·경고 발생)
# macOS uses built-in Korean fonts only; missing families trigger Qt alias-scan delay and warnings
if sys.platform == "darwin":
    CHAT_INPUT_FONT_FAMILIES = [
        "Apple SD Gothic Neo",
        "Helvetica Neue",
    ]
else:
    CHAT_INPUT_FONT_FAMILIES = [
        "Malgun Gothic",
        "Nanum Gothic",
        "Noto Sans CJK KR",
        "sans-serif",
    ]
CHAT_INPUT_FONT_SIZE_PT = 12
CHAT_INPUT_MAX_ASCII_LEAK_CHARS = 6
CHAT_IME_WARMUP_CHAR = "\u200b"
CHAT_INPUT_SOURCE_POLL_MS = 200
# 채팅 입력 커서 직접 렌더링 설정 / Self-drawn chat input caret settings
CHAT_INPUT_CARET_COLOR = "#c0caf5"
CHAT_INPUT_CARET_WIDTH = 2
CHAT_INPUT_CARET_BLINK_MS = 530
CHAT_ATTACHMENT_MAX_FILES = 5
CHAT_ATTACHMENT_MAX_CHARS_PER_FILE = 12_000
CHAT_ATTACHMENT_MAX_TOTAL_CHARS = 24_000
CHAT_ATTACHMENT_MAX_BYTES = 15 * 1024 * 1024
CHAT_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"})
CHAT_ATTACHMENT_KIND_TEXT = "text"
CHAT_ATTACHMENT_KIND_IMAGE = "image"

# Ollama 비전 모델 이름 힌트 (API 조회 실패 시 폴백) / Vision model name hints when /api/show is unavailable
OLLAMA_VISION_MODEL_NAME_HINTS = (
    "llava",
    "vision",
    "bakllava",
    "moondream",
    "minicpm-v",
    "gemma4",
    "llama3.2-vision",
    "qwen2-vl",
    "qwen-vl",
    "qwen3-vl",
    "pixtral",
    "granite3.2-vision",
    "phi4",
    "mistral-small3.2",
)

# RAG / Local retrieval-augmented generation
RAG_DIR = APP_DATA_DIR / "rag"
RAG_INDEX_FILE = RAG_DIR / "index.json"
RAG_DOCS_DIR = RAG_DIR / "documents"
DEFAULT_RAG_EMBED_MODEL = "nomic-embed-text"
DEFAULT_RAG_CHUNK_SIZE = 800
DEFAULT_RAG_CHUNK_OVERLAP = 120
# nomic-embed-text 등 임베딩 컨텍스트 보호 / Keep chunks under embed context limits
RAG_EMBED_MAX_CHARS = 1_800
# 대용량 문서 적응 청킹 / Adaptive chunking for large documents
RAG_LARGE_TEXT_CHARS = 200_000
RAG_LARGE_CHUNK_SIZE = 1_800
RAG_LARGE_CHUNK_OVERLAP = 200
RAG_HUGE_TEXT_CHARS = 1_000_000
RAG_HUGE_CHUNK_SIZE = 1_800
RAG_HUGE_CHUNK_OVERLAP = 200
# 중간 저장 주기 (청크 수) / Flush embeddings to disk every N chunks
RAG_INGEST_FLUSH_EVERY = 80
DEFAULT_RAG_TOP_K = 6
RAG_MIN_SCORE = 0.35
RAG_SOURCE_PATH_BONUS = 0.08
RAG_KEYWORD_BONUS_MAX = 0.12
RAG_VECTORIZED_MIN_CHUNKS = 48
DEFAULT_WEB_SEARCH_ENABLED = True
DEFAULT_WEB_SEARCH_MAX_RESULTS = 5
WEB_SEARCH_MODE_ALWAYS = "always"
WEB_SEARCH_MODE_AUTO = "auto"
WEB_SEARCH_MODE_MCP_ONLY = "mcp_only"
DEFAULT_WEB_SEARCH_MODE = WEB_SEARCH_MODE_AUTO
WEB_SEARCH_MODES = frozenset({
    WEB_SEARCH_MODE_ALWAYS,
    WEB_SEARCH_MODE_AUTO,
    WEB_SEARCH_MODE_MCP_ONLY,
})
# 수신함 메일 앱 / Inbox mail client selection
MAIL_CLIENT_MAIL_APP = "mail_app"
MAIL_CLIENT_OUTLOOK = "outlook"
DEFAULT_MAIL_CLIENT = MAIL_CLIENT_MAIL_APP
MAIL_CLIENTS = frozenset({MAIL_CLIENT_MAIL_APP, MAIL_CLIENT_OUTLOOK})
MAIL_CLIENT_LABELS = {
    MAIL_CLIENT_MAIL_APP: "Apple Mail (Mail.app)",
    MAIL_CLIENT_OUTLOOK: "Microsoft Outlook (New / Classic)",
}
# 수신함 자동 감시 / Inbox auto-watch (poll)
DEFAULT_MAIL_WATCH_ENABLED = False
DEFAULT_MAIL_WATCH_INTERVAL_SEC = 30
MAIL_WATCH_INTERVAL_MIN_SEC = 15
MAIL_WATCH_INTERVAL_MAX_SEC = 300
MAIL_WATCH_STATE_FILE = APP_DATA_DIR / "mail_watch_state.json"
# 감시 시 한 번에 조회할 최근 메일 수 / Recent messages fetched per watch poll
MAIL_WATCH_FETCH_TOP = 10
# 채팅 영속 안내문의 본문 상한 / Body cap for persisted chat notices
MAIL_NOTICE_BODY_MAX_CHARS = 1_500
# Microsoft Graph public client (override via config / env)
# Graph 공개 클라이언트 (설정·환경변수로 교체 가능)
DEFAULT_OUTLOOK_GRAPH_CLIENT_ID = "14d82eec-204b-4c2f-b7e8-296a70dab67e"

WEB_SEARCH_MIN_QUERY_CHARS = 4
WEB_SEARCH_TIMEOUT_SEC = 12.0
WEB_SEARCH_SNIPPET_MAX_CHARS = 400
# 웹 검색 결과 TTL 캐시 / In-memory web search result cache
WEB_SEARCH_CACHE_TTL_SEC = 120.0
WEB_SEARCH_CACHE_MAX_ENTRIES = 32
WEB_FETCH_TIMEOUT_SEC = 10.0
WEB_FETCH_MAX_CHARS = 3000
WEB_FETCH_MAX_REDIRECTS = 5
WEB_FETCH_USER_AGENT = "LocalPixelOffice/1.0 (web-search)"
# 로그·문서 인덱스 상한 (30MB) / Per-file ingest size cap (30MB)
RAG_MAX_FILE_BYTES = 30 * 1024 * 1024
RAG_PLAIN_TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".py", ".json", ".yaml", ".yml",
    ".ts", ".tsx", ".js", ".jsx", ".sh", ".bash", ".toml", ".html", ".css",
    ".java", ".go", ".rs", ".cpp", ".h", ".hpp", ".c", ".sql", ".xml", ".log",
}
RAG_BINARY_DOCUMENT_EXTENSIONS = {
    ".pdf", ".docx", ".xlsx", ".pptx",
}
RAG_INGEST_EXTENSIONS = RAG_PLAIN_TEXT_EXTENSIONS | RAG_BINARY_DOCUMENT_EXTENSIONS
RAG_INGEST_SKIP_DIR_NAMES = frozenset({
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    "dist",
    "build",
    ".idea",
    ".cursor",
    "site-packages",
})
RAG_FILE_DIALOG_FILTER = (
    "Supported documents (*.txt *.md *.py *.json *.yaml *.yml *.ts *.tsx *.log "
    "*.pdf *.docx *.xlsx *.pptx);;"
    "PDF (*.pdf);;"
    "Microsoft Office (*.docx *.xlsx *.pptx);;"
    "Text files (*.txt *.md *.py *.json *.yaml *.yml *.log);;"
    "All (*)"
)

# MCP / Model Context Protocol
MCP_DIR = APP_DATA_DIR / "mcp"
MCP_FILE = MCP_DIR / "servers.json"
MCP_OFFICE_SERVER_ID = "office"
MCP_EXCEL_SERVER_ID = "excel"
MCP_MAIL_SERVER_ID = "mail"
MCP_VSCODE_SERVER_ID = "vscode"
MCP_TERMINAL_SERVER_ID = "terminal"
MCP_JAMF_SERVER_ID = "jamf"
MCP_JAMF_PRO_SERVER_ID = "jamf_pro"
MCP_TRANSPORT_STDIO = "stdio"
MCP_TRANSPORT_HTTP = "http"
DEFAULT_MCP_JAMF_URL = "https://developer.jamf.com/mcp"
MCP_ALLOWED_REMOTE_HOSTS = frozenset({
    "developer.jamf.com",
})
DEFAULT_MCP_MAX_TOOL_ROUNDS = 16
DEFAULT_MCP_CHAT_TIMEOUT_SEC = 600.0
DEFAULT_MCP_TOOL_CALL_TIMEOUT_SEC = 90.0
MCP_MAX_TOOL_ROUNDS = 32
MCP_CONNECT_TIMEOUT_SEC = 20.0
MCP_TOOL_CALL_TIMEOUT_SEC = 120.0
# invalidate/shutdown 시 inflight tool 대기 상한 / Bound wait for inflight tools on pool mutate
MCP_INFLIGHT_DRAIN_TIMEOUT_SEC = 3.0
MCP_INFLIGHT_CANCEL_GRACE_SEC = 1.0
MCP_POOL_MUTATE_TIMEOUT_SEC = 8.0
MCP_CHAT_LOOP_TIMEOUT_SEC = 600.0
MCP_CHAT_TIMEOUT_MIN_SEC = 120.0
MCP_CHAT_TIMEOUT_MAX_SEC = 1800.0
MCP_TOOL_ROUNDS_MIN = 4
MCP_TOOL_ROUNDS_MAX = 32
MCP_ALLOWED_SERVER_MODULES = frozenset({
    "local_pixel_office.mcp.servers.office_server",
    "local_pixel_office.mcp.servers.excel_server",
    "local_pixel_office.mcp.servers.echo_server",
    "local_pixel_office.mcp.servers.mail_server",
    "local_pixel_office.mcp.servers.vscode_server",
    "local_pixel_office.mcp.servers.terminal_server",
    "local_pixel_office.mcp.servers.jamf_pro_server",
})

# Jamf Pro read-only MCP / Jamf Pro Classic API (GET only)
JAMF_PRO_PASSWORD_KEYCHAIN_ACCOUNT = "jamf_pro_password"
JAMF_PRO_PASSWORD_FILE = APP_DATA_DIR / "jamf_pro_password.txt"
# 비밀번호가 저장된 Jamf URL / URL the stored Jamf password is bound to
JAMF_PRO_PASSWORD_ORIGIN_FILE = APP_DATA_DIR / "jamf_pro_password.origin"
# MCP stdio 자식 프로세스용 (부모가 주입) / Injected by parent when spawning jamf_pro MCP
JAMF_PRO_ENV_PASSWORD = "LOCAL_PIXEL_OFFICE_JAMF_PRO_PASSWORD"
JAMF_PRO_ENV_USERNAME = "LOCAL_PIXEL_OFFICE_JAMF_PRO_USERNAME"
JAMF_PRO_ENV_URL = "LOCAL_PIXEL_OFFICE_JAMF_PRO_URL"
JAMF_PRO_TIMEOUT_SEC = 20.0
JAMF_PRO_MAX_REDIRECTS = 5
JAMF_PRO_MAX_RESULTS = 25
# Configuration Profile 전체 목록 상한 (빈 query) / Full profile list cap when query is empty
# ~200 lines keeps tool output under JAMF_PRO_MAX_TEXT_CHARS
JAMF_PRO_PROFILE_LIST_MAX = 200
# 카테고리 필터 시 General subset 조회 상한 / Max General lookups when filtering by category
# Must cover full tenant lists; old value 40 skipped profiles after the first page of ids
JAMF_PRO_CATEGORY_SCAN_MAX = 200
JAMF_PRO_MAX_TEXT_CHARS = 12_000
JAMF_PRO_SCRIPT_MAX_CHARS = 4_000
# Configuration Profile payload 설정 요약 한도 / Profile payload settings summary limits
JAMF_PRO_PAYLOAD_MAX_ITEMS = 20
JAMF_PRO_PAYLOAD_KEYS_PER_ITEM = 40
JAMF_PRO_PAYLOAD_VALUE_MAX_CHARS = 200
# Custom Settings(MCX) 중첩 펼침 깊이 / Nest depth for ManagedClient preference XML
JAMF_PRO_PAYLOAD_NEST_DEPTH = 6
JAMF_PRO_MATCH_QUERY_MAX_CHARS = 120
JAMF_PRO_INVENTORY_PAGE_SIZE = 200
JAMF_PRO_INVENTORY_MAX_PAGES = 50
JAMF_PRO_INVENTORY_SAMPLE_NAMES = 12
JAMF_PRO_CLASSIC_FALLBACK_MAX = 300

# VS Code 워크스페이스 MCP / VS Code workspace MCP
VSCODE_WORKSPACE_MAX_FILE_BYTES = 2 * 1024 * 1024
VSCODE_LIST_MAX_DEPTH = 4
VSCODE_LIST_MAX_ENTRIES = 200
VSCODE_CLI_COMMANDS = ("code", "code-insiders")
VSCODE_CLI_OPEN_TIMEOUT_SEC = 8.0
DEFAULT_VSCODE_OPEN_AFTER_WRITE = True
VSCODE_MAC_APP_PATHS = (
    "/Applications/Visual Studio Code.app",
    "/Applications/Visual Studio Code - Insiders.app",
)
VSCODE_MAC_CLI_RELATIVE = "Contents/Resources/app/bin/code"
VSCODE_CLI_BLOCKLIST_MARKERS = ("cursor.app",)

# 엑셀 MCP 작업 폴더 / Excel MCP writable directory
EXCEL_WORK_DIR = Path.home() / "Documents" / "local-pixel-office"

# 터미널 MCP / Terminal MCP
TERMINAL_COMMAND_TIMEOUT_SEC_DEFAULT = 60
TERMINAL_COMMAND_TIMEOUT_SEC_MAX = 120
TERMINAL_COMMAND_OUTPUT_MAX_BYTES = 32 * 1024
TERMINAL_BLOCKED_COMMAND_PATTERNS = (
    "rm -rf /",
    "rm -rf ~",
    "rm -rf /*",
    "sudo ",
    ":(){ :|:& };:",
    "mkfs.",
    "dd if=",
    "> /dev/sd",
    "chmod -R /",
    "chown -R /",
    "curl | sh",
    "curl | bash",
    "wget | sh",
    "wget | bash",
    "diskutil erase",
    "launchctl load",
    "launchctl unload",
    "networksetup ",
    "csrutil ",
    "nvram ",
)

# 셸 메타문자 차단 / Block shell chaining and substitution metacharacters
TERMINAL_BLOCKED_SHELL_METACHARACTERS = frozenset({";", "|", "&", "`", "\n", "\r", ">", "<", "$"})
TERMINAL_BLOCKED_SHELL_PATTERNS = (
    "$(",
    "${",
    "sudo",
)
TERMINAL_BLOCKED_BUILTINS = frozenset({
    "cd",
    "export",
    "source",
    ".",
    "alias",
    "eval",
    "exec",
    "unset",
    "set",
})

# 터미널 MCP 허용 실행 파일 / Terminal MCP executable allowlist (argv[0] basename)
TERMINAL_ALLOWED_EXECUTABLES = frozenset({
    "awk",
    "brew",
    "cargo",
    "cat",
    "chmod",
    "cmake",
    "cmp",
    "code",
    "cp",
    "cursor",
    "cut",
    "diff",
    "dotnet",
    "du",
    "echo",
    "env",
    "file",
    "gh",
    "git",
    "go",
    "gradle",
    "grep",
    "gunzip",
    "gzip",
    "head",
    "java",
    "javac",
    "ln",
    "ls",
    "make",
    "mkdir",
    "more",
    "mvn",
    "mv",
    "npm",
    "npx",
    "ollama",
    "pip",
    "pip3",
    "pnpm",
    "printenv",
    "pwd",
    "pytest",
    "rg",
    "rustc",
    "sed",
    "sort",
    "stat",
    "tail",
    "tar",
    "touch",
    "tr",
    "uniq",
    "unzip",
    "uv",
    "wc",
    "which",
    "xcodebuild",
    "xcrun",
    "yarn",
    "zip",
})

# 인터프리터 -c/-e 등 임의 코드 실행 플래그 차단 / Block interpreter inline-code flags
TERMINAL_INTERPRETER_EXECUTABLES = frozenset({
    "awk",
    "bun",
    "gawk",
    "lua",
    "mawk",
    "nawk",
    "node",
    "nodejs",
    "perl",
    "php",
    "py",
    "python",
    "python3",
    "ruby",
    "swift",
})

# 기본 차단·옵트인 인터프리터 (awk 제외) / Opt-in interpreters; awk stays allowlisted
TERMINAL_OPT_IN_INTERPRETER_EXECUTABLES = frozenset({
    "bun",
    "node",
    "nodejs",
    "perl",
    "php",
    "py",
    "python",
    "python3",
    "ruby",
    "swift",
})

# env KEY=value 로 인터프리터 옵션 주입 차단 / Block interpreter option injection via env
TERMINAL_BLOCKED_ENV_ASSIGNMENT_PREFIXES = (
    "NODE_OPTIONS",
    "NODE_OPTION",
    "PYTHON",
    "RUBYOPT",
    "RUBYLIB",
    "PERL5",
    "PERL_",
    "PHP_INI",
    "BASH_ENV",
    "ENV",
    "SHELLOPTS",
    "LD_PRELOAD",
    "LD_LIBRARY",
    "DYLD_",
    "GIT_",
)

# python -m 허용 모듈 / Allowed python -m modules when interpreters are opted in
TERMINAL_PYTHON_ALLOWED_MODULES = frozenset({"pytest"})

TERMINAL_INTERPRETER_BLOCKED_FLAGS = frozenset({
    "-c",
    "-e",
    "-r",
    "-p",
    "--command",
    "--eval",
    "--exec",
    "--print",
})

# 셸·스크립트 런처 직접 실행 금지 / Block direct shell/script launcher invocation
TERMINAL_BLOCKED_SHELL_EXECUTABLES = frozenset({
    "bash",
    "csh",
    "dash",
    "diskutil",
    "fish",
    "ksh",
    "launchctl",
    "networksetup",
    "nvram",
    "osascript",
    "sh",
    "tcsh",
    "zsh",
})

# 채팅 MCP UI / Chat MCP UI
CHAT_CONTINUE_USER_MESSAGE = "이어서 진행해줘"
CHAT_MCP_TOOL_CHIP_MAX = 12
MCP_MIN_QUERY_CHARS = 4
MCP_VSCODE_MODIFY_TOOLS = frozenset({"write_file", "edit_file"})
MCP_EXCEL_MODIFY_TOOLS = frozenset(
    {"create_workbook", "write_cell", "write_rows"}
)

# 스케줄 자동화 / Scheduled automations
DEFAULT_SCHEDULE_ENABLED = False
DEFAULT_SCHEDULE_INTERVAL_SEC = 3600
SCHEDULE_INTERVAL_MIN_SEC = 300
SCHEDULE_INTERVAL_MAX_SEC = 86_400

# MCP 스마트 라우팅 키워드 / MCP smart routing keywords
MCP_CODE_FILE_KEYWORDS = frozenset({
    "code",
    "file",
    "files",
    "folder",
    "directory",
    "refactor",
    "debug",
    "implement",
    "function",
    "class",
    "module",
    "script",
    "repository",
    "repo",
    "workspace",
    "vscode",
    "visual studio",
    "write_file",
    "edit_file",
    "read_file",
    "list_files",
    "코드",
    "파일",
    "폴더",
    "디렉토리",
    "리팩토",
    "리팩터",
    "디버그",
    "구현",
    "함수",
    "클래스",
    "모듈",
    "스크립트",
    "저장소",
    "워크스페이스",
    "수정",
    "작성",
    "생성",
    "추가",
    "삭제",
    "버그",
    "에러",
    "오류",
    "컴파일",
    "빌드",
    "테스트",
})

MCP_MAIL_KEYWORDS = frozenset({
    "email",
    "mail",
    "compose",
    "send mail",
    "메일",
    "이메일",
    "메일보내",
    "메일 보내",
    "메일 작성",
    "편지",
})

MCP_EXCEL_KEYWORDS = frozenset({
    "excel",
    "spreadsheet",
    "xlsx",
    "xls",
    "csv",
    "sheet",
    "workbook",
    "엑셀",
    "스프레드시트",
    "시트",
    "워크북",
    "셀",
})

MCP_TERMINAL_KEYWORDS = frozenset({
    "terminal",
    "shell",
    "bash",
    "zsh",
    "command line",
    "cli",
    "run command",
    "execute",
    "pip install",
    "npm ",
    "git ",
    "brew ",
    "python -m",
    "pytest",
    "터미널",
    "쉘",
    "명령어",
    "명령 실행",
    "실행해",
    "실행해줘",
    "설치해",
    "설치해줘",
})

MCP_TOOL_EXPLICIT_KEYWORDS = frozenset({
    "mcp",
    "tool",
    "search_web",
    "web search",
    "open_mail",
    "get_workspace",
    "도구",
    "검색해",
    "검색해줘",
    "찾아줘",
    "찾아봐",
})

# Jamf Pro MCP 라우팅 키워드 / Jamf Pro MCP routing keywords
MCP_JAMF_KEYWORDS = frozenset({
    "jamf",
    "jamf pro",
    "jamfcloud",
    "jss",
    "smart group",
    "computer group",
    "configuration profile",
    "구성 프로필",
    "구성프로필",
    "구성 프로파일",
    "구성프로파일",
    "configuration profiles",
    "프로필 id",
    "프로파일 id",
    "profile id",
    "jamf category",
    "jamf categories",
    "jamf 카테고리",
    "mobile device",
    "macos",
    "mac os",
    "jamf pro url",
    "jamf url",
    "explain_policy",
    "search_computers",
    "count_computers",
    "잼프",
    "정책",
    "스마트 그룹",
    "컴퓨터 그룹",
    "모바일 기기",
    "디바이스",
    "기기",
    "연결된",
    "fleet",
})
