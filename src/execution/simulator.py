"""Simulate a single market order against an eligible candle's reference open."""

from decimal import ROUND_DOWN, Decimal

import pandas as pd

from src.risk.sizing import requested_quantity

from .models import ONE, UNIT, ZERO, Costs, Fill, Order, OrderOutcome


def execute(
    order: Order, timestamp: pd.Timestamp, reference: Decimal, cash: Decimal,
    holdings: Decimal, costs: Costs, *, reduce: bool,
) -> tuple[Fill | None, OrderOutcome]:
    side, requested = requested_quantity(order.signal, cash, holdings, reference, costs)
    if requested == ZERO:
        return None, OrderOutcome(order, timestamp, "no_change", "Already at target exposure")
    price = costs.price(side, reference)
    available = cash / (price * (ONE + costs.fee_rate)) if side == "buy" else holdings
    limit = available.quantize(UNIT, rounding=ROUND_DOWN)
    limited = requested >= limit + UNIT
    if limited and not reduce:
        return None, OrderOutcome(order, timestamp, "rejected", "Insufficient cash" if side == "buy" else "Insufficient holdings")
    quantity = limit if limited else requested.quantize(UNIT, rounding=ROUND_DOWN)
    if quantity == ZERO:
        if limited:
            return None, OrderOutcome(order, timestamp, "rejected", "No executable quantity available")
        return None, OrderOutcome(order, timestamp, "no_change", "Below the base-quantity increment")
    fill = costs.fill(order.id, timestamp, side, quantity, reference)
    # Verify the final rounded arithmetic before returning any fill to the ledger.
    if side == "buy" and fill.notional + fill.fee > cash:
        quantity -= UNIT
        if not reduce or quantity <= ZERO:
            return None, OrderOutcome(order, timestamp, "rejected", "Insufficient cash after rounding")
        fill = costs.fill(order.id, timestamp, side, quantity, reference)
        limited = True
    return fill, OrderOutcome(order, timestamp, "reduced" if limited else "filled", "Quantity reduced to available resources" if limited else "")
