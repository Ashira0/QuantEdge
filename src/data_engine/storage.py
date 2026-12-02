"""Write immutable CSV artifacts and publish their manifest atomically."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd

from .candles import TRADE_COUNT, Window
from .sources import parse_csv, read_bounded, sha256
from .validation import validate_candles


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.close()
            os.replace(temporary, path)
        finally:
            file.close()
            temporary.unlink(missing_ok=True)


def write_json(path: Path, record: dict) -> None:
    atomic_write(path, (json.dumps(record, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def store_dataset(directory: Path, frame: pd.DataFrame) -> dict:
    if TRADE_COUNT in frame:
        frame = frame.assign(trade_count=frame[TRADE_COUNT].astype("int64"))
    content = frame.to_csv(index=False, date_format="%Y-%m-%dT%H:%M:%SZ", lineterminator="\n").encode("utf-8")
    checksum = sha256(content)
    name = f"{checksum}.csv"
    atomic_write(directory / name, content)
    return {"file": name, "sha256": checksum}


def load_dataset(manifest_path: Path, dataset: str, *, allow_gaps: bool = False, manifest: dict | None = None) -> pd.DataFrame:
    if manifest is None:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["schema_version"] != 1:
        raise ValueError("Unsupported manifest schema version")
    window = Window(**manifest["window"])
    entry = manifest["datasets"][dataset]
    name = entry["file"]
    if name != f"{entry['sha256']}.csv" or Path(name).name != name:
        raise ValueError("Invalid dataset filename")
    content = read_bounded(manifest_path.parent / name)
    if sha256(content) != entry["sha256"]:
        raise ValueError("Processed dataset checksum mismatch")
    frame = parse_csv(content, "standard", window)
    documented = frozenset(pd.Timestamp(stamp) for stamp in entry["documented_no_trade_intervals"])
    quality = validate_candles(frame, entry["timeframe"], window, documented_no_trade=documented)
    if quality.status != entry["status"] or quality.row_count != entry["row_count"]:
        raise ValueError("Processed dataset quality does not match the manifest")
    if "missing_intervals" in entry and quality.missing_intervals != tuple(entry["missing_intervals"]):
        raise ValueError("Processed timestamps do not match the manifest gaps")
    if quality.status == "invalid" or (quality.status == "incomplete" and not allow_gaps):
        raise ValueError(f"Dataset coverage status is {quality.status}")
    if TRADE_COUNT in frame:
        frame[TRADE_COUNT] = frame[TRADE_COUNT].astype("int64")
    return frame
