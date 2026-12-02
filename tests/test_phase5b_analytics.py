from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from src.analytics.benchmark_evaluation import daily_returns, equal_weight_sleeves, fit_passive_matches, revalue_hourly
from src.analytics.phase5b_diagnostics import drawdown
from src.analytics.uncertainty import block_indices, paired_intervals
from src.backtesting.engine import Config
from src.execution.models import Costs


def dates(periods, freq="D"):
    return pd.date_range("2021-01-01", periods=periods, freq=freq, tz="UTC")


def test_hourly_marks_preserve_open_execution_timing_and_gaps():
    hours = dates(5, "h")
    candles = pd.DataFrame({"timestamp": hours.delete(3), "close": [100, 110, 120, 130]})
    fills = pd.DataFrame({"timestamp": hours[[1, 4]], "cash": [10, 125], "quantity": [1, 0]})
    actual = revalue_hourly(candles, fills, 100)
    assert actual.index.tolist() == [*hours[:4], hours[-1] + pd.Timedelta(hours=1)]
    assert actual["equity"].tolist() == [100, 100, 120, 130, 125]
    assert actual["exposure"].tolist() == pytest.approx([0, 0, 110 / 120, 120 / 130, 0])
    with pytest.raises(ValueError, match="observed opening"):
        revalue_hourly(candles, fills.assign(timestamp=hours[[1, 3]]), 100)


def test_equal_initial_sleeves_retains_costs_and_drifts_without_rebalancing():
    equity = pd.DataFrame({"active": [100, 90, 180], "cash": [200, 200, 200]}, index=dates(3))
    actual = equal_weight_sleeves(equity)
    assert actual.tolist() == pytest.approx([1, .95, 1.40])
    assert daily_returns(actual).tolist() == pytest.approx([-.05, 1.40 / .95 - 1])
    with pytest.raises(ValueError, match="midnight"):
        daily_returns(actual.drop(actual.index[1]))


def test_drawdown_duration_reports_recovered_and_open_episodes():
    stats = drawdown(pd.Series([100, 80, 110, 105, 99], index=dates(5)))
    assert stats["common_drawdown"] == pytest.approx(.20)
    assert stats["peak_to_trough_days"] == 1
    assert stats["worst_recovery_days"] == stats["longest_underwater_days"] == stats["unrecovered_days"] == 2
    assert drawdown(pd.Series([100, 80, 90], index=dates(3)))["worst_recovery_days"] is None


def test_passive_match_fits_only_training_and_uses_registered_fill_costs():
    idx = dates(5)
    passive = pd.Series([-.2, .2, -.1, .1], index=idx[:4])
    exposure = pd.Series([0.4, 0.2, 0.4, 0.6], index=idx[:4])
    allocation, volatility = fit_passive_matches(passive * .5, passive, exposure, idx[4])
    assert allocation.initial_allocation == pytest.approx(.4)
    assert volatility.initial_allocation == pytest.approx(.5)
    assert fit_passive_matches(passive * 2, passive, exposure, idx[4])[1].initial_allocation == 1
    assert fit_passive_matches(passive * 0, passive, exposure, idx[4])[1].initial_allocation == 0
    with pytest.raises(ValueError, match="training window"):
        fit_passive_matches(passive, passive, exposure, idx[3])
    candles = pd.DataFrame({"timestamp": pd.date_range(idx[4], periods=3, freq="h"),
                            "open": 100, "high": 102, "low": 99, "close": 100, "volume": 10})
    config = Config(costs=Costs(fee_bps=Decimal(10), slippage_bps=Decimal(5)))
    result = allocation.run(candles, dataset_id="fixture", config=config, data_kind="synthetic")
    assert len(result.ledger) == 1
    assert result.ledger[0].fill.timestamp == candles["timestamp"].iloc[1]
    assert result.ledger[0].fill.fee > 0
    assert result.ending_equity < result.starting_equity
    with pytest.raises(ValueError, match="registered boundary"):
        allocation.run(candles.assign(timestamp=dates(3, "h")), dataset_id="fixture", config=config, data_kind="synthetic")


@pytest.mark.parametrize("method", ["moving", "stationary"])
def test_bootstrap_is_deterministic_and_preserves_pairs(method):
    index = dates(12)
    strategy = pd.Series(np.tile([.02, -.01, .025], 4), index=index)
    first = paired_intervals(strategy, strategy, method=method, length=4, draws=50)
    assert first == paired_intervals(strategy, strategy, method=method, length=4, draws=50)
    for name in ("sharpe_difference", "relative_growth", "relative_growth_family"):
        interval = first[name]
        assert (interval.estimate, interval.lower, interval.upper, interval.valid_draws) == (0, 0, 0, 50)
    positive = paired_intervals(strategy + .0002, strategy, method=method, length=4, draws=50)
    assert positive["relative_growth_family"].lower > 0
    assert positive["relative_growth_family"].lower <= positive["relative_growth"].lower
    with pytest.raises(ValueError, match="aligned contiguous"):
        paired_intervals(strategy.drop(index[1]), strategy.drop(index[1]), method=method, length=4, draws=50)


def test_moving_blocks_are_contiguous_and_nonwrapping():
    positions = block_indices(np.random.default_rng(12), "moving", 12, 5, 20)
    for offset in (0, 5):
        assert (np.diff(positions[:, offset:offset + 5], axis=1) == 1).all()
    assert ((positions >= 0) & (positions < 12)).all()


def test_stationary_blocks_allow_circular_endpoints_and_constant_sharpe_is_undefined():
    positions = block_indices(np.random.default_rng(12), "stationary", 8, 8, 500)
    assert ((positions[:, :-1] == 7) & (positions[:, 1:] == 0)).any()
    constant = pd.Series(0.0, index=dates(12))
    result = paired_intervals(constant, constant, method="stationary", length=4, draws=20)
    assert np.isnan(result["sharpe"].estimate)
    assert result["sharpe"].valid_draws == 0
