"""Produce the bounded 7B data QA, eligibility and Parquet pilot."""

from collections import Counter
import ctypes
from ctypes import wintypes
import platform
from time import perf_counter
from zipfile import ZipFile

import pandas as pd
import pyarrow as pa

from src.analytics.phase5b_diagnostics import digest, read_json

from .binance_funding import SPLICE, audit, checksum_for, parse_api, parse_archive
from .pilot_download import ROOT, SPEC, WORK
from .pilot_identity import END, START, eligibility
from .pilot_quality import inspect_market, parse_pilot_month, reconciliation, write_partition
from .sources import read_bounded
from .storage import write_json

DATA = ROOT / "data/processed/phase7b-pilot-v1/development"
OUTPUT = ROOT / "experiments/runs/phase7b-data-quality-v1"
EVIDENCE = ROOT / "research/PHASE_7A_EVENT_EVIDENCE.json"
SUPPLEMENT = ROOT / "research/PHASE_7B_EVENT_EVIDENCE.json"
FUNDING_SCHEMA = pa.schema([
    ("symbol", pa.string()), ("settlement_utc", pa.timestamp("ns", tz="UTC")), ("funding_rate", pa.float64()),
    ("reported_interval_hours", pa.int64()), ("source", pa.string()), ("audit_interval_hours", pa.int64()),
    ("nominal_slot_utc", pa.timestamp("ns", tz="UTC")), ("instrument_id", pa.string()),
])


def windows_peak_rss():
    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (key, ctypes.c_size_t) for key in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                              "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                              "PagefileUsage", "PeakPagefileUsage")
        ]
    if platform.system() != "Windows":
        return None
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.restype = wintypes.HANDLE
    if not ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(process()), ctypes.byref(counters), counters.cb):
        raise OSError("Could not read Windows process memory")
    return counters.PeakWorkingSetSize


def verified_payload(item):
    file = ROOT / item["file"]
    if digest(file) != item["sha256"]:
        raise ValueError("Acquisition payload receipt mismatch")
    content = read_bounded(file)
    if item["checksum_file"]:
        checksum = ROOT / item["checksum_file"]
        if digest(checksum) != item["checksum_sha256"]:
            raise ValueError("Acquisition checksum receipt mismatch")
        checksum_for(file.name, content, read_bounded(checksum))
    return content


def publish_years(frame, family, symbol, schema=None, time="timestamp"):
    entries = []
    for year, part in frame.groupby(frame[time].dt.year, sort=True):
        file = DATA / f"family={family}" / f"year={year}" / f"{symbol}.parquet"
        rows = write_partition(part, file) if schema is None else write_partition(part, file, schema)
        entries.append({"file": file.relative_to(ROOT).as_posix(), "sha256": digest(file),
                        "rows": rows, "bytes": file.stat().st_size})
    return entries


def process_funding(symbol, inputs):
    records = []
    for item in inputs:
        raw = verified_payload(item)
        if item["family"] == "funding-api":
            records.extend(parse_api(symbol, raw))
        else:
            month = pd.Timestamp(item["month"] + "-01", tz="UTC")
            records.extend(row for row in parse_archive(symbol, month, raw) if row[0] < SPLICE)
    funding, status = audit(records, symbol, allow_missing=True)
    funding["instrument_id"] = f"binance:usdm:{symbol}:perpetual"
    return funding, status


def run():
    if DATA.exists() or OUTPUT.exists():
        raise FileExistsError("Existing pilot data and QA outputs are preserved")
    started = perf_counter()
    spec, evidence, acquisition = read_json(SPEC), read_json(EVIDENCE), read_json(WORK / "acquisition.json")
    evidence["events"].extend(read_json(SUPPLEMENT)["events"])
    if acquisition["configuration_sha256"] != digest(SPEC):
        raise ValueError("Acquisition did not use the registered pilot specification")
    DATA.mkdir(parents=True)
    OUTPUT.mkdir(parents=True)
    quality, daily_audit, statuses, exclusions, funding_quality, partitions = [], [], [], [], [], []
    uncompressed, counted_rows = 0, 0
    decisions = pd.date_range(pd.Timestamp("2021-01-04", tz="UTC"), END, freq="W-MON", inclusive="left")
    for symbol in spec["symbols"]:
        inputs = [item for item in acquisition["objects"] if item["symbol"] == symbol]
        spot = {}
        for family in ("1h", "1d"):
            monthly = []
            for item in [row for row in inputs if row["family"] == family]:
                raw = verified_payload(item)
                with ZipFile(ROOT / item["file"]) as zipped:
                    uncompressed += sum(member.file_size for member in zipped.infolist())
                monthly.append(parse_pilot_month(item, raw))
            frame, stats = inspect_market(pd.concat(monthly, ignore_index=True), symbol, family, evidence)
            if symbol in spec["ordinary_controls"]:
                expected = int((END - START) / (pd.Timedelta(hours=1) if family == "1h" else pd.Timedelta(days=1)))
                stats["full_control_coverage"] = stats["usable"] / expected
            counted_rows += stats["raw_rows"]
            spot[family] = frame
            quality.append(stats)
        stats, mismatches = reconciliation(spot["1h"], spot["1d"])
        daily_audit.append({"symbol": symbol, **stats})
        flagged = spot["1d"].timestamp.isin(mismatches.index)
        spot["1d"].loc[flagged, "usable"] = False
        spot["1d"].loc[flagged, "flags"] = "native_hourly_disagreement"
        quality[-1]["additionally_excluded_daily_disagreement"] = int(flagged.sum())
        if symbol in spec["ordinary_controls"]:
            quality[-1]["full_control_coverage"] = spot["1d"].usable.sum() / int((END - START) / pd.Timedelta(days=1))
        if not mismatches.empty:
            exclusions.append(mismatches[["fields"]].assign(symbol=symbol).rename_axis("timestamp").reset_index())
        for family, frame in spot.items():
            partitions.extend(publish_years(frame, family, symbol))
        statuses.append(eligibility(symbol, spot["1h"], spot["1d"], decisions, evidence, spec["eligibility"]))
        if symbol in spec["funding_symbols"]:
            funding_inputs = [item for item in inputs if item["family"].startswith("funding")]
            for item in funding_inputs:
                if item["family"] == "funding-api":
                    uncompressed += item["bytes"]
                else:
                    with ZipFile(ROOT / item["file"]) as zipped:
                        uncompressed += sum(member.file_size for member in zipped.infolist())
            funding, stats = process_funding(symbol, funding_inputs)
            funding_quality.append(stats)
            partitions.extend(publish_years(funding, "funding", symbol, FUNDING_SCHEMA, "settlement_utc"))
            counted_rows += len(funding)
        print(f"Processed {symbol}.", flush=True)
    result = pd.DataFrame(quality)
    reconciled = pd.DataFrame(daily_audit)
    weekly = pd.concat(statuses, ignore_index=True)
    for name, table in (("spot-quality", result), ("daily-reconciliation", reconciled), ("weekly-eligibility", weekly),
                        ("funding-quality", pd.DataFrame(funding_quality)),
                        ("daily-mismatches", pd.concat(exclusions, ignore_index=True) if exclusions else pd.DataFrame(columns=["timestamp", "fields", "symbol"]))):
        table.to_csv(OUTPUT / f"{name}.csv", index=False)
    controls = result.loc[result.symbol.isin(spec["ordinary_controls"])]
    paired = reconciled.loc[reconciled.symbol.isin(spec["ordinary_controls"])]
    gates = {
        "checksummed_and_bounded_inputs": True,
        "all_inputs_parsed": True,
        "ordinary_hourly_min": float(controls.loc[controls.interval.eq("1h"), "full_control_coverage"].min()),
        "ordinary_daily_min": float(controls.loc[controls.interval.eq("1d"), "full_control_coverage"].min()),
        "ordinary_reconciliation": float(paired.fully_matching.sum() / paired.compared.sum()),
        "parquet_exact_roundtrips": True,
        "no_eligible_quarantined_rows": bool(~weekly.loc[weekly.symbol.isin(["LUNAUSDT", "BETHUSDT"]), "new_allocation_eligible"].any()),
    }
    gates["data_gate_passed"] = (gates["ordinary_hourly_min"] >= spec["acceptance"]["ordinary_hourly_coverage"]
                                and gates["ordinary_daily_min"] >= spec["acceptance"]["ordinary_daily_coverage"]
                                and gates["ordinary_reconciliation"] >= spec["acceptance"]["ordinary_daily_reconciliation"]
                                and gates["no_eligible_quarantined_rows"])
    duration = perf_counter() - started
    write_json(DATA / "manifest.json", {"pilot": spec["id"], "partitions": partitions,
                                        "window": {"start": START.isoformat(), "end_exclusive": END.isoformat()},
                                        "acquisition_sha256": digest(WORK / "acquisition.json"),
                                        "notice_evidence_sha256": {file.name: digest(file) for file in (EVIDENCE, SUPPLEMENT)}})
    write_json(OUTPUT / "telemetry.json", {
        "acquisition_seconds": acquisition["seconds"], "processing_seconds": duration,
        "objects_by_family": dict(Counter(item["family"] for item in acquisition["objects"])),
        "objects_by_origin": dict(Counter(item["origin"] for item in acquisition["objects"])),
        "compressed_zip_bytes": sum(item["bytes"] for item in acquisition["objects"] if item["checksum_file"]),
        "bounded_api_bytes": sum(item["bytes"] for item in acquisition["objects"] if not item["checksum_file"]),
        "uncompressed_input_bytes": uncompressed, "parquet_bytes": sum(row["bytes"] for row in partitions),
        "parquet_partitions": len(partitions), "observations": counted_rows, "rows_per_second": counted_rows / duration,
        "peak_process_working_set_bytes": windows_peak_rss(), "pyarrow": pa.__version__,
    })
    write_json(OUTPUT / "gate.json", gates)
    write_json(OUTPUT / "receipt.json", {
        "config_sha256": digest(SPEC), "data_manifest_sha256": digest(DATA / "manifest.json"),
        "implementation_sha256": {name: digest(ROOT / "src/data_engine" / name) for name in
                                  ("pilot_download.py", "phase7b_pilot.py", "pilot_quality.py", "pilot_identity.py",
                                   "binance_vision.py", "binance_funding.py")},
        "outputs": {path.relative_to(ROOT).as_posix(): digest(path) for path in sorted(OUTPUT.iterdir())},
    })
    print("Completed the bounded engineering pilot.")


if __name__ == "__main__":
    run()
