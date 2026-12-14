"""문서 텍스트 추출 / Document text extraction for RAG ingestion."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from local_pixel_office.constants import RAG_PLAIN_TEXT_EXTENSIONS

TEXT_ENCODINGS = ("utf-8", "utf-8-sig", "cp949", "latin-1")


def read_plain_text(path: Path) -> str:
    """일반 텍스트 파일 읽기 / Read plain text with encoding fallback."""
    for encoding in TEXT_ENCODINGS:
        try:
            return path.read_text(encoding=encoding)
        except (UnicodeDecodeError, OSError):
            continue
    return ""


def extract_pdf_text(path: Path) -> str:
    """PDF 텍스트 추출 / Extract text from PDF."""
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for page in reader.pages:
        text = page.extract_text()
        if text and text.strip():
            parts.append(text.strip())
    return "\n\n".join(parts)


def extract_docx_text(path: Path) -> str:
    """Word(.docx) 텍스트 추출 / Extract text from Word document."""
    from docx import Document

    document = Document(str(path))
    parts: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            parts.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def extract_xlsx_text(path: Path) -> str:
    """Excel(.xlsx) 텍스트 추출 / Extract text from Excel workbook."""
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    parts: list[str] = []
    try:
        for sheet in workbook.worksheets:
            parts.append(f"[Sheet: {sheet.title}]")
            for row in sheet.iter_rows(values_only=True):
                cells = [
                    str(value).strip()
                    for value in row
                    if value is not None and str(value).strip()
                ]
                if cells:
                    parts.append(" | ".join(cells))
    finally:
        workbook.close()
    return "\n".join(parts)


def extract_pptx_text(path: Path) -> str:
    """PowerPoint(.pptx) 텍스트 추출 / Extract text from PowerPoint deck."""
    from pptx import Presentation

    presentation = Presentation(str(path))
    parts: list[str] = []
    for index, slide in enumerate(presentation.slides, start=1):
        slide_lines: list[str] = []
        for shape in slide.shapes:
            text = getattr(shape, "text", "")
            if text and text.strip():
                slide_lines.append(text.strip())
        if slide_lines:
            parts.append(f"[Slide {index}]")
            parts.extend(slide_lines)
    return "\n".join(parts)


_EXTRACTORS: dict[str, Callable[[Path], str]] = {
    ".pdf": extract_pdf_text,
    ".docx": extract_docx_text,
    ".xlsx": extract_xlsx_text,
    ".pptx": extract_pptx_text,
}


def read_document_text(path: Path) -> str:
    """확장자별 문서 텍스트 추출 / Extract searchable text by file extension."""
    suffix = path.suffix.lower()
    if suffix in RAG_PLAIN_TEXT_EXTENSIONS:
        return read_plain_text(path)
    extractor = _EXTRACTORS.get(suffix)
    if extractor is None:
        return ""
    try:
        return extractor(path)
    except Exception:
        return ""
