"""Cash and passive spot benchmarks using the same execution path as a strategy."""

from collections.abc import Callable
from decimal import Decimal

from src.execution.models import ONE, Signal

from .engine import CloseContext


def cash_only(context: CloseContext) -> None:
    return None


def buy_and_hold_at(exposure: Decimal) -> Callable[[CloseContext], Signal | None]:
    signal = Signal("target_exposure", exposure)

    def on_close(context: CloseContext) -> Signal | None:
        return signal if not context.position.quantity else None

    return on_close


buy_and_hold = buy_and_hold_at(ONE)
