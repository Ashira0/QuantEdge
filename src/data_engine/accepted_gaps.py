"""Prepare the specifically approved Binance gap exception without repairing source data."""

from dataclasses import asdict
from pathlib import Path

import pandas as pd

from .aggregation import aggregate_four_hour
from .candles import Window
from .storage import load_dataset, store_dataset, write_json
from .validation import validate_candles

POLICY = "phase5-conservative-gaps-v1"


def exclude_early_closes(hourly: pd.DataFrame, early: pd.DatetimeIndex) -> pd.DataFrame:
    if not early.is_unique or len(early.difference(pd.DatetimeIndex(hourly.timestamp))):
        raise ValueError("Early-close provenance does not match the hourly timestamps")
    return hourly.loc[~hourly.timestamp.isin(early)].reset_index(drop=True)


def accept_source(path: Path, manifest: dict, expected: dict, asset: str) -> tuple[pd.DataFrame, dict]:
    if (manifest["provider"], manifest["exchange"], manifest["trading_pair"], manifest["quote_currency"]) != (
        "Binance Vision", "Binance Spot", asset, "USDT",
    ) or Window(**manifest["window"]) != Window():
        raise ValueError("Unexpected venue, asset, or window for the accepted exception")
    originals = manifest["datasets"]
    if {name: item.get("sha256") for name, item in originals.items()} != expected["dataset_sha256"]:
        raise ValueError("Source datasets differ from the approved checksums")
    if originals["hourly"]["missing_intervals"] != expected["missing_hourly"]:
        raise ValueError("Source gaps differ from the approved list")
    for key, approval_key in (("hourly", "early_hourly"), ("native_4h", "early_native_4h")):
        archives = manifest["sources"][key]["archives"]
        if len(archives) != 60 or any(not item.get("sha256") or not item.get("checksum_sha256") for item in archives):
            raise ValueError("Incomplete monthly archive provenance")
        if [item["open"] for archive in archives for item in archive["early_closes"]] != expected[approval_key]:
            raise ValueError("Early-close timestamps differ from the approved list")
    match = manifest["four_hour_comparison"]
    if (match["native_only"] != expected["native_only"] or match["aggregated_only"]
            or match["mismatches"] != expected["mismatches"] or any(match["mismatches"][p] for p in ("open", "high", "low", "close"))):
        raise ValueError("Four-hour differences fall outside the approved exception")
    hourly = load_dataset(path, "hourly", allow_gaps=True, manifest=manifest)
    for name in ("native_4h", "aggregated_4h"):
        load_dataset(path, name, allow_gaps=name == "aggregated_4h", manifest=manifest)
    return exclude_early_closes(hourly, pd.to_datetime(expected["early_hourly"], utc=True)), manifest


def write_accepted_snapshot(hourly: pd.DataFrame, original: dict, expected: dict, window: Window, directory: Path) -> Path:
    hourly = hourly.loc[hourly.timestamp.ge(window.start) & hourly.timestamp.lt(window.end)]
    frames = {"hourly": ("1h", hourly), "aggregated_4h": ("4h", aggregate_four_hour(hourly, window))}
    unavailable = set(pd.to_datetime(expected["missing_hourly"] + expected["early_hourly"], utc=True))
    entries = {}
    for name, (timeframe, frame) in frames.items():
        quality = validate_candles(frame, timeframe, window)
        absent = sorted({stamp.floor(timeframe) for stamp in unavailable if window.start <= stamp < window.end})
        if (quality.status == "invalid" or quality.missing_intervals != tuple(stamp.isoformat() for stamp in absent)
                or frame.empty or frame.timestamp.iloc[0] != window.start or frame.timestamp.iloc[-1] != window.grid(timeframe)[-1]):
            raise ValueError(f"Accepted {name} failed integrity or contains unapproved gaps")
        entries[name] = {**asdict(quality), **store_dataset(directory, frame), "timeframe": timeframe,
                         "status": quality.status, "missing_interval_count": quality.missing_interval_count}
    path = directory / "manifest.json"
    metadata = {key: original[key] for key in ("provider", "exchange", "trading_pair", "quote_currency", "usage_restrictions")}
    write_json(path, {**metadata, "schema_version": 1, "window": {"start": window.start.isoformat(), "end": window.end.isoformat()},
                      "datasets": entries, "quality_acceptance": POLICY, "original_manifest": expected["manifest"],
                      "original_dataset_sha256": expected["dataset_sha256"]})
    return path
