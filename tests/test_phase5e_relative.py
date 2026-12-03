from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from src.analytics.phase5e_relative import ASSETS, CANDIDATE, PRIMARY, clock_policy, fit_weights, relative_signal, weekly_observations
from src.analytics.relative_momentum_stats import paired_portfolios, predictive_intervals
from src.backtesting.multi_asset import MultiResult, run_multi_asset, synchronize
from src.execution.models import Costs


def bars(stamps, btc=None, eth=None):
    candles = {}
    for asset, prices in zip(ASSETS, (btc, eth), strict=True):
        values = [100] * len(stamps) if prices is None else prices
        candles[asset] = pd.DataFrame({"timestamp": stamps, "open": values, "close": values})
    return synchronize(candles)


def test_multi_asset_reallocation_sells_first_and_charges_both_legs():
    hourly = pd.date_range("2022-01-01", periods=4, freq="h", tz="UTC")
    targets = {hourly[1]: dict(zip(ASSETS, (.7125, .2375))), hourly[2]: dict(zip(ASSETS, (.2375, .7125)))}
    account = run_multi_asset(bars(hourly), lambda at, _: targets.get(at),
                              initial=Decimal(10000), costs=Costs())
    assert len(account.ledger) == 4
    assert [fill["side"] for fill in account.ledger] == ["buy", "buy", "sell", "buy"]
    assert [item["timestamp"] for item in account.ledger] == [hourly[1], hourly[1], hourly[2], hourly[2]]
    assert all(fill["fee"] > 0 and fill["slippage_cost"] > 0 and fill["cash_after"] >= 0 for fill in account.ledger)
    assert account.marks.iloc[-1][f"weight_{ASSETS[0]}"] == pytest.approx(.2375)
    assert account.marks.iloc[-1].exposure == pytest.approx(.95)
    assert account.marks.iloc[-1].equity == pytest.approx(10000 - sum(float(f["fee"] + f["slippage_cost"]) for f in account.ledger))
    assert account.ledger[2]["quantity"] < account.ledger[0]["quantity"]


def test_missing_synchronized_open_cancels_batch_for_both_assets():
    hourly = pd.date_range("2022-01-01", periods=5, freq="h", tz="UTC")
    btc = pd.DataFrame({"timestamp": hourly, "open": 100, "close": 100})
    eth = btc.drop(index=1)
    synchronized = synchronize(dict(zip(ASSETS, (btc, eth))))
    account = run_multi_asset(synchronized, lambda at, _: {ASSETS[0]: .95} if at == hourly[1] else None,
                              initial=Decimal(10000), costs=Costs())
    assert not account.ledger
    assert account.batch_events[0]["status"] == "cancelled-gap"
    assert hourly[2] not in account.marks.index


def test_signals_ignore_future_data_and_weekly_forward_holds_do_not_overlap():
    days = pd.date_range("2021-11-01", periods=100, freq="D", tz="UTC")
    prices = pd.DataFrame({ASSETS[0]: np.linspace(80, 120, len(days)), ASSETS[1]: 100}, index=days)
    cutoff = pd.Timestamp("2022-01-03", tz="UTC")
    past = relative_signal(prices, 30)
    prices.loc[prices.index > cutoff] *= 2
    revised = relative_signal(prices, 30)
    pd.testing.assert_series_equal(past.loc[:cutoff], revised.loc[:cutoff])
    sample = weekly_observations(prices, revised, cutoff, cutoff + pd.Timedelta(days=28), 7)
    assert len(sample) == 4
    assert sample.index.to_series().diff().dropna().eq(pd.Timedelta(days=7)).all()
    assert sample.hit.notna().all()


def test_matching_ignores_boundary_and_evaluation_marks():
    dates = pd.date_range("2021-01-01", periods=10, freq="D", tz="UTC")
    base = np.asarray([100, 110, 100, 120, 115, 114, 125, 130, 127, 129])
    frames = {CANDIDATE: pd.DataFrame({"equity": (base + 100)/2, "exposure": .50}, index=dates),
              PRIMARY: pd.DataFrame({"equity": base.astype(float), "exposure": .95}, index=dates)}
    results = {name: MultiResult(frame, [], [], [], []) for name, frame in frames.items()}
    before = fit_weights(results, dates[8], Decimal(".95"))
    for frame in frames.values():
        frame.loc[dates[8]:] *= 3
    assert before == fit_weights(results, dates[8], Decimal(".95"))


def test_daily_bootstrap_keeps_identical_paired_folds_equal():
    dates = pd.date_range("2022-01-01", periods=16, freq="D", tz="UTC")
    values = np.sin(np.arange(len(dates))) / 100
    frame = pd.DataFrame({"candidate": values, "benchmark": values}, index=dates)
    spec = {"daily_lengths": [5], "draws": 40, "seed": 52105}
    result, = paired_portfolios([frame.iloc[:8], frame.iloc[8:]], spec, family_size=2)
    assert [result[name] for name in ("relative_wealth", "wealth_lower", "wealth_upper", "sharpe_delta")] == [0, 0, 0, 0]


def test_missing_initial_momentum_waits_for_the_weekly_clock():
    timestamps = pd.date_range("2022-01-08 01:00", periods=3, freq="D", tz="UTC")
    calls = []

    def missing_weights(stamp):
        calls.append(stamp)

    decide = clock_policy(missing_weights, recurring=True, retry_initial=False)
    assert decide(timestamps[0], False) is None
    assert decide(timestamps[1], False) is None
    assert decide(timestamps[2].floor("D"), False) is None
    assert calls == [timestamps[0], timestamps[2].floor("D")]


def test_rank_correlation_uses_only_common_observations():
    weekly = pd.DataFrame({"signal": [1, 2, 3, 4], "forward_spread": [1, np.nan, 2, 3],
                           "signed_return": [1, np.nan, 2, 3], "hit": [1, np.nan, 1, 1]})
    config = {"weekly_lengths": [2], "seed": 52105, "draws": 40}
    result, = predictive_intervals([weekly], config)
    assert result["observed"] == 3 and result["btc_leads"] == 3
    assert result["spearman"] == pytest.approx(1)
