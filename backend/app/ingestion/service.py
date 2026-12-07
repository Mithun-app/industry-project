"""Batch ingestion entry point; safe to call from API or background workers."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from .chunker import chunk_pages
from .models import DocumentMetadata, IngestionResult
from .parser import ParseError, parse_file


def ingest_file(path: Path, *, machine: str | None = None, plant: str | None = None,
                document_type: str | None = None) -> IngestionResult:
    path = Path(path)
    try:
        pages = parse_file(path)
        metadata = DocumentMetadata(
            source=path.name,
            document_type=document_type or path.suffix.lower().lstrip("."),
            machine=machine, plant=plant,
            modified_at=datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
        )
        chunks = chunk_pages(pages, metadata)
        if not chunks:
            return IngestionResult(path, "empty", warnings=["No readable text found; OCR may be unavailable."])
        return IngestionResult(path, "indexed", chunks)
    except (ParseError, OSError, ValueError) as exc:
        return IngestionResult(path, "failed", warnings=[str(exc)])


def ingest_directory(directory: Path, **metadata) -> list[IngestionResult]:
    directory = Path(directory)
    results = []
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        results.append(ingest_file(path, **metadata))
    return results
