"""Run a bounded source import using a local JSON specification."""

import argparse
import csv
import json
import sys
from pathlib import Path

import requests

from .binance_vision import run_vision_import
from .pipeline import run_import


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("spec", type=Path, nargs="?", help="Local JSON import specification for one spot pair")
    mode.add_argument("--vision-cache", choices=("BTCUSDT", "ETHUSDT"), help="Validate the full offline Binance archive cache")
    mode.add_argument("--vision-download", choices=("BTCUSDT", "ETHUSDT"), help="Acquire the authorized 2021–2025 Binance archives and validate the cache")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    try:
        if args.vision_cache:
            _, complete = run_vision_import(args.vision_cache, root)
        elif args.vision_download:
            with requests.Session() as session:
                _, complete = run_vision_import(args.vision_download, root, session=session)
        else:
            spec = json.loads(args.spec.read_text(encoding="utf-8"))
            for name in ("hourly", "native_4h"):
                if name in spec and spec[name].get("path"):
                    spec[name]["path"] = str(args.spec.parent / spec[name]["path"])
            with requests.Session() as session:
                _, complete = run_import(spec, root, session)
    except (OSError, ValueError, TypeError, KeyError, csv.Error, requests.RequestException) as exc:
        print(f"Import rejected: {exc}", file=sys.stderr)
        return 1
    if not complete:
        print("Coverage or consistency checks need review. See reports/data_quality.", file=sys.stderr)
        return 1
    print("Dataset import passed. See reports/data_quality for coverage and validation results.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
