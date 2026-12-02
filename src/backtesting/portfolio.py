"""Fee-inclusive weighted-average accounting and flat-to-flat trade tracking."""

from dataclasses import dataclass
from decimal import Decimal

import pandas as pd

from src.execution.models import ZERO, Fill


@dataclass(frozen=True)
class EquityPoint:
    timestamp: pd.Timestamp
    equity: Decimal
    cash: Decimal
    quantity: Decimal
    average_entry_cost: Decimal | None
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    exposure: Decimal


@dataclass(frozen=True)
class Transaction:
    fill: Fill
    realized_pnl: Decimal
    balance: EquityPoint


@dataclass(frozen=True)
class Trade:
    opened_at: pd.Timestamp
    closed_at: pd.Timestamp
    net_pnl: Decimal


class Portfolio:
    def __init__(self, cash: Decimal) -> None:
        self.initial_cash = self.cash = cash
        self.quantity = self.basis = self.realized = self.cycle_pnl = ZERO
        self.opened_at: pd.Timestamp | None = None
        self.ledger: list[Transaction] = []
        self.trades: list[Trade] = []

    def mark(self, timestamp: pd.Timestamp, price: Decimal) -> EquityPoint:
        position = self.quantity * price
        equity = self.cash + position
        return EquityPoint(timestamp, equity, self.cash, self.quantity,
                           self.basis / self.quantity if self.quantity else None,
                           self.realized, position - self.basis, position / equity if equity else ZERO)

    def apply(self, fill: Fill) -> None:
        pnl = ZERO
        if fill.side == "buy":
            debit = fill.notional + fill.fee
            if debit > self.cash:
                raise ValueError("Fill exceeds cash")
            if not self.quantity:
                self.opened_at = fill.timestamp
            self.cash -= debit
            self.quantity += fill.quantity
            self.basis += debit
        else:
            if fill.quantity > self.quantity:
                raise ValueError("Fill exceeds holdings")
            allocated = self.basis if fill.quantity == self.quantity else self.basis * fill.quantity / self.quantity
            credit = fill.notional - fill.fee
            pnl = credit - allocated
            self.cash += credit
            self.basis -= allocated
            self.quantity -= fill.quantity
            self.realized += pnl
            self.cycle_pnl += pnl
            if not self.quantity:
                assert self.opened_at is not None
                self.trades.append(Trade(self.opened_at, fill.timestamp, self.cycle_pnl))
                self.opened_at, self.cycle_pnl = None, ZERO
        point = self.mark(fill.timestamp, fill.reference_price)
        residual = point.equity - (self.initial_cash + point.realized_pnl + point.unrealized_pnl)
        if self.cash < 0 or self.quantity < 0 or self.basis < 0 or abs(residual) > max(self.initial_cash, point.equity) * Decimal("1e-28"):
            raise ArithmeticError("Portfolio reconciliation failed")
        self.ledger.append(Transaction(fill, pnl, point))
