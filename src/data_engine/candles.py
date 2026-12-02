"""Canonical OHLCV schema and the locked development window."""

from dataclasses import dataclass

import pandas as pd

RESEARCH_START = pd.Timestamp("2021-01-01T00:00:00Z")
HOLDOUT_START = pd.Timestamp("2026-01-01T00:00:00Z")
STEPS = {"1h": pd.Timedelta(hours=1), "4h": pd.Timedelta(hours=4)}
PRICES = ("open", "high", "low", "close")
COLUMNS = ("timestamp", *PRICES, "volume")
TRADE_COUNT = "trade_count"


def utc_timestamp(value: str) -> pd.Timestamp:
    result = pd.Timestamp(value)
    if pd.isna(result) or result.tzinfo is None:
        raise ValueError("An explicit timezone is required")
    return result.tz_convert("UTC").as_unit("ns")


@dataclass(frozen=True)
class Window:
    start: pd.Timestamp = RESEARCH_START
    end: pd.Timestamp = HOLDOUT_START

    def __post_init__(self) -> None:
        start, end = utc_timestamp(self.start), utc_timestamp(self.end)
        if not RESEARCH_START <= start < end <= HOLDOUT_START:
            raise ValueError("Window must stay inside the locked 2021–2025 research period")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)

    def grid(self, timeframe: str) -> pd.DatetimeIndex:
        step = STEPS[timeframe]
        if self.start.floor(step) != self.start or self.end.floor(step) != self.end:
            raise ValueError(f"Window endpoints must be UTC-aligned to {timeframe}")
        return pd.date_range(self.start, self.end, freq=step, inclusive="left", unit="ns")

    def require_timestamp(self, timestamp: pd.Timestamp) -> None:
        if not self.start <= timestamp < self.end:
            raise ValueError("Candle timestamp outside the requested research window")


def numeric_value(value: str) -> float:
    try:
        return float(value)
    except (ValueError, OverflowError):
        return float("nan")
