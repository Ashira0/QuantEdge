"""Synthetic baseline and causal indicator checks."""

import json
from math import log, sqrt
from unittest.mock import patch

import pandas as pd
import pytest

from src.backtesting.engine import Config, run_backtest
from src.data_engine.candles import Window
from src.execution.models import COST_SCENARIOS
from src.indicators.causal import (
    ExponentialMovingAverage, average_true_range, donchian_channels,
    rolling_realized_volatility, rolling_standard_deviation, rolling_z_score,
    simple_moving_average, true_range,
)
from src.strategies.baselines import Breakout, MeanReversion, Trend
from src.strategies.runner import FIXTURE_WINDOW, Comparison, run_comparison


def bars(prices, timeframe):
    return pd.DataFrame({"timestamp": pd.date_range("2021-01-01", periods=len(prices), freq=timeframe, tz="UTC"),
                         "open": prices, "high": prices, "low": prices, "close": prices, "volume": 1})


def backtest(frame, strategy, *, timeframe="1h", costs="zero"):
    return run_backtest(frame, strategy.build(), strategy_id=strategy.strategy_id, dataset_id="synthetic-unit-fixture",
                        config=Config(timeframe=timeframe, costs=COST_SCENARIOS[costs]), data_kind="synthetic")


def test_trailing_indicators_against_hand_calculations():
    values = [999, 1, 2, 3]
    assert simple_moving_average(values, 3) == 2
    assert rolling_standard_deviation(values, 3) == pytest.approx(sqrt(2 / 3))
    assert rolling_z_score(values, 3) == pytest.approx(1 / sqrt(2 / 3))
    assert rolling_standard_deviation([2, 2], 2) == 0
    assert rolling_z_score([2, 2], 2) is None
    assert true_range(12, 10, None) == 2
    assert true_range(12, 10, 7) == 5
    assert true_range(12, 10, 15) == 5
    assert average_true_range([99, 2, 5], 2) == 3.5
    assert donchian_channels([999, 12, 14], [1, 11, 10], 2) == (14, 10)
    assert rolling_realized_volatility([1, 2, 4], 2, periods_per_year=365) == pytest.approx(sqrt(365) * log(2))
    assert all(indicator([2], 2) is None for indicator in (
        simple_moving_average, rolling_standard_deviation, rolling_z_score, average_true_range,
    ))
    assert rolling_realized_volatility([1, 2], 2, periods_per_year=365) is None


def test_ema_seed_recursive_update_and_reset():
    ema = ExponentialMovingAverage(3)
    assert [ema.update(value) for value in [1, 2, 3, 5, 3]] == [None, None, 2.0, 3.5, 3.25]
    ema.reset()
    assert [ema.update(value) for value in [9, 9, 9]] == [None, None, 9.0]


SCENARIOS = [
    (Trend(2, 3), [10, 10, 10, 12, 14, 7, 6, 6], (4, 6)),
    (MeanReversion(3, -1.2, 0), [10, 11, 10, 6, 5, 10, 9], (4, 6)),
    (Breakout(2, 2, 3), [10, 10, 12, 13, 8, 7], (3, 5)),
]


@pytest.mark.parametrize(("strategy", "prices", "expected"), SCENARIOS)
@pytest.mark.parametrize("timeframe", ["1h", "4h"])
def test_exact_entry_exit_clock_and_sizing(strategy, prices, expected, timeframe):
    frame = bars(prices, timeframe)
    result = backtest(frame, strategy, timeframe=timeframe)
    assert [tx.fill.side for tx in result.ledger] == ["buy", "sell"]
    assert [tx.fill.timestamp for tx in result.ledger] == [frame.timestamp.iloc[i] for i in expected]
    assert float(result.ledger[0].balance.exposure) == pytest.approx(0.95)
    assert result.ledger[1].balance.quantity == 0 and result.performance.completed_trades == 1
    assert all(point.cash >= 0 and point.quantity >= 0 for point in result.equity)


@pytest.mark.parametrize("strategy", [Trend(2, 3), MeanReversion(3, -1.2, 0), Breakout(2, 2, 3)])
def test_flat_and_insufficient_history(strategy):
    assert not backtest(bars([10] * 12, "1h"), strategy).orders
    assert not backtest(bars([10, 30], "1h"), strategy).orders


def test_trend_and_ranging_sequences():
    trend = backtest(bars([10, 10, 10, 11, 12, 13, 14], "1h"), Trend(2, 3))
    assert [tx.fill.side for tx in trend.ledger] == ["buy"]
    range_frame = bars([10, 11] * 20, "1h")
    assert not backtest(range_frame, MeanReversion()).orders
    assert not backtest(range_frame, Breakout(2, 2)).orders


@pytest.mark.parametrize("warmup", [[16, 15, 14, 13, 20, 9], [14, 15, 16, 17, 20, 9]])
def test_ema_recovers_from_gap_without_existing_position_exit_until_new_cross(warmup):
    frame = bars([10, 10, 10, 12, 14, 14, *warmup, 8], "1h").drop(index=5)
    result = backtest(frame, Trend(2, 3))
    assert [(tx.fill.side, tx.fill.timestamp.hour) for tx in result.ledger] == [("buy", 4), ("sell", 12)]
    assert all(point.quantity > 0 for point in result.equity if 6 <= point.timestamp.hour <= 12)


def test_cancelled_ema_entry_requires_a_new_observed_crossover():
    frame = bars([10, 10, 10, 12, 13, 14, 15, 16, 17], "1h").drop(index=4)
    result = backtest(frame, Trend(2, 3))
    assert [entry.status for entry in result.orders] == ["cancelled"]
    assert not result.ledger


def test_breakout_atr_is_diagnostic_and_gap_resets_state():
    # A run through the pre-gap channel would buy early after the gap.
    frame = bars([10, 10, 10, 20, 21, 22, 23, 24], "1h").drop(index=2)
    short = Breakout(2, 2, 1)
    long = Breakout(2, 2, 5)
    first, second = backtest(frame, short), backtest(frame, long)
    assert first.ledger == second.ledger
    assert [tx.fill.timestamp for tx in first.ledger] == [frame.timestamp.loc[6]]
    diagnostics = []
    run_backtest(frame, short.build(on_atr=lambda stamp, value: diagnostics.append((stamp, value))),
                 strategy_id=short.strategy_id, dataset_id="synthetic-unit-fixture", data_kind="synthetic")
    assert len(diagnostics) == len(frame)
    assert diagnostics[2][1] == 0  # First valid bar after a gap uses high minus low.


@pytest.mark.parametrize(("strategy", "prices", "expected"), SCENARIOS)
def test_repeatability_costs_and_future_mutation(strategy, prices, expected):
    frame = bars(prices, "1h")
    first = backtest(frame, strategy)
    assert first == backtest(frame, strategy)
    priced = backtest(frame, strategy, costs="base")
    assert priced.performance.fees > 0 and priced.performance.slippage_cost > 0
    assert priced.ending_equity < first.ending_equity
    changed = frame.copy()
    fill_index = expected[0]
    changed.loc[fill_index, ["close", "high"]] = frame.loc[fill_index, "open"] + 20
    changed.loc[fill_index+1:, ["close", "high"]] *= 10
    altered = backtest(changed, strategy)
    assert altered.ledger[0].fill == first.ledger[0].fill
    assert altered.orders[0] == first.orders[0]


def test_parameter_validation_and_unavailable_z_score():
    with pytest.raises(ValueError, match="Fast"):
        Trend(3, 2)
    with pytest.raises(ValueError, match="thresholds"):
        MeanReversion(5, 0, -1)
    with pytest.raises(ValueError, match="positive integers"):
        Breakout(atr_window=True)
    # Direct transition from an undefined flat window does not count as a crossing.
    assert not backtest(bars([10, 10, 10, 10, 6, 6], "1h"), MeanReversion(3, -1.2, 0)).orders


@pytest.mark.parametrize("timeframe", ["1h", "4h"])
def test_comparison_artifacts_and_benchmarks(tmp_path, timeframe):
    comparison = Comparison("ETH/USDT", FIXTURE_WINDOW, Config(timeframe=timeframe))
    path = run_comparison(comparison, {}, tmp_path)
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["label"] == "Synthetic engineering validation only"
    assert len(record["dataset"]["window_sha256"]) == 64
    assert set(record["summary"]) == {"cash", "buy-and-hold-95", "buy-and-hold-full", "ema-crossover", "z-score", "donchian-breakout"}
    assert record["summary"]["cash"]["total_net_return"] == 0
    assert record["summary"]["buy-and-hold-95"]["mean_close_allocation"] < record["summary"]["buy-and-hold-full"]["mean_close_allocation"]
    breakout = json.loads((path.parent / "donchian-breakout.json").read_text(encoding="utf-8"))
    assert len(breakout["diagnostics"]["atr"]) + 1 == len(breakout["equity"])
    assert len(breakout["equity"]) == len(FIXTURE_WINDOW.grid(timeframe)) + 1
    before = {file.name: file.read_bytes() for file in path.parent.glob("*.json")}
    assert run_comparison(comparison, {}, tmp_path) == path
    assert before == {file.name: file.read_bytes() for file in path.parent.glob("*.json")}


def test_runner_guards_holdout_before_loading_candle_files(tmp_path):
    with pytest.raises(ValueError, match="locked"):
        Window("2025-12-31T00:00:00Z", "2026-01-01T04:00:00Z")
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"window":{"start":"2025-01-01T00:00:00Z","end":"2026-02-01T00:00:00Z"}}', encoding="utf-8")
    with patch("src.strategies.runner.load_dataset") as load, pytest.raises(ValueError, match="locked"):
        run_comparison(Comparison("BTC/USDT", FIXTURE_WINDOW, Config(), dataset=manifest), {}, tmp_path)
    load.assert_not_called()


def test_runner_rejects_unselected_parameters(tmp_path):
    comparison = Comparison("BTC/USDT", FIXTURE_WINDOW, Config(), strategy="ema-crossover")
    with pytest.raises(ValueError, match="selected"):
        run_comparison(comparison, {"z-score": {"lookback": 10}}, tmp_path)
