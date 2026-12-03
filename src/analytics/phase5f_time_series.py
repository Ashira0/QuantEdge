"""Run the single frozen time-series momentum experiment on development data."""

from dataclasses import asdict
from decimal import Decimal
import platform

import numpy as np
import pandas as pd

from src.backtesting.benchmarks import buy_and_hold_at
from src.backtesting.engine import Config
from src.execution.models import Costs, Signal
from src.strategies.runner import BENCHMARKS, _code_checksum, _preserve_result

from .benchmark_evaluation import DAY, HOUR
from .phase5b_diagnostics import END, MARKET, ROOT, SOURCE, digest, read_json, verified_inputs
from .phase5d_exposure import account_paths, evaluate, matches_for_fold, verify_receipt
from .phase5e_relative import OUTPUT as PRIOR
from .phase5b_report import table
from .relative_momentum_stats import draw_folds, interval, mean_valid, paired_portfolios

SPEC = ROOT / "configs/phase5f_time_series.json"
PROTOCOL = ROOT / "docs/TIME_SERIES_MOMENTUM_STUDY.md"
OUTPUT = ROOT / "experiments/runs/phase5f-time-series-v1"
REPORT = ROOT / "reports/PHASE_5F_TIME_SERIES_MOMENTUM.md"
CANDIDATE = "momentum-180d"
MATCHES = ("exposure-matched", "volatility-matched")
COSTED = ("base", "stress")


def daily_closes(frame):
    stamps = pd.DatetimeIndex(frame.timestamp) + HOUR
    midnight = stamps == stamps.floor(DAY)
    return pd.Series(frame.close.to_numpy(dtype=float)[midnight], index=stamps[midnight]).asfreq("D")


def momentum(closes, lookback):
    return np.log(closes).diff(lookback)


def momentum_policy(feature, weight):
    first = True

    def on_close(context):
        nonlocal first
        stamp = context.position.timestamp
        eligible = first or (stamp.day_of_week == 0 and stamp == stamp.floor(DAY))
        first = False
        if eligible:
            value = feature.get(stamp.floor(DAY), np.nan)
            if pd.notna(value):
                if value > 0 and not context.position.quantity:
                    return Signal("target_exposure", weight)
                if value <= 0 and context.position.quantity:
                    return Signal("target_exposure", 0)
        return None

    return on_close


def prediction_samples(closes, feature, start, end, forward):
    offset = pd.Timedelta(days=forward)
    dates = pd.date_range(start, end - offset, freq="W-MON")
    returns = closes.reindex(dates + offset).to_numpy() / closes.reindex(dates).to_numpy() - 1
    return pd.DataFrame({"signal": feature.reindex(dates), "forward": returns}, index=dates)


def weekly_inference(samples, bootstrap):
    assets = tuple(samples)
    scope = tuple(samples[assets[0]])
    summaries = []
    for period in (*scope, "pooled"):
        years = scope if period == "pooled" else (period,)
        arrays = [np.stack([samples[asset][year][["signal", "forward"]].to_numpy() for asset in assets], axis=1)
                  for year in years]
        observed = {}
        for asset in assets:
            joined = pd.concat([samples[asset][year] for year in years]).dropna()
            signal, future = joined.signal, joined.forward
            positive, negative = signal.gt(0), signal.le(0)
            accuracy = (positive & future.gt(0)) | (negative & future.lt(0))
            direction_available = future.ne(0)
            up_frequency = future.gt(0)[direction_available].mean()
            observed[asset] = {
                "samples": len(joined), "positive_weeks": int(positive.sum()), "nonpositive_weeks": int(negative.sum()),
                "unconditional": future.mean(), "up_frequency": up_frequency,
                "accuracy": accuracy[direction_available].mean(), "constant_accuracy": max(up_frequency, 1-up_frequency),
                "after_positive": future[positive].mean(), "after_nonpositive": future[negative].mean(),
                "pearson": signal.corr(future), "spearman": signal.rank().corr(future.rank()),
            }
        for length in bootstrap["weekly_lengths"]:
            rng = np.random.default_rng(bootstrap["seed"])
            draws = draw_folds(rng, arrays, length, bootstrap["draws"])
            signal, forward = draws[..., 0], draws[..., 1]
            conditional = (mean_valid(np.where(signal > 0, forward, np.nan), axis=1)
                           - mean_valid(np.where(signal <= 0, forward, np.nan), axis=1))
            contrast = []
            for index, asset in enumerate(assets):
                values = observed[asset]
                point = values["after_positive"] - values["after_nonpositive"]
                lower, upper = interval(conditional[:, index], .05)
                contrast.append(point)
                summaries.append({"period": period, "asset": asset, "length": length, **values,
                                  "contrast": point, "lower": lower, "upper": upper})
            lower, upper = interval(conditional.mean(axis=1), .05)
            summaries.append({"period": period, "asset": "equal-asset", "length": length,
                              "contrast": np.mean(contrast), "lower": lower, "upper": upper})
    return pd.DataFrame(summaries)


def review_gate(prediction, relative, spec):
    cut = spec["gate"]
    primary_week = spec["bootstrap"]["primary_weeks"]
    signal = prediction[prediction.period.eq("pooled")]
    asset_signal = signal[signal.asset.ne("equal-asset") & signal.length.eq(primary_week)]
    combined = signal[signal.asset.eq("equal-asset")]
    checks = [
        ("prediction", "minimum weeks per asset and signal state", asset_signal[["positive_weeks", "nonpositive_weeks"]].to_numpy().min(), ">=", cut["min_regime_weeks_per_asset"]),
        ("prediction", "worst pooled asset contrast", asset_signal.contrast.min(skipna=False), ">", 0),
        ("prediction", "equal-asset pooled contrast", combined[combined.length.eq(primary_week)].contrast.iat[0], ">=", cut["min_signal_contrast"]),
        ("prediction", "lowest equal-asset interval endpoint across lengths", combined.lower.min(skipna=False), ">", 0),
    ]
    for cost in COSTED:
        pairs = relative[relative.cost.eq(cost) & relative.benchmark.isin(MATCHES)]
        joint = pairs[pairs.period.eq("pooled")]
        primary = joint[joint.length.eq(spec["bootstrap"]["primary_days"])]
        annual = pairs[pairs.period.ne("pooled") & pairs.length.eq(spec["bootstrap"]["primary_days"])]
        checks += [
            (cost, "worst pooled matched relative wealth", primary.relative_wealth.min(skipna=False), ">=", cut["min_relative_wealth"]),
            (cost, "worst pooled matched Sharpe delta", primary.sharpe_delta.min(skipna=False), ">=", cut["min_sharpe_delta"]),
            (cost, "lowest adjusted wealth endpoint across lengths", joint.wealth_lower.min(skipna=False), ">", 0),
            (cost, "lowest annual two-asset mean matched wealth", annual.groupby(["period", "benchmark"]).relative_wealth.mean().min(), ">", 0),
            (cost, "largest exposure-match gap", annual[annual.benchmark.eq(MATCHES[0])].exposure_gap.abs().max(skipna=False), "<=", cut["max_exposure_gap"]),
            (cost, "largest volatility-match gap", annual[annual.benchmark.eq(MATCHES[1])].volatility_gap.abs().max(skipna=False), "<=", cut["max_volatility_gap"]),
        ]
    result = pd.DataFrame(checks, columns=["scope", "criterion", "actual", "operator", "threshold"])
    result["passed"] = ((result.operator.eq(">") & result.actual.gt(result.threshold))
                        | (result.operator.eq(">=") & result.actual.ge(result.threshold))
                        | (result.operator.eq("<=") & result.actual.le(result.threshold)))
    return result


def render(performance, relative, prediction, gate):
    pct = {"net", "annualized", "common_drawdown", "common_intrabar_bound", "common_exposure", "annual_volatility",
           "relative_wealth", "wealth_lower", "wealth_upper", "exposure_gap", "volatility_gap", "unconditional",
           "up_frequency", "accuracy", "constant_accuracy", "after_positive", "after_nonpositive", "contrast", "lower", "upper"}
    verdict = "The gate passed. A candidate was frozen for independent review." if gate.passed.all() else (
        "The predictive and economic conditions are shown separately below. The overall gate failed. "
        "Stop further indicator-based strategy testing on BTC/ETH under the current protocol.")
    return f"""# Phase 5F time-series momentum

{verdict}

One 180-day hypothesis. All paths are development simulations. The zero-cost account is a gross diagnostic and has no bearing on acceptance. Annual comparisons restart in cash. Daily risk uses 365-day annualization. Drawdown uses common hourly marks. Profit factor is based on completed flat-to-flat trades and is undefined when there are no losing completed trades.

## Predictive evidence at the primary block length

{table(prediction[prediction.length.eq(2)], "period asset samples positive_weeks nonpositive_weeks unconditional up_frequency accuracy constant_accuracy pearson spearman after_positive after_nonpositive contrast lower upper", percent=pct)}

## Complete performance

{table(performance, "asset year cost account start end net annualized daily_sharpe sortino common_drawdown common_intrabar_bound annual_volatility common_exposure profit_factor turnover notional fees slippage execution_costs_usdt fills", percent=pct)}

## Primary portfolio comparisons

{table(relative[relative.length.eq(10)], "asset period cost benchmark relative_wealth wealth_lower wealth_upper sharpe_delta sharpe_lower sharpe_upper exposure_gap volatility_gap", percent=pct)}

## Frozen gate

{table(gate, "scope criterion actual operator threshold passed")}

The file receipt covers synchronized prediction samples, matches, all block-length sensitivities, ledgers, and marks. The short development window, dependence between markets, shared years, prior research on the same dates and stylized execution limit inference. Results do not establish independent validation or commercial viability.

[Registered study](../docs/TIME_SERIES_MOMENTUM_STUDY.md)
"""


def run():
    if OUTPUT.exists() or REPORT.exists():
        raise FileExistsError("Existing Phase 5F artifacts are preserved")
    old, _, _, hourly, _ = verified_inputs()
    previous = verify_receipt(PRIOR)
    spec = read_json(SPEC)
    starts = [pd.Timestamp(value, tz="UTC") for value in spec["evaluation_starts"]]
    training_start = pd.Timestamp(spec["training_start"], tz="UTC")
    if starts != list(pd.to_datetime(["2022-01-01", "2023-01-01"], utc=True)) or training_start != pd.Timestamp("2021-07-01", tz="UTC"):
        raise ValueError("Only the registered development folds are allowed")
    bounds = list(zip(starts, (*starts[1:], END), strict=True))
    bootstrap = spec["bootstrap"]
    OUTPUT.mkdir(parents=True, exist_ok=False)
    registration = {"spec": spec, "source_code_sha256": _code_checksum(), "config_sha256": digest(SPEC),
                    "protocol_sha256": digest(PROTOCOL), "phase5e_receipt_sha256": previous,
                    "inputs": {key: val["sha256"] for key, val in old.items() if val["timeframe"] == "1h"},
                    "versions": {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__}}
    _preserve_result(OUTPUT / "registration.json", registration)
    performance, weights, relative, samples = [], [], [], {}
    for asset, frame in hourly.items():
        dataset, = [row["sha256"] for row in old.values() if row["asset"] == asset and row["timeframe"] == "1h"]
        close = daily_closes(frame)
        feature = momentum(close, spec["lookback_days"])
        samples[asset] = {str(start.year): prediction_samples(close, feature, start, end, spec["forward_days"]) for start, end in bounds}
        pd.concat(samples[asset]).to_csv(OUTPUT / f"{asset.replace('/', '-')}-weeks.csv")
        for cost, params in spec["costs"].items():
            daily = {}
            config = Config(initial_cash=spec["initial_cash"], costs=Costs(**params), gap_policy="cancel", resource_policy="reduce")
            for start, end in bounds:
                key = {"asset": asset, "cost": cost, "year": start.year}
                train = frame.loc[(frame.timestamp >= training_start) & (frame.timestamp < start)]
                fold = frame.loc[(frame.timestamp >= start) & (frame.timestamp < end)]
                training = {CANDIDATE: momentum_policy(feature, Decimal(spec["risky_weight"]))}
                fits = matches_for_fold(train, training, config, dataset, training_start, start)[CANDIDATE]
                weights.extend({**key, **asdict(match)} for match in fits)
                controls = BENCHMARKS | {"buy-and-hold-50": buy_and_hold_at(Decimal(spec["fixed_weight"])),
                                         CANDIDATE: momentum_policy(feature, Decimal(spec["risky_weight"]))}
                accounts = account_paths(fold, controls, config, dataset)
                for name, match in zip(MATCHES, fits, strict=True):
                    accounts[name] = match.run(fold, dataset_id=dataset, config=config, data_kind="historical")
                metrics, daily_paths, grids = evaluate(fold, accounts, config, start, end)
                daily[start.year] = pd.DataFrame(daily_paths)
                file = OUTPUT / f"{asset.replace('/', '-')}-{cost}-{start.year}"
                grids.to_csv(file.with_suffix(".csv"))
                _preserve_result(file.with_suffix(".json"), {name: {
                    "fills": [asdict(item) for item in result.ledger], "trades": [asdict(item) for item in result.trades],
                    "orders": [asdict(item) for item in result.orders], "warnings": result.warnings
                } for name, result in accounts.items()})
                for name, result in accounts.items():
                    performance.append({**key, "account": name, "start": float(result.starting_equity),
                                        "end": float(result.ending_equity), "net": metrics[name]["total_net_return"],
                                        "annualized": result.performance.annualized_return, "sortino": result.performance.sortino,
                                        "profit_factor": result.performance.profit_factor,
                                        "notional": float(sum(item.fill.notional for item in result.ledger)), **metrics[name]})
            cost_metrics = pd.DataFrame([row for row in performance if row["asset"] == asset and row["cost"] == cost])
            for benchmark in sorted(set(next(iter(daily.values()))) - {CANDIDATE}):
                pairs = {year: frame[[CANDIDATE, benchmark]].set_axis(["candidate", "benchmark"], axis=1) for year, frame in daily.items()}
                periods = [(str(year), [frame]) for year, frame in pairs.items()] + [("pooled", list(pairs.values()))]
                for period, folds in periods:
                    pool = period == "pooled"
                    family = bootstrap["net_family_size"] if pool and cost in COSTED and benchmark in MATCHES else 1
                    grouped = cost_metrics if pool else cost_metrics[cost_metrics.year.eq(int(period))]
                    exposure = grouped.groupby("account").common_exposure.mean()
                    vol = pd.concat(folds).std()
                    relative.extend({"asset": asset, "cost": cost, "benchmark": benchmark, "period": period,
                                     "exposure_gap": exposure[CANDIDATE] - exposure[benchmark],
                                     "volatility_gap": vol.candidate / vol.benchmark - 1 if vol.benchmark else np.nan, **item}
                                    for item in paired_portfolios(folds, bootstrap, family))
    results = pd.DataFrame(performance)
    comparisons = pd.DataFrame(relative).sort_values(["asset", "cost", "benchmark", "period", "length"])
    prediction = weekly_inference(samples, bootstrap)
    gate = review_gate(prediction, comparisons, spec)
    if (len(results), len(comparisons), len(prediction), len(weights)) != (84, 324, 27, 24):
        raise ValueError("Incomplete registered experiment")
    for name, frame in {"performance": results, "comparisons": comparisons, "prediction": prediction,
                        "matches": pd.DataFrame(weights), "gate": gate}.items():
        frame.to_csv(OUTPUT / f"{name}.csv", index=False)
    content = render(results, comparisons, prediction, gate)
    with REPORT.open("x", encoding="utf-8", newline="\n") as file:
        file.write(content)
    if gate.passed.all():
        _preserve_result(OUTPUT / "validation-candidate.json", {"registration": registration, "validation_status": "sealed"})
    _preserve_result(OUTPUT / "receipt.json", {"outputs_sha256": {
        path.relative_to(ROOT).as_posix(): digest(path) for path in (*sorted(OUTPUT.iterdir()), REPORT)}})
    print("Completed TSM-001, 84 account paths and 324 paired interval rows.")


if __name__ == "__main__":
    run()
