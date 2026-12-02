"""Trailing indicators calculated from completed observations in chronological order."""

from collections.abc import Sequence
from itertools import islice
from math import fsum, log, sqrt
from statistics import fmean


def require_period(period: int) -> None:
    if type(period) is not int or period < 1:
        raise ValueError("Indicator periods must be positive integers")


def _trailing(values: Sequence[float], period: int) -> tuple[float, ...]:
    require_period(period)
    if len(values) < period:
        return ()
    return tuple(islice(reversed(values), period))[::-1]


def simple_moving_average(values: Sequence[float], period: int) -> float | None:
    sample = _trailing(values, period)
    return fmean(sample) if sample else None


class ExponentialMovingAverage:
    """Seed with a simple mean of the first period, then apply a causal recurrence."""

    def __init__(self, period: int) -> None:
        require_period(period)
        self.period = period
        self.alpha = 2 / (period + 1)
        self.reset()

    def reset(self) -> None:
        self._seed: list[float] = []
        self.value: float | None = None

    def update(self, close: float) -> float | None:
        if self.value is None:
            self._seed.append(close)
            if len(self._seed) == self.period:
                self.value = fmean(self._seed)
                self._seed.clear()
        else:
            self.value += self.alpha * (close - self.value)
        return self.value


def _population_deviation(sample: tuple[float, ...], mean: float) -> float:
    return sqrt(fsum((value - mean) ** 2 for value in sample) / len(sample))


def rolling_standard_deviation(values: Sequence[float], period: int) -> float | None:
    sample = _trailing(values, period)
    return _population_deviation(sample, fmean(sample)) if sample else None


def rolling_z_score(values: Sequence[float], period: int) -> float | None:
    sample = _trailing(values, period)
    if not sample:
        return None
    mean = fmean(sample)
    deviation = _population_deviation(sample, mean)
    return (sample[-1] - mean) / deviation if deviation else None


def true_range(high: float, low: float, previous_close: float | None) -> float:
    if previous_close is None:
        return high - low
    return max(high - low, abs(high - previous_close), abs(low - previous_close))


def average_true_range(ranges: Sequence[float], period: int) -> float | None:
    return simple_moving_average(ranges, period)


def donchian_channels(highs: Sequence[float], lows: Sequence[float], period: int) -> tuple[float, float] | None:
    upper, lower = _trailing(highs, period), _trailing(lows, period)
    return (max(upper), min(lower)) if upper and lower else None


def rolling_realized_volatility(closes: Sequence[float], period: int, *, periods_per_year: int) -> float | None:
    require_period(period)
    require_period(periods_per_year)
    sample = _trailing(closes, period + 1)
    if not sample:
        return None
    logs = tuple(log(value) for value in sample)
    return sqrt(periods_per_year * fsum((right - left) ** 2 for left, right in zip(logs, logs[1:])) / period)
