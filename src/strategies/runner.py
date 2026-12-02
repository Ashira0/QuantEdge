"""Run fixed single-window comparisons and export reproducible experiment artifacts."""

import json
import platform
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import fmean

import numpy as np
import pandas as pd

from src.backtesting.benchmarks import buy_and_hold, buy_and_hold_at, cash_only
from src.backtesting.engine import Config, run_backtest
from src.data_engine.accepted_gaps import POLICY
from src.data_engine.aggregation import aggregate_four_hour
from src.data_engine.candles import RESEARCH_START, Window
from src.data_engine.sources import sha256
from src.data_engine.storage import atomic_write, load_dataset

from .baselines import BASELINES, LONG_EXPOSURE, Breakout

ASSETS = ("BTC/USDT", "ETH/USDT")
FIXTURE_WINDOW = Window(RESEARCH_START, "2021-02-01T00:00:00Z")
VALIDATION_START = pd.Timestamp("2024-01-01T00:00:00Z")
BENCHMARKS = {"cash": cash_only, "buy-and-hold-95": buy_and_hold_at(LONG_EXPOSURE), "buy-and-hold-full": buy_and_hold}
DATASETS = {"1h": "hourly", "4h": "aggregated_4h"}
SOURCE_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Comparison:
    asset: str
    window: Window
    config: Config
    strategy: str = "all"
    dataset: Path | None = None
    native_four_hour: bool = False
    expected_dataset_sha256: str | None = None

    def __post_init__(self) -> None:
        if self.asset not in ASSETS or self.config.quote_currency != "USDT":
            raise ValueError("The approved research assets are BTC/USDT and ETH/USDT")
        if self.config.timeframe not in DATASETS:
            raise ValueError("The research runner supports 1h and 4h candles")
        self.window.grid(self.config.timeframe)
        if self.strategy != "all" and self.strategy not in BASELINES:
            raise ValueError("Unknown baseline strategy")
        if self.native_four_hour and (self.dataset is None or self.config.timeframe != "4h"):
            raise ValueError("Native four-hour candles require a historical 4h manifest")
        if self.dataset is not None and self.window.start < VALIDATION_START < self.window.end:
            raise ValueError("Historical runs must stay inside either development or validation")


def _window_metadata(window: Window) -> dict:
    return {"start": window.start.isoformat(), "end": window.end.isoformat()}


def _fixture(asset: str, timeframe: str) -> pd.DataFrame:
    stamps = FIXTURE_WINDOW.grid("1h")
    values = [1000 + (i % 96 if i // 96 % 2 == 0 else 96 - i % 96) - (85 if i % 73 == 52 else 0)
              for i in range(len(stamps))]
    scale = 10 if asset == ASSETS[0] else 1
    frame = pd.DataFrame({"timestamp": stamps, "open": [v * scale for v in values], "high": [(v + 2) * scale for v in values],
                          "low": [(v - 2) * scale for v in values], "close": [(v + 1) * scale for v in values], "volume": 1})
    return aggregate_four_hour(frame, FIXTURE_WINDOW) if timeframe == "4h" else frame


def _load(spec: Comparison) -> tuple[pd.DataFrame, dict]:
    accepted_gaps = False
    if spec.dataset is None:
        available, candles = FIXTURE_WINDOW, _fixture(spec.asset, spec.config.timeframe)
        source = {"kind": "synthetic", "id": "baseline-engineering-fixture-v1"}
    else:
        manifest = json.loads(spec.dataset.read_text(encoding="utf-8"))
        available = Window(**manifest["window"])
        if (manifest["trading_pair"], manifest["quote_currency"], manifest["exchange"]) != (spec.asset, "USDT", "Binance Spot"):
            raise ValueError("Dataset manifest does not match the approved asset and venue")
        key = "native_4h" if spec.native_four_hour else DATASETS[spec.config.timeframe]
        entry = manifest["datasets"][key]
        if entry["timeframe"] != spec.config.timeframe:
            raise ValueError("Dataset timeframe differs from the requested timeframe")
        comparison = manifest.get("four_hour_comparison")
        if key != "hourly" and comparison and (comparison["native_only"] or comparison["aggregated_only"] or any(comparison["mismatches"].values())):
            raise ValueError("Review and resolve native versus aggregated four-hour discrepancies before scoring")
        if spec.expected_dataset_sha256 is not None and spec.expected_dataset_sha256 != entry["sha256"]:
            raise ValueError("Dataset differs from the frozen registration")
        accepted_gaps = (spec.expected_dataset_sha256 is not None and manifest.get("quality_acceptance") == POLICY
                         and available == spec.window and spec.window.end <= VALIDATION_START
                         and spec.config.gap_policy == "cancel" and not spec.native_four_hour)
        candles = load_dataset(spec.dataset, key, allow_gaps=accepted_gaps, manifest=manifest)
        source = {"kind": "historical", "id": f"{key}:{entry['sha256']}", "entry": key,
                  "provider": manifest["provider"], "exchange": manifest["exchange"], "manifest": str(spec.dataset),
                  "file_sha256": entry["sha256"], "usage_restrictions": manifest["usage_restrictions"]}
        if accepted_gaps:
            source["quality_acceptance"] = POLICY
            source["missing_intervals"] = entry["missing_intervals"]
    if not available.start <= spec.window.start < spec.window.end <= available.end:
        raise ValueError("Requested window falls outside the dataset's available coverage")
    result = candles.loc[(candles.timestamp >= spec.window.start) & (candles.timestamp < spec.window.end)]
    if not accepted_gaps and not pd.DatetimeIndex(result.timestamp).equals(spec.window.grid(spec.config.timeframe)):
        raise ValueError("Comparison requires complete, aligned candle coverage")
    source["window_sha256"] = sha256(result.to_csv(index=False, lineterminator="\n").encode("utf-8"))
    return result, source


def _encode(data: dict) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, default=str, allow_nan=False) + "\n").encode("utf-8")


def _code_checksum() -> str:
    return sha256(_encode({path.relative_to(SOURCE_ROOT).as_posix(): sha256(path.read_bytes())
                           for path in sorted(SOURCE_ROOT.rglob("*.py"))}))


def _preserve_result(path: Path, data: dict) -> None:
    content = _encode(data)
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError(f"Existing experiment output differs and was preserved: {path}")
        return
    atomic_write(path, content)


def run_comparison(spec: Comparison, parameters: dict, output_root: Path) -> Path:
    selected = tuple(BASELINES) if spec.strategy == "all" else (spec.strategy,)
    if not isinstance(parameters, dict) or set(parameters) - set(selected) or any(not isinstance(p, dict) for p in parameters.values()):
        raise ValueError("Parameter JSON must map selected strategy IDs to parameter objects")
    strategies = [BASELINES[name](**parameters.get(name, {})) for name in selected]
    candles, source = _load(spec)
    metadata = {
        "schema_version": 1, "asset": spec.asset, "window": _window_metadata(spec.window), "dataset": source,
        "data_kind": source["kind"], "config": asdict(spec.config), "long_target": str(LONG_EXPOSURE),
        "strategies": {item.strategy_id: asdict(item) for item in strategies},
        "benchmarks": {"cash": "0", "buy-and-hold-95": str(LONG_EXPOSURE), "buy-and-hold-full": "1"},
        "code_sha256": _code_checksum(), "versions": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
    }
    run_id = sha256(_encode(metadata))
    directory = output_root / run_id
    callbacks = dict(BENCHMARKS)
    atr = []
    for item in strategies:
        callbacks[item.strategy_id] = (item.build(on_atr=lambda at, value: atr.append({"timestamp": at, "atr": value}))
                                       if isinstance(item, Breakout) else item.build())
    summary = {}
    for name, strategy in callbacks.items():
        result = run_backtest(candles, strategy, strategy_id=name, dataset_id=source["id"],
                              config=spec.config, data_kind=source["kind"])
        summary[name] = {**asdict(result.performance),
                         "candle_close_max_drawdown": result.performance.max_drawdown,
                         "intrabar_drawdown_lower_bound": result.intrabar_drawdown_lower_bound,
                         "starting_equity": str(result.starting_equity), "ending_equity": str(result.ending_equity),
                         "realized_pnl": str(result.equity[-1].realized_pnl),
                         "unrealized_pnl": str(result.equity[-1].unrealized_pnl),
                         "mean_close_allocation": fmean(float(point.exposure) for point in result.equity[1:])}
        artifact = asdict(result)
        if name == Breakout.strategy_id:
            artifact["diagnostics"] = {"atr": atr}
        _preserve_result(directory / f"{name}.json", artifact)
    record = {**metadata, "run_id": run_id, "summary": summary}
    if source["kind"] == "synthetic":
        record["label"] = "Synthetic engineering validation only"
    destination = directory / "summary.json"
    _preserve_result(destination, record)
    return destination
