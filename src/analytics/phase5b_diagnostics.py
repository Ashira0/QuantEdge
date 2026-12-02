"""Run registered Phase 5B diagnostics from verified private Phase 5 artifacts."""

from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import file_digest
from itertools import combinations
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.data_engine.storage import load_dataset, write_json
from src.strategies.research_report import LABELS

from .benchmark_evaluation import daily_returns, equal_weight_sleeves, revalue_hourly
from .uncertainty import paired_intervals, sharpe

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "experiments/runs/phase5-initial"
DESTINATION = ROOT / "experiments/runs/phase5b"
REPORT = ROOT / "reports/PHASE_5B_BASELINE_DIAGNOSTICS.md"
IDS = ("EXP-001", "EXP-002", "EXP-003", "EXP-004")
ACTIVE = ("ema-crossover", "z-score", "donchian-breakout")
PASSIVE = "buy-and-hold-95"
MARKET = "buy-and-hold-full"
START = pd.Timestamp("2021-01-01", tz="UTC")
END = pd.Timestamp("2024-01-01", tz="UTC")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check_window(window: dict) -> None:
    if (pd.Timestamp(window["start"]), pd.Timestamp(window["end"])) != (START, END):
        raise ValueError("Only the frozen development window is permitted")


def verified_inputs() -> tuple[dict, pd.DataFrame, dict, dict, dict]:
    registration_path = SOURCE / "registered-inputs.json"
    execution_path = SOURCE / "execution-receipt.json"
    registration = read_json(registration_path)
    execution = read_json(execution_path)
    verification = read_json(SOURCE / "verification-receipt.json")
    artifacts = verification["artifact_sha256"]
    check_window(registration["window"])
    check_window(execution["window"])
    if (
        verification["evaluations"] != 24 or len(artifacts) != 35
        or digest(execution_path) != verification["execution_receipt_sha256"]
        or digest(registration_path) != execution["registration_sha256"]
        or registration["source_code_sha256"] != execution["source_code_sha256"]
    ):
        raise ValueError("Invalid frozen verification receipts")
    for name, expected in artifacts.items():
        path = ROOT / name
        if not (path.is_relative_to(SOURCE) or path == ROOT / "reports/PHASE_5_INITIAL_RESEARCH.md"):
            raise ValueError("Original artifact path is outside the development scope")
        if digest(path) != expected:
            raise ValueError("Frozen artifact checksum mismatch")
    registrations = {row["id"]: row for row in registration["experiments"]}
    if set(registrations) != set(IDS) or set(execution["summary_paths"]) != set(IDS):
        raise ValueError("Unexpected original experiment set")
    hourly, summaries = {}, {}
    for key in IDS:
        row = registrations[key]
        path = ROOT / row["manifest"]
        if path.parent.name != "development" or not path.is_relative_to(ROOT / "data/processed"):
            raise ValueError("Dataset manifest is outside the development scope")
        manifest = read_json(path)
        check_window(manifest["window"])
        entry = "hourly" if row["timeframe"] == "1h" else "aggregated_4h"
        if row["sha256"] != manifest["datasets"][entry]["sha256"] or row["sha256"] != execution["verified_dataset_sha256"][key]:
            raise ValueError("Dataset checksum differs from frozen registration")
        if entry == "hourly":
            hourly[row["asset"]] = load_dataset(path, entry, allow_gaps=True, manifest=manifest)
        summary_path = execution["summary_paths"][key]
        if summary_path not in artifacts:
            raise ValueError("Original summary is missing from the verification receipt")
        summaries[key] = ROOT / summary_path
    metrics_path = SOURCE / "strategy_performance.csv"
    if metrics_path.relative_to(ROOT).as_posix() not in artifacts:
        raise ValueError("Original performance table is missing from the verification receipt")
    metrics = pd.read_csv(metrics_path).set_index(["experiment", "strategy"])
    if not metrics.index.is_unique or set(metrics.index) != {(key, label) for key in IDS for label in LABELS}:
        raise ValueError("Incomplete original performance table")
    return registrations, metrics, summaries, hourly, artifacts


def drawdown(equity: pd.Series) -> dict:
    values = equity.to_numpy()
    depth = 1 - values / np.maximum.accumulate(values)
    trough = int(depth.argmax())
    days = lambda left, right: (equity.index[right] - equity.index[left]).total_seconds() / 86400
    if depth[trough] == 0:
        return {"common_drawdown": 0.0, "peak_to_trough_days": 0.0, "worst_recovery_days": None,
                "longest_underwater_days": 0.0, "unrecovered_days": 0.0}
    peak = int(np.flatnonzero(values[:trough] == values[:trough].max())[-1])
    later = np.flatnonzero(values[trough + 1:] >= values[peak])
    highs = np.flatnonzero(depth == 0)
    durations = [days(left, right) for left, right in zip(highs[:-1], highs[1:]) if right - left > 1]
    unfinished = days(highs[-1], len(values) - 1)
    return {"common_drawdown": depth[trough], "peak_to_trough_days": days(peak, trough),
            "worst_recovery_days": days(peak, trough + 1 + later[0]) if len(later) else None,
            "longest_underwater_days": max([unfinished, *durations]), "unrecovered_days": unfinished}


def reconstruct(path: Path, candles: pd.DataFrame, artifacts: dict) -> tuple[pd.DataFrame, dict]:
    if path.relative_to(ROOT).as_posix() not in artifacts:
        raise ValueError("Original strategy result is missing from the verification receipt")
    result = read_json(path)
    fills = pd.DataFrame([{"timestamp": row["fill"]["timestamp"], "cash": row["balance"]["cash"],
                           "quantity": row["balance"]["quantity"]} for row in result["ledger"]])
    grid = revalue_hourly(candles, fills, float(result["starting_equity"]))
    original = pd.DataFrame(result["equity"]).set_index("timestamp")
    original.index = pd.to_datetime(original.index, utc=True)
    if grid.index[0] != START or grid.index[-1] != END or not original.index.isin(grid.index).all():
        raise ValueError("Portfolio marks do not match the bounded development grid")
    np.testing.assert_allclose(grid.loc[original.index, ["equity", "exposure"]],
                               original[["equity", "exposure"]].to_numpy(dtype=float), rtol=1e-10, atol=1e-10)
    trades = np.asarray([float(trade["net_pnl"]) for trade in result["trades"]])
    winners = np.sort(trades[trades > 0])[-5:]
    gross_winners = trades[trades > 0].sum()
    return grid, {
        "common_exposure": grid["exposure"].iloc[1:].mean(), "fills": len(fills), "fills_per_year": len(fills) / 3,
        "completed_trades": len(trades), "average_closed_pnl": trades.mean() if trades.size else None,
        "top5_win_share": winners.sum() / gross_winners if gross_winners else None,
        "closed_pnl_ex_top5": trades.sum() - winners.sum() if trades.size else None,
        **drawdown(grid["equity"]),
    }


def comparisons(key: str, daily: pd.DataFrame, equity: pd.DataFrame) -> tuple[list, list, list, dict, pd.Series]:
    market = daily[MARKET]
    market_daily_equity = equity[MARKET].reindex(equity.index[:1].append(daily.index))
    down = (market_daily_equity / market_daily_equity.cummax() - 1).shift(1).reindex(daily.index) <= -.10
    prior_30 = (1 + market).rolling(30).apply(np.prod, raw=True).shift(1) - 1
    regimes = {"rising": prior_30 >= .10, "falling": prior_30 <= -.10, "middle": prior_30.abs() < .10}
    beta = daily[list(ACTIVE)].apply(lambda series: series.cov(market) / market.var())
    residual = daily[list(ACTIVE)] - pd.DataFrame(np.outer(market, beta), index=daily.index, columns=list(ACTIVE))
    overall_corr, down_corr, residual_corr = (a.corr() for a in (daily, daily.loc[down], residual))
    correlations = [
        {"experiment": key, "left": LABELS[left], "right": LABELS[right], "all": overall_corr.loc[left, right],
         "drawdown": down_corr.loc[left, right], "drawdown_days": int(down.sum()),
         "market_residual": residual_corr.loc[left, right]}
        for left, right in combinations(ACTIVE, 2)
    ]
    environments = [
        {"experiment": key, "strategy": LABELS[name], "environment": regime, "days": int(mask.sum()),
         "mean_net_daily": daily.loc[mask, name].mean(), "mean_daily_excess_95": (daily[name] - daily[PASSIVE])[mask].mean()}
        for name in ACTIVE for regime, mask in regimes.items()
    ]
    intervals = [
        {"experiment": key, "strategy": LABELS[name], "method": method, "length": length, "statistic": statistic, **asdict(interval)}
        for name in ACTIVE for method in ("stationary", "moving") for length in (5, 10, 20)
        for statistic, interval in paired_intervals(daily[name], daily[PASSIVE], method=method, length=length).items()
    ]
    months = (daily.index - pd.Timedelta(nanoseconds=1)).strftime("%Y-%m")
    monthly = (1 + daily).groupby(months).prod() - 1
    cash_months = monthly.index[monthly[list(ACTIVE)].lt(monthly["cash"], axis=0).all(axis=1)].tolist()
    equal = equal_weight_sleeves(equity[list(ACTIVE)])
    mix = {"experiment": key, "net_return": equal.iloc[-1] - 1,
           "sharpe": float(sharpe(daily_returns(equal).to_numpy())), **drawdown(equal),
           "best_active_sharpe": max(float(sharpe(daily[name].to_numpy())) for name in ACTIVE),
           "best_passive_sharpe": max(float(sharpe(daily[name].to_numpy())) for name in (PASSIVE, MARKET)),
           "cash_beats_all_months": ", ".join(cash_months) or "None", "months": len(monthly)}
    return correlations, environments, intervals, mix, beta


def run() -> None:
    from .phase5b_report import render

    if REPORT.exists() or DESTINATION.exists():
        raise FileExistsError("The registered diagnostic destination already exists")
    registrations, metrics, summaries, hourly, artifacts = verified_inputs()
    rows, correlations, environments, intervals, mixes, grids = [], [], [], [], [], {}
    for key, summary in summaries.items():
        candles = hourly[registrations[key]["asset"]]
        equity = {}
        start = len(rows)
        for name, label in LABELS.items():
            grid, stats = reconstruct(summary.parent / f"{name}.json", candles, artifacts)
            equity[name] = grid["equity"]
            grids[key, name] = grid
            original = metrics.loc[(key, name)].to_dict()
            rows.append({"experiment": key, "strategy": label, **original, **stats})
        equity = pd.DataFrame(equity)
        daily = equity.apply(daily_returns)
        if len(daily) != (END - START).days:
            raise ValueError("Daily returns must cover the complete development period")
        pairs, regimes, uncertainty, mix, beta = comparisons(key, daily, equity)
        correlations.extend(pairs)
        environments.extend(regimes)
        intervals.extend(uncertainty)
        mixes.append(mix)
        for name, row in zip(LABELS, rows[start:], strict=True):
            row["daily_sharpe"] = float(sharpe(daily[name].to_numpy()))
            row["beta"] = daily[name].cov(daily[MARKET]) / daily[MARKET].var()
            row["lag1"] = daily[name].autocorr(lag=1) if daily[name].nunique() > 1 else np.nan
            row["lag5"] = daily[name].autocorr(lag=5) if daily[name].nunique() > 1 else np.nan
            if name in ACTIVE:
                np.testing.assert_allclose(row["beta"], beta[name])
    frames = {name: pd.DataFrame(values) for name, values in (
        ("performance", rows), ("correlations", correlations), ("environments", environments),
        ("uncertainty", intervals), ("static_sleeves", mixes),
    )}
    if (len(rows), len(correlations), len(environments), len(intervals), len(mixes)) != (24, 12, 36, 288, 4):
        raise ValueError("Missing registered diagnostic outputs")
    content = render(**frames)
    DESTINATION.mkdir(parents=True, exist_ok=False)
    for name, frame in frames.items():
        frame.to_csv(DESTINATION / f"{name}.csv", index=False)
    for (key, name), grid in grids.items():
        grid.to_csv(DESTINATION / f"{key}-{name}-hourly.csv", index_label="utc")
    with REPORT.open("x", encoding="utf-8", newline="\n") as file:
        file.write(content)
    sources = ("benchmark_evaluation.py", "uncertainty.py", "phase5b_diagnostics.py", "phase5b_report.py")
    write_json(DESTINATION / "receipt.json", {
        "completed_utc": datetime.now(UTC).isoformat(), "source_verification_receipt": digest(SOURCE / "verification-receipt.json"),
        "source_artifact_count": len(artifacts), "source_sha256": {name: digest(Path(__file__).with_name(name)) for name in sources},
        "development_start": START.isoformat(), "development_end_exclusive": END.isoformat(),
        "outputs_sha256": {path.name: digest(path) for path in (*sorted(DESTINATION.glob("*.csv")), REPORT)},
        "bootstrap": {"seed": 52105, "draws": 4000, "lengths_days": [5, 10, 20], "family_size": 12},
    })
    print("Phase 5B diagnostics complete. Verified 35 original artifacts and analyzed 24 original evaluations.")


if __name__ == "__main__":
    run()
