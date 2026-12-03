"""Verified monthly Binance Vision spot archives and their provenance."""

import csv
import io
import re
import stat
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import pandas as pd
import requests

from .candles import COLUMNS, STEPS, TRADE_COUNT, Window, numeric_value
from .pipeline import publish_import
from .sources import download_bytes, read_bounded, sha256
from .storage import atomic_write

BASE_URL = "https://data.binance.vision/data/spot/monthly/klines"
TERMS = "https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md"
HEADER = ("open_time", "open", "high", "low", "close", "volume", "close_time", "quote_asset_volume",
          "number_of_trades", "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore")
ZIP_MEMBER_LIMIT = 8 * 1024 * 1024


@dataclass(frozen=True)
class Month:
    symbol: str
    interval: str
    year: int
    month: int

    def __post_init__(self) -> None:
        if self.symbol not in {"BTCUSDT", "ETHUSDT"} or self.interval not in STEPS:
            raise ValueError("Unsupported Binance spot symbol or interval")
        if not 2021 <= self.year <= 2025 or not 1 <= self.month <= 12:
            raise ValueError("Binance downloads are limited to January 2021 through December 2025")

    @property
    def window(self) -> Window:
        start = pd.Timestamp(year=self.year, month=self.month, day=1, tz="UTC")
        return Window(start, start + pd.offsets.MonthBegin(1))

    @property
    def filename(self) -> str:
        return f"{self.symbol}-{self.interval}-{self.year:04d}-{self.month:02d}.zip"

    @property
    def url(self) -> str:
        return f"{BASE_URL}/{self.symbol}/{self.interval}/{self.filename}"


def verify_checksum(month: Month, content: bytes, checksum: bytes) -> str:
    match = re.fullmatch(rb"([0-9a-fA-F]{64})[ \t]+\*?([^\r\n]+)\r?\n?", checksum)
    if match is None or match[2] != month.filename.encode("ascii"):
        raise ValueError(f"Invalid publisher checksum file for {month.filename}")
    expected = match[1].decode("ascii").lower()
    if sha256(content) != expected:
        raise ValueError(f"SHA-256 mismatch for {month.filename}")
    return expected


def parse_month(month: Month, content: bytes, *, strict_clock: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    try:
        with ZipFile(io.BytesIO(content)) as archive:
            members = archive.infolist()
            if len(members) != 1:
                raise ValueError("A kline archive must contain exactly one CSV")
            member = members[0]
            if (member.filename != month.filename.removesuffix(".zip") + ".csv"
                    or stat.S_IFMT(member.external_attr >> 16) not in {0, stat.S_IFREG}
                    or member.flag_bits & 1 or member.file_size > ZIP_MEMBER_LIMIT):
                raise ValueError("Unexpected or unsafe Binance ZIP member")
            with archive.open(member) as stream:
                data = stream.read(ZIP_MEMBER_LIMIT + 1)
            if len(data) > ZIP_MEMBER_LIMIT:
                raise ValueError("Binance ZIP member exceeds size limit")
    except (BadZipFile, NotImplementedError) as exc:
        raise ValueError(f"Invalid Binance ZIP archive for {month.filename}") from exc

    window = month.window
    unit = "us" if month.year >= 2025 else "ms"
    tick = pd.Timedelta(1, unit=unit)
    step = pd.Timedelta(days=1) if month.interval == "1d" else STEPS[month.interval]
    timestamps, values, extra = [], [], []
    for i, row in enumerate(csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)):
        if i == 0 and tuple(row) == HEADER:
            continue
        if len(row) != len(HEADER) or not (row[0].isascii() and row[0].isdecimal() and row[6].isascii() and row[6].isdecimal()):
            raise ValueError("Unexpected Binance kline schema")
        opening = pd.Timestamp(int(row[0]), unit=unit, tz="UTC")
        closing = pd.Timestamp(int(row[6]), unit=unit, tz="UTC")
        window.require_timestamp(opening)
        window.require_timestamp(closing)
        if strict_clock and not opening <= closing <= opening + step - tick:
            raise ValueError("Binance kline close timestamp falls outside its scheduled interval")
        timestamps.append(opening)
        values.append((*row[1:6], row[8]))
        extra.append((closing, row[7], row[9], row[10], row[11]))

    if not timestamps:
        raise ValueError(f"Empty Binance kline archive for {month.filename}")
    for _, quote, base_taker, quote_taker, _ in extra:
        try:
            amounts = [Decimal(value) for value in (quote, base_taker, quote_taker)]
        except InvalidOperation as exc:
            raise ValueError("Invalid auxiliary Binance kline volume") from exc
        if any(not amount.is_finite() or amount < 0 for amount in amounts):
            raise ValueError("Invalid auxiliary Binance kline volume")
    index = pd.DatetimeIndex(timestamps, dtype="datetime64[ns, UTC]")
    frame = pd.DataFrame(([numeric_value(v) for v in row] for row in values), columns=(*COLUMNS[1:], TRADE_COUNT), dtype=float)
    frame.insert(0, "timestamp", index)
    extras = pd.DataFrame(extra, columns=("close_time", "quote_asset_volume", "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore"))
    extras.insert(0, "timestamp", index)
    return frame, extras


def load_month(month: Month, raw_dir: Path, *, session: requests.Session | None = None) -> tuple[pd.DataFrame, dict]:
    """Use the offline cache by default. A session opts in to authorized network acquisition."""
    archive_path = raw_dir / month.filename
    checksum_path = raw_dir / f"{month.filename}.CHECKSUM"
    if session is None and not (archive_path.is_file() and checksum_path.is_file()):
        raise FileNotFoundError(f"Missing offline archive or checksum for {month.filename}")
    checksum = read_bounded(checksum_path) if checksum_path.is_file() else download_bytes(session, month.url + ".CHECKSUM")
    content = read_bounded(archive_path) if archive_path.is_file() else download_bytes(session, month.url)
    digest = verify_checksum(month, content, checksum)
    frame, extras = parse_month(month, content)
    if not archive_path.is_file():
        atomic_write(archive_path, content)
    if not checksum_path.is_file():
        atomic_write(checksum_path, checksum)
    unit = "us" if month.year >= 2025 else "ms"
    scheduled_close = extras.timestamp + STEPS[month.interval] - pd.Timedelta(1, unit=unit)
    early = extras.loc[extras.close_time < scheduled_close, ["timestamp", "close_time"]]
    provenance = {
        "url": month.url, "file": archive_path.name, "sha256": digest,
        "checksum_url": month.url + ".CHECKSUM", "checksum_file": checksum_path.name, "checksum_sha256": sha256(checksum),
        "acquisition_timestamp": datetime.fromtimestamp(archive_path.stat().st_mtime, UTC).isoformat(),
        "timestamp_unit": unit,
        "early_closes": [{"open": row.timestamp.isoformat(), "source_close": row.close_time.isoformat()}
                         for row in early.itertuples(index=False)],
        "first_timestamp": frame.timestamp.min().isoformat(), "last_timestamp": frame.timestamp.max().isoformat(),
        "row_count": len(frame), "volume_unit": month.symbol.removesuffix("USDT"),
    }
    return frame, provenance


def run_vision_import(
    symbol: str, root: Path, *, window: Window = Window(), session: requests.Session | None = None,
    include_native: bool = True,
) -> tuple[Path, bool]:
    if any(date.day != 1 or date != date.normalize() for date in (window.start, window.end)):
        raise ValueError("Binance archive imports require month-aligned UTC bounds")
    raw_dir = root / "data" / "raw" / "binance-vision"
    sources, frames = {}, {}
    intervals = (("hourly", "1h"), ("native_4h", "4h")) if include_native else (("hourly", "1h"),)
    for key, interval in intervals:
        chunks, records = [], []
        for date in pd.date_range(window.start, window.end, freq="MS", inclusive="left"):
            month = Month(symbol, interval, date.year, date.month)
            frame, provenance = load_month(month, raw_dir, session=session)
            chunks.append(frame)
            records.append(provenance)
        frames[key] = pd.concat(chunks, ignore_index=True)
        sources[key] = {"url": BASE_URL, "acquisition_timestamp": max(r["acquisition_timestamp"] for r in records), "archives": records}
    early_count = sum(len(archive["early_closes"]) for source in sources.values() for archive in source["archives"])
    spec = {
        "trading_pair": symbol.removesuffix("USDT") + "/USDT", "exchange": "Binance Spot", "provider": "Binance Vision",
        "usage_restrictions": [f"Private non-production research scope under the Binance Vision dataset terms ({TERMS})."],
        "known_limitations": ["USDT introduces stablecoin and venue-specific risk.",
                              "Auxiliary archive fields are retained in the original ZIP and accessible with parse_month.",
                              f"Source-reported early closes total {early_count}. Exact timestamps are in archive provenance."],
    }
    manifest, complete = publish_import(spec, root, window, frames, sources)
    return manifest, complete and not early_count
