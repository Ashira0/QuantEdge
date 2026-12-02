"""Synthetic fixtures only. These tests make no live market-data requests."""

import json
from unittest.mock import MagicMock, Mock, patch

import pandas as pd
import pytest
import requests

from src.data_engine.aggregation import aggregate_four_hour, compare_four_hour
from src.data_engine.candles import Window
from src.data_engine.pipeline import run_import
from src.data_engine.sources import download_csv, parse_csv, sha256
from src.data_engine.storage import load_dataset
from src.data_engine.validation import validate_candles

WINDOW = Window("2021-01-01T00:00:00Z", "2021-01-01T04:00:00Z")
URL = "https://example.invalid/synthetic.csv"
HOURLY = b"""1609459200,100,104,99,102,0.1,1
1609462800,102,105,98,103,0.2,2
1609466400,103,107,102,104,0.3,3
1609470000,104,106,103,105,0.4,4
"""
NATIVE = b"1609459200,100,107,98,105,1,10\n"


@pytest.fixture
def hourly():
    return parse_csv(HOURLY, "kraken-ohlcvt", WINDOW)


def test_normalize_epoch_and_offset(hourly):
    assert str(hourly.timestamp.dtype) == "datetime64[ns, UTC]"
    assert hourly.timestamp.tolist() == list(WINDOW.grid("1h"))
    text = b"timestamp,open,high,low,close,volume\n2020-12-31T19:00:00-05:00,1,2,1,2,1\n"
    assert parse_csv(text, "standard", WINDOW).timestamp.iloc[0] == WINDOW.start
    with pytest.raises(ValueError, match="explicit timezone"):
        parse_csv(text.replace(b"-05:00", b""), "standard", WINDOW)


def test_theoretical_coverage():
    assert len(Window().grid("1h")) == 43_824
    assert len(Window().grid("4h")) == 10_956


def test_schema_validation(hourly):
    with pytest.raises(ValueError, match="columns"):
        validate_candles(hourly.drop(columns="volume"), "1h", WINDOW)
    with pytest.raises(ValueError, match="number of fields"):
        parse_csv(b"1609459200,1,2,1,2,1,1,extra\n", "kraken-ohlcvt", WINDOW)


@pytest.mark.parametrize(("field", "value", "property_name"), [
    ("high", 95, "invalid_ohlc_rows"), ("low", 103, "invalid_ohlc_rows"),
    ("open", 0, "nonpositive_price_rows"), ("volume", -0.1, "negative_volume_rows"),
    ("volume", float("inf"), "nonfinite_rows"), ("close", float("nan"), "nonfinite_rows"),
    ("trade_count", 1.5, "invalid_trade_count_rows"),
])
def test_invalid_values(hourly, field, value, property_name):
    hourly.loc[0, field] = value
    result = validate_candles(hourly, "1h", WINDOW)
    assert getattr(result, property_name) == 1
    assert result.invalid_rows == 1
    assert result.status == "invalid"


def test_order_and_alignment(hourly):
    assert validate_candles(hourly.iloc[::-1], "1h", WINDOW).out_of_order
    hourly.loc[0, "timestamp"] += pd.Timedelta(minutes=30)
    result = validate_candles(hourly, "1h", WINDOW)
    assert result.misaligned_rows == result.invalid_rows == result.missing_interval_count == 1


def test_duplicates_and_conflicts(hourly):
    repeated = hourly.iloc[[0]]
    conflict = repeated.assign(volume=100)
    result = validate_candles(pd.concat([repeated, conflict, hourly]), "1h", WINDOW)
    assert result.duplicate_count == 2
    assert result.conflicting_duplicate_timestamps == 1
    assert not result.out_of_order
    assert validate_candles(pd.concat([repeated, hourly]), "1h", WINDOW).conflicting_duplicate_timestamps == 0


def test_missing_intervals(hourly):
    result = validate_candles(hourly.iloc[1:3], "1h", WINDOW, documented_no_trade=frozenset({WINDOW.start}))
    assert result.missing_intervals == (WINDOW.start.isoformat(), hourly.timestamp.iloc[-1].isoformat())
    assert result.documented_no_trade_intervals == (WINDOW.start.isoformat(),)
    assert result.status == "incomplete"
    with pytest.raises(ValueError, match="must match"):
        validate_candles(hourly, "1h", WINDOW, documented_no_trade=frozenset({WINDOW.start}))


def test_aggregation_and_native_comparison(hourly):
    aggregated = aggregate_four_hour(hourly, WINDOW)
    assert aggregated.iloc[0].tolist() == [WINDOW.start, 100, 107, 98, 105, 1, 10]
    native = parse_csv(NATIVE, "kraken-ohlcvt", WINDOW)
    comparison = compare_four_hour(native, aggregated)
    assert comparison["shared_intervals"] == 1
    assert not any(comparison["mismatches"].values())
    native.loc[0, "close"] += 1
    assert compare_four_hour(native, aggregated)["mismatches"]["close"] == [WINDOW.start.isoformat()]
    assert aggregate_four_hour(hourly.drop(index=2), WINDOW).empty
    assert aggregate_four_hour(hourly.iloc[:0], WINDOW).empty


def test_holdout_boundary(hourly):
    with pytest.raises(ValueError, match="locked"):
        Window("2025-12-31T20:00:00Z", "2026-01-01T04:00:00Z")
    with patch("src.data_engine.sources.numeric_value") as convert, pytest.raises(ValueError, match="outside"):
        parse_csv(HOURLY + b"1767225600,unused,unused,unused,unused,unused,unused\n", "kraken-ohlcvt", Window())
    convert.assert_not_called()
    hourly.loc[3, "timestamp"] = Window().end
    with pytest.raises(ValueError, match="outside"):
        validate_candles(hourly, "1h", Window())


def response(status=200, headers=None, chunks=(HOURLY,)):
    reply = MagicMock(status_code=status, headers=headers or {})
    reply.__enter__.return_value = reply
    reply.iter_content.return_value = iter(chunks)
    if status >= 400:
        reply.raise_for_status.side_effect = requests.HTTPError(response=reply)
    return reply


def test_retry_behaviour():
    session = Mock()
    session.get.side_effect = [requests.Timeout(), response(429, {"Retry-After": "7"}), response()]
    with patch("src.data_engine.sources.time.sleep") as sleep:
        assert download_csv(session, URL) == HOURLY
    assert [call.args for call in sleep.call_args_list] == [(1,), (7,)]
    assert session.get.call_count == 3
    session.get.assert_called_with(URL, timeout=(5, 30), stream=True, allow_redirects=False)


def test_failed_and_interrupted_requests():
    session = Mock()
    session.get.return_value = response(403)
    with patch("src.data_engine.sources.time.sleep") as sleep, pytest.raises(requests.HTTPError):
        download_csv(session, URL)
    sleep.assert_not_called()
    assert session.get.call_count == 1
    session.reset_mock()
    interrupted = response()
    interrupted.iter_content.side_effect = requests.exceptions.ChunkedEncodingError()
    session.get.side_effect = [interrupted, response(503), response(503)]
    with patch("src.data_engine.sources.time.sleep") as sleep, pytest.raises(requests.HTTPError):
        download_csv(session, URL)
    assert [call.args for call in sleep.call_args_list] == [(1,), (2,)]


@pytest.mark.parametrize(("reply", "message"), [
    (response(302), "without redirects"),
    (response(headers={"Content-Length": str(33 * 1024 * 1024)}), "32 MiB"),
])
def test_download_rejects_redirects_and_large_files(reply, message):
    session = Mock()
    session.get.return_value = reply
    with pytest.raises(ValueError, match=message):
        download_csv(session, URL)
    reply.iter_content.assert_not_called()


def import_spec(hourly_bytes=HOURLY):
    return {
        "provider": "Synthetic", "exchange": "Synthetic", "trading_pair": "BTC/USD",
        "window": {"start": WINDOW.start.isoformat(), "end": WINDOW.end.isoformat()},
        "usage_restrictions": ["Synthetic test fixture"],
        "hourly": {"url": URL, "format": "kraken-ohlcvt", "sha256": sha256(hourly_bytes),
                   "acquisition_timestamp": "2025-12-31T00:00:00Z"},
    }


def test_reproducible_import_and_loading(tmp_path, hourly):
    spec = import_spec()
    spec["hourly"].pop("acquisition_timestamp")
    spec["native_4h"] = {**spec["hourly"], "sha256": sha256(NATIVE)}
    session = Mock()
    session.get.side_effect = [response(), response(chunks=(NATIVE,))]
    path, passed = run_import(spec, tmp_path, session)
    assert passed
    original = path.read_bytes()
    manifest = json.loads(original)
    assert manifest["quote_currency"] == "USD"
    assert manifest["sources"]["hourly"]["acquisition_timestamp"].endswith("+00:00")
    assert manifest["four_hour_comparison"]["shared_intervals"] == 1
    assert (tmp_path / "data" / "raw" / f"{sha256(HOURLY)}.csv").read_bytes() == HOURLY
    pd.testing.assert_frame_equal(load_dataset(path, "hourly"), hourly.astype({"trade_count": "int64"}))
    assert len(load_dataset(path, "aggregated_4h")) == 1
    assert run_import(spec, tmp_path, session) == (path, True)
    assert session.get.call_count == 2
    assert path.read_bytes() == original
    (path.parent / manifest["datasets"]["hourly"]["file"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        load_dataset(path, "hourly")


def test_local_source_and_checksum(tmp_path):
    file = tmp_path / "source.csv"
    file.write_bytes(HOURLY)
    spec = import_spec()
    spec["hourly"]["path"] = str(file)
    session = Mock()
    with pytest.raises(ValueError, match="checksum"):
        file.write_bytes(b"incomplete transfer")
        run_import(spec, tmp_path, session)
    assert not (tmp_path / "data").exists()
    file.write_bytes(HOURLY)
    path, passed = run_import(spec, tmp_path, session)
    assert passed
    assert json.loads(path.read_bytes())["sources"]["hourly"]["acquisition_timestamp"] == "2025-12-31T00:00:00+00:00"
    session.get.assert_not_called()


def test_incomplete_import_requires_explicit_loading(tmp_path):
    sample = HOURLY.splitlines(keepends=True)[0]
    session = Mock()
    session.get.return_value = response(chunks=(sample,))
    path, passed = run_import(import_spec(sample), tmp_path, session)
    assert not passed
    with pytest.raises(ValueError, match="incomplete"):
        load_dataset(path, "hourly")
    assert len(load_dataset(path, "hourly", allow_gaps=True)) == 1
    assert load_dataset(path, "aggregated_4h", allow_gaps=True).empty


def test_invalid_input_is_reported_without_publishing(tmp_path):
    sample = HOURLY + HOURLY.splitlines(keepends=True)[0]
    session = Mock()
    session.get.return_value = response(chunks=(sample,))
    path, passed = run_import(import_spec(sample), tmp_path, session)
    assert not passed and not path.exists()
    report = next((tmp_path / "reports" / "data_quality").glob("*.json"))
    assert json.loads(report.read_text(encoding="utf-8"))["datasets"]["hourly"]["duplicate_count"] == 1


def test_failed_holdout_import_writes_no_artifact(tmp_path):
    sample = b"1767225600,unused,unused,unused,unused,unused,unused\n"
    session = Mock()
    session.get.return_value = response(chunks=(sample,))
    with pytest.raises(ValueError, match="outside"):
        run_import(import_spec(sample), tmp_path, session)
    assert list(tmp_path.iterdir()) == []
