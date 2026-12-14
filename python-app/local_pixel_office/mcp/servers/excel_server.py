"""
엑셀 읽기/쓰기 MCP 서버 / Excel read-write MCP server.

허용 폴더 / Allowed directory:
    ~/Documents/local-pixel-office/

macOS 실행 / Run on macOS:
    python -m local_pixel_office.mcp.servers.excel_server
"""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP
from openpyxl import Workbook
from openpyxl.utils.cell import column_index_from_string, coordinate_from_string

from local_pixel_office.mcp.excel_paths import (
    backup_workbook,
    ensure_excel_work_dir,
    get_worksheet,
    load_workbook_jailed,
    resolve_excel_path,
    save_workbook_jailed,
)

mcp = FastMCP("local-excel")


def _sheet_to_text(ws, max_rows: int = 200) -> str:
    """시트 내용을 TSV 텍스트로 변환 / Convert worksheet to TSV text."""
    lines: list[str] = []
    row_count = 0
    for row in ws.iter_rows(values_only=True):
        if row_count >= max_rows:
            lines.append("... (truncated)")
            break
        cells = ["" if value is None else str(value) for value in row]
        if any(cells):
            lines.append("\t".join(cells))
        row_count += 1
    return "\n".join(lines) if lines else "(empty sheet)"


def _parse_rows(rows_json: str) -> list[list[str]]:
    """JSON 행 데이터 파싱 / Parse JSON rows payload."""
    try:
        parsed = json.loads(rows_json)
    except json.JSONDecodeError as exc:
        raise ValueError("rows_json must be valid JSON.") from exc
    if not isinstance(parsed, list) or not parsed:
        raise ValueError("rows_json must be a non-empty JSON array.")
    rows: list[list[str]] = []
    for item in parsed:
        if isinstance(item, list):
            rows.append(["" if value is None else str(value) for value in item])
        else:
            rows.append([str(item)])
    return rows


def _write_rows_at(ws, start_cell: str, rows: list[list[str]]) -> int:
    """시작 셀부터 행 기록 / Write rows starting at a cell coordinate."""
    col_letter, start_row = coordinate_from_string(start_cell.upper())
    start_col = column_index_from_string(col_letter)
    written = 0
    for row_offset, row_values in enumerate(rows):
        for col_offset, value in enumerate(row_values):
            ws.cell(
                row=start_row + row_offset,
                column=start_col + col_offset,
                value=value,
            )
        written += 1
    return written


@mcp.tool()
def excel_work_dir() -> str:
    """엑셀 작업 허용 폴더 경로를 반환합니다 / Return allowed Excel work directory."""
    path = ensure_excel_work_dir()
    return str(path)


@mcp.tool()
def list_workbooks() -> str:
    """작업 폴더의 xlsx 파일 목록을 반환합니다 / List .xlsx files in work directory."""
    folder = ensure_excel_work_dir()
    files = sorted(path for path in folder.rglob("*.xlsx") if not path.is_symlink())
    if not files:
        return f"No workbooks in {folder}"
    return "\n".join(str(file.relative_to(folder)) for file in files)


@mcp.tool()
def create_workbook(file_name: str, sheet_name: str = "Sheet1") -> str:
    """새 xlsx 파일을 생성합니다 / Create a new .xlsx workbook."""
    path = resolve_excel_path(file_name, must_exist=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet_name or "Sheet1"
    save_workbook_jailed(workbook, path)
    return f"Created: {path}"


@mcp.tool()
def read_sheet(file_name: str, sheet_name: str = "", max_rows: int = 100) -> str:
    """엑셀 시트 내용을 읽습니다 / Read worksheet contents as TSV text."""
    path = resolve_excel_path(file_name, must_exist=True)
    workbook = load_workbook_jailed(path, read_only=True, data_only=True)
    try:
        if sheet_name and sheet_name in workbook.sheetnames:
            worksheet = workbook[sheet_name]
        else:
            worksheet = workbook.active
        title = worksheet.title
        body = _sheet_to_text(worksheet, max(1, min(int(max_rows), 500)))
        return f"file: {path.name}\nsheet: {title}\n{body}"
    finally:
        workbook.close()


@mcp.tool()
def write_cell(
    file_name: str,
    sheet_name: str,
    cell: str,
    value: str,
) -> str:
    """엑셀 셀 하나에 값을 기록합니다 / Write a single cell value."""
    path = resolve_excel_path(file_name, must_exist=True)
    backup_workbook(path)
    workbook = load_workbook_jailed(path)
    try:
        worksheet = get_worksheet(workbook, sheet_name or workbook.sheetnames[0])
        worksheet[cell.upper()] = value
        save_workbook_jailed(workbook, path)
        return f"OK: {path.name} [{worksheet.title}!{cell.upper()}] = {value}"
    finally:
        workbook.close()


@mcp.tool()
def write_rows(
    file_name: str,
    sheet_name: str,
    start_cell: str,
    rows_json: str,
) -> str:
    """여러 행을 엑셀에 기록합니다 / Write multiple rows from JSON array."""
    path = resolve_excel_path(file_name, must_exist=True)
    rows = _parse_rows(rows_json)
    backup_workbook(path)
    workbook = load_workbook_jailed(path)
    try:
        worksheet = get_worksheet(workbook, sheet_name or workbook.sheetnames[0])
        count = _write_rows_at(worksheet, start_cell, rows)
        save_workbook_jailed(workbook, path)
        return (
            f"OK: wrote {count} row(s) to {path.name} "
            f"[{worksheet.title}!{start_cell.upper()}]"
        )
    finally:
        workbook.close()


@mcp.tool()
def append_row(
    file_name: str,
    sheet_name: str,
    row_json: str,
) -> str:
    """마지막 행 다음에 한 행을 추가합니다 / Append one row after the last used row."""
    path = resolve_excel_path(file_name, must_exist=True)
    rows = _parse_rows(row_json)
    if len(rows) != 1:
        raise ValueError("row_json must be a JSON array with exactly one row.")
    backup_workbook(path)
    workbook = load_workbook_jailed(path)
    try:
        worksheet = get_worksheet(workbook, sheet_name or workbook.sheetnames[0])
        next_row = worksheet.max_row + 1 if worksheet.max_row else 1
        if worksheet.max_row == 1:
            first_cell = worksheet.cell(row=1, column=1).value
            if first_cell in (None, ""):
                next_row = 1
        start_cell = f"A{next_row}"
        _write_rows_at(worksheet, start_cell, rows)
        save_workbook_jailed(workbook, path)
        return f"OK: appended 1 row to {path.name} [{worksheet.title}!{start_cell}]"
    finally:
        workbook.close()


@mcp.resource("excel://workdir")
def excel_workdir_resource() -> dict[str, str]:
    """엑셀 작업 폴더 리소스 / Excel work directory resource."""
    folder = ensure_excel_work_dir()
    files = sorted(path.name for path in folder.glob("*.xlsx"))
    return {
        "work_dir": str(folder),
        "workbooks": ", ".join(files) if files else "(none)",
    }


def main() -> None:
    """stdio 전송으로 서버 실행 / Run server over stdio transport."""
    ensure_excel_work_dir()
    mcp.run()


if __name__ == "__main__":
    main()
