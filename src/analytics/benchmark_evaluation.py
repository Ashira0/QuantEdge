"""Common-grid valuation and training-only passive benchmark construction."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

import numpy as np
import pandas as pd

from src.backtesting.benchmarks import buy_and_hold_at
from src.backtesting.engine import Config, Result, run_backtest

HOUR = pd.Timedelta(hours=1)
DAY = pd.Timedelta(days=1)


def utc_index(values) -> pd.DatetimeIndex:
    index = pd.DatetimeIndex(values)
    if index.tz is None or index.hasnans or not index.is_monotonic_increasing or not index.is_unique:
        raise ValueError("Expected increasing, unique, timezone-aware observations")
    return index.tz_convert("UTC")


def revalue_hourly(candles: pd.DataFrame, fills: pd.DataFrame, initial_cash: float) -> pd.DataFrame:
    """Mark existing post-fill balances at eligible hourly closes. Fill times are opens."""
    opens = utc_index(candles["timestamp"])
    prices = candles["close"].to_numpy(dtype=float)
    if (
        not len(opens) or not opens.equals(opens.floor(HOUR))
        or not np.isfinite(prices).all() or np.any(prices <= 0)
        or not np.isfinite(initial_cash) or initial_cash <= 0
    ):
        raise ValueError("Expected positive prices and capital with hourly candle opens")
    balances = np.array([[initial_cash, 0.0]])
    locations = np.zeros(len(opens), dtype=int)
    if not fills.empty:
        times = utc_index(fills["timestamp"])
        if not times.isin(opens).all() or times[0] == opens[0]:
            raise ValueError("Fills must occur at an observed opening after initialization")
        post_fill = fills[["cash", "quantity"]].to_numpy(dtype=float)
        if not np.isfinite(post_fill).all() or (post_fill < 0).any():
            raise ValueError("Expected finite long-or-cash balances")
        balances = np.vstack((balances, post_fill))
        locations = times.searchsorted(opens, side="right")
    cash, quantity = balances[locations].T
    marked = quantity * prices
    equity = cash + marked
    if (equity <= 0).any():
        raise ValueError("Positive portfolio equity is required")
    return pd.DataFrame(
        {"equity": np.r_[initial_cash, equity], "exposure": np.r_[0.0, marked / equity]},
        index=opens[:1].append(opens + HOUR),
    )


def equal_weight_sleeves(equity: pd.DataFrame) -> pd.Series:
    """One equal initial allocation; sleeve weights drift without reallocations."""
    utc_index(equity.index)
    values = equity.to_numpy(dtype=float)
    if not values.size or not np.isfinite(values).all() or (values <= 0).any():
        raise ValueError("Expected positive equity on a complete shared grid")
    return (equity / equity.iloc[0]).mean(axis=1).rename("equal-initial-sleeves")


def daily_returns(equity: pd.Series) -> pd.Series:
    series = pd.Series(equity.to_numpy(dtype=float), index=utc_index(equity.index))
    if len(series) < 2 or not np.isfinite(series).all() or (series <= 0).any():
        raise ValueError("Expected finite positive portfolio equity")
    boundaries = pd.date_range(series.index[0].ceil(DAY), series.index[-1].floor(DAY), freq=DAY)
    marked = series.reindex(boundaries)
    if len(marked) < 2 or marked.isna().any():
        raise ValueError("Daily return intervals require observed UTC midnight marks")
    return marked.pct_change(fill_method=None).iloc[1:]


@dataclass(frozen=True)
class PassiveMatch:
    criterion: Literal["exposure", "volatility"]
    initial_allocation: float
    effective_from: pd.Timestamp
    training_end: pd.Timestamp

    def run(self, candles: pd.DataFrame, *, dataset_id: str, config: Config,
            data_kind: Literal["synthetic", "historical"]) -> Result:
        opens = utc_index(candles["timestamp"])
        if not len(opens) or opens[0] < self.effective_from:
            raise ValueError("Matched evaluation must start at or after its registered boundary")
        return run_backtest(
            candles, buy_and_hold_at(Decimal(str(self.initial_allocation))),
            strategy_id=f"passive-matched-{self.criterion}", dataset_id=dataset_id,
            config=config, data_kind=data_kind,
        )


def fit_passive_matches(strategy: pd.Series, passive: pd.Series, exposure: pd.Series,
                        evaluation_start: pd.Timestamp) -> tuple[PassiveMatch, PassiveMatch]:
    """Fit initial long-or-cash weights strictly from pre-evaluation observations."""
    start = pd.Timestamp(evaluation_start)
    if start.tzinfo is None:
        raise ValueError("Evaluation start must be timezone-aware")
    returns = utc_index(strategy.index)
    exposures = utc_index(exposure.index)
    if (
        len(returns) < 2 or not returns.equals(utc_index(passive.index))
        or (returns[1:] - returns[:-1] != DAY).any()
        or not len(exposures) or max(returns[-1], exposures[-1]) >= start
        or exposures[0] < returns[0] - DAY
    ):
        raise ValueError("Require aligned daily returns and exposure from the training window only")
    values = np.column_stack((strategy.to_numpy(dtype=float), passive.to_numpy(dtype=float)))
    weights = exposure.to_numpy(dtype=float)
    if (
        not np.isfinite(values).all() or (values <= -1).any()
        or not np.isfinite(weights).all() or ((weights < 0) | (weights > 1)).any()
        or np.ptp(values[:, 1]) == 0
    ):
        raise ValueError("Invalid training returns, passive volatility, or observed exposures")
    strategy_vol, passive_vol = values.std(axis=0, ddof=1)
    return (
        PassiveMatch("exposure", float(weights.mean()), start, exposures[-1]),
        PassiveMatch("volatility", float(np.clip(strategy_vol / passive_vol, 0, 1)), start, returns[-1]),
    )
