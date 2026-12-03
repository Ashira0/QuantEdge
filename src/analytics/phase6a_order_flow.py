"""Run FLOW-001 from verified local development archives without network acquisition."""

from pathlib import Path
import platform

import numpy as np
import pandas as pd

from src.data_engine.order_flow import recover_development
from src.strategies.runner import _code_checksum, _preserve_result

from .order_flow_prediction import coefficient_intervals, daily_observations, diagnostics, fit, mse_reduction, pooled_intervals
from .phase5b_diagnostics import END, ROOT, SOURCE, digest, read_json, verified_inputs
from .phase5b_report import table
from .phase5d_exposure import verify_receipt
from .phase5f_time_series import OUTPUT as PRIOR

SPEC = ROOT / "configs/phase6a_order_flow.json"
PROTOCOL = ROOT / "docs/ORDER_FLOW_RESEARCH_PROTOCOL.md"
OUTPUT = ROOT / "experiments/runs/phase6a-order-flow-v1"
DATA = ROOT / "data/processed/phase6a-taker-flow-v1/development"
REPORT = ROOT / "reports/PHASE_6A_ORDER_FLOW_RESEARCH.md"


def gate_checks(coefficients, cells, pooled, selected, spec):
    criteria = spec["gate"]
    slope = coefficients.loc[coefficients.model.eq("combined") & coefficients.term.eq("flow"), "estimate"]
    checks = [
        ("minimum training combined flow coefficient", slope.min(), ">", 0),
        ("pooled price-only MSE reduction", pooled.estimate.iloc[0], ">=", criteria["min_mse_improvement"]),
        ("minimum block-length lower MSE endpoint", pooled.lower.min(skipna=False), ">", 0),
        ("asset-years with lower MSE", cells.improvement.gt(0).sum(), ">=", criteria["min_improving_cells"]),
        ("minimum selected high-residual observations", selected.high_residual_count.min(), ">=", criteria["min_selected_per_asset"]),
        ("equal-asset mean gross return on high-residual days", selected.high_residual_mean.mean(), ">=", criteria["min_selected_gross"]),
        ("equal-asset mean uplift on high-residual days", selected.high_residual_uplift.mean(), ">=", criteria["min_selected_uplift"]),
    ]
    result = pd.DataFrame(checks, columns=["criterion", "actual", "operator", "threshold"])
    result["passed"] = (result.operator.eq(">") & result.actual.gt(result.threshold)) | (
        result.operator.eq(">=") & result.actual.ge(result.threshold))
    return result


def render(quality, model_results, signals, coefficients, cells, pooled, gate):
    pct = {"unconditional", "up_frequency", "majority_direction_accuracy", "positive_flow_mean", "nonpositive_flow_mean",
           "high_residual_mean", "high_residual_uplift", "rmse", "mae", "accuracy",
           "estimate", "lower", "upper", "improvement"}
    result = "Predictive gate passed." if gate.passed.all() else (
        "The registered predictive gate failed. No trading candidate or portfolio result was produced.")
    return f"""# Phase 6A signed taker-volume results

{result}

FLOW-001 tested positive continuation beyond the previous day's price move, using a 2021 fit and fixed 2022–2023 forecasts. Returns are forward 24-hour open-to-open observations starting one hour after the decision. No execution is simulated. These development results reuse the calendar from earlier research and do not establish tradable alpha.

## Recovered data

{table(quality, "asset archives raw_rows accepted_rows missing_hours early_close_excluded duplicates zero_volume invalid_auxiliary nonfinite negative buy_exceeds_total invalid_trade_count inconsistent_zero inconsistent_units")}

The original normalized files retained trade counts and base volume. The research recovery adds quote total, taker base and quote volumes, and the source close timestamp. Unit checks use total, buy, and residual sell implied prices. New data and receipts reference locally checksum-verified archives and frozen accepted clock and OHLCV. No network acquisition was used.

## Out-of-fit forecasts

{table(model_results, "asset period model rmse mae accuracy pearson spearman", percent=pct)}

{table(signals, "asset period count unconditional up_frequency majority_direction_accuracy flow_pearson flow_spearman positive_flow_mean nonpositive_flow_mean high_residual_count high_residual_mean high_residual_uplift", percent=pct)}

High residual means standardized imbalance above its training upper quartile after removing its fitted price component. Its realized gross target return and unconditional uplift diagnose economic magnitude. Neither is portfolio P&L.

## Training coefficients

Coefficients are changes in simple target return per training standard deviation. Bounds are nominal 95% intervals at stationary expected length 10 days with fixed scaling.

{table(coefficients, "asset model term estimate lower upper", percent=pct)}

## Incremental combined-model MSE reduction

{table(cells, "asset period count improvement", percent=pct)}

{table(pooled, "length estimate lower upper", percent=pct)}

## Frozen gate

{table(gate, "criterion actual operator threshold passed")}

The gross hurdle compares selected target returns against an illustrative 60 bps stress round-trip. It omits realized spread, fees on changes in portfolio holdings, sizing, liquidity and market impact. All portfolio metrics are inapplicable to this predictive-only study when the gate fails.

[Frozen protocol](../docs/ORDER_FLOW_RESEARCH_PROTOCOL.md)
"""


def run():
    if any(path.exists() for path in (OUTPUT, DATA, REPORT)):
        raise FileExistsError("Existing study artifacts are preserved")
    old, _, _, hourly, _ = verified_inputs()
    prior = verify_receipt(PRIOR)
    spec = read_json(SPEC)
    if (spec["training_year"], spec["evaluation_years"]) != (2021, [2022, 2023]):
        raise ValueError("Only the registered development split is allowed")
    cutoff = pd.Timestamp("2022-01-01", tz="UTC")
    OUTPUT.mkdir(parents=True, exist_ok=False)
    DATA.mkdir(parents=True, exist_ok=False)
    recovered, quality, provenance = {}, [], {}
    for asset, accepted in sorted(hourly.items()):
        symbol = asset.replace("/", "")
        data, inputs, stats = recover_development(symbol, ROOT / "data/raw/binance-vision", accepted)
        path = DATA / f"{symbol}.csv"
        data.to_csv(path, index=False)
        recovered[asset] = data
        quality.append({"asset": asset, **stats})
        provenance[asset] = {"dataset_sha256": digest(path), "archive_inputs": inputs}
    _preserve_result(DATA / "manifest.json", {"data": provenance, "quality": quality,
                     "window": {"start": "2021-01-01T00:00:00Z", "end": "2024-01-01T00:00:00Z"}})
    _preserve_result(OUTPUT / "registration.json", {
        "spec": spec, "config_sha256": digest(SPEC), "protocol_sha256": digest(PROTOCOL),
        "source_code_sha256": _code_checksum(), "phase5f_receipt_sha256": prior,
        "phase5_registration_sha256": digest(SOURCE / "registered-inputs.json"), "research_dataset_sha256": digest(DATA / "manifest.json"),
        "accepted_hourly": {key: row["sha256"] for key, row in old.items() if row["timeframe"] == "1h"},
        "versions": {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__},
    })
    observations, fitted, summaries, coefficients = {}, {}, [], []
    for asset, data in recovered.items():
        sample = daily_observations(data, spec)
        model, train = fit(sample, cutoff, spec["high_residual_quantile"])
        observations[asset], fitted[asset] = sample, model
        summaries.append({"asset": asset, "last_fitted_exit": model.last_exit, "days_in_fit": len(train.dropna()),
                          "feature_mean": model.mean.to_dict(), "feature_scale": model.scale.to_dict(),
                          "high_residual": model.high_residual, "residual_model": model.flow_from_price.tolist(),
                          "coefficients": {key: value.tolist() for key, value in model.coefficients.items()}})
        coefficients.extend({"asset": asset, **row} for row in coefficient_intervals(model, train, spec["bootstrap"]))
    forecasts, calendar, cells = {}, {}, []
    for year in spec["evaluation_years"]:
        start = pd.Timestamp(f"{year}-01-01", tz="UTC")
        end = min(start + pd.DateOffset(years=1), END)
        offered = {asset: sample.loc[(sample.index >= start) & (sample.index < end) & (sample.label_exit < end)]
                   .dropna() for asset, sample in observations.items()}
        shared = None
        for sample in offered.values():
            shared = sample.index if shared is None else shared.intersection(sample.index)
        calendar_days = pd.date_range(start, end, freq="D", inclusive="left")
        errors = []
        for asset, sample in offered.items():
            scored = fitted[asset].predict(sample.loc[shared])
            forecasts[(asset, year)] = scored
            price = (scored["price-only"] - scored.target).pow(2)
            combined = (scored["combined"] - scored.target).pow(2)
            errors.append(pd.DataFrame({"price": price, "combined": combined}).reindex(calendar_days).to_numpy())
            cells.append({"asset": asset, "period": year, "count": len(scored),
                          "improvement": float(mse_reduction(price, combined))})
        calendar[year] = np.stack(errors, axis=1)
    models, signals = [], []
    for asset in fitted:
        periods = [(str(year), forecasts[asset, year]) for year in spec["evaluation_years"]]
        periods.append(("pooled", pd.concat([sample for _, sample in periods])))
        for period, sample in periods:
            signal, performance = diagnostics(sample)
            signals.append({"asset": asset, "period": period, **signal})
            models.extend({"asset": asset, "period": period, **row} for row in performance)
    tables = {key: pd.DataFrame(rows) for key, rows in (
        ("quality", quality), ("model_results", models), ("signals", signals), ("coefficients", coefficients),
        ("cells", cells), ("pooled", list(pooled_intervals(calendar, spec["bootstrap"])))
    )}
    tables["gate"] = gate_checks(tables["coefficients"], tables["cells"], tables["pooled"],
                                  tables["signals"][tables["signals"].period.eq("pooled")], spec)
    if tuple(map(len, tables.values())) != (2, 24, 6, 16, 4, 3, 7):
        raise ValueError("Incomplete registered study")
    for key, frame in tables.items():
        frame.to_csv(OUTPUT / f"{key}.csv", index=False)
    for (asset, year), frame in forecasts.items():
        frame.to_csv(OUTPUT / f"{asset.replace('/', '-')}-{year}-forecasts.csv", index_label="decision_utc")
    _preserve_result(OUTPUT / "fits.json", {"assets": summaries})
    with REPORT.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(render(**tables))
    _preserve_result(OUTPUT / "receipt.json", {"outputs_sha256": {
        path.relative_to(ROOT).as_posix(): digest(path) for path in (*sorted(OUTPUT.iterdir()), *sorted(DATA.iterdir()), REPORT)}})
    print("Completed 72 archive checks, four forecasting models in four asset-year cells, and the registered gate.")


if __name__ == "__main__":
    run()
