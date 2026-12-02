"""Run the registered Phase 5 development comparisons after quality acceptance."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from src.backtesting.engine import Config
from src.data_engine.accepted_gaps import POLICY, accept_source, write_accepted_snapshot
from src.data_engine.candles import Window
from src.data_engine.sources import sha256
from src.execution.models import Costs

from .baselines import LONG_EXPOSURE
from .runner import ASSETS, VALIDATION_START, Comparison, _code_checksum, run_comparison

ROOT = Path(__file__).resolve().parents[2]
DEVELOPMENT = Window(end=VALIDATION_START)
EXPECTED = {"hourly": 43824, "native_4h": 10956, "aggregated_4h": 10956}


def require_complete_archive(manifest: dict, asset: str) -> None:
    if (manifest["provider"], manifest["exchange"], manifest["trading_pair"]) != ("Binance Vision", "Binance Spot", asset):
        raise ValueError(f"Unexpected archive provenance for {asset}")
    if Window(**manifest["window"]) != Window():
        raise ValueError(f"Expected full 2021–2025 archive coverage for {asset}")
    for name, count in EXPECTED.items():
        item = manifest["datasets"][name]
        if item["status"] != "complete" or item["row_count"] != count or not item.get("sha256"):
            raise ValueError(f"{asset} {name} fails established completeness or integrity checks")
    for name in ("hourly", "native_4h"):
        archives = manifest["sources"][name]["archives"]
        if len(archives) != 60 or any("early_closes" not in row or row["early_closes"] for row in archives):
            raise ValueError(f"{asset} {name} has unresolved source-close quality or incomplete provenance")
    result = manifest["four_hour_comparison"]
    if (result is None or result["shared_intervals"] != EXPECTED["native_4h"] or result["native_only"]
            or result["aggregated_only"] or any(result["mismatches"].values())):
        raise ValueError(f"{asset} has unresolved native versus aggregated four-hour discrepancies")


def _read_registrations(root: Path) -> dict:
    registration = json.loads((root / "configs/phase5_initial.json").read_text(encoding="utf-8"))
    if Window(**registration["window"]) != DEVELOPMENT or registration["long_target"] != str(LONG_EXPOSURE):
        raise ValueError("Phase 5 requires the registered development window and long target")
    pairs = [(asset, timeframe) for asset in ASSETS for timeframe in ("1h", "4h")]
    expected = [{"id": f"EXP-{i:03}", "asset": asset, "timeframe": timeframe} for i, (asset, timeframe) in enumerate(pairs, 1)]
    if registration["experiments"] != expected:
        raise ValueError("Phase 5 comparison registrations do not match the four expected experiments")
    return registration


def prepare(root: Path) -> dict:
    """Verify the accepted exception and freeze the development-only inputs before scoring."""
    registration = _read_registrations(root)
    approval_bytes = (root / "configs/phase5_gap_acceptance.json").read_bytes()
    approval = json.loads(approval_bytes)
    if approval["policy"] != POLICY or set(approval["sources"]) != set(ASSETS):
        raise ValueError("Missing the approved Binance gap policy")
    registration.update(gap_policy="cancel", resource_policy="reject", source_code_sha256=_code_checksum(),
                        quality_acceptance=POLICY, quality_policy_sha256=sha256(approval_bytes))
    for asset in ASSETS:
        expected = approval["sources"][asset]
        source = root / expected["manifest"]
        manifest_bytes = source.read_bytes()
        if sha256(manifest_bytes) != expected["manifest_sha256"]:
            raise ValueError(f"Original archive manifest differs from the approved snapshot for {asset}")
        hourly, original = accept_source(source, json.loads(manifest_bytes), expected, asset)
        destination = root / "data/processed" / f"{POLICY}-{asset.replace('/', '').lower()}"
        write_accepted_snapshot(hourly, original, expected, Window(), destination / "full-quality")
        path = write_accepted_snapshot(hourly, original, expected, DEVELOPMENT, destination / "development")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for item in registration["experiments"]:
            if item["asset"] == asset:
                key = "hourly" if item["timeframe"] == "1h" else "aggregated_4h"
                item.update(manifest=path.relative_to(root).as_posix(), sha256=manifest["datasets"][key]["sha256"])
    directory = root / "experiments/runs/phase5-initial"
    return freeze_registration(directory / "registered-inputs.json", registration)


def freeze_registration(path: Path, registration: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {**registration, "registered_at_utc": datetime.now(UTC).isoformat()}
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2)
            handle.write("\n")
    except FileExistsError:
        prior = json.loads(path.read_text(encoding="utf-8"))
        prior_inputs = {key: value for key, value in prior.items() if key != "registered_at_utc"}
        if prior_inputs != registration or not prior.get("registered_at_utc"):
            raise ValueError("Frozen registration differs. Preserve it and register a new experiment identity.") from None
        return prior
    return record


def run_registered(root: Path) -> dict:
    registration = prepare(root)
    output = root / "experiments/runs/phase5-initial"
    costs = Costs(**registration["costs_bps"])
    summaries = {}
    for item in registration["experiments"]:
        config = Config(initial_cash=registration["initial_cash"], quote_currency=registration["quote_currency"],
                        timeframe=item["timeframe"], costs=costs, gap_policy=registration["gap_policy"],
                        resource_policy=registration["resource_policy"])
        spec = Comparison(item["asset"], DEVELOPMENT, config, dataset=root / item["manifest"],
                          expected_dataset_sha256=item["sha256"])
        summaries[item["id"]] = run_comparison(spec, registration["parameters"], output / item["id"])
    return summaries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="Check data quality and register checksums without scoring")
    args = parser.parse_args()
    try:
        if args.prepare:
            prepare(ROOT)
            print("Development inputs pinned. No strategy was evaluated.")
        else:
            from .research_report import export_research

            summaries = run_registered(ROOT)
            path = export_research(summaries, ROOT / "experiments/runs/phase5-initial", ROOT / "reports/PHASE_5_INITIAL_RESEARCH.md")
            print(path)
    except (OSError, ValueError, ArithmeticError, KeyError) as exc:
        print(f"Phase 5 stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
