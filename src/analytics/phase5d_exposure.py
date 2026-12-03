"""Run the registered development-only long-or-cash exposure study."""

from dataclasses import asdict
import platform

import numpy as np
import pandas as pd

from src.backtesting.benchmarks import buy_and_hold_at
from src.backtesting.engine import Config, run_backtest
from src.execution.models import Costs, Signal
from src.strategies.baselines import BASELINES
from src.strategies.runner import BENCHMARKS, _code_checksum, _preserve_result

from .benchmark_evaluation import daily_returns, fit_passive_matches
from .phase5b_diagnostics import ACTIVE, END, MARKET, ROOT, SOURCE, START, digest, read_json, verified_inputs
from .phase5c_matched import OUTPUT as PHASE5C_OUTPUT, intrabar_bound, mark_result, portfolio_metrics
from .uncertainty import paired_intervals

OUTPUT = ROOT / "experiments/runs/phase5d-exposure-v1"
REPORT = ROOT / "reports/PHASE_5D_EXPOSURE_CONTROLS.md"
SPEC = ROOT / "configs/phase5d_exposure.json"
PROTOCOL = ROOT / "docs/EXPOSURE_CONTROL_STUDY.md"
PARTIAL = "buy-and-hold-50"
CASH = "cash"


def daily_market_close(hourly: pd.DataFrame) -> pd.Series:
    marks = pd.DatetimeIndex(hourly.timestamp) + pd.Timedelta(hours=1)
    midnight = marks == marks.floor("D")
    observed = pd.Series(hourly.close.to_numpy(dtype=float)[midnight], index=marks[midnight])
    return observed.asfreq("D")


def daily_targets(closes: pd.Series, parameters: dict) -> dict:
    rule = parameters["rule"]
    if rule == "constant":
        return {}
    if rule == "volatility":
        returns = np.log(closes).diff()
        volatility = returns.rolling(parameters["lookback"]).std() * np.sqrt(365)
        target = (parameters["target"] / volatility.where(volatility > 0)).clip(upper=parameters["cap"])
    elif rule == "trend":
        average = closes.rolling(parameters["lookback"]).mean()
        target = pd.Series(np.where(closes > average, parameters["above"], parameters["below"]), index=closes.index)
        target = target.where(average.notna())
    else:
        raise ValueError("Unknown registered exposure rule")
    return {stamp: float(value) for stamp, value in target.dropna().items()}


def exposure_callback(parameters: dict, targets: dict, rebalance: dict):
    first = True

    def on_close(context):
        nonlocal first
        stamp = context.position.timestamp
        decision = first or (stamp.day_of_week == rebalance["weekday"] and stamp.hour == rebalance["hour_utc"])
        first = False
        if not decision:
            return None
        target = parameters["allocation"] if parameters["rule"] == "constant" else targets.get(stamp.floor("D"))
        if target is None or abs(target - float(context.position.exposure)) < rebalance["allocation_band"]:
            return None
        return Signal("target_exposure", target)

    return on_close


def verify_receipt(directory):
    receipt = read_json(directory / "receipt.json")
    for relative, expected in receipt["outputs_sha256"].items():
        path = (ROOT / relative).resolve()
        if not path.is_relative_to(directory) and path.parent != ROOT / "reports":
            raise ValueError("Receipt path is outside allowed experiment locations")
        if digest(path) != expected:
            raise ValueError("Existing experiment checksum mismatch")
    return digest(directory / "receipt.json")


def account_paths(bars, callbacks, config, dataset):
    accounts = {name: run_backtest(bars, callback, config=config, dataset_id=dataset,
                                  strategy_id=name, data_kind="historical") for name, callback in callbacks.items()}
    return accounts


def matches_for_fold(bars, callbacks, config, dataset, score_start, cutoff):
    accounts = account_paths(bars, callbacks | {MARKET: BENCHMARKS[MARKET]}, config, dataset)
    training = {}
    for name, account in accounts.items():
        grid, _ = mark_result(account, bars)
        eligible = grid.loc[(grid.index >= score_start) & (grid.index < cutoff)]
        if eligible.index[0] != score_start:
            raise ValueError("Missing registered training start mark")
        training[name] = eligible
    market = daily_returns(training[MARKET].equity)
    return {
        name: fit_passive_matches(daily_returns(training[name].equity), market, training[name].exposure, cutoff)
        for name in callbacks
    }


def evaluate(bars, accounts, config, start, end):
    metrics, daily, grids = {}, {}, {}
    for name, result in accounts.items():
        grid, positions = mark_result(result, bars)
        days = daily_returns(grid.equity)
        if grid.index[0] != start or grid.index[-1] != end or len(days) != (end - start).days:
            raise ValueError("Unexpected development fold coverage")
        perf = result.performance
        metrics[name] = {**portfolio_metrics(grid, intrabar_bound(bars, positions, float(config.initial_cash)), days),
                         "turnover": perf.turnover, "fees": perf.fees, "slippage": perf.slippage_cost,
                         "spread": perf.spread_cost, "execution_costs_usdt": perf.fees + perf.slippage_cost + perf.spread_cost,
                         "fills": len(result.ledger)}
        daily[name], grids[name] = days, grid
    return metrics, daily, pd.concat(grids, axis=1)


def comparisons(metrics, daily, spec):
    bootstrap = spec["bootstrap"]
    for name in spec["candidates"]:
        keys = (CASH, MARKET, PARTIAL, *ACTIVE, f"{name}:exposure", f"{name}:volatility")
        for key in keys:
            matched = key.startswith(f"{name}:")
            active, control = metrics[name], metrics[key]
            for length in bootstrap["lengths"]:
                intervals = paired_intervals(daily[name], daily[key], method="stationary", length=length,
                                             seed=bootstrap["seed"], draws=bootstrap["draws"],
                                             family_size=bootstrap["family_size"] if matched else 1)
                wealth = intervals["relative_growth_family" if matched else "relative_growth"]
                sharpe = intervals["sharpe_difference"]
                yield {
                    "strategy": name, "benchmark": key, "matched": matched, "length": length,
                    "relative_wealth": wealth.estimate, "wealth_lower": wealth.lower, "wealth_upper": wealth.upper,
                    "sharpe_delta": sharpe.estimate, "sharpe_lower": sharpe.lower, "sharpe_upper": sharpe.upper,
                    "wealth_draws": wealth.valid_draws, "sharpe_draws": sharpe.valid_draws,
                    "exposure_gap": active["common_exposure"] - control["common_exposure"],
                    "volatility_gap": active["annual_volatility"] / control["annual_volatility"] - 1
                    if control["annual_volatility"] else np.nan,
                    "drawdown_reduction": 1 - active["common_drawdown"] / control["common_drawdown"]
                    if control["common_drawdown"] else np.nan,
                }


def decision(performance: pd.DataFrame, contrasts: pd.DataFrame, spec: dict) -> pd.DataFrame:
    settings = spec["gate"]
    match = contrasts.loc[contrasts.matched].copy()
    match["match_ok"] = np.where(match.benchmark.str.endswith(":exposure"),
                                 match.exposure_gap.abs() <= settings["max_exposure_gap"],
                                 match.volatility_gap.abs() <= settings["max_volatility_gap"])
    match["sharpe_ok"] = match.sharpe_delta >= settings["min_sharpe_delta"]
    match["drawdown_ok"] = match.drawdown_reduction >= settings["min_drawdown_reduction"]
    match["wealth_ok"] = match.wealth_lower > -settings["max_wealth_sacrifice"]
    checks = ["match_ok", "sharpe_ok", "drawdown_ok", "wealth_ok"]
    gate = match.groupby("strategy")[checks].all()
    capital = performance.loc[performance.strategy.isin(spec["candidates"])].copy()
    capital["growth"] = 1 + capital.total_net_return
    positive = capital.groupby(["strategy", "asset", "cost"]).growth.prod() > 1
    gate["compounded_return_ok"] = positive.groupby("strategy").all()
    gate["passed"] = gate.all(axis=1)
    return gate.reset_index()


def run():
    if OUTPUT.exists() or REPORT.exists():
        raise FileExistsError("Existing Phase 5D experiments are preserved")
    _, _, _, hourly, _ = verified_inputs()
    prior_checksum = verify_receipt(PHASE5C_OUTPUT)
    prior = pd.read_csv(PHASE5C_OUTPUT / "performance.csv")
    prior_contrasts = pd.read_csv(PHASE5C_OUTPUT / "comparisons.csv")
    prior_gate = pd.read_csv(PHASE5C_OUTPUT / "gate.csv")
    prior_correlations = pd.read_csv(PHASE5C_OUTPUT / "correlations.csv")
    spec, settings = read_json(SPEC), read_json(SOURCE / "registered-inputs.json")
    starts = [pd.Timestamp(value, tz="UTC") for value in spec["fold_starts"]]
    if starts != [pd.Timestamp("2022-01-01", tz="UTC"), pd.Timestamp("2023-01-01", tz="UTC")]:
        raise ValueError("Phase 5D requires the two registered development folds")
    score_start = pd.Timestamp(spec["training_score_start"], tz="UTC")
    OUTPUT.mkdir(parents=True, exist_ok=False)
    _preserve_result(OUTPUT / "registration.json", {
        "spec": spec, "protocol_sha256": digest(PROTOCOL), "config_sha256": digest(SPEC),
        "source_code_sha256": _code_checksum(), "prior_receipt_sha256": prior_checksum,
        "phase5_registration_sha256": digest(SOURCE / "registered-inputs.json"),
        "versions": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
    })
    performance, contrasts, weights = [], [], []
    for asset, frame in hourly.items():
        if frame.timestamp.min() != START or frame.timestamp.max() + pd.Timedelta(hours=1) != END:
            raise ValueError("Hourly data is outside frozen development")
        dataset, = [item["sha256"] for item in settings["experiments"] if item["asset"] == asset and item["timeframe"] == "1h"]
        closes = daily_market_close(frame)
        target_series = {name: daily_targets(closes, params) for name, params in spec["candidates"].items()}
        for cost, scenario in spec["costs"].items():
            config = Config(initial_cash=settings["initial_cash"], quote_currency=settings["quote_currency"],
                            costs=Costs(**scenario), gap_policy=settings["gap_policy"], resource_policy=settings["resource_policy"])
            for start, end in zip(starts, (*starts[1:], END), strict=True):
                key = {"asset": asset, "year": start.year, "cost": cost}
                training = frame.loc[frame.timestamp.lt(start)]
                evaluation = frame.loc[frame.timestamp.ge(start) & frame.timestamp.lt(end)]

                def candidate_callbacks():
                    return {name: exposure_callback(params, target_series[name], spec["rebalance"])
                            for name, params in spec["candidates"].items()}

                matches = matches_for_fold(training, candidate_callbacks(), config, dataset, score_start, start)
                weights.extend({**key, "strategy": name, **asdict(match)} for name, pair in matches.items() for match in pair)
                static = {name: BASELINES[name](**settings["parameters"][name]).build() for name in ACTIVE}
                controls = {CASH: BENCHMARKS[CASH], MARKET: BENCHMARKS[MARKET], PARTIAL: buy_and_hold_at(spec["candidates"]["RISK-001"]["allocation"])}
                accounts = account_paths(evaluation, candidate_callbacks() | static | controls, config, dataset)
                for name, candidates in matches.items():
                    for match in candidates:
                        accounts[f"{name}:{match.criterion}"] = match.run(evaluation, dataset_id=dataset, config=config, data_kind="historical")
                metrics, daily, grids = evaluate(evaluation, accounts, config, start, end)
                prefix = f"{asset.replace('/', '-')}-{start.year}-{cost}"
                grids.to_csv(OUTPUT / f"{prefix}-hourly.csv")
                _preserve_result(OUTPUT / f"{prefix}-ledger.json", {
                    name: {"ledger": [asdict(tx) for tx in result.ledger],
                           "orders": [asdict(order) for order in result.orders], "warnings": result.warnings}
                    for name, result in accounts.items()
                })
                performance.extend({**key, "strategy": name, **metrics[name]} for name in metrics)
                contrasts.extend({**key, **row} for row in comparisons(metrics, daily, spec))
    frames = {name: pd.DataFrame(rows) for name, rows in (
        ("performance", performance), ("comparisons", contrasts), ("weights", weights)
    )}
    if tuple(map(len, frames.values())) != (120, 576, 48):
        raise ValueError("Incomplete Phase 5D study")
    frames["gate"] = decision(frames["performance"], frames["comparisons"], spec)
    for name, frame in frames.items():
        frame.to_csv(OUTPUT / f"{name}.csv", index=False)
    from .phase5d_report import render

    content = render(**frames, prior=prior, prior_gate=prior_gate, prior_contrasts=prior_contrasts,
                     prior_correlations=prior_correlations, primary_length=spec["bootstrap"]["primary_length"])
    with REPORT.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
    _preserve_result(OUTPUT / "receipt.json", {
        "outputs_sha256": {path.relative_to(ROOT).as_posix(): digest(path) for path in (*sorted(OUTPUT.iterdir()), REPORT)},
    })
    print("Completed three registered candidates, 120 portfolio paths, and 576 paired comparison rows.")


if __name__ == "__main__":
    run()
