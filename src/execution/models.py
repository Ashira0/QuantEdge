"""Market order and execution records for a single spot asset."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

import pandas as pd

ZERO = Decimal(0)
ONE = Decimal(1)
UNIT = Decimal("0.000000000001")
Side = Literal["buy", "sell"]


def decimal(value: object) -> Decimal:
    return Decimal(str(value))


@dataclass(frozen=True)
class Signal:
    mode: Literal["quantity", "notional", "equity_fraction", "target_exposure"]
    amount: Decimal
    side: Side | None = None

    def __post_init__(self) -> None:
        amount = decimal(self.amount)
        if self.mode not in {"quantity", "notional", "equity_fraction", "target_exposure"}:
            raise ValueError("Unknown sizing mode")
        if not amount.is_finite() or amount < 0 or (self.mode != "target_exposure" and amount == 0):
            raise ValueError("Invalid signal amount")
        if self.mode in {"equity_fraction", "target_exposure"} and amount > ONE:
            raise ValueError("Equity fraction must be between zero and one")
        if (self.mode == "target_exposure" and self.side is not None) or (
            self.mode != "target_exposure" and self.side not in {"buy", "sell"}
        ):
            raise ValueError("Specify a side for non-target signals only")
        object.__setattr__(self, "amount", amount)


@dataclass(frozen=True)
class Order:
    id: int
    signal: Signal
    submitted_at: pd.Timestamp


@dataclass(frozen=True)
class OrderOutcome:
    order: Order
    timestamp: pd.Timestamp
    status: Literal["filled", "reduced", "rejected", "cancelled", "no_change"]
    reason: str = ""


@dataclass(frozen=True)
class Fill:
    order_id: int
    timestamp: pd.Timestamp
    side: Side
    quantity: Decimal
    reference_price: Decimal
    price: Decimal
    notional: Decimal
    fee: Decimal
    slippage_cost: Decimal
    spread_cost: Decimal


@dataclass(frozen=True)
class Costs:
    fee_bps: Decimal = Decimal(10)
    slippage_bps: Decimal = Decimal(5)
    half_spread_bps: Decimal = ZERO

    def __post_init__(self) -> None:
        for field in ("fee_bps", "slippage_bps", "half_spread_bps"):
            value = decimal(getattr(self, field))
            if not value.is_finite() or not ZERO <= value < 10_000:
                raise ValueError(f"Invalid basis points for {field}")
            object.__setattr__(self, field, value)
        if self.slippage_bps + self.half_spread_bps >= 10_000:
            raise ValueError("Combined sell price impact must be less than 100%")

    @property
    def fee_rate(self) -> Decimal:
        return self.fee_bps / 10_000

    def price(self, side: Side, reference: Decimal) -> Decimal:
        impact = (self.slippage_bps + self.half_spread_bps) / 10_000
        return reference * (ONE + impact if side == "buy" else ONE - impact)

    def fill(self, order_id: int, timestamp: pd.Timestamp, side: Side, qty: Decimal, reference: Decimal) -> Fill:
        price = self.price(side, reference)
        notional = qty * price
        return Fill(order_id, timestamp, side, qty, reference, price, notional, notional * self.fee_rate,
                    qty * reference * self.slippage_bps / 10_000, qty * reference * self.half_spread_bps / 10_000)


COST_SCENARIOS = {"zero": Costs(0, 0), "base": Costs(), "elevated": Costs(15, 10), "severe": Costs(30, 30)}
