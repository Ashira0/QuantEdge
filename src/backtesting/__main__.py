"""Run a synthetic engineering example from the repository root."""

from dataclasses import asdict
import json

import pandas as pd

from src.execution.models import Costs, Signal

from .engine import Config, run_backtest


def main() -> None:
    data = pd.DataFrame({
        "timestamp": pd.date_range("2021-01-01", periods=3, freq="h", tz="UTC"),
        "open": [39500, 40000, 44000], "high": [39500, 40000, 44000],
        "low": [39500, 40000, 44000], "close": [39500, 40000, 44000], "volume": [1, 1, 1],
    })
    signals = {data.timestamp[0]: Signal("quantity", "0.1", "buy"), data.timestamp[1]: Signal("quantity", "0.1", "sell")}
    result = run_backtest(data, lambda context: signals.get(context.candle.timestamp), strategy_id="scripted-fixture",
                          dataset_id="synthetic-three-hour-v1", config=Config(costs=Costs(10, 0)), data_kind="synthetic")
    print(json.dumps(asdict(result), default=str, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
