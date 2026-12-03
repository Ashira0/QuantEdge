"""Acquire only the registered Phase 7B development objects."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import local
from time import perf_counter

import requests

from src.analytics.phase5b_diagnostics import digest, read_json

from .binance_funding import api_url, checksum_for, parse_api
from .sources import download_bytes, read_bounded
from .storage import atomic_write, write_json

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "configs/phase7b_pilot.json"
CATALOG = ROOT / ".local/phase7a-universe/development-catalog.json"
WORK = ROOT / ".local/phase7b"
CACHE = ROOT / "data/raw/phase7b-pilot-v1"
THREAD = local()


def selected_objects(catalog, spec):
    if (spec["start"], spec["end_exclusive"]) != ("2021-01-01", "2024-01-01"):
        raise ValueError("Pilot acquisition is limited to 2021–2023")
    for symbol in spec["symbols"]:
        families = catalog["historical"][symbol]
        for family in ("1h", "1d", "fundingRate"):
            if family == "fundingRate" and symbol not in spec["funding_symbols"]:
                continue
            for record in families[family]["objects"]:
                month = record["month"]
                if not month.startswith(("2021-", "2022-", "2023-")) or not record["publisher_checksum_key_present"]:
                    raise ValueError("Out-of-window object or missing publisher checksum")
                if family == "fundingRate" and month == "2023-12":
                    continue  # The official monthly object can contain the next-year settlement.
                prefix = f"data/futures/um/monthly/fundingRate/{symbol}/" if family == "fundingRate" else f"data/spot/monthly/klines/{symbol}/{family}/"
                if record["key"] != f"{prefix}{symbol}-{family}-{month}.zip":
                    raise ValueError("Unexpected registered object key")
                yield symbol, family, month, "https://data.binance.vision/" + record["key"]
            if family == "fundingRate":
                yield symbol, "funding-api", "2023-12", api_url(symbol)


def retrieve(task):
    if not hasattr(THREAD, "session"):
        THREAD.session = requests.Session()
    symbol, family, month, url = task
    api = family == "funding-api"
    name = f"{symbol}-fundingRate-2023-12.json" if api else f"{symbol}-{family}-{month}.zip"
    reference = ROOT / "data/raw" / ("binance-funding-2021-2023-v1" if family.startswith("funding") else "binance-vision")
    reference_path = reference / name
    path = reference_path if reference_path.is_file() else CACHE / name
    checksum = path.with_name(path.name + ".CHECKSUM")
    cached = path.is_file() and (api or checksum.is_file())
    if path == reference_path and not cached:
        raise ValueError("A legacy local archive lacks its checksum")
    content = read_bounded(path) if cached else download_bytes(THREAD.session, url)
    if api:
        parse_api(symbol, content)
    else:
        sidecar = read_bounded(checksum) if cached else download_bytes(THREAD.session, url + ".CHECKSUM")
        checksum_for(name, content, sidecar)
        if not cached:
            atomic_write(checksum, sidecar)
    if not cached:
        atomic_write(path, content)
    return {
        "symbol": symbol, "family": family, "month": month, "url": url,
        "file": path.relative_to(ROOT).as_posix(), "sha256": digest(path), "bytes": len(content),
        "checksum_file": None if api else checksum.relative_to(ROOT).as_posix(),
        "checksum_sha256": None if api else digest(checksum),
        "origin": "prior_verified_cache" if path == reference_path else "resumed_pilot_cache" if cached else "downloaded",
        "saved_utc": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
    }


def run():
    WORK.mkdir(parents=True, exist_ok=True)
    receipt = WORK / "acquisition.json"
    if receipt.exists():
        raise FileExistsError("Existing pilot acquisition receipt is preserved")
    source = read_json(CATALOG.parent / "receipt.json")
    if digest(CATALOG) != source["outputs_sha256"][CATALOG.relative_to(ROOT).as_posix()]:
        raise ValueError("Phase 7A catalog checksum mismatch")
    tasks = list(selected_objects(read_json(CATALOG), read_json(SPEC)))
    start = perf_counter()
    records = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        tasks_run = [pool.submit(retrieve, item) for item in tasks]
        for task in tasks_run:
            try:
                records.append(task.result())
            except Exception:
                for item in tasks_run:
                    item.cancel()
                raise
            if len(records) % 150 == 0:
                print(f"Verified {len(records)}/{len(tasks)} pilot input objects.", flush=True)
    write_json(receipt, {"configuration_sha256": digest(SPEC), "catalog_sha256": digest(CATALOG),
                         "seconds": perf_counter() - start, "objects": records})
    print(f"Pilot input acquisition complete. Verified {len(records)} objects.")


if __name__ == "__main__":
    run()
