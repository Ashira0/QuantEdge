"""Measure integrity and coverage without repairing source candles."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .candles import COLUMNS, PRICES, STEPS, TRADE_COUNT, Window


@dataclass(frozen=True)
class Quality:
    expected_rows: int
    row_count: int
    first_timestamp: str | None
    last_timestamp: str | None
    duplicate_count: int
    conflicting_duplicate_timestamps: int
    out_of_order: bool
    misaligned_rows: int
    nonfinite_rows: int
    nonpositive_price_rows: int
    negative_volume_rows: int
    invalid_ohlc_rows: int
    invalid_trade_count_rows: int
    invalid_rows: int
    missing_intervals: tuple[str, ...]
    documented_no_trade_intervals: tuple[str, ...]

    @property
    def missing_interval_count(self) -> int:
        return len(self.missing_intervals)

    @property
    def status(self) -> str:
        if self.invalid_rows or self.duplicate_count or self.out_of_order:
            return "invalid"
        if self.missing_intervals:
            return "incomplete"
        return "complete"


def validate_candles(
    frame: pd.DataFrame,
    timeframe: str,
    window: Window,
    *,
    documented_no_trade: frozenset[pd.Timestamp] = frozenset(),
) -> Quality:
    grid = window.grid(timeframe)
    columns = tuple(frame.columns)
    if columns not in (COLUMNS, (*COLUMNS, TRADE_COUNT)):
        raise ValueError("Unexpected OHLCV columns or column order")
    timestamps = pd.DatetimeIndex(frame["timestamp"])
    if timestamps.hasnans or str(timestamps.tz) != "UTC":
        raise ValueError("Timestamps must be valid UTC candle opens")
    if len(timestamps):
        window.require_timestamp(timestamps.min())
        window.require_timestamp(timestamps.max())
    values = frame[list(columns[1:])].to_numpy(dtype=float, na_value=np.nan)
    finite = np.isfinite(values)
    nonfinite = ~finite.all(axis=1)
    price_values = frame[list(PRICES)].to_numpy(dtype=float, na_value=np.nan)
    nonpositive = (np.isfinite(price_values) & (price_values <= 0)).any(axis=1)
    negative_volume = finite[:, 4] & (values[:, 4] < 0)
    opening, high, low, close = price_values.T
    invalid_ohlc = (high < opening) | (high < close) | (low > opening) | (low > close) | (high < low)
    invalid_count = np.zeros(len(frame), dtype=bool)
    if TRADE_COUNT in columns:
        counts = np.where(finite[:, 5], values[:, 5], 0)
        invalid_count = (counts < 0) | (counts > 2**53 - 1) | (counts != np.floor(counts))
    misaligned = timestamps != timestamps.floor(STEPS[timeframe])
    duplicate_rows = frame.loc[timestamps.duplicated(keep=False)].drop_duplicates()
    conflicts = duplicate_rows["timestamp"].duplicated(keep=False)
    missing = grid.difference(timestamps)
    confirmed = pd.DatetimeIndex(sorted(documented_no_trade), tz="UTC")
    if len(confirmed.difference(missing)):
        raise ValueError("Documented no-trade intervals must match missing timestamps")
    return Quality(
        expected_rows=len(grid),
        row_count=len(frame),
        first_timestamp=timestamps.min().isoformat() if len(timestamps) else None,
        last_timestamp=timestamps.max().isoformat() if len(timestamps) else None,
        duplicate_count=int(timestamps.duplicated().sum()),
        conflicting_duplicate_timestamps=duplicate_rows.loc[conflicts, "timestamp"].nunique(),
        out_of_order=not timestamps.is_monotonic_increasing,
        misaligned_rows=int(misaligned.sum()),
        nonfinite_rows=int(nonfinite.sum()),
        nonpositive_price_rows=int(nonpositive.sum()),
        negative_volume_rows=int(negative_volume.sum()),
        invalid_ohlc_rows=int(invalid_ohlc.sum()),
        invalid_trade_count_rows=int(invalid_count.sum()),
        invalid_rows=int((misaligned | nonfinite | nonpositive | negative_volume | invalid_ohlc | invalid_count).sum()),
        missing_intervals=tuple(stamp.isoformat() for stamp in missing),
        documented_no_trade_intervals=tuple(stamp.isoformat() for stamp in confirmed),
    )
