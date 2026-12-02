"""Run data quality checks and publish one pair's bounded snapshot."""

import re
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import requests

from .aggregation import aggregate_four_hour, compare_four_hour
from .candles import Window, utc_timestamp
from .sources import Source, import_source
from .storage import atomic_write, store_dataset, write_json
from .validation import validate_candles


def render_report(manifest: dict) -> str:
    lines = [
        f"# Data quality for {manifest['trading_pair']}", "",
        f"Provider and venue are {manifest['provider']} and {manifest['exchange']}.", "",
        f"Requested UTC window runs from `{manifest['window']['start']}` through "
        f"`{manifest['window']['end']}` (exclusive).", "",
        "| Dataset | First UTC open | Last UTC open | Expected | Actual | Missing | No-trade confirmed | Duplicates | Invalid rows | Status |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for name, entry in manifest["datasets"].items():
        lines.append(
            f"| {name} | {entry['first_timestamp'] or '—'} | {entry['last_timestamp'] or '—'} | "
            f"{entry['expected_rows']} | {entry['row_count']} | {entry['missing_interval_count']} | "
            f"{len(entry['documented_no_trade_intervals'])} | {entry['duplicate_count']} | "
            f"{entry['invalid_rows']} | {entry['status']} |"
        )
    lines.extend(["", "## Sources and limitations", ""])
    for name, source in manifest["sources"].items():
        lines.append(f"- {name} source acquired at `{source['acquisition_timestamp']}`. [Source]({source['url']})")
    lines.extend(f"- {item}" for item in manifest["known_limitations"])
    lines.extend(f"- {item}" for item in manifest["usage_restrictions"])
    lines.extend(["", "## Native and aggregated four-hour consistency", ""])
    comparison = manifest["four_hour_comparison"]
    if comparison is None:
        lines.append("Comparison unavailable. It requires structurally valid hourly and native four-hour inputs.")
    else:
        lines.append(
            f"Compared {comparison['shared_intervals']} shared intervals. "
            f"Native-only intervals total {len(comparison['native_only'])}, and aggregate-only intervals "
            f"total {len(comparison['aggregated_only'])}."
        )
        lines.extend(f"- {field} discrepancies total {len(stamps)}." for field, stamps in comparison["mismatches"].items())
    lines.extend(["", "## Validation details", ""])
    for name, entry in manifest["datasets"].items():
        unexplained = entry["missing_interval_count"] - len(entry["documented_no_trade_intervals"])
        ordering = "Input order was invalid." if entry["out_of_order"] else "Input was in chronological order."
        lines.append(f"- {name} has {unexplained} gaps lacking a no-trade classification and "
                     f"{entry['conflicting_duplicate_timestamps']} conflicting duplicate timestamps. {ordering}")
    lines.append("\nThe machine-readable record lists each gap and comparison discrepancy by UTC open.")
    return "\n".join(lines) + "\n"


def run_import(spec: dict, root: Path, session: requests.Session) -> tuple[Path, bool]:
    window = Window(**spec.get("window", {}))
    window.grid("4h")
    pair = spec["trading_pair"]
    if pair not in {"BTC/USD", "ETH/USD"}:
        raise ValueError("Phase 2 is limited to BTC/USD and ETH/USD spot")
    raw_dir = root / "data" / "raw"
    frames, sources = {}, {}
    for key in ("hourly", "native_4h"):
        if key == "native_4h" and key not in spec:
            continue
        source = Source(**spec[key])
        frame, content, cached = import_source(source, raw_dir, window, session)
        if not cached.exists():
            atomic_write(cached, content)
        frames[key] = frame
        acquisition = source.acquisition_timestamp or datetime.fromtimestamp(cached.stat().st_mtime, UTC).isoformat()
        sources[key] = {
            "url": source.url, "acquisition_timestamp": acquisition,
            "format": source.format, "sha256": source.sha256, "file": cached.name,
        }
    return publish_import(spec, root, window, frames, sources)


def publish_import(spec: dict, root: Path, window: Window, frames: dict, sources: dict) -> tuple[Path, bool]:
    pair = spec["trading_pair"]
    if pair not in {"BTC/USD", "ETH/USD", "BTC/USDT", "ETH/USDT"}:
        raise ValueError("Unsupported spot pair")
    provider, exchange = spec["provider"], spec["exchange"]
    restrictions = spec["usage_restrictions"]
    if not provider.strip() or not exchange.strip() or not isinstance(restrictions, list) or not restrictions:
        raise ValueError("Provider, exchange and documented usage restrictions are required")
    exchange_id = re.sub(r"[^a-z0-9]+", "-", exchange.lower()).strip("-")
    if not exchange_id:
        raise ValueError("Exchange name requires an alphanumeric identifier")
    address = f"{exchange_id}-{pair.replace('/', '').lower()}-{window.start:%Y%m%dT%H}-{window.end:%Y%m%dT%H}"
    processed = root / "data" / "processed" / address
    report_dir = root / "reports" / "data_quality"
    manifest_path = processed / "manifest.json"
    manifest = {
        "schema_version": 1,
        "provider": provider,
        "exchange": exchange,
        "trading_pair": pair,
        "quote_currency": pair.split("/")[1],
        "window": {"start": window.start.isoformat(), "end": window.end.isoformat()},
        "usage_restrictions": restrictions,
        "known_limitations": [
            "An aggregated gap occurs when at least one constituent hourly candle is absent.",
            *spec.get("known_limitations", []),
        ],
        "sources": sources,
        "datasets": {},
        "four_hour_comparison": None,
    }
    frames = frames.copy()
    for key, timeframe in (("hourly", "1h"), ("native_4h", "4h")):
        if key not in frames:
            continue
        documented = frozenset(utc_timestamp(value) for value in spec.get("documented_no_trade", {}).get(key, []))
        if documented and not spec.get("no_trade_evidence"):
            raise ValueError("No-trade classifications require a documented evidence reference")
        quality = validate_candles(frames[key], timeframe, window, documented_no_trade=documented)
        manifest["datasets"][key] = {
            **asdict(quality), "timeframe": timeframe, "status": quality.status,
            "missing_interval_count": quality.missing_interval_count, "source_inputs": [key],
        }
    if spec.get("no_trade_evidence"):
        manifest["known_limitations"] = [*manifest["known_limitations"], f"No-trade evidence is {spec['no_trade_evidence']}."]

    if manifest["datasets"]["hourly"]["status"] != "invalid":
        aggregate = aggregate_four_hour(frames["hourly"], window)
        frames["aggregated_4h"] = aggregate
        quality = validate_candles(aggregate, "4h", window)
        manifest["datasets"]["aggregated_4h"] = {
            **asdict(quality), "timeframe": "4h", "status": quality.status,
            "missing_interval_count": quality.missing_interval_count, "source_inputs": ["hourly"],
        }
        native = manifest["datasets"].get("native_4h")
        if native and native["status"] != "invalid" and quality.status != "invalid":
            manifest["four_hour_comparison"] = compare_four_hour(frames["native_4h"], aggregate)

    entries = manifest["datasets"]
    if all(entry["status"] != "invalid" for entry in entries.values()):
        for key, frame in frames.items():
            entries[key].update(store_dataset(processed, frame))
        write_json(manifest_path, manifest)
    write_json(report_dir / f"{address}.json", manifest)
    atomic_write(report_dir / f"{address}.md", render_report(manifest).encode("utf-8"))
    comparison = manifest["four_hour_comparison"]
    consistent = comparison is None or not (
        comparison["native_only"] or comparison["aggregated_only"] or any(comparison["mismatches"].values())
    )
    return manifest_path, consistent and all(entry["status"] == "complete" for entry in entries.values())
