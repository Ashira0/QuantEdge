import numpy as np
import pandas as pd
import pytest

from src.analytics.order_flow_prediction import causal_features, daily_observations, fit, hourly_grid, pooled_intervals
from src.data_engine.order_flow import BUY, BUY_QUOTE, QUOTE, signed_imbalance, volume_quality


def hourly(periods=100):
    index = pd.date_range("2021-01-01", periods=periods, freq="h", tz="UTC")
    return pd.DataFrame({"timestamp": index, "open": 100 + np.arange(periods), "close": 101 + np.arange(periods),
                         "volume": 10, BUY: 6, "feature_eligible": True})


def test_signed_imbalance_uses_summed_volumes_and_withholds_zero():
    frame = hourly(25)
    frame.loc[:22, ["volume", BUY]] = [1, 1]
    frame.loc[23, ["volume", BUY]] = [100, 0]
    observed = causal_features(hourly_grid(frame), 24).flow.iloc[24]
    assert observed == pytest.approx((2 * 23 - 123) / 123)
    assert np.isnan(signed_imbalance(0, 0))
    assert signed_imbalance(5.000000001, 5) == 1
    with pytest.raises(ValueError, match="allowable"):
        signed_imbalance(6, 5)


def test_volume_quality_applies_trade_count_unit_and_subset_checks():
    frame = pd.DataFrame({"low": [99]*6, "high": [101]*6, "volume": [10, 10, 10, 10, 0, 10],
                          "trade_count": [10, .2, 10, 10, 0, 10], QUOTE: [1000, 1000, 1000, 1000, 0, np.nan],
                          BUY: [5, 5, 11, 5, 0, -1], BUY_QUOTE: [500, 500, 900, 300, 0, 500]})
    quality = volume_quality(frame)
    assert not quality.iloc[0].any() and not quality.iloc[4].any()
    assert quality.loc[1, "invalid_trade_count"] and quality.loc[2, "buy_exceeds_total"]
    assert quality.loc[3, "inconsistent_units"] and quality.loc[5, ["negative", "nonfinite"]].all()


def test_feature_uses_only_completed_bars_and_target_waits_one_hour():
    frame = hourly()
    spec = {"feature_hours": 24, "execution_delay_hours": 1, "forward_hours": 24, "decision_hour_utc": 0}
    outcome = daily_observations(frame, spec)
    when = frame.timestamp.iloc[24]
    assert outcome.loc[when, "target"] == pytest.approx(149 / 125 - 1)
    revised = frame.copy()
    revised.loc[24:, BUY] = 1
    revised.loc[24:, "open"] *= 2
    changed = daily_observations(revised, spec)
    pd.testing.assert_series_equal(outcome.loc[when, ["price", "flow"]], changed.loc[when, ["price", "flow"]])
    gap = daily_observations(frame.drop(index=[10, 40]), spec)
    assert np.isnan(gap.loc[when, "flow"]) and np.isnan(gap.loc[when, "target"])


def test_training_only_fit_and_scaler_ignore_boundary_label_and_future_values():
    dates = pd.date_range("2021-11-01", periods=90, freq="D", tz="UTC")
    x = np.arange(len(dates))
    sample = pd.DataFrame({"price": np.sin(x), "flow": np.cos(x), "target": .003*np.cos(x) + .001*np.sin(x),
                           "label_exit": dates + pd.Timedelta(hours=25)}, index=dates)
    cutoff = pd.Timestamp("2022-01-01", tz="UTC")
    baseline, _ = fit(sample, cutoff, .75)
    sample.loc[sample.label_exit >= cutoff, ["price", "flow", "target"]] = 999
    updated, _ = fit(sample, cutoff, .75)
    for key in baseline.coefficients:
        np.testing.assert_array_equal(baseline.coefficients[key], updated.coefficients[key])
    pd.testing.assert_series_equal(baseline.mean, updated.mean)
    assert baseline.high_residual == updated.high_residual and updated.last_exit < cutoff


def test_paired_inference_keeps_identical_errors_equal():
    calendar = {2022: np.ones((30, 2, 2)), 2023: np.full((30, 2, 2), 4.0)}
    calendar[2022][1] = np.nan
    result, = pooled_intervals(calendar, {"draws": 64, "seed": 52105, "lengths": [5]})
    assert (result["estimate"], result["lower"], result["upper"]) == (0, 0, 0)
