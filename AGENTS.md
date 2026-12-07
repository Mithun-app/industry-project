# Repository conventions

- Python backend modules live in `backend/app`; keep parsing, chunking, persistence, and API concerns in separate modules.
- Use Python 3.11+, type hints, small functions, and explicit error handling. Never commit secrets or local environment files.
- Ingestion output must preserve source filename and page/sheet/section metadata so later answers can cite evidence.
- Keep user-visible safety instructions grounded in source documents; do not invent machine-specific procedures.
- Put representative, synthetic industrial documents in `sample_data/`; clearly identify generated data as demonstration content.
- Run `cd backend && python -m pytest ../tests` for backend changes and report the result.
