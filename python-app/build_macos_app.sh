#!/bin/bash
# macOS .app 번들 빌드 / Build macOS .app bundle
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Anaconda Python은 libffi 등 동적 라이브러리 누락으로 .app 기동이 깨질 수 있음
# Prefer portable Homebrew/system Python over Anaconda for py2app bundles
pick_python() {
  local candidates=(
    "/opt/homebrew/opt/python@3.12/bin/python3.12"
    "/opt/homebrew/bin/python3.12"
    "/usr/local/opt/python@3.12/bin/python3.12"
    "/usr/local/bin/python3.12"
  )
  local c
  for c in "${candidates[@]}"; do
    if [ -x "$c" ]; then
      echo "$c"
      return 0
    fi
  done
  # conda가 PATH 앞에 있어도 /usr/bin/python3 는 피하고 command -v 사용
  # Prefer non-conda python3 when available
  command -v python3.12 || command -v python3
}

BASE_PYTHON="$(pick_python)"
echo "빌드 Python / Build Python: $BASE_PYTHON ($("$BASE_PYTHON" --version 2>&1))"

# 기존 venv가 다른 인터프리터면 재생성 / Recreate venv if interpreter mismatch
NEED_VENV=0
if [ ! -x ".venv/bin/python" ]; then
  NEED_VENV=1
else
  CURRENT="$(".venv/bin/python" -c 'import sys; print(sys.version.split()[0])' 2>/dev/null || true)"
  EXPECTED="$("$BASE_PYTHON" -c 'import sys; print(sys.version.split()[0])')"
  if [ "$CURRENT" != "$EXPECTED" ]; then
    echo "venv Python 불일치 ($CURRENT ≠ $EXPECTED) → 재생성 / Recreating mismatched venv"
    NEED_VENV=1
  fi
fi
if [ "$NEED_VENV" = "1" ]; then
  rm -rf .venv
  "$BASE_PYTHON" -m venv .venv
fi

PYTHON=".venv/bin/python"
"$PYTHON" -m pip install -q -U pip
"$PYTHON" -m pip install -q -e ".[build]"

echo "빌드 중... / Building Local Pixel Office.app"
# 이전 빌드 산출물 정리 / Clean previous build artifacts
rm -rf build dist
"$PYTHON" setup_app.py py2app

echo ""
echo "완료 / Done: dist/Local Pixel Office.app"
echo "실행 / Run: open 'dist/Local Pixel Office.app'"
