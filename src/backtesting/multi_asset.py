"""Synchronized spot rebalancing with one cash account and fee-inclusive cost basis."""

from dataclasses import asdict, dataclass, field
from decimal import Decimal, localcontext
from typing import Callable

import pandas as pd

from src.analytics.benchmark_evaluation import HOUR, utc_index
from src.execution.models import Costs, ONE, Order, Signal, ZERO, decimal
from src.execution.simulator import execute


@dataclass
class Holding:
    units: Decimal = ZERO
    basis: Decimal = ZERO
    cycle_pnl: Decimal = ZERO


@dataclass
class SpotBook:
    initial: Decimal
    costs: Costs
    assets: tuple[str, ...]
    cash: Decimal = field(init=False)
    positions: dict[str, Holding] = field(init=False)
    realized: Decimal = ZERO
    sequence: int = 0
    ledger: list[dict] = field(default_factory=list)
    orders: list[dict] = field(default_factory=list)
    closed_trades: list[dict] = field(default_factory=list)

    def __post_init__(self):
        self.cash = self.initial
        self.positions = {name: Holding() for name in self.assets}

    def mark(self, prices: dict) -> dict:
        value = {name: position.units * prices[name] for name, position in self.positions.items()}
        equity = self.cash + sum(value.values())
        unrealized = sum(value[name] - holding.basis for name, holding in self.positions.items())
        if self.cash < ZERO or equity <= ZERO or abs(equity - self.initial - self.realized - unrealized) > self.initial * Decimal("1e-28"):
            raise ArithmeticError("Shared cash and marked portfolio equity failed to reconcile")
        return {"equity": equity, "cash": self.cash, "exposure": sum(value.values()) / equity,
                **{f"weight_{name}": value[name] / equity for name in self.assets},
                **{f"units_{name}": self.positions[name].units for name in self.assets}}

    def rebalance(self, stamp, submitted, prices, weights):
        before = self.mark(prices)["equity"]
        after_cost = before
        current = {name: self.positions[name].units for name in self.assets}
        # Solve for the post-cost budget. The long-only fee/slippage mapping is a contraction.
        for _ in range(16):
            targets = {name: weights.get(name, ZERO) * after_cost / prices[name] for name in self.assets}
            drag = ZERO
            for name, price in prices.items():
                change = targets[name] - current[name]
                side = "buy" if change >= ZERO else "sell"
                net = self.costs.price(side, price) * (ONE + self.costs.fee_rate if side == "buy" else ONE - self.costs.fee_rate)
                drag += change * (net - price)
            after_cost = before - drag
        deltas = {name: weights.get(name, ZERO) * after_cost / prices[name] - current[name] for name in self.assets}
        for name in sorted(self.assets, key=lambda item: (deltas[item] >= ZERO, item)):
            quantity = deltas[name]
            if not quantity:
                continue
            side = "buy" if quantity > ZERO else "sell"
            self.sequence += 1
            order = Order(self.sequence, Signal("quantity", abs(quantity), side), submitted)
            holding = self.positions[name]
            fill, outcome = execute(order, stamp, prices[name], self.cash, holding.units, self.costs, reduce=True)
            self.orders.append({"asset": name, **asdict(outcome)})
            if fill is None:
                continue
            if side == "buy":
                debit = fill.notional + fill.fee
                self.cash -= debit
                holding.units += fill.quantity
                holding.basis += debit
                pnl = ZERO
            else:
                basis = holding.basis if fill.quantity == holding.units else holding.basis * fill.quantity / holding.units
                proceeds = fill.notional - fill.fee
                pnl = proceeds - basis
                self.cash += proceeds
                holding.units -= fill.quantity
                holding.basis -= basis
                holding.cycle_pnl += pnl
                self.realized += pnl
                if not holding.units:
                    self.closed_trades.append({"asset": name, "closed_at": stamp, "net_pnl": holding.cycle_pnl})
                    holding.cycle_pnl = ZERO
            self.ledger.append({"asset": name, **asdict(fill), "realized_pnl": pnl, "cash_after": self.cash,
                                "units_after": holding.units, "basis_after": holding.basis})
            self.mark(prices)


@dataclass(frozen=True)
class MultiResult:
    marks: pd.DataFrame
    ledger: list[dict]
    orders: list[dict]
    batch_events: list[dict]
    closed_trades: list[dict]


def synchronize(candles: dict[str, pd.DataFrame]) -> pd.DataFrame:
    prices = {}
    for asset, frame in candles.items():
        index = utc_index(frame.timestamp)
        if not index.equals(index.floor(HOUR)):
            raise ValueError("Expected aligned hourly open timestamps")
        prices[asset] = pd.DataFrame(frame[["open", "close"]].to_numpy(), index=index, columns=["open", "close"])
    return pd.concat(prices, join="inner", axis=1).sort_index()


def run_multi_asset(bars: pd.DataFrame, decide: Callable, *, initial: Decimal, costs: Costs) -> MultiResult:
    """Evaluate common closes and submit each target for the immediately following open."""
    opens = utc_index(bars.index)
    if not len(opens) or initial <= ZERO or not opens.equals(opens.floor(HOUR)):
        raise ValueError("Expected positive capital and a nonempty aligned hourly grid")
    assets = tuple(bars.columns.get_level_values(0).unique())
    if list(bars.columns) != [(name, field) for name in assets for field in ("open", "close")]:
        raise ValueError("Each asset requires an opening price and a closing price")
    book = SpotBook(initial, costs, assets)
    pending, initialized, events = None, False, []
    rows, timestamps = [], [opens[0], *(opens + HOUR)]
    with localcontext() as context:
        context.prec = 40
        rows.append(book.mark({name: ZERO for name in assets}))
        for stamp, raw in zip(opens, bars.itertuples(index=False, name=None), strict=True):
            values = tuple(map(decimal, raw))
            if any(not value.is_finite() or value <= ZERO for value in values):
                raise ValueError("Both synchronized assets require positive finite prices")
            opening = dict(zip(assets, values[::2], strict=True))
            closing = dict(zip(assets, values[1::2], strict=True))
            if pending is not None:
                scheduled, weights = pending
                if stamp == scheduled:
                    book.rebalance(stamp, scheduled, opening, weights)
                    initialized = True
                events.append({"submitted_at": scheduled, "status": "executed" if stamp == scheduled else "cancelled-gap",
                               "observed_open": stamp, "weights": weights})
                pending = None
            rows.append(book.mark(closing))
            close_time = stamp + HOUR
            requested = decide(close_time, initialized)
            if requested is not None:
                weights = {name: decimal(value) for name, value in requested.items()}
                if (set(weights) - set(assets) or any(not weight.is_finite() or weight < ZERO for weight in weights.values())
                        or sum(weights.values()) > ONE):
                    raise ValueError("Portfolio targets must be long-only and sum to at most one")
                pending = close_time, weights
        if pending:
            events.append({"submitted_at": pending[0], "status": "cancelled-end", "weights": pending[1]})
    return MultiResult(pd.DataFrame(rows, index=pd.DatetimeIndex(timestamps), dtype=float),
                       book.ledger, book.orders, events, book.closed_trades)
