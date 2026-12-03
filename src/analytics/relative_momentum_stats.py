"""Fold-aware inference for one weekly signal and its paired portfolio comparisons."""

import numpy as np
import pandas as pd

from .uncertainty import block_indices, sharpe


def mean_valid(values, axis=-1):
    counts = np.isfinite(values).sum(axis=axis)
    return np.divide(np.nansum(values, axis=axis), counts, where=counts > 0,
                     out=np.full(np.shape(counts), np.nan))


def interval(values, alpha):
    clean = values[np.isfinite(values)]
    return np.quantile(clean, [alpha / 2, 1 - alpha / 2]) if clean.size else (np.nan, np.nan)


def draw_folds(generator, folds, length, count):
    resampled = []
    for values in folds:
        indices = block_indices(generator, "stationary", len(values), length, count)
        resampled.append(values[indices])
    return np.concatenate(resampled, axis=1)


def predictive_intervals(folds, spec):
    fields = ["signed_return", "hit"]
    arrays = [frame[fields].to_numpy() for frame in folds]
    joined = pd.concat(folds)
    complete = joined.dropna(subset=["signal", "forward_spread"])
    summary = {
        "scheduled": len(joined), "observed": int(joined.signed_return.notna().sum()),
        "btc_leads": int(complete.signal.gt(0).sum()), "eth_leads": int(complete.signal.lt(0).sum()),
        "forward_when_btc_leads": joined.loc[joined.signal.gt(0), "forward_spread"].mean(),
        "forward_when_eth_leads": joined.loc[joined.signal.lt(0), "forward_spread"].mean(),
        "pearson": complete.signal.corr(complete.forward_spread),
        "spearman": complete.signal.rank().corr(complete.forward_spread.rank()),
        **joined[fields].mean().to_dict(),
    }
    for length in spec["weekly_lengths"]:
        rng = np.random.default_rng(spec["seed"])
        pairs = draw_folds(rng, arrays, length, spec["draws"])
        signed = mean_valid(pairs[:, :, 0])
        hits = mean_valid(pairs[:, :, 1])
        lower, upper = interval(signed, .05)
        hit_lower, hit_upper = interval(hits, .05)
        yield {**summary, "length": length, "signed_lower": lower, "signed_upper": upper,
               "hit_lower": hit_lower, "hit_upper": hit_upper}


def paired_portfolios(folds, spec, family_size=1):
    arrays = []
    for frame in folds:
        expected = pd.date_range(frame.index[0], frame.index[-1], freq="D", tz="UTC")
        values = frame[["candidate", "benchmark"]].to_numpy()
        if not frame.index.equals(expected) or not np.isfinite(values).all() or (values <= -1).any():
            raise ValueError("Paired accounts require contiguous, finite UTC daily returns")
        arrays.append(values)
    joined = np.concatenate(arrays)
    daily_gap = np.log1p(joined[:, 0]) - np.log1p(joined[:, 1])
    growth = np.expm1(daily_gap.mean() * 365)
    delta = sharpe(joined[:, 0]) - sharpe(joined[:, 1])
    for length in spec["daily_lengths"]:
        rng = np.random.default_rng(spec["seed"])
        wealth, sharpe_gaps = [], []
        for batch in range(0, spec["draws"], 128):
            paths = draw_folds(rng, arrays, length, min(128, spec["draws"] - batch))
            active, control = paths[:, :, 0], paths[:, :, 1]
            wealth.extend(np.expm1((np.log1p(active) - np.log1p(control)).mean(axis=1) * 365))
            sharpe_gaps.extend(sharpe(active) - sharpe(control))
        lower, upper = interval(np.asarray(wealth), .05 / family_size)
        sharpe_lower, sharpe_upper = interval(np.asarray(sharpe_gaps), .05)
        yield {"length": length, "relative_wealth": growth, "wealth_lower": lower, "wealth_upper": upper,
               "sharpe_delta": delta, "sharpe_lower": sharpe_lower, "sharpe_upper": sharpe_upper,
               "family_size": family_size}
