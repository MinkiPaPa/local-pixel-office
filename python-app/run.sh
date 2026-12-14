#!/bin/bash
# Local Pixel Office macOS 실행 스크립트 / macOS launch script
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

LOCK_FILE="requirements.lock"
LOCK_STAMP=".venv/.requirements.lock.sha256"
# conda activate 상태에서도 PATH에 의존하지 않음
# Never rely on PATH after `conda activate` (it can shadow .venv/bin/python)
VENV_PY="$SCRIPT_DIR/.venv/bin/python"

# requirements.lock SHA-256 / Hash lockfile for drift detection
_lock_sha256() {
  if [ ! -f "$LOCK_FILE" ]; then
    echo ""
    return 0
  fi
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$LOCK_FILE" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$LOCK_FILE" | awk '{print $1}'
  else
    # 해시 도구 없으면 drift 검사 생략 / Skip drift check without hash tool
    echo ""
  fi
}

if [ ! -x "$VENV_PY" ]; then
  echo "가상환경 생성 중... / Creating virtual environment..."
  # conda base가 아닌 시스템/명시 python3로 venv 생성 시도
  # Prefer a non-conda python3 when available
  if command -v python3 >/dev/null 2>&1; then
    python3 -m venv .venv
  else
    python -m venv .venv
  fi
fi

if [ ! -x "$VENV_PY" ]; then
  echo "ERROR: .venv python missing: $VENV_PY" >&2
  exit 1
fi

# shellcheck disable=SC1091
# PATH 정리용(선택). 실제 실행은 항상 VENV_PY 절대경로 사용.
# Optional PATH tidy; all installs/runs still use absolute VENV_PY.
source .venv/bin/activate

# 이미 editable 설치돼 있으면 pip 스킵 (FORCE_REINSTALL=1로 강제)
# Skip reinstall when editable package already present
need_install=1
lock_hash="$(_lock_sha256)"
if [ "${FORCE_REINSTALL:-0}" != "1" ]; then
  if "$VENV_PY" -c "import local_pixel_office, importlib.metadata as m; m.version('local-pixel-office')" \
    >/dev/null 2>&1; then
    need_install=0
    # lock 해시 불일치 또는 stamp 없음 → 재설치 / Reinstall on drift or missing stamp
    if [ -n "$lock_hash" ]; then
      if [ ! -f "$LOCK_STAMP" ]; then
        echo "requirements.lock stamp 없음 → 핀 적용 / Missing lock stamp → pinning..."
        need_install=1
      else
        stored_hash="$(tr -d '[:space:]' <"$LOCK_STAMP" || true)"
        if [ -n "$stored_hash" ] && [ "$stored_hash" != "$lock_hash" ]; then
          echo "requirements.lock 변경 감지 → 의존성 재설치 / Lockfile drift detected → reinstalling..."
          need_install=1
        fi
      fi
    fi
  fi
fi
if [ "$need_install" -eq 1 ]; then
  echo "의존성 설치 중... / Installing dependencies..."
  # editable 먼저, 이어서 lock 핀으로 재현성 확보
  # Install editable package first, then pin deps from requirements.lock
  if [ "${INSTALL_DEV:-0}" = "1" ]; then
    "$VENV_PY" -m pip install -q -e ".[dev]"
  else
    "$VENV_PY" -m pip install -q -e .
  fi
  if [ -f "$LOCK_FILE" ]; then
    echo "requirements.lock 핀 적용 / Applying pinned deps from requirements.lock..."
    "$VENV_PY" -m pip install -q -r "$LOCK_FILE"
  fi
fi

# 설치 성공/스킵 후 stamp 갱신 / Refresh stamp after install or when missing
if [ -n "$lock_hash" ]; then
  printf '%s\n' "$lock_hash" >"$LOCK_STAMP"
fi

"$VENV_PY" scripts/generate_floors.py 2>/dev/null || true

echo "Local Pixel Office 시작 / Starting Local Pixel Office..."
echo "Python: $VENV_PY"
"$VENV_PY" -c "import sys; print('interpreter:', sys.executable)"
"$VENV_PY" main.py
