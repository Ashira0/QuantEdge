"""Translate spot sizing instructions into requested base-asset quantities."""

from decimal import Decimal

from src.execution.models import ONE, Costs, Side, Signal


def requested_quantity(signal: Signal, cash: Decimal, holdings: Decimal, reference: Decimal, costs: Costs) -> tuple[Side, Decimal]:
    equity = cash + holdings * reference
    if signal.mode == "target_exposure":
        change = signal.amount * equity - holdings * reference
        side = "buy" if change >= 0 else "sell"
        price = costs.price(side, reference)
        net = price * (ONE + costs.fee_rate if side == "buy" else ONE - costs.fee_rate)
        # Account for how costs change equity when solving for target exposure at the reference open.
        return side, abs(change) / (reference + signal.amount * (net - reference))
    assert signal.side is not None
    if signal.mode == "quantity":
        return signal.side, signal.amount
    notional = signal.amount if signal.mode == "notional" else signal.amount * equity
    return signal.side, notional / costs.price(signal.side, reference)
