"""QA and native-daily reconciliation for bounded Pilot 7B klines."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .binance_vision import parse_month
from .candles import TRADE_COUNT, Window
from .order_flow import BUY, BUY_QUOTE, QUOTE, VOLUME, volume_quality
from .pilot_identity import DAY, END, HOUR, LUNA_NEW, LUNA_PAUSE, START, event_set, identities

ADDITIVE = ("volume", QUOTE, TRADE_COUNT, BUY, BUY_QUOTE)
PRICES = ("open", "high", "low", "close")
FIELDS = (*PRICES, *ADDITIVE)
BASE_SCHEMA = pa.schema([
    ("timestamp", pa.timestamp("ns", tz="UTC")), ("close_time", pa.timestamp("ns", tz="UTC")),
    ("instrument_id", pa.string()), ("symbol", pa.string()), ("interval", pa.string()),
    *((name, pa.float64()) for name in FIELDS if name != TRADE_COUNT),
    (TRADE_COUNT, pa.int64()), ("usable", pa.bool_()), ("flags", pa.string()),
])


@dataclass(frozen=True)
class PilotMonth:
    symbol: str
    interval: str
    year: int
    month: int

    def __post_init__(self):
        if self.interval not in ("1h", "1d") or self.year not in (2021, 2022, 2023) or not 1 <= self.month <= 12:
            raise ValueError("Pilot archive outside the authorized scope")

    @property
    def filename(self):
        return f"{self.symbol}-{self.interval}-{self.year:04d}-{self.month:02d}.zip"

    @property
    def window(self):
        start = pd.Timestamp(year=self.year, month=self.month, day=1, tz="UTC")
        return Window(start, start + pd.offsets.MonthBegin(1))


def parse_pilot_month(task, payload):
    stamp = pd.Period(task["month"], freq="M")
    archive = PilotMonth(task["symbol"], task["family"], stamp.year, stamp.month)
    frame, auxiliary = parse_month(archive, payload, strict_clock=False)
    frame = frame.join(auxiliary.drop(columns=["timestamp", "ignore"]))
    frame[list(VOLUME)] = frame[list(VOLUME)].apply(pd.to_numeric, errors="coerce")
    return frame


def flags_to_text(flags):
    return ["|".join(flags.columns[mask]) for mask in flags.to_numpy(dtype=bool)]


def inspect_market(frame, symbol, interval, evidence):
    frame = frame.copy()
    step = HOUR if interval == "1h" else DAY
    time = frame.timestamp
    if not time.between(START, END, inclusive="left").all() or not time.is_monotonic_increasing:
        raise ValueError("Unexpected spot clock or observation outside development")
    prices = frame[list(PRICES)].to_numpy()
    opening, high, low, closing = prices.T
    flags = volume_quality(frame)
    repeated = time.duplicated(keep=False)
    conflict = frame.loc[repeated].groupby("timestamp")[list(FIELDS)].nunique().gt(1).any(axis=1)
    flags["duplicate"] = repeated
    flags["conflicting_duplicate"] = time.isin(conflict[conflict].index)
    flags["invalid_ohlc"] = (~np.isfinite(prices).all(axis=1) | (low <= 0) |
                             (low > np.minimum(opening, closing)) | (high < np.maximum(opening, closing)))
    flags["off_grid"] = time.ne(time.dt.floor(step))
    scheduled_close = time + step - pd.Timedelta(milliseconds=1)
    flags["early_close"] = frame.close_time.ge(time) & frame.close_time.lt(scheduled_close)
    flags["outside_close"] = frame.close_time.lt(time) | frame.close_time.gt(scheduled_close)
    flags["zero_trade"] = frame.trade_count.eq(0)
    flags["identity_or_status_boundary"] = False
    events = event_set(symbol, evidence)
    for event in events:
        effective = pd.Timestamp(event["effective_utc"])
        if event["event"] == "listing" and event["precision"] == "announced_time" and symbol != "LUNAUSDT":
            flags["identity_or_status_boundary"] |= time.lt(effective)
        if event["event"] == "delisting":
            reopened = min((pd.Timestamp(e["effective_utc"]) for e in events
                            if e["event"] == "relisting" and pd.Timestamp(e["effective_utc"]) > effective), default=END)
            flags["identity_or_status_boundary"] |= (time + step).gt(effective) & time.lt(reopened)
    if symbol == "LUNAUSDT":
        flags["identity_or_status_boundary"] |= (time.lt(LUNA_PAUSE) & (time + step).gt(LUNA_PAUSE)) | (
            time.lt(LUNA_NEW) & (time + step).gt(LUNA_NEW))
    frame["symbol"], frame["interval"] = symbol, interval
    frame["instrument_id"] = identities(symbol, pd.DatetimeIndex(time), evidence)
    frame["usable"] = ~flags.any(axis=1)
    frame["flags"] = flags_to_text(flags)
    frame[TRADE_COUNT] = frame[TRADE_COUNT].where(~flags.invalid_trade_count & np.isfinite(frame[TRADE_COUNT])).astype("Int64")
    flag_counts = {key: int(value) for key, value in flags.sum().items()}
    distinct = pd.DatetimeIndex(time).unique()
    internal = pd.date_range(distinct.min(), distinct.max(), freq=step)
    return frame, {
        **flag_counts, "symbol": symbol, "interval": interval, "raw_rows": len(frame),
        "first": time.iloc[0].isoformat(), "last": time.iloc[-1].isoformat(),
        "coverage_expected_in_observed_span": len(internal), "absent_in_observed_span": len(internal.difference(distinct)),
        "excluded": int((~frame.usable).sum()), "usable": int(frame.usable.sum()),
    }


def reconciliation(hourly, daily):
    h = hourly.loc[hourly.usable].copy()
    h["day"] = h.timestamp.dt.floor(DAY)
    daily_agg = h.groupby("day").agg(
        count=("timestamp", "size"), identities=("instrument_id", "nunique"),
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
        **{name: (name, "sum") for name in ADDITIVE},
    )
    complete = daily_agg.loc[daily_agg["count"].eq(24) & daily_agg.identities.eq(1), list(FIELDS)]
    native = daily.loc[daily.usable].set_index("timestamp")
    shared = complete.index.intersection(native.index)
    a, b = (dataset.loc[shared, list(FIELDS)].to_numpy(dtype=float) for dataset in (complete, native))
    equal = np.isclose(a, b, rtol=2e-8, atol=1e-7)
    mismatch = pd.DataFrame(~equal, index=shared, columns=FIELDS)
    mismatch["fields"] = flags_to_text(mismatch)
    mismatch = mismatch.loc[mismatch.fields.ne("")]
    return {
        "complete_hourly_days": len(complete), "native_usable_before_compare": len(native), "compared": len(shared),
        "fully_matching": int(equal.all(axis=1).sum()), "native_usable_uncompared": len(native) - len(shared),
        **{f"mismatch_{name}": int(value) for name, value in zip(FIELDS, (~equal).sum(axis=0), strict=True)},
    }, mismatch


def write_partition(frame, path, schema=BASE_SCHEMA):
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(frame, schema=schema, preserve_index=False, safe=True)
    with path.open("xb") as stream:
        pq.write_table(table, stream, compression="zstd")
    restored = pq.ParquetFile(path).read()
    if not restored.equals(table, check_metadata=True):
        raise ValueError("Parquet round-trip mismatch")
    return len(table)
