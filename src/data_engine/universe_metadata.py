"""Inventory Binance Vision object metadata for the Phase 7A development years."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
from threading import local
import xml.etree.ElementTree as ET

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .storage import atomic_write

ENDPOINT = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
SPOT = "data/spot/monthly/klines/"
FUNDING = "data/futures/um/monthly/fundingRate/"
YEARS = (2021, 2022, 2023)
FAMILIES = ("1h", "1d", "fundingRate")
NAMESPACE = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
THREAD = local()
LIMIT = 512 * 1024


def parse_listing(payload, prefix):
    tree = ET.fromstring(payload)
    if (tree.tag != f"{{{NAMESPACE['s3']}}}ListBucketResult"
            or tree.findtext("s3:Name", namespaces=NAMESPACE) != "data.binance.vision"
            or tree.findtext("s3:Prefix", namespaces=NAMESPACE) != prefix):
        raise ValueError("Unexpected public archive listing response")
    directories = [item.text for item in tree.findall("s3:CommonPrefixes/s3:Prefix", NAMESPACE)]
    objects = [{
        "key": row.findtext("s3:Key", namespaces=NAMESPACE),
        "size": int(row.findtext("s3:Size", namespaces=NAMESPACE)),
        "etag": row.findtext("s3:ETag", namespaces=NAMESPACE),
        "catalog_last_modified_utc": row.findtext("s3:LastModified", namespaces=NAMESPACE),
    } for row in tree.findall("s3:Contents", NAMESPACE)]
    token = tree.findtext("s3:NextContinuationToken", namespaces=NAMESPACE)
    if (tree.findtext("s3:IsTruncated", namespaces=NAMESPACE) == "true") != bool(token):
        raise ValueError("Incomplete public object listing")
    if any(not name.startswith(prefix) for name in (*directories, *(item["key"] for item in objects))):
        raise ValueError("An object escaped the requested catalog prefix")
    return directories, objects, token


def list_metadata(prefix, *, delimiter=None):
    if not hasattr(THREAD, "session"):
        THREAD.session = requests.Session()
        policy = Retry(total=2, connect=2, read=1, status=2, backoff_factor=.4,
                       status_forcelist=(429, 500, 502, 503, 504), allowed_methods={"GET"})
        THREAD.session.mount(ENDPOINT, HTTPAdapter(max_retries=policy))
    params = {"list-type": 2, "prefix": prefix, "max-keys": 1000}
    if delimiter:
        params["delimiter"] = delimiter
    directories, objects, checks = [], [], []
    for _ in range(25):
        with THREAD.session.get(ENDPOINT, params=params, timeout=(6, 20), stream=True, allow_redirects=False) as response:
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("Expected a complete HTTP 200 catalog page")
            payload = response.raw.read(LIMIT + 1, decode_content=True)
            if len(payload) > LIMIT:
                raise ValueError("Public catalog response exceeded its metadata size bound")
        prefixes, entries, token = parse_listing(payload, prefix)
        directories.extend(prefixes)
        objects.extend(entries)
        checks.append(hashlib.sha256(payload).hexdigest())
        if not token:
            return directories, objects, checks
        if token == params.get("continuation-token"):
            raise ValueError("Object catalog repeated its continuation token")
        params["continuation-token"] = token
    raise ValueError("Unexpected catalog pagination depth")


def spot_symbol(prefix, root):
    symbol = prefix.removeprefix(root).rstrip("/")
    return symbol if re.fullmatch(r"[^/\s]+USDT", symbol) else None


def archive_rows(symbol, family, year, entries):
    if year not in YEARS:
        raise ValueError("Only 2021–2023 catalog keys are allowed")
    pattern = re.compile(re.escape(f"{symbol}-{family}-{year}-") + r"(0[1-9]|1[0-2])\.zip")
    entry_map = {row["key"]: row for row in entries}
    if len(entry_map) != len(entries):
        raise ValueError("Object listing contains duplicate metadata keys")
    return [{
        **row, "month": f"{year}-{match[1]}", "publisher_checksum_key_present": key + ".CHECKSUM" in entry_map,
    } for key, row in sorted(entry_map.items()) if (match := pattern.fullmatch(key.rsplit("/", 1)[-1]))]


def query_symbol(symbol, funding_directories):
    families = {}
    for family in FAMILIES:
        if family == "fundingRate" and symbol not in funding_directories:
            families[family] = {"objects": [], "catalog_query_hashes": [], "catalog_directory_present": False}
            continue
        base = f"{FUNDING}{symbol}/" if family == "fundingRate" else f"{SPOT}{symbol}/{family}/"
        rows, query_hashes = [], []
        for year in YEARS:
            prefix = f"{base}{symbol}-{family}-{year}-"
            _, entries, checks = list_metadata(prefix)
            rows.extend(archive_rows(symbol, family, year, entries))
            query_hashes.append({"prefix": prefix, "pages_sha256": checks})
        families[family] = {"objects": rows, "catalog_query_hashes": query_hashes, "catalog_directory_present": True}
    return symbol, families


def audit(folder, workers):
    folder.mkdir(parents=True, exist_ok=True)
    state = folder / "scan.jsonl"
    if state.exists():
        completed = dict(json.loads(line) for line in state.read_text(encoding="utf-8").splitlines())
    else:
        completed = {}
    spot_prefixes, _, spot_digests = list_metadata(SPOT, delimiter="/")
    funding_prefixes, _, funding_digests = list_metadata(FUNDING, delimiter="/")
    symbols = {value for item in spot_prefixes if (value := spot_symbol(item, SPOT))}
    funding_names = {value for item in funding_prefixes if (value := spot_symbol(item, FUNDING))}
    if completed.keys() - symbols:
        raise ValueError("Cached metadata includes symbols outside the present archive directory")
    failures = {}
    with ThreadPoolExecutor(max_workers=workers) as pool, state.open("a", encoding="utf-8", newline="\n") as stream:
        pending = {pool.submit(query_symbol, symbol, funding_names): symbol for symbol in sorted(symbols - completed.keys())}
        for job in as_completed(pending):
            try:
                symbol, families = job.result()
            except (OSError, ValueError, requests.RequestException, ET.ParseError) as exc:
                failures[pending[job]] = str(exc)
                if isinstance(exc, requests.HTTPError) and exc.response.status_code in {401, 403, 451}:
                    for outstanding in pending:
                        outstanding.cancel()
                    raise
                continue
            completed[symbol] = families
            stream.write(json.dumps([symbol, families], ensure_ascii=False, separators=(",", ":")) + "\n")
            stream.flush()
            if len(completed) % 100 == 0:
                print(f"Catalog metadata checked for {len(completed)}/{len(symbols)} USDT directory names.", flush=True)
    payload = {
        "catalog_endpoint": ENDPOINT, "audited_utc": datetime.now(UTC).isoformat(), "allowed_years": list(YEARS),
        "spot_directory_count_usdt": len(symbols), "spot_root_page_sha256": spot_digests,
        "funding_root_page_sha256": funding_digests, "checked_directories": len(completed), "failures": failures,
        "historical": {symbol: families for symbol, families in sorted(completed.items())
                       if families["1h"]["objects"] or families["1d"]["objects"]},
    }
    atomic_write(folder / "development-catalog.json", (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
    if failures:
        raise ValueError(f"Catalog audit retained {len(failures)} unresolved metadata requests")
    print(f"Catalog audit complete. Checked {len(completed)} names; found {len(payload['historical'])} development candidate-market records.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=12)
    args = parser.parse_args()
    audit(Path(__file__).resolve().parents[2] / ".local/phase7a-universe", args.workers)
