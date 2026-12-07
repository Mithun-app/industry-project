# Phase 2: document assistant

The prototype now posts questions to `POST /api/chat`. The backend ingests the synthetic `sample_data/` corpus on first use, ranks chunks with BM25, and returns answer text, source excerpts, section/page/sheet citation metadata, and safety-source excerpts for identified risk topics. Queries with insufficient lexical evidence receive an explicit refusal and upload guidance.

If a local Ollama server and `OLLAMA_MODEL` are configured in `.env`, the backend asks that model to synthesize an answer using only retrieved excerpts. Without Ollama, it returns the source excerpts with a retrieval-only explanation. A model outage falls back to retrieval. This is a demonstration corpus and is not suitable for real maintenance decisions without site document review and testing.

Run `make dev` with Python 3.11+ and the dependencies in `backend/pyproject.toml`, then open `http://localhost:8000/prototype.html`.
