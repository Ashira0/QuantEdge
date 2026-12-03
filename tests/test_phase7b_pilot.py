from hashlib import sha256

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

from src.data_engine.binance_funding import END, START, audit, checksum_for
from src.data_engine.order_flow import BUY, BUY_QUOTE, QUOTE
from src.data_engine.pilot_download import selected_objects
from src.data_engine.pilot_identity import DAY, HOUR, eligibility, identities
from src.data_engine.pilot_quality import BASE_SCHEMA, inspect_market, reconciliation, write_partition

THRESHOLDS = {"listing_age_days": 90, "feature_days": 60, "min_valid_daily": 29, "liquidity_days": 30,
              "hourly_coverage": .99, "min_median_quote": 5e6}
NO_EVENTS = {"events": []}


def raw(stamps, step):
    count = 24 if step == DAY else 1
    return pd.DataFrame({"timestamp": stamps, "close_time": stamps + step - pd.Timedelta(milliseconds=1),
                         "open": 100., "close": 100., "high": 100., "low": 100., "volume": 3000.*count,
                         QUOTE: 300000.*count, BUY: 1500.*count, BUY_QUOTE: 150000.*count, "trade_count": 10*count})


def fixture(days=110):
    start = pd.Timestamp("2021-01-01", tz="UTC")
    daily = raw(pd.date_range(start, periods=days, freq=DAY), DAY)
    hourly = raw(pd.date_range(start, periods=days*24, freq=HOUR), HOUR)
    h, _ = inspect_market(hourly, "TESTUSDT", "1h", NO_EVENTS)
    d, _ = inspect_market(daily, "TESTUSDT", "1d", NO_EVENTS)
    return h, d


def test_recycled_symbol_and_migration_stay_separate():
    times = pd.to_datetime(["2021-01-01", "2022-05-20", "2022-06-01"], utc=True)
    assert len(set(identities("LUNAUSDT", times))) == 3
    assert identities("BTTUSDT", times)[0] != identities("BTTCUSDT", times)[0]
    h, d = fixture()
    assert not eligibility("LUNAUSDT", h, d, d.timestamp.iloc[90:95], NO_EVENTS, THRESHOLDS).new_allocation_eligible.any()


def test_eligibility_age_liquidity_future_mutation_and_missing_bars():
    h, d = fixture()
    dates = pd.DatetimeIndex(d.timestamp.iloc[[89, 90, 105]])
    first = eligibility("TESTUSDT", h, d, dates, NO_EVENTS, THRESHOLDS)
    assert first.new_allocation_eligible.tolist() == [False, True, True]
    decision = dates[1]
    revised = d.copy()
    revised.loc[revised.timestamp >= decision, QUOTE] = 0
    pd.testing.assert_frame_equal(first.iloc[:2], eligibility("TESTUSDT", h, revised, dates, NO_EVENTS, THRESHOLDS).iloc[:2])
    reduced = d.copy()
    reduced.loc[reduced.timestamp < decision, QUOTE] = 100
    assert "quote_turnover" in eligibility("TESTUSDT", h, reduced, [decision], NO_EVENTS, THRESHOLDS).reasons.iat[0]
    missing = h.drop(index=h.index[h.timestamp.between(decision - DAY, decision - HOUR)])
    result = eligibility("TESTUSDT", missing, d, [decision], NO_EVENTS, THRESHOLDS).iloc[0]
    assert "hourly_coverage" in result.reasons and "recent_hourly_observation" in result.reasons


def test_announced_delisting_transitions_without_hindsight():
    h, d = fixture()
    dates = pd.DatetimeIndex(d.timestamp.iloc[[99, 100, 105]])
    evidence = {"events": [{"symbols": ["TESTUSDT"], "event": "delisting",
                            "published_date_utc": dates[0].date().isoformat(), "effective_utc": dates[-1].isoformat()}]}
    result = eligibility("TESTUSDT", h, d, dates, evidence, THRESHOLDS)
    assert result.status.tolist() == ["observed_history_only", "exit_only", "ceased"]
    assert result.new_allocation_eligible.tolist() == [True, False, False]
    suspension = {"events": [{"symbols": ["TESTUSDT"], "event": "spot_suspension",
                              "published_date_utc": dates[0].date().isoformat(), "effective_utc": dates[1].isoformat(),
                              "resume_utc": dates[-1].isoformat()}]}
    suspended = eligibility("TESTUSDT", h, d, dates, suspension, THRESHOLDS)
    assert suspended.status.tolist() == ["observed_history_only", "suspended", "observed_history_only"]


def test_parquet_roundtrip_daily_aggregation_and_schema(tmp_path):
    h, d = fixture(2)
    stats, exceptions = reconciliation(h, d)
    assert stats["fully_matching"] == 2 and exceptions.empty
    d.loc[0, BUY] += 1
    stats, exceptions = reconciliation(h, d)
    assert stats["mismatch_taker_buy_base_asset_volume"] == 1
    assert exceptions.fields.iat[0] == BUY
    file = tmp_path / "data.parquet"
    assert write_partition(d, file) == 2
    assert pq.ParquetFile(file).schema_arrow.equals(BASE_SCHEMA, check_metadata=False)
    assert pq.read_table(file)["trade_count"].to_pylist() == [240, 240]
    with pytest.raises(FileExistsError):
        write_partition(d, file)


def test_conflicting_duplicates_and_bad_auxiliary_quarantined():
    clock = pd.date_range("2021-01-01", periods=3, freq=HOUR, tz="UTC")
    frame = raw(clock.insert(1, clock[0]), HOUR)
    frame.loc[1, "close"] = 110
    frame.loc[2, BUY] = np.inf
    checked, stats = inspect_market(frame, "TESTUSDT", "1h", NO_EVENTS)
    assert stats["conflicting_duplicate"] == 2 and stats["nonfinite"] == 1
    assert checked.usable.tolist() == [False, False, False, True]


def test_acquisition_checksum_and_window_bounds():
    data = b"fixture"
    receipt = f"{sha256(data).hexdigest()}  file.zip".encode()
    assert checksum_for("file.zip", data, receipt) == sha256(data).hexdigest()
    with pytest.raises(ValueError, match="checksum"):
        checksum_for("file.zip", b"corrupt", receipt)
    spec = {"start": "2021-01-01", "end_exclusive": "2024-01-01", "symbols": ["TESTUSDT"], "funding_symbols": []}
    catalog = {"historical": {"TESTUSDT": {"1h": {"objects": [{"month": "2024-01", "publisher_checksum_key_present": True}]},
                                         "1d": {"objects": []}}}}
    with pytest.raises(ValueError, match="Out-of-window"):
        list(selected_objects(catalog, spec))


def test_relisting_resets_observed_age_in_the_new_episode():
    h, d = fixture()
    restart = d.timestamp.iloc[93]
    notice = {"symbols": ["TESTUSDT"], "event": "relisting", "effective_utc": restart.isoformat(),
              "published_date_utc": d.timestamp.iloc[92].date().isoformat()}
    evidence = {"events": [notice]}
    for frame in (h, d):
        frame["instrument_id"] = identities("TESTUSDT", pd.DatetimeIndex(frame.timestamp), evidence)
    decisions = pd.DatetimeIndex(d.timestamp.iloc[[92, 94]])
    result = eligibility("TESTUSDT", h, d, decisions, evidence, THRESHOLDS)
    assert result.new_allocation_eligible.tolist() == [True, False]
    assert result.observed_age_days.tolist() == [92, 1]
    assert "feature_history" in result.reasons.iat[1]


def test_funding_gap_is_reported_without_filling_and_legacy_audit_is_strict():
    slots = pd.date_range(START, END, freq="8h", inclusive="left")
    records = [(stamp, 0.0001, 8, "fixture") for stamp in slots.delete(100)]
    with pytest.raises(ValueError, match="cadence mismatch"):
        audit(records, "TESTUSDT")
    frame, result = audit(records, "TESTUSDT", allow_missing=True)
    assert result["missing_nominal_slots"] == [slots[100].isoformat()]
    assert len(frame) == len(slots) - 1
