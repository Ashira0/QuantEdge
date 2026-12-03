"""Execute the frozen development-only Phase 5C protocol and retain private outputs."""

from dataclasses import asdict
from itertools import combinations
from pathlib import Path
import platform

import numpy as np
import pandas as pd

from src.backtesting.engine import Config, Result, run_backtest
from src.data_engine.storage import load_dataset
from src.execution.models import Costs
from src.strategies.baselines import BASELINES
from src.strategies.runner import BENCHMARKS, _code_checksum, _preserve_result

from .benchmark_evaluation import daily_returns, equal_weight_sleeves, fit_passive_matches, revalue_hourly
from .phase5b_diagnostics import ACTIVE, END, IDS, MARKET, ROOT, SOURCE, START, digest, read_json, reconstruct, verified_inputs
from .phase5b_report import table
from .uncertainty import paired_intervals, sharpe

OUTPUT = ROOT / "experiments/runs/phase5c-matched-v1"
SPEC = ROOT / "configs/phase5c_matched.json"
PROTOCOL = ROOT / "docs/MATCHED_BENCHMARK_STUDY.md"
REPORT = ROOT / "reports/PHASE_5C_MATCHED_BENCHMARKS.md"
MIX = "equal-initial-sleeves"
MATCHES = ("exposure", "volatility")


def fit_from_history(history: dict, strategy: str, start: pd.Timestamp, cutoff: pd.Timestamp):
    active = history[strategy].loc[(history[strategy].index >= start) & (history[strategy].index < cutoff)]
    passive = history[MARKET].loc[(history[MARKET].index >= start) & (history[MARKET].index < cutoff)]
    return fit_passive_matches(daily_returns(active.equity), daily_returns(passive.equity),
                               active.exposure.iloc[1:], cutoff)


def post_open_balances(fills: pd.DataFrame, opens: pd.DatetimeIndex, initial: float) -> np.ndarray:
    if fills.empty:
        return np.tile([initial, 0.0], (len(opens), 1))
    positions = pd.DatetimeIndex(fills.timestamp).searchsorted(opens, side="right")
    balances = np.vstack(([initial, 0.0], fills[["cash", "quantity"]].to_numpy(dtype=float)))
    return balances[positions]


def intrabar_bound(bars: pd.DataFrame, balances: np.ndarray, initial: float) -> float:
    cash, quantity = balances.T
    opening, high, low = (cash + quantity * bars[field].to_numpy(dtype=float) for field in ("open", "high", "low"))
    prior_high = np.maximum.accumulate(np.r_[initial, high])[:-1]
    return float(np.max(1 - low / np.maximum(prior_high, opening)))


def portfolio_metrics(grid: pd.DataFrame, intrabar: float, days: pd.Series) -> dict:
    equity = grid.equity
    return {
        "total_net_return": equity.iloc[-1] / equity.iloc[0] - 1,
        "daily_sharpe": float(sharpe(days.to_numpy())),
        "annual_volatility": days.std() * np.sqrt(365),
        "common_drawdown": 1 - (equity / equity.cummax()).min(),
        "common_intrabar_bound": intrabar,
        "common_exposure": grid.exposure.iloc[1:].mean(),
    }


def mark_result(result: Result, hourly: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    fills = pd.DataFrame([{"timestamp": item.fill.timestamp, "cash": item.balance.cash,
                           "quantity": item.balance.quantity} for item in result.ledger])
    initial = float(result.starting_equity)
    grid = revalue_hourly(hourly, fills, initial)
    original = pd.DatetimeIndex([point.timestamp for point in result.equity])
    np.testing.assert_allclose(grid.loc[original, ["equity", "exposure"]],
                               [(float(p.equity), float(p.exposure)) for p in result.equity], rtol=1e-10, atol=1e-10)
    return grid, post_open_balances(fills, pd.DatetimeIndex(hourly.timestamp), initial)


def evaluate_fold(train: dict, hourly: pd.DataFrame, native: pd.DataFrame, settings: dict,
                  config: Config, dataset_id: str, start: pd.Timestamp, end: pd.Timestamp):
    if not START < start < end <= END or hourly.timestamp.iat[0] != start or native.timestamp.iat[0] != start:
        raise ValueError("Fold must start on both observed openings and stay within development")
    if hourly.timestamp.iat[-1] + pd.Timedelta(hours=1) != end or native.timestamp.iat[-1] + pd.Timedelta(config.timeframe) != end:
        raise ValueError("Fold must have the final eligible close on both clocks")
    common = {"config": config, "dataset_id": dataset_id, "data_kind": "historical"}
    callbacks = {name: BASELINES[name](**settings["parameters"][name]).build() for name in ACTIVE}
    accounts = {name: run_backtest(native, callback, strategy_id=name, **common)
                for name, callback in (callbacks | BENCHMARKS).items()}
    for name, matches in train.items():
        for match in matches:
            accounts[f"{name}:{match.criterion}"] = match.run(native, **common)

    marks, holdings, daily, metrics = {}, {}, {}, {}
    initial = float(config.initial_cash)
    for name, result in accounts.items():
        grid, positions = mark_result(result, hourly)
        marks[name], holdings[name], daily[name] = grid, positions, daily_returns(grid.equity)
        perf = result.performance
        metrics[name] = {
            **portfolio_metrics(grid, intrabar_bound(hourly, positions, initial), daily[name]),
            "candle_close_max_drawdown": perf.max_drawdown,
            "intrabar_drawdown_lower_bound": result.intrabar_drawdown_lower_bound,
            "turnover": perf.turnover, "profit_factor": perf.profit_factor,
            "fees": perf.fees, "spread": perf.spread_cost, "slippage": perf.slippage_cost,
            "execution_costs_usdt": perf.fees + perf.spread_cost + perf.slippage_cost,
        }
    active_equity = pd.DataFrame({name: marks[name].equity for name in ACTIVE})
    sleeve_equity = equal_weight_sleeves(active_equity) * initial
    risky = sum(marks[name].exposure * marks[name].equity for name in ACTIVE) / len(ACTIVE)
    marks[MIX] = pd.DataFrame({"equity": sleeve_equity, "exposure": risky / sleeve_equity})
    daily[MIX] = daily_returns(sleeve_equity)
    sleeve_positions = np.mean([holdings[name] for name in ACTIVE], axis=0)
    close_equity = sleeve_positions[:, 0] + sleeve_positions[:, 1] * hourly.close.to_numpy(dtype=float)
    np.testing.assert_allclose(sleeve_equity.iloc[1:], close_equity, rtol=1e-10)
    metrics[MIX] = {
        **portfolio_metrics(marks[MIX], intrabar_bound(hourly, sleeve_positions, initial), daily[MIX]),
        "candle_close_max_drawdown": None, "intrabar_drawdown_lower_bound": None, "profit_factor": None,
        "turnover": sum(float(tx.fill.notional) for name in ACTIVE for tx in accounts[name].ledger)
        / len(ACTIVE) / sleeve_equity.iloc[1:].mean(),
        **{key: np.mean([metrics[name][key] for name in ACTIVE]) for key in ("fees", "spread", "slippage", "execution_costs_usdt")},
    }
    if any(len(days) != (end - start).days for days in daily.values()):
        raise ValueError("Fold daily return calendar is incomplete")
    return metrics, pd.DataFrame(daily), pd.concat(marks, axis=1), accounts


def fold_diagnostics(group: dict, performance: dict, daily: pd.DataFrame, spec: dict):
    boot = spec["bootstrap"]
    comparisons, environments = [], []
    condition = (1 + daily[MARKET]).rolling(30).apply(np.prod, raw=True).shift(1) - 1
    masks = {"rising": condition >= .10, "falling": condition <= -.10, "middle": condition.abs() < .10}
    for name in ACTIVE:
        for environment, mask in masks.items():
            environments.append({**group, "strategy": name, "environment": environment,
                                 "days": int(mask.sum()), "mean_net_daily": daily.loc[mask, name].mean(),
                                 "mean_excess_full": (daily[name] - daily[MARKET])[mask].mean()})
        for benchmark in (*BENCHMARKS, MIX, *(f"{name}:{match}" for match in MATCHES)):
            candidate, control = performance[name], performance[benchmark]
            matched = benchmark in (f"{name}:exposure", f"{name}:volatility")
            for length in boot["lengths"]:
                intervals = paired_intervals(daily[name], daily[benchmark], method="stationary", length=length,
                                             seed=boot["seed"], draws=boot["draws"],
                                             family_size=boot["matched_family_size"] if matched else 1)
                growth = intervals["relative_growth_family" if matched else "relative_growth"]
                difference = intervals["sharpe_difference"]
                comparisons.append({
                    **group, "strategy": name, "benchmark": benchmark, "length": length,
                    "interval_scope": "family-adjusted" if matched else "marginal",
                    "relative_wealth": growth.estimate, "wealth_lower": growth.lower, "wealth_upper": growth.upper,
                    "sharpe_difference": difference.estimate, "sharpe_lower": difference.lower, "sharpe_upper": difference.upper,
                    "growth_draws": growth.valid_draws, "sharpe_draws": difference.valid_draws,
                    "exposure_gap": candidate["common_exposure"] - control["common_exposure"],
                    "volatility_gap": candidate["annual_volatility"] / control["annual_volatility"] - 1
                    if control["annual_volatility"] else np.nan,
                    "drawdown_reduction": 1 - candidate["common_drawdown"] / control["common_drawdown"]
                    if control["common_drawdown"] else np.nan,
                })
    correlations = [{**group, "left": left, "right": right, "correlation": daily[left].corr(daily[right])}
                    for left, right in combinations(ACTIVE, 2)]
    return comparisons, environments, correlations


def assess_gate(metrics: pd.DataFrame, relative: pd.DataFrame, spec: dict) -> pd.DataFrame:
    match = relative[relative.interval_scope == "family-adjusted"].copy()
    control = spec["decision"]
    columns = ["registration", "year", "strategy"]
    active = metrics[columns + ["total_net_return"]]
    match = match.merge(active, on=columns, validate="many_to_one")
    exposure = match.benchmark.str.endswith(":exposure")
    match["match_ok"] = np.where(exposure, match.exposure_gap.abs() <= control["max_exposure_gap"],
                                 match.volatility_gap.abs() <= control["max_relative_volatility_gap"])
    match["return_ok"] = match.total_net_return > 0
    match["sharpe_ok"] = match.sharpe_difference >= control["min_sharpe_improvement"]
    match["drawdown_ok"] = match.drawdown_reduction >= control["min_relative_drawdown_reduction"]
    match["wealth_ok"] = match.wealth_lower > -control["max_annual_relative_wealth_sacrifice"]
    checks = ["match_ok", "return_ok", "sharpe_ok", "drawdown_ok", "wealth_ok"]
    gate = match.groupby(["timeframe", "strategy"])[checks].all()
    gate["eligible_for_review"] = gate.all(axis=1)
    return gate.reset_index()


def run() -> None:
    if OUTPUT.exists() or REPORT.exists():
        raise FileExistsError("Existing Phase 5C artifacts are preserved")
    old, _, summaries, hourly, originals = verified_inputs()
    settings = read_json(SOURCE / "registered-inputs.json")
    spec = read_json(SPEC)
    if tuple(spec["groups"].values()) != IDS:
        raise ValueError("Expected the four preregistered groups")
    folds = [{name: pd.Timestamp(value, tz="UTC") for name, value in fold.items()} for fold in spec["folds"]]
    jan_2022 = pd.Timestamp("2022-01-01", tz="UTC")
    jan_2023 = pd.Timestamp("2023-01-01", tz="UTC")
    if [tuple(f[key] for key in ("train_start", "evaluate_start", "evaluate_end")) for f in folds] != [
        (START, jan_2022, jan_2023), (START, jan_2023, END)
    ]:
        raise ValueError("Unexpected folds outside the Phase 5C protocol")
    prior_report = ROOT / "reports/PHASE_5B_BASELINE_DIAGNOSTICS.md"
    prior_dir = ROOT / "experiments/runs/phase5b"
    prior = read_json(prior_dir / "receipt.json")
    for name, expected in prior["outputs_sha256"].items():
        path = prior_report if name == prior_report.name else prior_dir / Path(name).name
        if digest(path) != expected:
            raise ValueError("Phase 5B output checksum mismatch")
    learned = prior_report.read_text(encoding="utf-8")
    if "## Research recommendation" not in learned:
        raise ValueError("Missing private Phase 5B recommendation")
    OUTPUT.mkdir(parents=True, exist_ok=False)
    _preserve_result(OUTPUT / "registration.json", {
        "spec": spec, "frozen_original_settings": settings, "config_sha256": digest(SPEC), "protocol_sha256": digest(PROTOCOL),
        "source_code_sha256": _code_checksum(), "phase5_receipt_sha256": digest(SOURCE / "verification-receipt.json"),
        "phase5b_receipt_sha256": digest(prior_dir / "receipt.json"), "phase5_dataset_digests": old,
        "versions": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
    })
    results, contrasts, conditions, correlations, fitted = [], [], [], [], []
    for registration, original in spec["groups"].items():
        asset, timeframe = old[original]["asset"], old[original]["timeframe"]
        manifest = ROOT / old[original]["manifest"]
        h = hourly[asset]
        bars = h if timeframe == "1h" else load_dataset(manifest, "aggregated_4h", allow_gaps=True)
        training = {name: reconstruct(summaries[original].parent / f"{name}.json", h, originals)[0]
                    for name in (*ACTIVE, MARKET)}
        config = Config(initial_cash=settings["initial_cash"], quote_currency=settings["quote_currency"],
                        timeframe=timeframe, costs=Costs(**settings["costs_bps"]),
                        gap_policy=settings["gap_policy"], resource_policy=settings["resource_policy"])
        for fold in folds:
            start, end = fold["evaluate_start"], fold["evaluate_end"]
            key = {"registration": registration, "asset": asset, "timeframe": timeframe, "year": start.year}
            fits = {name: fit_from_history(training, name, fold["train_start"], start) for name in ACTIVE}
            fitted.extend({**key, "strategy": name, **asdict(match)} for name, matches in fits.items() for match in matches)
            bounded_h = h.loc[h.timestamp.ge(start) & h.timestamp.lt(end)]
            bounded_bars = bars.loc[bars.timestamp.ge(start) & bars.timestamp.lt(end)]
            performance, daily, paths, accounts = evaluate_fold(fits, bounded_h, bounded_bars, settings,
                                                               config, old[original]["sha256"], start, end)
            base = OUTPUT / f"{registration}-{start.year}"
            paths.to_csv(base.with_name(base.name + "-hourly.csv"))
            _preserve_result(base.with_name(base.name + "-ledgers.json"), {
                name: {"ledger": [asdict(item) for item in result.ledger],
                       "trades": [asdict(item) for item in result.trades],
                       "orders": [asdict(item) for item in result.orders], "warnings": result.warnings}
                for name, result in accounts.items()
            })
            results.extend({**key, "strategy": name, **metric} for name, metric in performance.items())
            paired, environments, corr = fold_diagnostics(key, performance, daily, spec)
            contrasts.extend(paired)
            conditions.extend(environments)
            correlations.extend(corr)
    frames = {key: pd.DataFrame(rows) for key, rows in (
        ("performance", results), ("comparisons", contrasts), ("environments", conditions),
        ("correlations", correlations), ("fitted_weights", fitted),
    )}
    if tuple(map(len, frames.values())) != (104, 432, 72, 24, 48):
        raise ValueError("Incomplete registered comparison family")
    frames["gate"] = assess_gate(frames["performance"], frames["comparisons"], spec)
    for name, frame in frames.items():
        frame.to_csv(OUTPUT / f"{name}.csv", index=False)
    from .phase5c_report import render

    content = render(**frames)
    with REPORT.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
    _preserve_result(OUTPUT / "receipt.json", {
        "registration_sha256": digest(OUTPUT / "registration.json"),
        "outputs_sha256": {path.relative_to(ROOT).as_posix(): digest(path)
                           for path in (*sorted(OUTPUT.iterdir()), REPORT)},
    })
    print("Completed four registered groups, eight folds, 104 account paths and 432 comparison rows.")


if __name__ == "__main__":
    run()
