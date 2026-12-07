from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.ingestion import ingest_file
from app.ingestion.chunker import chunk_pages
from app.ingestion.models import DocumentMetadata, ParsedPage

ROOT = Path(__file__).resolve().parents[1]


def test_manual_ingestion_keeps_heading_and_source():
    result = ingest_file(ROOT / "sample_data/pump_p101_manual.txt", machine="P-101", plant="Chennai")
    assert result.status == "indexed"
    assert any("Mechanical seal replacement" in c.text for c in result.chunks)
    assert all(c.metadata.source == "pump_p101_manual.txt" for c in result.chunks)
    assert all(c.metadata.machine == "P-101" for c in result.chunks)


def test_csv_ingestion_keeps_column_labels():
    result = ingest_file(ROOT / "sample_data/maintenance_log.csv")
    assert result.status == "indexed"
    assert "symptom: Seal leakage" in result.chunks[0].text


def test_chunking_rejects_invalid_overlap():
    try:
        chunk_pages([ParsedPage("text")], DocumentMetadata("x", "txt"), 10, 10)
    except ValueError as exc:
        assert "chunk_size" in str(exc)
    else:
        raise AssertionError("invalid overlap should fail")
