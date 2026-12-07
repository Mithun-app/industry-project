# Industrial Knowledge Assistant

A safety-aware assistant for finding answers in industrial manuals, SOPs, SDS documents, and maintenance records. This repository is being built phase by phase; Phase 1 provides document extraction and citation-ready chunking.

## Architecture

```mermaid
flowchart LR
  A[PDF / DOCX / XLSX / CSV / TXT / images] --> B[Format parsers]
  B --> C[OCR for scanned pages and images]
  C --> D[Section-aware chunking]
  D --> E[Chunks with source, page, sheet, machine, plant metadata]
  E --> F[Hybrid retrieval and grounded chat — Phase 2]
  F --> G[Cited answers and safety checks — Phase 3]
  H[Next.js interface and role access — Phase 4] --> F
```

## Prototype preview

Serve the repository root over localhost to use the responsive prototype and its installable web-app shell:

```sh
python3 -m http.server 8000
```

Then open `http://localhost:8000/prototype.html`. Service workers and installation require localhost or HTTPS. The prototype uses sample content; chat retrieval and the secondary modules are not connected. See [Play Store readiness](docs/play-store-readiness.md) for release gaps.

## Phase 1 setup

Requires Python 3.11+. From the repository root:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e 'backend[dev]'
python -m app.ingestion.cli sample_data --plant 'Chennai Utilities'
```

For OCR of scanned PDFs and images, install the Tesseract executable for your OS. Text-based PDFs and other formats work without OCR. Image formats are PNG, JPEG, and TIFF.

## Project layout

- `backend/`: FastAPI application and ingestion implementation
- `ingestion/`: reserved for ingestion assets and pipeline operations
- `sample_data/`: synthetic pump manual, safety SOP, SDS, and maintenance log
- `tests/`: ingestion checks
- `eval/`: reserved for RAG evaluation
- `docs/`: design and demo documentation

## Configuration

No API keys or external model credentials are needed for Phase 1. Later phases will add documented environment variables in `.env.example`.

## Screenshots

Screenshots will be added when the application interface is implemented.
