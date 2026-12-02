"""Import bounded candle CSV files from a local copy or an authorized HTTPS URL."""

import csv
import hashlib
import io
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import requests

from .candles import COLUMNS, TRADE_COUNT, Window, numeric_value, utc_timestamp

MAX_SOURCE_BYTES = 32 * 1024 * 1024
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class Source:
    url: str
    format: str
    sha256: str
    path: str | None = None
    acquisition_timestamp: str | None = None

    def __post_init__(self) -> None:
        parsed = urlsplit(self.url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Source URL must be HTTPS without embedded credentials")
        if self.format not in {"kraken-ohlcvt", "standard"}:
            raise ValueError("Unsupported source CSV format")
        if not re.fullmatch(r"[a-f0-9]{64}", self.sha256):
            raise ValueError("A lowercase SHA-256 of the bounded source file is required")
        if self.path is not None and self.acquisition_timestamp is None:
            raise ValueError("Provide the acquisition timestamp for a local source")
        if self.acquisition_timestamp is not None:
            stamp = utc_timestamp(self.acquisition_timestamp)
            object.__setattr__(self, "acquisition_timestamp", stamp.isoformat())


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_csv(data: bytes, source_format: str, window: Window) -> pd.DataFrame:
    """Reject mixed-window files before converting any price or volume values."""
    if source_format not in {"kraken-ohlcvt", "standard"}:
        raise ValueError("Unsupported source CSV format")
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    columns = (*COLUMNS, TRADE_COUNT)
    if source_format == "standard":
        columns = tuple(next(reader, ()))
        if columns not in (COLUMNS, (*COLUMNS, TRADE_COUNT)):
            raise ValueError("Unexpected standardized CSV header")

    timestamps = []
    numeric_rows = []
    for row in reader:
        if len(row) != len(columns):
            raise ValueError(f"CSV row {reader.line_num} has an unexpected number of fields")
        if source_format == "kraken-ohlcvt":
            timestamp = pd.Timestamp(int(row[0]), unit="s", tz="UTC").as_unit("ns")
        else:
            timestamp = utc_timestamp(row[0])
        window.require_timestamp(timestamp)
        timestamps.append(timestamp)
        numeric_rows.append(row[1:])

    frame = pd.DataFrame(
        ([numeric_value(value) for value in row] for row in numeric_rows),
        columns=columns[1:],
        dtype="float64",
    )
    frame.insert(0, "timestamp", pd.DatetimeIndex(timestamps, dtype="datetime64[ns, UTC]"))
    return frame


def download_bytes(session: requests.Session, url: str) -> bytes:
    for attempt in range(3):
        delay = 2**attempt
        try:
            with session.get(url, timeout=(5, 30), stream=True, allow_redirects=False) as response:
                if response.status_code in RETRYABLE_STATUS:
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        # Defer to the caller for long or date-based Retry-After values.
                        if not retry_after.isdecimal() or len(retry_after) > 2 or int(retry_after) > 30:
                            raise ValueError("Server requested a longer retry interval; retry later")
                        delay = max(delay, int(retry_after))
                    response.raise_for_status()
                if response.status_code != 200:
                    response.raise_for_status()
                    raise ValueError("Expected a complete HTTP 200 response without redirects")
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) > MAX_SOURCE_BYTES:
                    raise ValueError("Source exceeds the 32 MiB targeted-file limit")
                result = bytearray()
                for chunk in response.iter_content(chunk_size=65536):
                    if len(result) + len(chunk) > MAX_SOURCE_BYTES:
                        raise ValueError("Source exceeds the 32 MiB targeted-file limit")
                    result.extend(chunk)
                return bytes(result)
        except requests.HTTPError as exc:
            if attempt == 2 or exc.response.status_code not in RETRYABLE_STATUS:
                raise
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
            if attempt == 2:
                raise
        time.sleep(delay)
    raise AssertionError("Retry loop exhausted without returning or raising")


download_csv = download_bytes


def read_bounded(path: Path) -> bytes:
    with path.open("rb") as file:
        data = file.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("Source exceeds the 32 MiB targeted-file limit")
    return data


def import_source(
    source: Source, raw_dir: Path, window: Window, session: requests.Session,
) -> tuple[pd.DataFrame, bytes, Path]:
    cached = raw_dir / f"{source.sha256}.csv"
    if cached.exists():
        data = read_bounded(cached)
    elif source.path is not None:
        data = read_bounded(Path(source.path))
    else:
        data = download_csv(session, source.url)
    if sha256(data) != source.sha256:
        raise ValueError("Source checksum does not match the pinned SHA-256")
    return parse_csv(data, source.format, window), data, cached
