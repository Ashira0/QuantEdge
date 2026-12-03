from hashlib import sha256
import json

import numpy as np
import pandas as pd
import pytest

from src.analytics.phase6b_funding import cumulative_funding, fit_funding, observations
from src.data_engine.binance_funding import END, SPLICE, checksum_for, funding_stamp, parse_api, rate


def realized_fixture():
    slots = pd.date_range("2021-01-01", periods=12, freq="8h", tz="UTC")
    return pd.DataFrame({"nominal_slot_utc": slots, "settlement_utc": slots + pd.Timedelta(seconds=2),
                         "funding_rate": .001, "audit_interval_hours": 8})


def test_publisher_checksum_has_scope_and_accepts_blank_lines():
    data = b"test zip"
    expected = sha256(data).hexdigest()
    receipt = f"{expected}  month.zip\r\n\r\n".encode()
    assert checksum_for("month.zip", data, receipt) == expected
    with pytest.raises(ValueError, match="checksum"):
        checksum_for("different.zip", data, receipt)


@pytest.mark.parametrize("amount", ["NaN", "Inf", ".051"])
def test_bad_rates_rejected(amount):
    with pytest.raises(ValueError, match="large"):
        rate(amount)


def test_api_bounds_symbols_and_units():
    def record(stamp, name="BTCUSDT"):
        return {"symbol": name, "fundingTime": stamp.value // 1_000_000, "fundingRate": ".001"}

    rows = parse_api("BTCUSDT", json.dumps([record(SPLICE)]))
    assert rows[0] == (SPLICE, .001, None, "funding-history-api")
    for unavailable in (record(END), record(SPLICE, "ETHUSDT")):
        with pytest.raises(ValueError, match="unexpected"):
            parse_api("BTCUSDT", json.dumps([unavailable]))
    with pytest.raises(ValueError, match="millisecond"):
        funding_stamp(1_700_000_000)
    with pytest.raises(ValueError, match="duplicated"):
        parse_api("BTCUSDT", json.dumps([record(SPLICE), record(SPLICE)]))


def test_funding_actual_publication_delay_and_gap():
    frame = realized_fixture()
    instant = pd.Timestamp("2021-01-02 02:00:00", tz="UTC")
    exact = instant + pd.Timedelta(seconds=2)
    window, delay = pd.Timedelta(hours=24), pd.Timedelta(hours=2)
    frame.loc[3, "funding_rate"] = .01
    decisions = pd.DatetimeIndex([instant, exact])
    predicted = cumulative_funding(frame, decisions, window, delay)
    assert predicted.iloc[0] == pytest.approx(.003)
    assert predicted.iloc[1] == pytest.approx(.012)
    assert np.isnan(cumulative_funding(frame.drop(index=2), decisions, window, delay).iloc[1])
    frame.loc[frame.settlement_utc > exact, "funding_rate"] = .02
    pd.testing.assert_series_equal(predicted, cumulative_funding(frame, decisions, window, delay))


def test_spot_label_starts_at_next_available_registered_open():
    stamps = pd.date_range("2021-01-01", periods=97, freq="h", tz="UTC")
    spot = pd.DataFrame({"timestamp": stamps, "open": np.arange(100, 197), "close": np.arange(101, 198)})
    spec = {"feature_hours": 24, "forward_hours": 24, "observation_delay_hours": 2,
            "execution_delay_hours": 1, "decision_hour_utc": 3}
    decision = stamps[27]
    frame = realized_fixture()
    scores = observations(spot, frame, spec)
    assert scores.loc[decision, "target"] == pytest.approx(152/128 - 1)
    assert scores.loc[decision, "label_exit"] == stamps[52]
    assert pd.isna(observations(spot.drop(index=45), frame, spec).loc[decision, "target"])


def test_regression_and_tail_threshold_use_only_closed_training_labels():
    dates = pd.date_range("2021-11-01", periods=90, freq="D", tz="UTC")
    k = np.arange(len(dates))
    frame = pd.DataFrame({"price": np.sin(k), "flow": np.cos(k), "target": -np.cos(k)/100,
                          "label_exit": dates + pd.Timedelta(hours=25)}, index=dates)
    cutoff = pd.Timestamp("2022-01-01", tz="UTC")
    baseline, _, low = fit_funding(frame, cutoff, [.25, .75])
    frame.loc[frame.label_exit >= cutoff, ["price", "flow", "target"]] = 999
    changed, _, revised_low = fit_funding(frame, cutoff, [.25, .75])
    np.testing.assert_array_equal(baseline.coefficients["combined"], changed.coefficients["combined"])
    assert low == revised_low and baseline.high_residual == changed.high_residual and changed.last_exit < cutoff
