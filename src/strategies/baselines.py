"""Frozen baseline specifications that create fresh, causal strategy callbacks."""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from typing import ClassVar

import pandas as pd

from src.backtesting.engine import CloseContext
from src.execution.models import Signal
from src.indicators.causal import (
    ExponentialMovingAverage,
    average_true_range,
    donchian_channels,
    require_period,
    rolling_z_score,
    true_range,
)

Strategy = Callable[[CloseContext], Signal | None]
LONG_EXPOSURE = Decimal("0.95")
LONG = Signal("target_exposure", LONG_EXPOSURE)
CASH = Signal("target_exposure", 0)


@dataclass(frozen=True)
class Trend:
    strategy_id: ClassVar[str] = "ema-crossover"
    fast: int = 20
    slow: int = 50

    def __post_init__(self) -> None:
        require_period(self.fast)
        require_period(self.slow)
        if self.fast >= self.slow:
            raise ValueError("Fast EMA period must be smaller than slow EMA period")

    def build(self) -> Strategy:
        fast, slow = ExponentialMovingAverage(self.fast), ExponentialMovingAverage(self.slow)
        prior = None

        def on_close(ctx: CloseContext) -> Signal | None:
            nonlocal prior
            if ctx.follows_gap:
                fast.reset()
                slow.reset()
                prior = None
            close = float(ctx.candle.close)
            quick, delayed = fast.update(close), slow.update(close)
            current = quick - delayed if quick is not None and delayed is not None else None
            previous, prior = prior, current
            if current is None or previous is None:
                return None
            if not ctx.position.quantity and previous <= 0 < current:
                return LONG
            if ctx.position.quantity and previous >= 0 > current:
                return CASH
            return None

        return on_close


@dataclass(frozen=True)
class MeanReversion:
    strategy_id: ClassVar[str] = "z-score"
    lookback: int = 20
    entry: float = -2.0
    exit: float = 0.0

    def __post_init__(self) -> None:
        require_period(self.lookback)
        if self.lookback < 2 or not isfinite(self.entry) or not isfinite(self.exit) or self.entry >= self.exit:
            raise ValueError("Mean reversion requires a lookback of at least two and finite, ordered thresholds")

    def build(self) -> Strategy:
        closes: deque[float] = deque(maxlen=self.lookback)
        prior = None

        def on_close(ctx: CloseContext) -> Signal | None:
            nonlocal prior
            if ctx.follows_gap:
                closes.clear()
                prior = None
            closes.append(float(ctx.candle.close))
            score = rolling_z_score(closes, self.lookback)
            previous, prior = prior, score
            if score is None:
                return None
            if ctx.position.quantity:
                return CASH if score >= self.exit else None
            return LONG if previous is not None and previous >= self.entry > score else None

        return on_close


@dataclass(frozen=True)
class Breakout:
    strategy_id: ClassVar[str] = "donchian-breakout"
    entry_window: int = 20
    exit_window: int = 10
    atr_window: int = 14

    def __post_init__(self) -> None:
        for period in (self.entry_window, self.exit_window, self.atr_window):
            require_period(period)

    def build(self, *, on_atr: Callable[[pd.Timestamp, float | None], None] | None = None) -> Strategy:
        length = max(self.entry_window, self.exit_window)
        highs: deque[float] = deque(maxlen=length)
        lows: deque[float] = deque(maxlen=length)
        ranges: deque[float] = deque(maxlen=self.atr_window)
        previous_close = None

        def on_close(ctx: CloseContext) -> Signal | None:
            nonlocal previous_close
            if ctx.follows_gap:
                highs.clear()
                lows.clear()
                ranges.clear()
                previous_close = None
            holding = bool(ctx.position.quantity)
            channel = donchian_channels(highs, lows, self.exit_window if holding else self.entry_window)
            high, low, close = map(float, (ctx.candle.high, ctx.candle.low, ctx.candle.close))
            ranges.append(true_range(high, low, previous_close))
            highs.append(high)
            lows.append(low)
            previous_close = close
            if on_atr is not None:
                on_atr(ctx.position.timestamp, average_true_range(ranges, self.atr_window))
            if channel is None:
                return None
            ceiling, floor = channel
            if holding and close < floor:
                return CASH
            if not holding and close > ceiling:
                return LONG
            return None

        return on_close


BASELINES = {spec.strategy_id: spec for spec in (Trend, MeanReversion, Breakout)}
