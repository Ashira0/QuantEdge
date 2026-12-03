from decimal import Decimal
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from src.analytics.phase5f_time_series import momentum, momentum_policy, prediction_samples, weekly_inference


def test_momentum_uses_exact_completed_daily_endpoints_only():
    dates = pd.date_range("2021-01-01", periods=201, freq="D", tz="UTC")
    close = pd.Series(100 + np.arange(len(dates)), index=dates)
    cutoff = dates[190]
    expected = momentum(close, 180)
    assert expected.loc[dates[180]] == pytest.approx(np.log(2.8))
    close.loc[dates > cutoff] *= 10
    actual = momentum(close, 180)
    pd.testing.assert_series_equal(actual.loc[:cutoff], expected.loc[:cutoff])
    close.loc[dates[0]] = np.nan
    assert np.isnan(momentum(close, 180).loc[dates[180]])
    sample = prediction_samples(close, actual, dates[175], dates[200], 7)
    assert sample.index.to_series().diff().dropna().eq(pd.Timedelta(days=7)).all()


def test_momentum_policy_enters_exits_and_waits_for_weekly_with_missing_inputs():
    saturday = pd.Timestamp("2022-01-01", tz="UTC")
    monday = saturday + pd.Timedelta(days=2)
    following = monday + pd.Timedelta(days=7)
    missing = following + pd.Timedelta(days=7)
    policy = momentum_policy({monday: .3, following: 0.0}, Decimal(".95"))

    def mark(timestamp, quantity):
        return SimpleNamespace(position=SimpleNamespace(timestamp=timestamp, quantity=quantity))

    assert policy(mark(saturday + pd.Timedelta(hours=1), 0)) is None
    assert policy(mark(saturday + pd.Timedelta(days=1), 0)) is None
    assert policy(mark(monday, 0)).amount == Decimal(".95")
    assert policy(mark(following, 1)).amount == 0
    assert policy(mark(missing, 1)) is None


def test_prediction_uses_within_asset_contrasts_and_synchronized_weeks():
    weeks = pd.date_range("2022-01-03", periods=8, freq="W-MON", tz="UTC")
    a = pd.DataFrame({"signal": [-1, 1] * 4, "forward": [.02, .03] * 4}, index=weeks)
    b = pd.DataFrame({"signal": [-1, 1] * 4, "forward": [-.03, -.01] * 4}, index=weeks)
    summary = weekly_inference({"BTC": {"2022": a}, "ETH": {"2022": b}},
                               {"weekly_lengths": [2], "seed": 52105, "draws": 100})
    rows = summary[summary.period == "pooled"].set_index("asset")
    assert rows.loc["BTC", "constant_accuracy"] == rows.loc["ETH", "constant_accuracy"] == 1
    assert rows.loc["BTC", "accuracy"] == rows.loc["ETH", "accuracy"] == .5
    assert rows.loc["equal-asset", "contrast"] == pytest.approx(.015)
