"""Binance Vision adapter tests with generated ZIP files and mock HTTP responses."""

import io
import json
from unittest.mock import MagicMock, Mock, patch
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd
import pytest
import requests

from src.data_engine.binance_vision import HEADER, Month, load_month, parse_month, run_vision_import, verify_checksum
from src.data_engine.candles import STEPS, Window
from src.data_engine.sources import sha256
from src.data_engine.storage import load_dataset
from src.data_engine.validation import validate_candles


def archive(month, stamps=None, *, unit=None, header=False, name=None, close_offset=0):
    data = io.BytesIO()
    if unit is None:
        unit = "us" if month.year >= 2025 else "ms"
    if stamps is None:
        stamps = month.window.grid(month.interval)
    step = STEPS[month.interval]
    volume = 1 if month.interval == "1h" else 4
    lines = [",".join(HEADER)] if header else []
    for stamp in stamps:
        start = stamp.as_unit(unit).asm8.astype("int64")
        end = (stamp + step).as_unit(unit).asm8.astype("int64") - 1 + close_offset
        lines.append(f"{start},100,101,99,100,{volume},{end},{volume * 100},{volume},{volume},{volume * 100},0")
    with ZipFile(data, "w", ZIP_DEFLATED) as zip_file:
        zip_file.writestr(name or month.filename.replace(".zip", ".csv"), "\n".join(lines) + "\n")
    return data.getvalue()


def checksum(month, content):
    return f"{sha256(content)}  {month.filename}\n".encode()


def response(data):
    reply = MagicMock(status_code=200, headers={})
    reply.__enter__.return_value = reply
    reply.iter_content.return_value = iter([data])
    return reply


@pytest.mark.parametrize(("year", "unit", "header"), [(2024, "ms", False), (2025, "us", True)])
@pytest.mark.parametrize("interval", ["1h", "4h"])
def test_units_schema_and_extras(year, unit, header, interval):
    month = Month("ETHUSDT", interval, year, 1)
    data = archive(month, unit=unit, header=header)
    frame, extras = parse_month(month, data)
    assert frame.timestamp.tolist() == month.window.grid(interval).tolist()
    assert frame.volume.iloc[0] == frame.trade_count.iloc[0] == (1 if interval == "1h" else 4)
    assert extras.close_time.iloc[-1] == month.window.end - pd.Timedelta(1, unit=unit)
    assert extras.quote_asset_volume.iloc[0] == ("100" if interval == "1h" else "400")
    assert verify_checksum(month, data, checksum(month, data)) == sha256(data)


def test_boundary_and_wrong_units_fail_closed(tmp_path):
    with pytest.raises(ValueError, match="2025"):
        Month("BTCUSDT", "1h", 2026, 1)
    month = Month("BTCUSDT", "1h", 2025, 12)
    with pytest.raises(ValueError, match="outside"):
        parse_month(month, archive(month, [month.window.end]))
    with pytest.raises(ValueError, match="outside"):
        parse_month(month, archive(month, [month.window.start], unit="ms"))
    session = Mock()
    with pytest.raises(ValueError, match="month-aligned"):
        run_vision_import("BTCUSDT", tmp_path, window=Window("2025-12-02T00:00:00Z", "2026-01-01T00:00:00Z"), session=session)
    session.get.assert_not_called()


def test_corrupt_mismatched_and_unsafe_archives():
    month = Month("BTCUSDT", "4h", 2021, 1)
    with pytest.raises(ValueError, match="unsafe"):
        parse_month(month, archive(month, name="../bad.csv"))
    with pytest.raises(ValueError, match="Invalid Binance ZIP"):
        parse_month(month, b"truncated")
    with pytest.raises(ValueError, match="SHA-256"):
        verify_checksum(month, b"changed", checksum(month, b"original"))
    with pytest.raises(ValueError, match="checksum file"):
        verify_checksum(month, b"original", checksum(Month("BTCUSDT", "4h", 2021, 2), b"original"))


def test_early_source_close_is_retained_and_disqualifies_import(tmp_path):
    month = Month("BTCUSDT", "1h", 2021, 1)
    raw = tmp_path / "data" / "raw" / "binance-vision"
    raw.mkdir(parents=True)
    content = archive(month, close_offset=-1)
    (raw / month.filename).write_bytes(content)
    (raw / (month.filename + ".CHECKSUM")).write_bytes(checksum(month, content))
    path, complete = run_vision_import("BTCUSDT", tmp_path, window=month.window, include_native=False)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert not complete and manifest["datasets"]["hourly"]["status"] == "complete"
    assert len(manifest["sources"]["hourly"]["archives"][0]["early_closes"]) == 744
    with pytest.raises(ValueError, match="outside its scheduled interval"):
        parse_month(month, archive(month, [month.window.start], close_offset=1))


def test_duplicate_and_missing_rows_reach_quality_checks():
    month = Month("BTCUSDT", "1h", 2021, 1)
    stamps = month.window.grid("1h").tolist()
    stamps[1] = stamps[0]
    frame, _ = parse_month(month, archive(month, stamps))
    quality = validate_candles(frame, "1h", month.window)
    assert quality.duplicate_count == quality.missing_interval_count == 1
    assert quality.status == "invalid"


def test_download_cache_retry_and_interruption(tmp_path):
    month = Month("BTCUSDT", "1h", 2025, 1)
    data = archive(month)
    receipt = checksum(month, data)
    session = Mock()
    session.get.side_effect = [response(receipt), requests.Timeout(), requests.Timeout(), requests.Timeout()]
    with patch("src.data_engine.sources.time.sleep") as sleep, pytest.raises(requests.Timeout):
        load_month(month, tmp_path, session=session)
    assert [call.args for call in sleep.call_args_list] == [(1,), (2,)]
    assert list(tmp_path.iterdir()) == []
    session.get.side_effect = [response(receipt), response(data)]
    frame, first = load_month(month, tmp_path, session=session)
    assert [call.args[0] for call in session.get.call_args_list[-2:]] == [month.url + ".CHECKSUM", month.url]
    reused, second = load_month(month, tmp_path)
    assert first == second and first["volume_unit"] == "BTC"
    pd.testing.assert_frame_equal(frame, reused)
    (tmp_path / month.filename).write_bytes(b"corrupted cache")
    with pytest.raises(ValueError, match="SHA-256"):
        load_month(month, tmp_path)


def test_rate_limit_respects_retry_after(tmp_path):
    month = Month("ETHUSDT", "4h", 2025, 1)
    data = archive(month)
    limit = response(b"")
    limit.status_code = 429
    limit.headers["Retry-After"] = "4"
    limit.raise_for_status.side_effect = requests.HTTPError(response=limit)
    session = Mock()
    session.get.side_effect = [limit, response(checksum(month, data)), response(data)]
    with patch("src.data_engine.sources.time.sleep") as sleep:
        load_month(month, tmp_path, session=session)
    sleep.assert_called_once_with(4)


def test_offline_pipeline_and_month_boundaries(tmp_path):
    raw = tmp_path / "data" / "raw" / "binance-vision"
    raw.mkdir(parents=True)
    for interval in ("1h", "4h"):
        for year, month_no in ((2024, 12), (2025, 1)):
            month = Month("ETHUSDT", interval, year, month_no)
            data = archive(month)
            (raw / month.filename).write_bytes(data)
            (raw / f"{month.filename}.CHECKSUM").write_bytes(checksum(month, data))
    window = Window("2024-12-01T00:00:00Z", "2025-02-01T00:00:00Z")
    path, passed = run_vision_import("ETHUSDT", tmp_path, window=window)
    assert passed
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert manifest["quote_currency"] == "USDT"
    assert [row["timestamp_unit"] for row in manifest["sources"]["hourly"]["archives"]] == ["ms", "us"]
    assert len(load_dataset(path, "hourly")) == 1488
    assert len(load_dataset(path, "aggregated_4h")) == 372
