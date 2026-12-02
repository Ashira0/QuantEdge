"""Check Phase 5 preflight and calendar reporting with small fixtures."""

import pandas as pd
import pytest

from src.data_engine.accepted_gaps import accept_source, exclude_early_closes, write_accepted_snapshot
from src.data_engine.candles import Window
from src.data_engine.storage import load_dataset
from src.strategies.initial_research import EXPECTED, freeze_registration, require_complete_archive
from src.strategies.research_report import annual_calendar_returns
from src.strategies.runner import _preserve_result


def complete_manifest() -> dict:
    return {
        "provider": "Binance Vision", "exchange": "Binance Spot", "trading_pair": "BTC/USDT",
        "window": {"start": Window().start.isoformat(), "end": Window().end.isoformat()},
        "datasets": {name: {"status": "complete", "row_count": count, "sha256": "synthetic"} for name, count in EXPECTED.items()},
        "sources": {name: {"archives": [{"early_closes": []} for _ in range(60)]} for name in ("hourly", "native_4h")},
        "four_hour_comparison": {"shared_intervals": EXPECTED["native_4h"], "native_only": [], "aggregated_only": [], "mismatches": {}},
    }


@pytest.mark.parametrize("issue", ["missing", "early_close", "native_disagreement"])
def test_research_gate_rejects_unresolved_quality(issue):
    manifest = complete_manifest()
    require_complete_archive(manifest, "BTC/USDT")
    if issue == "missing":
        manifest["datasets"]["hourly"]["status"] = "incomplete"
    elif issue == "early_close":
        manifest["sources"]["hourly"]["archives"][0]["early_closes"].append({"open": "synthetic"})
    else:
        manifest["four_hour_comparison"]["mismatches"]["volume"] = ["synthetic"]
    with pytest.raises(ValueError):
        require_complete_archive(manifest, "BTC/USDT")


def test_year_return_exact_boundaries_with_missing_year():
    indices = pd.to_datetime(["2021-01-01", "2022-01-01", "2023-01-02", "2024-01-01"], utc=True)
    returns = annual_calendar_returns(pd.Series([100, 120, 90, 96], index=indices))
    assert returns[2021] == pytest.approx(0.2)
    assert returns[2022] is None and returns[2023] is None


def test_frozen_registration_preserves_timestamp_and_rejects_changes(tmp_path):
    path = tmp_path / "registration.json"
    state = {"id": "EXP-001", "code": "version-a", "data": "snapshot-a"}
    first = freeze_registration(path, state)
    before = path.read_bytes()
    assert freeze_registration(path, state) == first
    with pytest.raises(ValueError, match="new experiment identity"):
        freeze_registration(path, {**state, "code": "version-b"})
    assert path.read_bytes() == before


def test_conflicting_result_cannot_replace_prior_output(tmp_path):
    path = tmp_path / "result.json"
    _preserve_result(path, {"status": "unsuccessful"})
    before = path.read_bytes()
    _preserve_result(path, {"status": "unsuccessful"})
    with pytest.raises(ValueError, match="preserved"):
        _preserve_result(path, {"status": "successful"})
    assert path.read_bytes() == before


def test_accepted_exception_rejects_unpinned_source(tmp_path):
    manifest = {**complete_manifest(), "quote_currency": "USDT"}
    approval = {"dataset_sha256": {name: "pinned" for name in manifest["datasets"]}}
    with pytest.raises(ValueError, match="approved checksums"):
        accept_source(tmp_path / "manifest.json", manifest, approval, "BTC/USDT")


def test_acceptance_excludes_early_closes_before_four_hour_aggregation(tmp_path):
    window = Window("2021-01-01T00:00:00Z", "2021-01-01T16:00:00Z")
    grid = window.grid("1h")
    frame = pd.DataFrame({"timestamp": grid, "open": 1., "high": 1., "low": 1., "close": 1., "volume": 1.}).drop(index=10)
    early = pd.DatetimeIndex([grid[5]])
    accepted = exclude_early_closes(frame, early)
    approval = {"early_hourly": [grid[5].isoformat()], "missing_hourly": [grid[10].isoformat()], "manifest": "original.json", "dataset_sha256": {}}
    original = {"provider": "fixture", "exchange": "fixture", "trading_pair": "BTC/USDT", "quote_currency": "USDT", "usage_restrictions": []}
    path = write_accepted_snapshot(accepted, original, approval, window, tmp_path)
    assert len(load_dataset(path, "hourly", allow_gaps=True)) == 14
    assert load_dataset(path, "aggregated_4h", allow_gaps=True).timestamp.tolist() == [grid[0], grid[12]]
    with pytest.raises(ValueError, match="unapproved gaps"):
        write_accepted_snapshot(accepted.loc[accepted.timestamp.ne(grid[1])], original, approval, window, tmp_path)


def test_accepted_development_utc_grid_keeps_daily_boundaries(tmp_path):
    window = Window("2021-01-01T00:00:00Z", "2021-01-04T00:00:00Z")
    grid = window.grid("1h")
    frame = pd.DataFrame({"timestamp": grid, "open": 1., "high": 1., "low": 1., "close": 1., "volume": 1.})
    early, missing = grid[[4, 41]]
    accepted = exclude_early_closes(frame.drop(index=41), pd.DatetimeIndex([early]))
    approval = {
        "early_hourly": [early.isoformat()], "missing_hourly": [missing.isoformat()],
        "manifest": "synthetic.json", "dataset_sha256": {},
    }
    original = {
        "provider": "fixture", "exchange": "fixture", "trading_pair": "BTC/USDT",
        "quote_currency": "USDT", "usage_restrictions": [],
    }
    path = write_accepted_snapshot(accepted, original, approval, window, tmp_path)
    expected = pd.date_range(window.start + pd.Timedelta(days=1), window.end, freq="D")
    for dataset, step in (("hourly", "1h"), ("aggregated_4h", "4h")):
        marks = load_dataset(path, dataset, allow_gaps=True).timestamp + pd.Timedelta(step)
        assert pd.DatetimeIndex(marks[marks == marks.dt.floor("D")]).equals(expected)
