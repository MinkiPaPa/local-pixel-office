"""엑셀 MCP 경로 검증 / Excel MCP path validation."""

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from local_pixel_office.constants import EXCEL_WORK_DIR
from local_pixel_office.path_jail import assert_path_inside_base, open_jailed, write_bytes_jailed


def ensure_excel_work_dir() -> Path:
    """엑셀 작업 폴더 생성 / Create Excel work directory if needed."""
    EXCEL_WORK_DIR.mkdir(parents=True, exist_ok=True)
    return EXCEL_WORK_DIR


def _assert_real_path_within_base(base: Path, target: Path) -> None:
    """realpath 기준 작업 폴더 내부 확인 / Ensure real path stays inside Excel work dir."""
    base_real = os.path.realpath(base)
    if target.exists() or target.is_symlink():
        target_real = os.path.realpath(target)
    else:
        parent = target.parent
        if parent.exists() or parent.is_symlink():
            parent_real = os.path.realpath(parent)
        else:
            parent_real = base_real
        target_real = os.path.normpath(os.path.join(parent_real, target.name))
    if os.path.commonpath([base_real, target_real]) != base_real:
        raise ValueError(f"Path must stay inside allowed directory: {base}")


def resolve_excel_path(file_path: str, must_exist: bool = True) -> Path:
    """허용된 경로의 xlsx 파일 해석 / Resolve .xlsx path inside allowed directory."""
    base = ensure_excel_work_dir().resolve()
    raw = Path(file_path).expanduser()
    if raw.is_absolute():
        target = raw.resolve()
    else:
        # 상대 경로 보존 (reports/a.xlsx → work/reports/a.xlsx)
        # Preserve relative path under work dir instead of collapsing to basename
        target = (base / raw).resolve()

    if target.suffix.lower() != ".xlsx":
        raise ValueError("Only .xlsx files are supported.")

    try:
        target.relative_to(base)
    except ValueError as exc:
        raise ValueError(
            f"Path must be inside allowed directory: {base}"
        ) from exc

    _assert_real_path_within_base(base, target)
    # 사용 직전 심볼릭·realpath를 다시 검사 / Re-check symlink and realpath at resolve time
    assert_path_inside_base(target, base)

    if must_exist and not target.exists():
        raise FileNotFoundError(f"Workbook not found: {target}")
    if not must_exist and target.exists():
        raise FileExistsError(f"Workbook already exists: {target}")

    return target


def load_workbook_jailed(path: Path, **kwargs):
    """jail 재확인 후 통합문서 로드 / Load workbook after a jail re-check (no symlink follow)."""
    base = ensure_excel_work_dir()
    assert_path_inside_base(path, base)
    fd = open_jailed(path, base, os.O_RDONLY)
    try:
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            # 핸들을 닫기 전에 전부 읽어 read_only 모드도 안전하게 유지
            # Read fully so read_only workbooks do not depend on a later-closed fd
            payload = handle.read()
    finally:
        if fd >= 0:
            os.close(fd)
    return load_workbook(BytesIO(payload), **kwargs)


def save_workbook_jailed(workbook, path: Path) -> None:
    """jail 내부로 원자적 저장 / Atomically save workbook inside the Excel jail."""
    base = ensure_excel_work_dir()
    buffer = BytesIO()
    workbook.save(buffer)
    write_bytes_jailed(path, base, buffer.getvalue())


def backup_workbook(path: Path) -> None:
    """저장 전 백업 / Backup workbook before modifying."""
    if not path.exists():
        return
    base = ensure_excel_work_dir()
    assert_path_inside_base(path, base)
    backup_path = path.with_suffix(path.suffix + ".bak")
    fd = open_jailed(path, base, os.O_RDONLY)
    try:
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            write_bytes_jailed(backup_path, base, handle.read())
    finally:
        if fd >= 0:
            os.close(fd)


def get_worksheet(workbook, sheet_name: str):
    """시트 조회 또는 생성 / Get worksheet or create when writing."""
    if sheet_name in workbook.sheetnames:
        return workbook[sheet_name]
    return workbook.create_sheet(sheet_name)
