"""Bounded Binance USDⓈ-M realized funding acquisition and cadence audit."""

import csv
import io
import json
import re
import stat
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
from zipfile import ZipFile

import numpy as np
import pandas as pd
import requests

from .sources import download_bytes, read_bounded, sha256
from .storage import atomic_write, write_json

ARCHIVE = "https://data.binance.vision/data/futures/um/monthly/fundingRate"
API = "https://fapi.binance.com/fapi/v1/fundingRate"
SYMBOLS = ("BTCUSDT", "ETHUSDT")
START, SPLICE, END = pd.to_datetime(["2021-01-01", "2023-12-01", "2024-01-01"], utc=True)
HEADER = ("calc_time", "funding_interval_hours", "last_funding_rate")
RAW_LIMIT = 131072


def funding_stamp(value):
    stamp = str(value)
    if not re.fullmatch(r"[0-9]{13}", stamp):
        raise ValueError("Realized funding requires a 13-digit Unix millisecond timestamp")
    return pd.Timestamp(int(stamp), unit="ms", tz="UTC")


def rate(value):
    amount = Decimal(str(value))
    if not amount.is_finite() or abs(amount) > Decimal(".05"):
        raise ValueError("Non-finite or unexpectedly large realized funding rate")
    return float(amount)


def checksum_for(name, payload, receipt):
    expected, filename = receipt.decode("ascii").split()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", expected) or filename != name or expected.lower() != sha256(payload):
        raise ValueError(f"Invalid publisher checksum for {name}")
    return expected.lower()


def parse_archive(symbol, month, payload):
    name = f"{symbol}-fundingRate-{month:%Y-%m}.csv"
    with ZipFile(io.BytesIO(payload)) as zip_file:
        member, = zip_file.infolist()
        if (member.filename != name or member.file_size > RAW_LIMIT or member.flag_bits & 1
                or stat.S_IFMT(member.external_attr >> 16) not in {0, stat.S_IFREG}):
            raise ValueError("Unexpected funding archive member")
        with zip_file.open(member) as stream:
            raw = stream.read(RAW_LIMIT + 1)
    if len(raw) > RAW_LIMIT:
        raise ValueError("Funding archive member exceeds the bounded size")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    if tuple(next(reader, ())) != HEADER:
        raise ValueError("Unexpected funding archive schema")
    records = []
    following = month + pd.offsets.MonthBegin(1)
    for timestamp, hours, amount in reader:
        settled = funding_stamp(timestamp)
        if not START <= settled < END or not month - pd.Timedelta(minutes=15) <= settled <= following + pd.Timedelta(minutes=15):
            raise ValueError("Funding archive contains a settlement outside the permitted monthly scope")
        if not hours.isdecimal() or int(hours) not in (1, 2, 4, 8, 12, 24):
            raise ValueError("Unsupported reported funding cadence")
        records.append((settled, rate(amount), int(hours), "vision-archive"))
    return checked_page(records)


def checked_page(records):
    if not records or any(left[0] >= right[0] for left, right in zip(records[:-1], records[1:])):
        raise ValueError("Funding page is empty, duplicated, or out of order")
    return records


def api_url(symbol):
    return API + "?" + urlencode({"symbol": symbol, "startTime": SPLICE.value // 1_000_000,
                                  "endTime": END.value // 1_000_000 - 1, "limit": 1000})


def parse_api(symbol, payload):
    data = json.loads(payload)
    if not isinstance(data, list) or not 0 < len(data) < 1000:
        raise ValueError("Funding endpoint did not return one complete bounded page")
    records = []
    for row in data:
        settled = funding_stamp(row["fundingTime"])
        if row["symbol"] != symbol or not SPLICE <= settled < END:
            raise ValueError("Funding API returned an unexpected instrument or timestamp")
        records.append((settled, rate(row["fundingRate"]), None, "funding-history-api"))
    return checked_page(records)


def audit(records, symbol, *, allow_missing=False):
    frame = pd.DataFrame(records, columns=["settlement_utc", "funding_rate", "reported_interval_hours", "source"])
    frame.insert(0, "symbol", symbol)
    stamps = pd.DatetimeIndex(frame.settlement_utc)
    if not stamps.is_monotonic_increasing or not stamps.is_unique:
        raise ValueError("Funding pages overlap or are out of sequence after the bounded splice")
    nominal = stamps.round("h")
    offsets = abs(stamps - nominal)
    if not nominal.is_unique or (offsets > pd.Timedelta(minutes=15)).any():
        raise ValueError("Funding nominal slots overlap or exceed the clock tolerance")
    intervals = frame.reported_interval_hours.ffill()
    if intervals.isna().any():
        raise ValueError("Missing initial documented cadence")
    frame["reported_interval_hours"] = frame.reported_interval_hours.astype("Int64")
    frame["audit_interval_hours"] = intervals.astype(int)
    frame["nominal_slot_utc"] = nominal
    hours = np.asarray((nominal[1:] - nominal[:-1]) / pd.Timedelta(hours=1))
    expected = intervals.to_numpy(dtype=int)[1:]
    if nominal[0] != START or nominal[-1] + pd.Timedelta(hours=int(intervals.iloc[-1])) != END:
        raise ValueError("Funding observations do not cover both end boundaries")
    mismatch = ~np.equal(hours, expected)
    missing = int(np.maximum(0, np.floor(hours / expected) - 1).sum())
    if mismatch.any() and (not allow_missing or (hours < expected).any() or (hours % expected != 0).any()):
        raise ValueError(f"Funding cadence mismatch at {int((hours != expected).sum())} transitions; estimated {missing} missing slots")
    quality = {
        "symbol": symbol, "observations": len(frame), "first": stamps[0].isoformat(), "last": stamps[-1].isoformat(),
        "archive_rows": int(frame.reported_interval_hours.notna().sum()),
        "api_rows": int(frame.reported_interval_hours.isna().sum()),
        "cadence_hours": sorted(set(expected.tolist())), "cadence_changes": int(intervals.ne(intervals.shift()).sum() - 1),
        "missing": missing, "duplicates": 0, "min_rate": float(frame.funding_rate.min()), "max_rate": float(frame.funding_rate.max()),
        "largest_clock_offset_ms": float((offsets / pd.Timedelta(milliseconds=1)).max()),
    }
    if allow_missing:
        quality["missing_nominal_slots"] = [
            (nominal[index] + pd.Timedelta(hours=hour)).isoformat()
            for index in np.flatnonzero(mismatch)
            for hour in range(int(expected[index]), int(hours[index]), int(expected[index]))
        ]
    return frame, quality


def cached(session, folder, name, url):
    path = folder / name
    payload = read_bounded(path) if path.exists() else download_bytes(session, url)
    if len(payload) > RAW_LIMIT:
        raise ValueError("Funding input exceeds the bounded size")
    return payload, path


def save(path, payload, url):
    if not path.exists():
        atomic_write(path, payload)
    return {"file": path.name, "url": url, "sha256": sha256(payload),
            "local_saved_utc": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()}


def acquire(root):
    raw = root / "data/raw/binance-funding-2021-2023-v1"
    target = root / "data/processed/phase6b-funding-v1/development"
    if target.exists():
        raise FileExistsError("Existing normalized funding research data is preserved")
    provenance, frames = {}, {}
    with requests.Session() as session:
        for symbol in SYMBOLS:
            records, inputs = [], []
            for month in pd.date_range(START, SPLICE, inclusive="left", freq="MS"):
                name = f"{symbol}-fundingRate-{month:%Y-%m}.zip"
                url = f"{ARCHIVE}/{symbol}/{name}"
                checksum, check_path = cached(session, raw, name + ".CHECKSUM", url + ".CHECKSUM")
                payload, path = cached(session, raw, name, url)
                digest = checksum_for(name, payload, checksum)
                parsed = parse_archive(symbol, month, payload)
                records.extend(row for row in parsed if row[0] < SPLICE)
                inputs.append({**save(path, payload, url), "publisher_sha256": digest,
                               "publisher_receipt": save(check_path, checksum, url + ".CHECKSUM"), "rows": len(parsed)})
            url = api_url(symbol)
            payload, path = cached(session, raw, f"{symbol}-fundingRate-2023-12.json", url)
            records.extend(parse_api(symbol, payload))
            inputs.append({**save(path, payload, url), "checksum_authority": "locally recorded SHA-256"})
            frame, quality = audit(records, symbol)
            provenance[symbol] = {"inputs": inputs, "quality": quality}
            frames[symbol] = frame
    target.mkdir(parents=True, exist_ok=False)
    for symbol, frame in frames.items():
        content = frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
        atomic_write(target / f"{symbol}.csv", content)
        provenance[symbol]["normalized_sha256"] = sha256(content)
    write_json(target / "manifest.json", {"window": {"start": START.isoformat(), "end": END.isoformat()},
                                         "data_kind": "realized USDⓈ-M perpetual funding", "symbols": provenance})


if __name__ == "__main__":
    acquire(Path(__file__).resolve().parents[2])
    print("Published checksum-audited 2021–2023 realized funding for both registered symbols.")
