.PHONY: ingest test dev

PYTHON ?= python3

ingest:
	cd backend && $(PYTHON) -m app.ingestion.cli ../sample_data --plant 'Chennai Utilities'

test:
	cd backend && $(PYTHON) -m pytest ../tests

dev:
	cd backend && $(PYTHON) -m uvicorn app.main:app --reload
