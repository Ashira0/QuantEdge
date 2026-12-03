"""Execute the single registered development-only relative-momentum study."""

from decimal import Decimal
from pathlib import Path
import platform

import numpy as np
import pandas as pd

from src.backtesting.multi_asset import run_multi_asset, synchronize
from src.execution.models import Costs, ONE, ZERO
from src.strategies.runner import _code_checksum, _preserve_result

from .benchmark_evaluation import DAY, HOUR, daily_returns
from .phase5b_diagnostics import END, ROOT, SOURCE, digest, read_json, verified_inputs
from .phase5d_exposure import OUTPUT as PRIOR, verify_receipt
from .relative_momentum_stats import paired_portfolios, predictive_intervals
from .uncertainty import sharpe

SPEC = ROOT / "configs/phase5e_relative_momentum.json"
PROTOCOL = ROOT / "docs/RELATIVE_MOMENTUM_STUDY.md"
OUTPUT = ROOT / "experiments/runs/phase5e-relative-v1"
REPORT = ROOT / "reports/PHASE_5E_RELATIVE_MOMENTUM.md"
ASSETS = ("BTC/USDT", "ETH/USDT")
CANDIDATE = "relative-30d"
PRIMARY = "weekly-equal"
MATCHES = ("exposure-matched", "volatility-matched")
COSTED = ("base", "stress")


def market_midnights(bars):
    close = bars.xs("close", axis=1, level=1).copy()
    close.index += HOUR
    return close.loc[close.index == close.index.floor(DAY)].asfreq("D")


def relative_signal(midnight, lookback):
    relative = midnight.pct_change(lookback, fill_method=None)
    return (relative[ASSETS[0]] - relative[ASSETS[1]]).rename("signal")


def weekly_observations(midnight, signal, start, end, forward_days):
    forward = pd.Timedelta(days=forward_days)
    dates = pd.date_range(start, end - forward, freq="W-MON")
    present = midnight.reindex(dates).to_numpy()
    future = midnight.reindex(dates + forward).to_numpy()
    result = pd.DataFrame({"signal": signal.reindex(dates)}, index=dates)
    changes = future / present - 1
    result["forward_spread"] = changes[:, 0] - changes[:, 1]
    sign = np.sign(result.signal)
    result["signed_return"] = sign * result.forward_spread
    available = result.signed_return.notna() & sign.ne(0)
    result["hit"] = sign.eq(np.sign(result.forward_spread)).astype(float).where(available)
    return result


def allocate(weight, btc_share):
    return {ASSETS[0]: weight * btc_share, ASSETS[1]: weight * (ONE - btc_share)}


def clock_policy(weights, *, recurring, retry_initial=True):
    first_close = True

    def decide(stamp, initialized):
        nonlocal first_close
        weekly = recurring and stamp.day_of_week == 0 and stamp == stamp.floor(DAY)
        initial = not initialized and (first_close or retry_initial)
        first_close = False
        if initial or weekly:
            return weights(stamp)
        return None

    return decide


def simulate(bars, spec, signal, initial, cost, weights=None):
    target = Decimal(spec["risky_weight"])
    leader = Decimal(spec["leader_share"])
    half = Decimal("0.5")

    def tilted(stamp):
        value = signal.get(stamp.floor(DAY), np.nan)
        if pd.isna(value):
            return None
        return allocate(target, leader if value > 0 else ONE - leader if value < 0 else half)

    def fixed(amount, share, recurring):
        return clock_policy(lambda _: allocate(amount, share), recurring=recurring)

    strategies = {CANDIDATE: clock_policy(tilted, recurring=True, retry_initial=False), PRIMARY: fixed(target, half, True)}
    if weights is not None:
        strategies |= {
            "initial-equal": fixed(target, half, False), "btc-passive": fixed(target, ONE, False),
            "eth-passive": fixed(target, ZERO, False), "cash": lambda *_: None,
            **{name: fixed(weight, half, True) for name, weight in weights.items()},
        }
    return {name: run_multi_asset(bars, policy, initial=initial, costs=cost)
            for name, policy in strategies.items()}


def fit_weights(training, cutoff, target):
    equity = {name: result.marks.loc[result.marks.index < cutoff] for name, result in training.items()}
    candidate, equal = equity[CANDIDATE], equity[PRIMARY]
    active, passive = daily_returns(candidate.equity), daily_returns(equal.equity)
    if not active.index.equals(passive.index) or passive.std() <= 0:
        raise ValueError("Training portfolios require aligned daily observations and nonzero passive volatility")
    exposure = candidate.exposure.iloc[1:].mean()
    volatility_weight = float(target) * active.std() / passive.std()
    weights = {name: Decimal(str(np.clip(value, 0, 1))) for name, value in zip(MATCHES, (exposure, volatility_weight), strict=True)}
    return weights, {"last_exposure_mark": candidate.index[-1], "last_volatility_mark": active.index[-1],
                     "train_mean_exposure": exposure, "volatility_weight_before_clip": volatility_weight}


def summarize(result, days):
    marks = result.marks
    equity = marks.equity
    notional, fees, slip, spread = [float(sum(row[column] for row in result.ledger))
                                  for column in ("notional", "fee", "slippage_cost", "spread_cost")]
    factor = equity.iloc[-1] / equity.iloc[0]
    downside = np.sqrt(np.minimum(days, 0).pow(2).mean())
    pnl = [item["net_pnl"] for item in result.closed_trades]
    loss = -sum(value for value in pnl if value < ZERO)
    return {
        "start": equity.iloc[0], "end": equity.iloc[-1], "net": factor - 1, "annualized": factor ** (365 / len(days)) - 1,
        "sharpe": float(sharpe(days.to_numpy())), "sortino": days.mean() * np.sqrt(365) / downside if downside else np.nan,
        "drawdown": 1 - (equity / equity.cummax()).min(), "volatility": days.std() * np.sqrt(365),
        "profit_factor": float(sum(value for value in pnl if value > ZERO) / loss) if loss else np.nan,
        "notional": notional, "costs": fees + slip + spread, "fee": fees, "slippage": slip, "spread": spread,
        "turnover": notional / equity.iloc[1:].mean(), "fills": len(result.ledger),
        "missing_open_batches": sum(event["status"] == "cancelled-gap" for event in result.batch_events),
        "exposure": marks.exposure.iloc[1:].mean(), "btc_weight": marks[f"weight_{ASSETS[0]}"].iloc[1:].mean(),
        "eth_weight": marks[f"weight_{ASSETS[1]}"].iloc[1:].mean(),
        "end_btc_weight": marks[f"weight_{ASSETS[0]}"].iloc[-1], "end_eth_weight": marks[f"weight_{ASSETS[1]}"].iloc[-1],
    }


def evaluate_gate(prediction, comparisons, performance, returns, spec):
    counts = []
    thresholds = spec["gate"]
    forward = prediction[prediction.length == spec["bootstrap"]["primary_weeks"]]
    pooled = forward[forward.period == "pooled"].iloc[0]
    counts.append(("signal", "positive signed spread in both years", float(forward[forward.period != "pooled"].signed_return.min(skipna=False)), 0.0, ">"))
    counts.append(("signal", "minimum pooled weekly signed return", float(pooled.signed_return), thresholds["min_weekly_signed_return"], ">="))
    counts.append(("signal", "signed-return interval lower endpoint across lengths",
                   float(prediction[prediction.period == "pooled"].signed_lower.min(skipna=False)), 0.0, ">"))
    for cost in COSTED:
        relative = comparisons[(comparisons.cost == cost) & (comparisons.benchmark == PRIMARY)]
        joint = relative[relative.period == "pooled"]
        primary = joint[joint.length == spec["bootstrap"]["primary_days"]].iloc[0]
        annual = relative[(relative.period != "pooled") & (relative.length == spec["bootstrap"]["primary_days"])]
        counts += [
            (cost, "pooled annualized relative wealth", float(primary.relative_wealth), thresholds["min_relative_growth"], ">="),
            (cost, "relative wealth in both years", float(annual.relative_wealth.min()), 0.0, ">"),
            (cost, "family-adjusted wealth interval lower endpoint across lengths", float(joint.wealth_lower.min(skipna=False)), 0.0, ">"),
            (cost, "pooled Sharpe delta", float(primary.sharpe_delta), thresholds["min_sharpe_delta"], ">="),
        ]
        exposures = performance[performance.cost == cost].pivot(index="year", columns="account", values="exposure")
        counts.append((cost, "maximum annual exposure gap", float((exposures[CANDIDATE] - exposures[PRIMARY]).abs().max()),
                       thresholds["max_exposure_gap"], "<="))
        days = pd.concat([frame for (scenario, _), frame in returns.items() if scenario == cost])
        gap = abs(days[CANDIDATE].std() / days[PRIMARY].std() - 1)
        counts.append((cost, "pooled absolute relative volatility gap", float(gap), thresholds["max_volatility_gap"], "<="))
        matched = comparisons[(comparisons.cost == cost) & (comparisons.period == "pooled")
                              & (comparisons.length == spec["bootstrap"]["primary_days"]) & comparisons.benchmark.isin(MATCHES)]
        counts.append((cost, "minimum pooled wealth advantage versus matched controls", float(matched.relative_wealth.min()), 0.0, ">"))
    result = pd.DataFrame(counts, columns=["scope", "criterion", "actual", "threshold", "comparison"])
    result["passed"] = ((result.comparison.eq(">") & result.actual.gt(result.threshold))
                        | (result.comparison.eq(">=") & result.actual.ge(result.threshold))
                        | (result.comparison.eq("<=") & result.actual.le(result.threshold)))
    return result


def run():
    from .phase5e_report import render

    if OUTPUT.exists() or REPORT.exists():
        raise FileExistsError("Existing Phase 5E artifacts are preserved")
    old, _, _, hourly, _ = verified_inputs()
    prior = verify_receipt(PRIOR)
    spec = read_json(SPEC)
    starts = [pd.Timestamp(value, tz="UTC") for value in spec["evaluation_starts"]]
    training_start = pd.Timestamp(spec["training_start"], tz="UTC")
    if starts != list(pd.to_datetime(["2022-01-01", "2023-01-01"], utc=True)) or training_start != pd.Timestamp("2021-02-01", tz="UTC"):
        raise ValueError("Unregistered split")
    bounds = list(zip(starts, (*starts[1:], END), strict=True))
    initial = Decimal(spec["initial_cash"])
    target = Decimal(spec["risky_weight"])
    common = synchronize({name: hourly[name] for name in ASSETS})
    if common.index[-1] + HOUR != END:
        raise ValueError("Synchronized input is outside the development scope")
    midnight = market_midnights(common)
    signal = relative_signal(midnight, spec["lookback_days"])
    OUTPUT.mkdir(parents=True, exist_ok=False)
    registration = {
        "spec": spec, "source_code_sha256": _code_checksum(), "config_sha256": digest(SPEC),
        "protocol_sha256": digest(PROTOCOL), "phase5_registration_sha256": digest(SOURCE / "registered-inputs.json"),
        "phase5d_receipt_sha256": prior, "datasets": {key: value["sha256"] for key, value in old.items() if value["timeframe"] == "1h"},
        "versions": {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__},
    }
    _preserve_result(OUTPUT / "registration.json", registration)
    weekly = [weekly_observations(midnight, signal, start, end, spec["forward_days"]) for start, end in bounds]
    observations = pd.concat(weekly)
    observation_summary = [{"period": tag, **row} for tag, folds in ((str(starts[0].year), weekly[:1]),
                           (str(starts[1].year), weekly[1:]), ("pooled", weekly)) for row in predictive_intervals(folds, spec["bootstrap"])]
    observations.to_csv(OUTPUT / "weekly_prediction_samples.csv", index_label="decision_utc")
    performance, matches, returns = [], [], {}
    for scenario, settings in spec["costs"].items():
        costs = Costs(**settings)
        for start, end in bounds:
            training = common.loc[(common.index >= training_start) & (common.index < start)]
            fold = common.loc[(common.index >= start) & (common.index < end)]
            if fold.index[0] != start or fold.index[-1] + HOUR != end:
                raise ValueError("Folds require exact opening and ending marks")
            fit = simulate(training, spec, signal, initial, costs)
            weights, timing = fit_weights(fit, start, target)
            key = {"cost": scenario, "year": start.year}
            matches.append({**key, **timing, **weights})
            accounts = simulate(fold, spec, signal, initial, costs, weights)
            daily = {name: daily_returns(result.marks.equity) for name, result in accounts.items()}
            if any(len(series) != (end - start).days for series in daily.values()):
                raise ValueError("Evaluation days are incomplete")
            returns[scenario, start.year] = pd.DataFrame(daily)
            performance.extend({**key, "account": name, **summarize(result, daily[name])} for name, result in accounts.items())
            path = OUTPUT / f"{scenario}-{start.year}"
            pd.concat({name: result.marks for name, result in accounts.items()}, axis=1).to_csv(path.with_suffix(".csv"))
            _preserve_result(path.with_suffix(".json"), {name: {"fills": result.ledger, "orders": result.orders,
                             "batches": result.batch_events, "closed_trades": result.closed_trades} for name, result in accounts.items()})
    comparisons = []
    for scenario in spec["costs"]:
        for benchmark in returns[scenario, starts[0].year].columns.drop(CANDIDATE):
            daily = [returns[scenario, start.year][[CANDIDATE, benchmark]].set_axis(["candidate", "benchmark"], axis=1) for start in starts]
            periods = [(str(start.year), [frame]) for start, frame in zip(starts, daily, strict=True)] + [("pooled", daily)]
            for period, frames in periods:
                family = spec["bootstrap"]["net_family_size"] if period == "pooled" and benchmark == PRIMARY and scenario in COSTED else 1
                comparisons.extend({"cost": scenario, "benchmark": benchmark, "period": period, **item}
                                   for item in paired_portfolios(frames, spec["bootstrap"], family))
    tables = {name: pd.DataFrame(records) for name, records in (
        ("performance", performance), ("comparisons", comparisons), ("prediction", observation_summary), ("fits", matches)
    )}
    if tuple(map(len, tables.values())) != (48, 189, 9, 6):
        raise ValueError("Incomplete registered study")
    tables["gate"] = evaluate_gate(tables["prediction"], tables["comparisons"], tables["performance"], returns, spec)
    for name, data in tables.items():
        data.to_csv(OUTPUT / f"{name}.csv", index=False)
    content = render(**tables, spec=spec)
    with REPORT.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
    if tables["gate"].passed.all():
        _preserve_result(OUTPUT / "validation-candidate.json", {
            "candidate": registration, "phase5e_registration_sha256": digest(OUTPUT / "registration.json"),
            "authorization_required": True, "validation_status": "sealed",
        })
    _preserve_result(OUTPUT / "receipt.json", {"outputs_sha256": {
        path.relative_to(ROOT).as_posix(): digest(path) for path in (*sorted(OUTPUT.iterdir()), REPORT)
    }})
    print("Completed REL-001, six cost/fold cells, 48 account paths and 189 paired interval rows.")


if __name__ == "__main__":
    run()
