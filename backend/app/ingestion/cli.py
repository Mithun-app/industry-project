"""Print a compact ingestion report for a file or sample-data directory."""
import argparse
import json
from pathlib import Path
from .service import ingest_directory, ingest_file


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="File or directory to ingest")
    parser.add_argument("--machine")
    parser.add_argument("--plant")
    args = parser.parse_args()
    options = {"machine": args.machine, "plant": args.plant}
    results = ingest_directory(args.path, **options) if args.path.is_dir() else [ingest_file(args.path, **options)]
    print(json.dumps([{"source": str(item.source), "status": item.status,
                       "chunk_count": len(item.chunks), "warnings": item.warnings}
                      for item in results], indent=2))
    if any(item.status == "failed" for item in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
