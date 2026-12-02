"""Chronological single-asset simulation with an immutable close-only strategy interface."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from typing import Callable, Literal

import pandas as pd

from src.analytics.performance import Performance, evaluate
from src.execution.models import Costs, Order, OrderOutcome, Signal, decimal
from src.execution.simulator import execute

from .portfolio import EquityPoint, Portfolio, Trade, Transaction

COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")


@dataclass(frozen=True)
class Config:
    initial_cash: Decimal = Decimal("10000")
    quote_currency: str = "USDT"
    timeframe: Literal["1h", "4h", "1d"] = "1h"
    costs: Costs = Costs()
    resource_policy: Literal["reject", "reduce"] = "reject"
    gap_policy: Literal["cancel", "defer"] = "cancel"

    def __post_init__(self) -> None:
        cash = decimal(self.initial_cash)
        if not cash.is_finite() or cash <= 0 or not self.quote_currency.strip():
            raise ValueError("Positive initial cash and a quote currency are required")
        if self.timeframe not in {"1h", "4h", "1d"} or self.resource_policy not in {"reject", "reduce"} or self.gap_policy not in {"cancel", "defer"}:
            raise ValueError("Invalid timeframe or simulation policy")
        object.__setattr__(self, "initial_cash", cash)


@dataclass(frozen=True)
class Candle:
    timestamp: pd.Timestamp
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True)
class CloseContext:
    candle: Candle
    position: EquityPoint
    follows_gap: bool


@dataclass(frozen=True)
class Result:
    strategy_id: str
    dataset_id: str
    data_kind: Literal["synthetic", "historical"]
    config: Config
    starting_equity: Decimal
    ending_equity: Decimal
    hypothetical_liquidation_value: Decimal | None
    equity: tuple[EquityPoint, ...]
    ledger: tuple[Transaction, ...]
    trades: tuple[Trade, ...]
    orders: tuple[OrderOutcome, ...]
    performance: Performance
    warnings: tuple[str, ...]
    intrabar_drawdown_lower_bound: float


def _valid_candle(timestamp: pd.Timestamp, values: tuple) -> Candle | None:
    try:
        opening, high, low, close, volume = map(decimal, values)
    except (InvalidOperation, ValueError):
        return None
    if not all(value.is_finite() for value in (opening, high, low, close, volume)):
        return None
    if not (0 < low <= min(opening, close) <= max(opening, close) <= high and volume >= 0):
        return None
    return Candle(timestamp, opening, high, low, close, volume)


def run_backtest(
    candles: pd.DataFrame, strategy: Callable[[CloseContext], Signal | None], *,
    strategy_id: str, dataset_id: str, config: Config = Config(),
    data_kind: Literal["synthetic", "historical"],
) -> Result:
    if not set(COLUMNS).issubset(candles.columns) or not candles.columns.is_unique or candles.empty:
        raise ValueError("A nonempty OHLCV frame with unique columns is required")
    if data_kind not in {"synthetic", "historical"} or not strategy_id or not dataset_id:
        raise ValueError("Strategy ID, dataset ID, and data kind are required")
    with localcontext() as arithmetic:
        arithmetic.prec = 40
        return _simulate(candles, strategy, strategy_id, dataset_id, config, data_kind)


def _simulate(candles, strategy, strategy_id, dataset_id, config, data_kind) -> Result:
    step = pd.Timedelta(days=1) if config.timeframe == "1d" else pd.Timedelta(config.timeframe)
    portfolio = Portfolio(config.initial_cash)
    history: list[EquityPoint] = []
    outcomes: list[OrderOutcome] = []
    previous = last_valid = None
    pending = None
    missing = invalid = sequence = 0
    last_close = None
    observed_peak = config.initial_cash
    intrabar_drawdown = Decimal(0)
    for raw_timestamp, *values in candles[list(COLUMNS)].itertuples(index=False, name=None):
        timestamp = pd.Timestamp(raw_timestamp)
        if pd.isna(timestamp) or timestamp.tzinfo is None:
            raise ValueError("Candle opens must be timezone-aware")
        timestamp = timestamp.tz_convert("UTC")
        if timestamp != timestamp.floor(step) or (previous is not None and timestamp <= previous):
            raise ValueError("Candle opens must be aligned, strictly increasing, and unique")
        if previous is None:
            history.append(portfolio.mark(timestamp, Decimal(0)))
        else:
            missing += (timestamp - previous) // step - 1
        previous = timestamp
        candle = _valid_candle(timestamp, values)
        disrupted = (last_valid is not None and timestamp != last_valid + step) or (last_valid is None and invalid > 0)
        if pending is not None and (candle is None or disrupted) and config.gap_policy == "cancel":
            outcomes.append(OrderOutcome(pending, min(timestamp, last_valid + step), "cancelled", "Invalid or missing scheduled candle"))
            pending = None
        if candle is None:
            invalid += 1
            continue
        if pending is not None:
            fill, outcome = execute(pending, timestamp, candle.open, portfolio.cash, portfolio.quantity,
                                    config.costs, reduce=config.resource_policy == "reduce")
            outcomes.append(outcome)
            if fill is not None:
                portfolio.apply(fill)
            pending = None
        open_equity = portfolio.cash + portfolio.quantity * candle.open
        low_equity = portfolio.cash + portfolio.quantity * candle.low
        known_peak = max(observed_peak, open_equity)
        intrabar_drawdown = max(intrabar_drawdown, 1 - low_equity / known_peak)
        # This high can establish a peak for later bars, whose lows necessarily follow it.
        observed_peak = max(known_peak, portfolio.cash + portfolio.quantity * candle.high)
        point = portfolio.mark(timestamp + step, candle.close)
        history.append(point)
        last_valid, last_close = timestamp, candle.close
        signal = strategy(CloseContext(candle, point, disrupted))
        if signal is not None:
            if not isinstance(signal, Signal):
                raise TypeError("Strategy must return a Signal or None")
            sequence += 1
            pending = Order(sequence, signal, point.timestamp)
    if last_valid is None:
        raise ValueError("At least one valid candle is required")
    if pending is not None:
        outcomes.append(OrderOutcome(pending, max(history[-1].timestamp, previous), "cancelled", "End of input before eligible fill"))
    terminal = history[-1]
    liquidation = None
    warnings = []
    if data_kind == "synthetic":
        warnings.append("Synthetic engineering test. No market performance inference.")
    if missing or invalid:
        warnings.append(f"Skipped {missing} missing and {invalid} invalid candles; no synthetic prices or fills were generated.")
    if last_valid != previous:
        warnings.append("Terminal equity uses the last valid candle close; later input candles were invalid.")
    if terminal.quantity:
        offer = config.costs.fill(0, terminal.timestamp, "sell", terminal.quantity, last_close)
        liquidation = terminal.cash + offer.notional - offer.fee
        warnings.append("The ending position is open. Hypothetical liquidation costs are outside the actual ledger.")
    points, ledger, trades = tuple(history), tuple(portfolio.ledger), tuple(portfolio.trades)
    metrics = evaluate(points, ledger, trades)
    if metrics.daily_return_count < 2:
        warnings.append("Fewer than two consecutive daily returns are available for risk statistics.")
    if metrics.unavailable_daily_returns:
        warnings.append(f"{metrics.unavailable_daily_returns} daily returns lack observed UTC boundaries. Daily risk metrics are withheld.")
    return Result(strategy_id, dataset_id, data_kind, config, config.initial_cash, terminal.equity,
                  liquidation, points, ledger, trades, tuple(outcomes), metrics, tuple(warnings), float(intrabar_drawdown))
