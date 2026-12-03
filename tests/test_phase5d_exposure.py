from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from src.analytics.phase5d_exposure import daily_targets, exposure_callback
from src.backtesting.engine import run_backtest

SCHEDULE = {"weekday": 0, "hour_utc": 0, "allocation_band": .05}


@pytest.mark.parametrize("parameters", [
    {"rule": "trend", "lookback": 4, "above": .95, "below": .25},
    {"rule": "volatility", "lookback": 4, "target": .25, "cap": .95},
])
def test_targets_are_causal_and_do_not_bridge_missing_daily_marks(parameters):
    dates = pd.date_range("2021-01-01", periods=14, freq="D", tz="UTC")
    closes = pd.Series(100 + np.arange(14, dtype=float) ** 1.5, index=dates)
    original = daily_targets(closes, parameters)
    closes.loc[dates[10]:] *= 2
    closes.loc[dates[10]] = np.nan
    changed = daily_targets(closes, parameters)
    assert {stamp: weight for stamp, weight in original.items() if stamp < dates[10]} == {
        stamp: weight for stamp, weight in changed.items() if stamp < dates[10]}
    assert dates[9] in changed
    assert dates[10] not in changed and dates[13] not in changed


def test_weekly_rule_uses_available_close_and_applies_band():
    params = {"rule": "trend"}
    first = pd.Timestamp("2023-01-01 01:00", tz="UTC")
    monday = pd.Timestamp("2023-01-02", tz="UTC")
    callback = exposure_callback(params, {first.floor("D"): .25, monday: .95}, SCHEDULE)

    def context(stamp, exposure):
        return SimpleNamespace(position=SimpleNamespace(timestamp=stamp, exposure=exposure))

    assert float(callback(context(first, 0)).amount) == .25
    assert callback(context(first + pd.Timedelta(hours=1), 0)) is None
    assert float(callback(context(monday, .25)).amount) == .95
    next_callback = exposure_callback(params, {monday: .95}, SCHEDULE)
    assert next_callback(context(monday, .92)) is None


def test_rebalancing_uses_simulated_cash_inventory_and_fees():
    timestamps = pd.date_range("2023-01-01", periods=27, freq="h", tz="UTC")
    prices = np.where(timestamps.hour == 0, 150, 100)
    bars = pd.DataFrame({"timestamp": timestamps, "open": prices, "high": prices, "low": prices,
                         "close": prices, "volume": 1})
    targets = {timestamps[0]: .25, timestamps[24]: .95}
    result = run_backtest(bars, exposure_callback({"rule": "trend"}, targets, SCHEDULE),
                          strategy_id="fixture", dataset_id="fixture", data_kind="synthetic")
    assert [item.fill.timestamp for item in result.ledger] == [timestamps[1], timestamps[24]]
    assert all(item.fill.fee > 0 and item.balance.cash >= 0 for item in result.ledger)
