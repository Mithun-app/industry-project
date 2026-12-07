"""Format-aware document extraction with optional OCR for image-only files."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from .models import ParsedPage

SUPPORTED = {".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}


class ParseError(ValueError):
    """Raised when a file cannot be parsed or has an unsupported format."""


def _ocr_image(image) -> str:
    try:
        import pytesseract
        return pytesseract.image_to_string(image).strip()
    except (ImportError, OSError) as exc:
        raise ParseError("OCR requires pytesseract and an installed Tesseract binary") from exc


def _pdf(path: Path) -> Iterable[ParsedPage]:
    import fitz
    with fitz.open(path) as document:
        for index, page in enumerate(document, start=1):
            text = page.get_text("text", sort=True).strip()
            if not text:
                try:
                    import pytesseract
                    from PIL import Image
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                    import io
                    text = _ocr_image(Image.open(io.BytesIO(pix.tobytes("png"))))
                except ImportError:
                    text = ""
            if text:
                yield ParsedPage(text=text, page=index)


def _docx(path: Path) -> Iterable[ParsedPage]:
    from docx import Document
    doc = Document(path)
    blocks: list[str] = []
    for paragraph in doc.paragraphs:
        value = paragraph.text.strip()
        if value:
            # Keep heading boundaries explicit for downstream chunking.
            if paragraph.style and paragraph.style.name.startswith("Heading"):
                blocks.append(f"\n## {value}\n")
            else:
                blocks.append(value)
    for table in doc.tables:
        for row in table.rows:
            blocks.append(" | ".join(cell.text.strip() for cell in row.cells))
    content = "\n".join(blocks).strip()
    if content:
        yield ParsedPage(content)


def _spreadsheet(path: Path) -> Iterable[ParsedPage]:
    from openpyxl import load_workbook
    book = load_workbook(path, read_only=True, data_only=True)
    for sheet in book.worksheets:
        lines = []
        headers: list[str] = []
        for row_idx, row in enumerate(sheet.iter_rows(values_only=True)):
            values = ["" if value is None else str(value).strip() for value in row]
            if not any(values):
                continue
            if row_idx == 0:
                headers = values
                lines.append(" | ".join(values))
            else:
                pairs = [f"{headers[i] if i < len(headers) and headers[i] else f'Column {i + 1}'}: {v}"
                         for i, v in enumerate(values) if v]
                lines.append(" | ".join(pairs))
        if lines:
            yield ParsedPage("\n".join(lines), sheet=sheet.title)


def _csv(path: Path) -> Iterable[ParsedPage]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.reader(stream))
    if not rows:
        return
    headers = rows[0]
    lines = [" | ".join(headers)]
    for row in rows[1:]:
        lines.append(" | ".join(f"{headers[i] if i < len(headers) else f'Column {i + 1}'}: {v}"
                                 for i, v in enumerate(row) if v.strip()))
    yield ParsedPage("\n".join(lines))


def parse_file(path: Path) -> list[ParsedPage]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED:
        raise ParseError(f"Unsupported file type: {suffix or '(no extension)'}")
    if suffix == ".pdf":
        pages = list(_pdf(path))
    elif suffix == ".docx":
        pages = list(_docx(path))
    elif suffix == ".xlsx":
        pages = list(_spreadsheet(path))
    elif suffix == ".csv":
        pages = list(_csv(path))
    elif suffix in {".txt", ".md"}:
        pages = [ParsedPage(path.read_text(encoding="utf-8-sig"))]
    else:
        from PIL import Image
        with Image.open(path) as image:
            text = _ocr_image(image)
        pages = [ParsedPage(text)] if text else []
    return [page for page in pages if page.text.strip()]
