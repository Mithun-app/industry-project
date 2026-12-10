"""Work-order PDF rendering using reportlab when available, with a pure-Python PDF fallback."""
from __future__ import annotations

import html
from io import BytesIO
from typing import Iterable


def _escape_pdf_text(value: str) -> str:
    ascii_text = value.encode("latin-1", "replace").decode("latin-1")
    return ascii_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_lines(text: str, width: int = 86) -> list[str]:
    lines: list[str] = []
    for raw_line in text.splitlines() or [""]:
        words = raw_line.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            if len(current) + 1 + len(word) <= width:
                current = f"{current} {word}"
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def _minimal_pdf(lines: Iterable[str]) -> bytes:
    """Generate a valid single-page PDF 1.4 document without external dependencies."""
    content_ops = ["BT", "/F1 11 Tf", "50 780 Td", "15 TL"]
    for idx, line in enumerate(lines):
        if idx > 46:
            break
        safe = _escape_pdf_text(line)
        content_ops.append(f"({safe}) Tj T*")
    content_ops.append("ET")
    stream_bytes = "\n".join(content_ops).encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("ascii") + stream_bytes + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def render_work_order_pdf(fields: list[tuple[str, str]]) -> bytes:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

        output = BytesIO()
        document = SimpleDocTemplate(
            output,
            pagesize=A4,
            rightMargin=20 * mm,
            leftMargin=20 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
        )
        styles = getSampleStyleSheet()
        escape = lambda value: html.escape(value).replace("\n", "<br/>")
        story = [
            Paragraph("Maintenance Work Order Draft", styles["Title"]),
            Paragraph("DEMO / DRAFT DOCUMENT - verify all details and site procedures before release.", styles["BodyText"]),
            Spacer(1, 8 * mm),
        ]
        for label, value in fields:
            story.extend([
                Paragraph(f"<b>{html.escape(label)}</b>", styles["Heading3"]),
                Paragraph(escape(value), styles["BodyText"]),
                Spacer(1, 3 * mm),
            ])
        document.build(story)
        return output.getvalue()
    except ImportError:
        lines = [
            "FORGE - MAINTENANCE WORK ORDER DRAFT",
            "Verify all details, LOTO isolation, and site safety procedures before release.",
            "-" * 72,
            "",
        ]
        for label, value in fields:
            lines.append(f"{label}:")
            lines.extend(f"  {wrapped}" for wrapped in _wrap_lines(value))
            lines.append("")
        return _minimal_pdf(lines)
