"""Recover and validate the unused fields of frozen-development Binance spot klines."""

import numpy as np
import pandas as pd

from src.analytics.benchmark_evaluation import HOUR, utc_index

from .binance_vision import Month, parse_month, verify_checksum
from .candles import COLUMNS, TRADE_COUNT
from .sources import read_bounded, sha256

QUOTE = "quote_asset_volume"
BUY = "taker_buy_base_asset_volume"
BUY_QUOTE = "taker_buy_quote_asset_volume"
VOLUME = ("volume", QUOTE, BUY, BUY_QUOTE)


def volume_quality(frame: pd.DataFrame) -> pd.DataFrame:
    volumes = frame[list(VOLUME)].to_numpy(dtype=float)
    total, quote, buy, buy_quote = volumes.T
    count = frame[TRADE_COUNT].to_numpy(dtype=float)
    low, high = frame["low"].to_numpy(dtype=float), frame["high"].to_numpy(dtype=float)
    tolerance = np.maximum(1e-8, np.abs(volumes[:, :2]) * 1e-9)
    finite = np.isfinite(volumes).all(axis=1) & np.isfinite(count)
    negative = (volumes < 0).any(axis=1)
    over = (volumes[:, 2:] - volumes[:, :2] > tolerance).any(axis=1)
    invalid_count = (count < 0) | (count != np.floor(count)) | ((count == 0) != (total == 0))
    zero_inconsistent = (total == 0) & (volumes[:, 1:] != 0).any(axis=1)
    units = np.zeros(len(frame), dtype=bool)
    for base, amount in ((total, quote), (buy, buy_quote), (total - buy, quote - buy_quote)):
        # Residual sell volume can approach precision limits after subtraction.
        material = (base > tolerance[:, 0]) | (amount > tolerance[:, 1])
        lower = base * low * (1 - 1e-6) - tolerance[:, 1]
        upper = base * high * (1 + 1e-6) + tolerance[:, 1]
        units |= material & ((amount < lower) | (amount > upper))
    return pd.DataFrame({"nonfinite": ~finite, "negative": negative, "buy_exceeds_total": over,
                         "invalid_trade_count": invalid_count, "inconsistent_zero": zero_inconsistent,
                         "inconsistent_units": units}, index=frame.index)


def signed_imbalance(buy, total):
    buys, totals = np.broadcast_arrays(np.asarray(buy, dtype=float), np.asarray(total, dtype=float))
    if np.isinf(buys).any() or np.isinf(totals).any() or (
        (buys < 0) | (totals < 0) | (buys - totals > np.maximum(1e-8, np.abs(totals) * 1e-9))
    ).any():
        raise ValueError("Taker volume is outside the allowable total")
    values = np.divide(buys, totals, out=np.full(totals.shape, np.nan), where=totals > 0)
    return np.clip(2 * values - 1, -1, 1)


def recover_development(symbol, directory, accepted):
    chunks, provenance = [], []
    for year in (2021, 2022, 2023):
        for number in range(1, 13):
            month = Month(symbol, "1h", year, number)
            content = read_bounded(directory / month.filename)
            checksum = read_bounded(directory / (month.filename + ".CHECKSUM"))
            archive_digest = verify_checksum(month, content, checksum)
            frame, auxiliary = parse_month(month, content)
            enriched = frame.join(auxiliary.drop(columns=["timestamp", "ignore"]))
            enriched[list(VOLUME)] = enriched[list(VOLUME)].apply(pd.to_numeric, errors="coerce")
            index = utc_index(enriched.timestamp)
            if not index.equals(index.floor(HOUR)):
                raise ValueError("Misaligned raw hourly bar")
            chunks.append(enriched)
            provenance.append({"file": month.filename, "archive_sha256": archive_digest,
                               "publisher_checksum_sha256": sha256(checksum), "rows": len(frame)})
    raw = pd.concat(chunks, ignore_index=True)
    open_index = utc_index(raw.timestamp)
    expected_index = utc_index(accepted.timestamp)
    early = raw.close_time.lt(raw.timestamp + HOUR - pd.Timedelta(milliseconds=1))
    keep = raw.loc[~early].reset_index(drop=True)
    if not utc_index(keep.timestamp).equals(expected_index):
        raise ValueError("Raw archive clock and approved development clock do not reconcile")
    columns = [*COLUMNS[1:], TRADE_COUNT]
    np.testing.assert_allclose(keep[columns], accepted[columns], rtol=1e-12, atol=1e-10)
    quality = volume_quality(keep)
    keep = keep.join(quality)
    keep["feature_eligible"] = ~quality.any(axis=1)
    development_hours = int((pd.Timestamp("2024-01-01", tz="UTC") - pd.Timestamp("2021-01-01", tz="UTC")) / HOUR)
    summary = {"archives": len(provenance), "raw_rows": len(raw), "accepted_rows": len(keep),
               "missing_hours": development_hours - len(open_index),
               "early_close_excluded": int(early.sum()), "duplicates": 0,
               "zero_volume": int(keep.volume.eq(0).sum()), "invalid_auxiliary": int((~keep.feature_eligible).sum()),
               **{name: int(count) for name, count in quality.sum().items()}}
    return keep, provenance, summary
