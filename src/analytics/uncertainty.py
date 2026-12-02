"""Paired block-bootstrap intervals for contiguous UTC daily portfolio returns."""

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from .benchmark_evaluation import DAY, utc_index

Method = Literal["stationary", "moving"]
DAYS_PER_YEAR = 365


def sharpe(values: np.ndarray, axis: int = -1) -> np.ndarray:
    """Zero risk-free rate and sample daily standard deviation."""
    volatility = values.std(axis=axis, ddof=1)
    return np.divide(
        values.mean(axis=axis) * np.sqrt(DAYS_PER_YEAR), volatility,
        out=np.full_like(volatility, np.nan), where=np.ptp(values, axis=axis) > 0,
    )


@dataclass(frozen=True)
class Interval:
    estimate: float
    lower: float
    upper: float
    valid_draws: int


def block_indices(rng: np.random.Generator, method: Method, size: int,
                  length: int, draws: int) -> np.ndarray:
    if not 1 <= length <= size or draws < 1:
        raise ValueError("Block length and draw count are out of range")
    if method == "moving":
        starts = rng.integers(size - length + 1, size=(draws, (size + length - 1) // length))
        return (starts[..., None] + np.arange(length)).reshape(draws, -1)[:, :size]
    if method != "stationary":
        raise ValueError("Unknown block bootstrap method")
    positions = np.arange(size)
    restart = rng.random((draws, size)) < 1 / length
    restart[:, 0] = True
    last_restart = np.maximum.accumulate(np.where(restart, positions, 0), axis=1)
    origins = rng.integers(size, size=(draws, size))
    return (np.take_along_axis(origins, last_restart, axis=1) + positions - last_restart) % size


def _interval(estimate: float, draws: np.ndarray, alpha: float) -> Interval:
    valid = draws[np.isfinite(draws)]
    lower, upper = np.quantile(valid, (alpha / 2, 1 - alpha / 2)) if valid.size else (np.nan, np.nan)
    return Interval(float(estimate), float(lower), float(upper), int(valid.size))


def paired_intervals(strategy: pd.Series, benchmark: pd.Series, *, method: Method,
                     length: int, draws: int = 4000, seed: int = 52105,
                     family_size: int = 12) -> dict[str, Interval]:
    dates = utc_index(strategy.index)
    if (
        len(dates) < 2 or not dates.equals(utc_index(benchmark.index))
        or not dates.equals(dates.floor(DAY)) or ((dates[1:] - dates[:-1]) != DAY).any()
        or draws < 2 or family_size < 1
    ):
        raise ValueError("Bootstrap requires aligned contiguous UTC daily observations")
    active = strategy.to_numpy(dtype=float)
    passive = benchmark.to_numpy(dtype=float)
    for values in (active, passive):
        if not np.isfinite(values).all() or (values <= -1).any():
            raise ValueError("Daily returns must be finite and greater than -100%")
    relative_log = np.log1p(active) - np.log1p(passive)
    annual_growth = np.expm1(relative_log.mean() * DAYS_PER_YEAR)
    rng = np.random.default_rng(seed)
    active_draws, difference_draws, growth_draws = (np.empty(draws) for _ in range(3))
    for start in range(0, draws, 128):
        stop = min(draws, start + 128)
        indices = block_indices(rng, method, len(dates), length, stop - start)
        active_draws[start:stop] = sharpe(active[indices])
        difference_draws[start:stop] = active_draws[start:stop] - sharpe(passive[indices])
        growth_draws[start:stop] = np.expm1(relative_log[indices].mean(axis=1) * DAYS_PER_YEAR)
    return {
        "sharpe": _interval(sharpe(active), active_draws, .05),
        "sharpe_difference": _interval(sharpe(active) - sharpe(passive), difference_draws, .05),
        "relative_growth": _interval(annual_growth, growth_draws, .05),
        "relative_growth_family": _interval(annual_growth, growth_draws, .05 / family_size),
    }
