# Phase 1: ingestion

The ingestion module extracts text from PDF pages, DOCX paragraphs and tables, XLSX worksheets, CSV rows, plain text/Markdown, and common image formats. Scanned PDF pages use Tesseract when the optional OCR runtime is installed. Image uploads use the same OCR path.

Chunks retain the original filename and available page, worksheet, section, machine, plant, document type, and modification time. CSV and spreadsheet rows are rendered with column labels to keep values interpretable after splitting. The current CLI reports counts and parse failures; vector persistence and the ingestion dashboard arrive in later phases.

Run `make ingest` to process the included synthetic examples. These samples demonstrate formats and procedures only; validate all procedures against approved site documentation before operational use.
