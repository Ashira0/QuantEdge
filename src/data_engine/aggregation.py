"""Aggregate complete UTC-aligned groups and compare with native candles."""

import numpy as np
import pandas as pd

from .candles import COLUMNS, TRADE_COUNT, Window
from .validation import validate_candles


def aggregate_four_hour(hourly: pd.DataFrame, window: Window) -> pd.DataFrame:
    window.grid("4h")
    if validate_candles(hourly, "1h", window).status == "invalid":
        raise ValueError("Cannot aggregate invalid hourly candles")
    methods = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    if TRADE_COUNT in hourly:
        methods[TRADE_COUNT] = "sum"
    groups = hourly.groupby(hourly["timestamp"].dt.floor("4h"))
    result = groups.agg(methods).loc[groups.size().eq(4)].reset_index()
    return result


def compare_four_hour(native: pd.DataFrame, aggregated: pd.DataFrame) -> dict:
    native, aggregated = native.set_index("timestamp"), aggregated.set_index("timestamp")
    shared = native.index.intersection(aggregated.index)
    fields = list(COLUMNS[1:])
    if TRADE_COUNT in native and TRADE_COUNT in aggregated:
        fields.append(TRADE_COUNT)
    mismatches = {}
    for field in fields:
        actual, derived = native.loc[shared, field], aggregated.loc[shared, field]
        # Prices and trade counts should match exactly. Volume sums can round.
        equal = (
            np.isclose(actual, derived, rtol=1e-9, atol=1e-12)
            if field == "volume" else actual.eq(derived)
        )
        mismatches[field] = [stamp.isoformat() for stamp in shared[~equal]]
    return {
        "shared_intervals": len(shared),
        "native_only": [stamp.isoformat() for stamp in native.index.difference(aggregated.index)],
        "aggregated_only": [stamp.isoformat() for stamp in aggregated.index.difference(native.index)],
        "mismatches": mismatches,
    }
