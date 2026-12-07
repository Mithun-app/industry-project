"""Section-aware chunking that preserves page, sheet, and heading provenance."""
from __future__ import annotations
import hashlib
import re
from .models import Chunk, DocumentMetadata, ParsedPage

_HEADING = re.compile(r"^\s{0,3}(?:#{1,6}\s+(.+)|\d+(?:\.\d+)*\.?\s+(.+)|([A-Z][A-Z0-9 /()_-]{3,}):?\s*$)")


def chunk_pages(pages: list[ParsedPage], metadata: DocumentMetadata,
                chunk_size: int = 1100, overlap: int = 140) -> list[Chunk]:
    if chunk_size < 1 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Require chunk_size > overlap >= 0")
    result = []
    for page in pages:
        sections: list[tuple[str | None, str]] = []
        heading, current = page.section, []
        for line in page.text.splitlines():
            match = _HEADING.match(line)
            is_numbered_sentence = bool(re.match(r"^\s*\d+(?:\.\d+)*\.\s+", line) and line.rstrip().endswith((".", "!", "?")))
            if is_numbered_sentence:
                match = None
            if match:
                if current:
                    sections.append((heading, "\n".join(current).strip()))
                heading = next((part for part in match.groups() if part), line.lstrip("# ")).strip().rstrip(":")
                current = [line.strip()]
            else:
                current.append(line)
        if current:
            sections.append((heading, "\n".join(current).strip()))
        for section, content in sections:
            if not content:
                continue
            start = 0
            while start < len(content):
                end = min(start + chunk_size, len(content))
                if end < len(content):
                    boundary = max(content.rfind("\n", start, end), content.rfind(". ", start, end))
                    if boundary > start + chunk_size // 2:
                        end = boundary + 1
                text = content[start:end].strip()
                if text:
                    meta = DocumentMetadata(**{**metadata.__dict__, "page": page.page,
                                               "sheet": page.sheet, "section": section})
                    identity = f"{meta.source}|{meta.page}|{meta.sheet}|{section}|{start}|{text}"
                    result.append(Chunk(hashlib.sha256(identity.encode()).hexdigest()[:24], text, meta))
                if end >= len(content):
                    break
                start = max(start + 1, end - overlap)
    return result
