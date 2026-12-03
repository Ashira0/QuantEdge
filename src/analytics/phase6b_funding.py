"""FUND-001 fixed funding-reversal forecasts from bounded official data."""

import numpy as np
import pandas as pd

from src.data_engine.binance_funding import END, START, SYMBOLS
from src.strategies.runner import _code_checksum, _preserve_result

from .order_flow_prediction import coefficient_intervals, design, diagnostics, fit, hourly_grid, mse_reduction
from .phase5b_diagnostics import ROOT, SOURCE, digest, read_json, verified_inputs
from .phase5b_report import table
from .phase6a_order_flow import OUTPUT as PRIOR
from .relative_momentum_stats import draw_folds, interval, mean_valid

SPEC = ROOT / "configs/phase6b_funding.json"
PROTOCOL = ROOT / "docs/FUNDING_RATE_RESEARCH_PROTOCOL.md"
DATA = ROOT / "data/processed/phase6b-funding-v1/development"
OUTPUT = ROOT / "experiments/runs/phase6b-funding-v1"
REPORT = ROOT / "reports/PHASE_6B_FUNDING_RATE_RESEARCH.md"


def cumulative_funding(frame, decisions, window, delay):
    actual = pd.DatetimeIndex(frame.settlement_utc)
    if not actual.is_unique or not actual.is_monotonic_increasing or actual.tz is None:
        raise ValueError("Expected strictly ordered UTC funding settlements")
    available = actual + delay
    intervals = frame.audit_interval_hours.to_numpy()
    rates = frame.funding_rate.to_numpy(dtype=float)
    slots = pd.DatetimeIndex(frame.nominal_slot_utc)
    left = available.searchsorted(decisions - window, side="right")
    right = available.searchsorted(decisions, side="right")
    result = np.full(len(decisions), np.nan)
    for index, (i, j) in enumerate(zip(left, right, strict=True)):
        subslots = slots[i:j]
        intervals_match = np.equal((subslots[1:] - subslots[:-1]) / pd.Timedelta(hours=1), intervals[i + 1:j]).all()
        if intervals[i:j].sum() == window / pd.Timedelta(hours=1) and intervals_match and np.isfinite(rates[i:j]).all():
            result[index] = rates[i:j].sum()
    return pd.Series(result, index=decisions)


def observations(spot, funding, spec):
    grid = hourly_grid(spot)
    hours, lag, forward = (spec[key] for key in ("feature_hours", "execution_delay_hours", "forward_hours"))
    dates = grid.index[grid.index.hour == spec["decision_hour_utc"]]
    observed = grid.open.rolling(hours).count().shift(1).eq(hours)
    price = np.log(grid.close.shift(1) / grid.open.shift(hours)).where(observed)
    complete = grid.open.rolling(forward + 1).count().shift(-(lag + forward)).eq(forward + 1)
    target = (grid.open.shift(-(lag + forward)) / grid.open.shift(-lag) - 1).where(complete)
    funding_feature = cumulative_funding(funding, dates, pd.Timedelta(hours=hours),
                                         pd.Timedelta(hours=spec["observation_delay_hours"]))
    # The shared regression utility calls its second predictor 'flow'. The
    # data, artifacts and report for this study label it realized funding.
    return pd.DataFrame({"price": price.reindex(dates), "flow": funding_feature, "target": target.reindex(dates),
                         "label_exit": dates + pd.Timedelta(hours=lag + forward)}, index=dates)


def fit_funding(samples, cutoff, quantiles):
    model, train = fit(samples, cutoff, quantiles[1])
    complete = train.dropna(subset=["price", "flow", "target"])
    scaled = (complete[["price", "flow"]] - model.mean) / model.scale
    residual = scaled.flow - design(scaled, ("price",)) @ model.flow_from_price
    low = float(np.quantile(residual, quantiles[0]))
    return model, train, low


def score(sample, model, low):
    predicted = model.predict(sample)
    scaled = (sample[["price", "flow"]] - model.mean) / model.scale
    residual = scaled.flow - design(scaled, ("price",)) @ model.flow_from_price
    return predicted.assign(low_residual=residual.le(low))


def contrast_stats(calendar, bootstrap):
    arrays = list(calendar.values())
    all_days = np.concatenate(arrays)

    def statistics(data):
        p, q, lo, hi = (data[..., k] for k in range(4))
        shape = (len(data), -1)
        contrast = (mean_valid(lo, axis=1) - mean_valid(hi, axis=1)).mean(axis=1)
        return mse_reduction(p.reshape(shape), q.reshape(shape)), contrast

    point_mse, point_reversal = statistics(all_days[None, ...])
    for length in bootstrap["lengths"]:
        draws = draw_folds(np.random.default_rng(bootstrap["seed"]), arrays, length, bootstrap["draws"])
        mse, reversal = statistics(draws)
        mlo, mhi = interval(mse, .05)
        rlo, rhi = interval(reversal, .05)
        yield {"length": length, "mse": point_mse[0], "mse_lower": mlo, "mse_upper": mhi,
               "reversal": point_reversal[0], "reversal_lower": rlo, "reversal_upper": rhi}


def decision(coeffs, cells, pooled, tails, spec):
    cut = spec["gate"]
    slopes = coeffs[coeffs.model.eq("combined") & coeffs.term.eq("funding")].estimate
    checks = [
        ("worst training combined funding coefficient", slopes.max(), "<", 0),
        ("pooled price-only MSE improvement", pooled.mse.iloc[0], ">=", cut["min_mse_improvement"]),
        ("worst pooled MSE interval lower endpoint", pooled.mse_lower.min(skipna=False), ">", 0),
        ("asset-years with better MSE", cells.mse.gt(0).sum(), ">=", cut["min_improving_cells"]),
        ("minimum observations per asset and tail", tails[["low_count", "high_count"]].to_numpy().min(), ">=", cut["min_tail_observations"]),
        ("pooled reversal contrast", pooled.reversal.iloc[0], ">=", cut["min_reversal"]),
        ("worst pooled reversal interval lower endpoint", pooled.reversal_lower.min(skipna=False), ">", 0),
        ("asset-years with positive reversal", cells.reversal.gt(0).sum(), ">=", cut["min_improving_cells"]),
        ("equal-asset low-tail mean gross", tails.low_mean.mean(), ">=", cut["min_low_tail_gross"]),
    ]
    gate = pd.DataFrame(checks, columns=["criterion", "actual", "comparison", "threshold"])
    gate["passed"] = ((gate.comparison.eq("<") & gate.actual.lt(gate.threshold)) |
                      (gate.comparison.eq(">") & gate.actual.gt(gate.threshold)) |
                      (gate.comparison.eq(">=") & gate.actual.ge(gate.threshold)))
    return gate


def tail_means(sample):
    low, high = sample.target[sample.low_residual], sample.target[sample.high_residual]
    return {"low_count": len(low), "high_count": len(high), "low_mean": low.mean(), "high_mean": high.mean(),
            "reversal": low.mean() - high.mean()}


def render(quality, forecasts, means, coefficients, cells, intervals, gate):
    verdict = "FUND-001 passed its gate." if gate.passed.all() else "FUND-001 failed its gate. No portfolio was simulated."
    pct = {"min_rate", "max_rate", "rmse", "mae", "accuracy", "unconditional", "up_frequency",
           "positive_funding_mean", "nonpositive_funding_mean", "low_mean", "high_mean", "reversal",
           "estimate", "lower", "upper", "mse", "mse_lower", "mse_upper", "reversal_lower", "reversal_upper"}
    return f"""# Phase 6B perpetual funding research

{verdict}

One registered reversal hypothesis, trained separately for BTC and ETH on 2021. Hold the forecasts fixed in 2022 and 2023. No post-result reversal, feature search, or portfolio inference from conditional return tables.

## Coverage

{table(quality, "symbol observations archive_rows api_rows first last cadence_hours cadence_changes missing duplicates min_rate max_rate largest_clock_offset_ms", percent=pct)}

Monthly publisher receipts cover the ZIPs and locally recorded SHA-256 covers the bounded December REST responses. December's reported cadence field is unavailable. The inherited cadence passed observed timestamp checks. Use actual settlement time plus two hours for signal eligibility. The hourly spot labels start one hour after decision.

## Forecast performance

{table(forecasts, "asset period model rmse mae accuracy pearson spearman", percent=pct)}

## Funding reversal diagnostics

Raw funding signs and training-defined, price-residualized tails are shown separately. The reversal contrast is mean low-tail return minus high-tail return. A conditional spot return is a gross prediction diagnostic.

{table(means, "asset period count unconditional up_frequency funding_pearson funding_spearman positive_funding_mean nonpositive_funding_mean low_count high_count low_mean high_mean reversal", percent=pct)}

{table(cells, "asset period count mse reversal", percent=pct)}

## Training coefficients and pooled forecast intervals

Coefficient units are returns per training standard deviation. Intercept intervals are in return units. Each evaluation bootstrap resamples both assets together within yearly folds.

{table(coefficients, "asset model term estimate lower upper", percent=pct)}

{table(intervals, "length mse mse_lower mse_upper reversal reversal_lower reversal_upper", percent=pct)}

## Frozen decision

{table(gate, "criterion actual comparison threshold passed")}

The 30 bps/day economic hurdle amortizes a modeled stress round trip over a hypothetical two-day position. The one-day forecasts cannot establish holding-period P&L. Two related instruments, two evaluation years, use of realized single-venue settlement rates, and repeated development-window research limit inference.

[Registered research protocol](../docs/FUNDING_RATE_RESEARCH_PROTOCOL.md)
"""


def run():
    if OUTPUT.exists() or REPORT.exists():
        raise FileExistsError("Existing funding research artifacts are preserved")
    old, _, _, hourly, _ = verified_inputs()
    prior = read_json(PRIOR / "receipt.json")
    if any(digest(ROOT / path) != expected for path, expected in prior["outputs_sha256"].items()):
        raise ValueError("Phase 6A artifact checksum mismatch")
    manifest, spec = read_json(DATA / "manifest.json"), read_json(SPEC)
    if (pd.Timestamp(manifest["window"]["start"]), pd.Timestamp(manifest["window"]["end"])) != (START, END):
        raise ValueError("Unexpected funding data window")
    if (spec["training_year"], spec["evaluation_years"]) != (2021, [2022, 2023]):
        raise ValueError("Only the registered development fold is allowed")
    OUTPUT.mkdir(parents=True, exist_ok=False)
    _preserve_result(OUTPUT / "registration.json", {
        "spec": spec, "source_sha256": _code_checksum(), "config_sha256": digest(SPEC),
        "protocol_sha256": digest(PROTOCOL), "funding_manifest_sha256": digest(DATA / "manifest.json"),
        "phase6a_receipt_sha256": digest(PRIOR / "receipt.json"),
        "spot_inputs": {key: entry["sha256"] for key, entry in old.items() if entry["timeframe"] == "1h"},
    })
    cutoff = pd.Timestamp("2022-01-01", tz="UTC")
    obs, models, coeffs, fits, quality = {}, {}, [], [], []
    for symbol in SYMBOLS:
        asset, entry = symbol.replace("USDT", "/USDT"), manifest["symbols"][symbol]
        file = DATA / f"{symbol}.csv"
        if digest(file) != entry["normalized_sha256"]:
            raise ValueError("Funding payload differs from its receipt")
        funding = pd.read_csv(file)
        for key in ("settlement_utc", "nominal_slot_utc"):
            funding[key] = pd.to_datetime(funding[key], utc=True, format="mixed")
        if not funding.symbol.eq(symbol).all() or not (funding.settlement_utc.ge(START) & funding.settlement_utc.lt(END)).all():
            raise ValueError("Funding data escaped its bounded scope")
        sample = observations(hourly[asset], funding, spec)
        model, fit_data, low = fit_funding(sample, cutoff, spec["tail_quantiles"])
        obs[asset], models[asset] = sample, (model, low)
        quality.append(entry["quality"])
        fits.append({"asset": asset, "last_fit_exit": model.last_exit, "n": len(fit_data.dropna()),
                     "means": model.mean.to_dict(), "scales": model.scale.to_dict(), "low_residual": low,
                     "high_residual": model.high_residual, "residual_coefficients": model.flow_from_price.tolist(),
                     "model_coefficients": {key: value.tolist() for key, value in model.coefficients.items()}})
        coeffs.extend({"asset": asset, **row} for row in coefficient_intervals(model, fit_data, spec["bootstrap"]))
    calendar, predictions, cells = {}, {}, []
    for year in spec["evaluation_years"]:
        start, end = pd.Timestamp(f"{year}-01-01", tz="UTC"), pd.Timestamp(f"{year + 1}-01-01", tz="UTC")
        sampling_grid = pd.date_range(start + pd.Timedelta(hours=spec["decision_hour_utc"]), end, freq="D", inclusive="left")
        candidates = {asset: frame.loc[(frame.index >= start) & (frame.label_exit < end)].dropna() for asset, frame in obs.items()}
        eligible = candidates["BTC/USDT"].index.intersection(candidates["ETH/USDT"].index)
        errors = []
        for asset, frame in candidates.items():
            predicted = score(frame.loc[eligible], *models[asset])
            predictions[asset, year] = predicted
            p, q = (predicted[name].sub(predicted.target).pow(2) for name in ("price-only", "combined"))
            outcomes = pd.DataFrame({"p": p, "q": q, "lo": predicted.target.where(predicted.low_residual),
                                     "hi": predicted.target.where(predicted.high_residual)})
            errors.append(outcomes.reindex(sampling_grid).to_numpy())
            cells.append({"asset": asset, "period": year, "count": len(predicted), "mse": float(mse_reduction(p, q)),
                          "reversal": tail_means(predicted)["reversal"]})
        calendar[year] = np.stack(errors, axis=1)
    forecasts, means = [], []
    for asset in models:
        parts = [(str(year), predictions[asset, year]) for year in spec["evaluation_years"]]
        parts.append(("pooled", pd.concat([frame for _, frame in parts])))
        for period, frame in parts:
            detail, performance = diagnostics(frame)
            renamed = {key.replace("flow", "funding"): value for key, value in detail.items()}
            means.append({"asset": asset, "period": period, **renamed, **tail_means(frame)})
            forecasts.extend({"asset": asset, "period": period, **row} for row in performance)
    tables = {name: pd.DataFrame(rows) for name, rows in (
        ("quality", quality), ("forecasts", forecasts), ("means", means), ("coefficients", coeffs),
        ("cells", cells), ("intervals", list(contrast_stats(calendar, spec["bootstrap"])))
    )}
    for section in ("forecasts", "coefficients"):
        tables[section].model = tables[section].model.replace("flow-only", "funding-only")
    tables["coefficients"].term = tables["coefficients"].term.replace("flow", "funding")
    tables["gate"] = decision(tables["coefficients"], tables["cells"], tables["intervals"],
                              tables["means"].loc[tables["means"].period.eq("pooled")], spec)
    if tuple(map(len, tables.values())) != (2, 24, 6, 16, 4, 3, 9):
        raise ValueError("Incomplete registered experiment")
    for key, frame in tables.items():
        frame.to_csv(OUTPUT / f"{key}.csv", index=False)
    for (asset, year), frame in predictions.items():
        frame.rename(columns={"flow": "funding", "flow-only": "funding-only"}).to_csv(
            OUTPUT / f"{asset.replace('/', '-')}-{year}-forecasts.csv", index_label="decision_utc")
    _preserve_result(OUTPUT / "fits.json", {"assets": fits})
    content = render(**tables)
    with REPORT.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
    _preserve_result(OUTPUT / "receipt.json", {"outputs_sha256": {
        path.relative_to(ROOT).as_posix(): digest(path) for path in (*sorted(OUTPUT.iterdir()), *sorted(DATA.iterdir()), REPORT)
    }})
    print("Completed one registered reversal hypothesis, four forecast models, and the frozen predictive gate.")


if __name__ == "__main__":
    run()
