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

Install the backend and run the app on localhost:

```sh
python3 -m pip install -e 'backend[dev]'
make dev
```

Open `http://localhost:8000/prototype.html`. FastAPI serves the prototype and `/api/chat` from one origin. The assistant searches the included sample documents and returns cited excerpts. Set `OLLAMA_MODEL` in `.env` to enable optional local answer synthesis. Without Ollama, the assistant uses retrieval-only responses. Service workers and installation require localhost or HTTPS. Photo diagnosis and secondary modules are not connected. See [Play Store readiness](docs/play-store-readiness.md) for release gaps.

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

- `backend/`: FastAPI application, source-grounded assistant, and ingestion implementation
- `ingestion/`: reserved for ingestion assets and pipeline operations
- `sample_data/`: synthetic pump manual, safety SOP, SDS, and maintenance log
- `tests/`: ingestion and assistant retrieval checks
- `eval/`: reserved for RAG evaluation
- `docs/`: design and demo documentation

## Configuration

Copy `.env.example` to `.env` only if you want to configure local Ollama synthesis. The assistant works without a model by returning source excerpts and citations; no API keys are required for that mode.

## Screenshots

Screenshots will be added when the application interface is implemented.
