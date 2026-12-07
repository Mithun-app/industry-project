from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class DocumentMetadata:
    source: str
    document_type: str
    machine: str | None = None
    plant: str | None = None
    modified_at: str | None = None
    page: int | None = None
    sheet: str | None = None
    section: str | None = None


@dataclass(frozen=True)
class ParsedPage:
    text: str
    page: int | None = None
    sheet: str | None = None
    section: str | None = None


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    metadata: DocumentMetadata


@dataclass
class IngestionResult:
    source: Path
    status: str
    chunks: list[Chunk] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
