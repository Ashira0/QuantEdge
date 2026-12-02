"""Deterministic engineering checks using synthetic candles and scripted signals."""

from decimal import Decimal
from math import sqrt

import pandas as pd
import pytest

from src.backtesting.benchmarks import buy_and_hold, cash_only
from src.backtesting.engine import Config, run_backtest
from src.execution.models import COST_SCENARIOS, Costs, Signal


def market(prices, *, timeframe="1h", close=None):
    close = prices if close is None else close
    frequency = "D" if timeframe == "1d" else timeframe
    return pd.DataFrame({"timestamp": pd.date_range("2021-01-01", periods=len(prices), freq=frequency, tz="UTC"),
                         "open": prices, "high": [max(o, c) for o, c in zip(prices, close)],
                         "low": [min(o, c) for o, c in zip(prices, close)], "close": close, "volume": 1})


def run(data, script=None, *, strategy=None, config=Config(costs=Costs(10, 0))):
    if strategy is None:
        signals = {data.timestamp.iloc[i]: signal for i, signal in (script or {}).items()}
        strategy = lambda ctx: signals.get(ctx.candle.timestamp)
    return run_backtest(data, strategy, strategy_id="synthetic-script", dataset_id="synthetic-fixture", config=config, data_kind="synthetic")


def qty(side, amount="0.1"):
    return Signal("quantity", amount, side)


@pytest.mark.parametrize(("exit_open", "expected"), [(44_000, "10391.60"), (36_000, "9592.40"), (40_000, "9992.00")])
def test_profitable_losing_and_flat_trades(exit_open, expected):
    data = market([39_000, 40_000, exit_open])
    result = run(data, {0: qty("buy"), 1: qty("sell")})
    assert result.ending_equity == Decimal(expected)
    assert result.trades[0].net_pnl == Decimal(expected) - Decimal(10_000)
    assert result.performance.completed_trades == 1
    assert result.performance.win_rate == (1 if exit_open > 40_000 else 0)
    assert result.performance.profit_factor == (None if exit_open > 40_000 else 0)
    assert [tx.fill.timestamp for tx in result.ledger] == data.timestamp.iloc[1:].tolist()
    assert result.performance.fees == pytest.approx((40_000 + exit_open) * 0.0001)


def test_cash_and_buy_hold_benchmarks():
    data = market([80, 100, 120])
    config = Config(costs=COST_SCENARIOS["zero"])
    cash = run(data, strategy=cash_only, config=config)
    passive = run(data, strategy=buy_and_hold, config=config)
    assert cash.ending_equity == 10_000 and not cash.ledger and cash.performance.market_exposure == 0
    assert passive.ending_equity == 12_000 and passive.performance.market_exposure == pytest.approx(2 / 3)
    assert len(passive.ledger) == 1 and passive.ledger[0].fill.timestamp == data.timestamp[1]
    assert passive.equity[-1].quantity == 100 and passive.performance.turnover > 0
    paid = run(data, strategy=buy_and_hold, config=Config(costs=COST_SCENARIOS["base"]))
    assert len(paid.ledger) == 1 and paid.performance.fees > 0 and paid.performance.slippage_cost > 0


def test_resources_reject_and_explicitly_reduce():
    data = market([100, 100, 100])
    result = run(data, {0: qty("buy", 200), 1: qty("sell", 1)})
    assert [(o.status, o.reason) for o in result.orders] == [("rejected", "Insufficient cash"), ("rejected", "Insufficient holdings")]
    assert result.ending_equity == 10_000 and not result.ledger
    reduced = run(data, {0: qty("buy", 200), 1: qty("sell", 200)}, config=Config(resource_policy="reduce"))
    assert [order.status for order in reduced.orders] == ["reduced", "reduced"]
    assert all(tx.balance.cash >= 0 and tx.balance.quantity >= 0 for tx in reduced.ledger)
    assert reduced.equity[-1].quantity == 0


def test_multiple_entries_partial_exits_and_reconciliation():
    result = run(market([90, 100, 120, 140, 160]), {0: qty("buy", 2), 1: qty("buy", 1), 2: qty("sell", 1), 3: qty("sell", 2)})
    first, second, partial, final = result.ledger
    assert first.balance.average_entry_cost == Decimal("100.10")
    assert float(second.balance.average_entry_cost) == pytest.approx(320.32 / 3)
    assert float(partial.balance.average_entry_cost) == pytest.approx(320.32 / 3)
    assert partial.balance.quantity == 2 and final.balance.quantity == 0
    assert len(result.trades) == 1
    assert result.trades[0].net_pnl == Decimal("139.22")
    for tx in result.ledger:
        state = tx.balance
        assert float(state.equity) == pytest.approx(float(10_000 + state.realized_pnl + state.unrealized_pnl))
        assert state.equity == state.cash + state.quantity * tx.fill.reference_price
    open_cycle = run(market([90, 100, 140]), {0: qty("buy", 2), 1: qty("sell", 1)})
    assert open_cycle.equity[-1].realized_pnl > 0 and open_cycle.performance.completed_trades == 0


@pytest.mark.parametrize("gap_kind", ["missing", "invalid"])
@pytest.mark.parametrize("policy", ["cancel", "defer"])
def test_gap_policy_and_signal_visibility(gap_kind, policy):
    data = market([100, 110, 120, 130])
    if gap_kind == "missing":
        data = data.drop(index=1)
    else:
        data.loc[1, "volume"] = -1
    contexts = []

    def strategy(ctx):
        contexts.append(ctx)
        return qty("buy") if len(contexts) == 1 else None

    result = run(data, strategy=strategy, config=Config(gap_policy=policy))
    assert [ctx.follows_gap for ctx in contexts] == [False, True, False]
    assert all(ctx.candle.timestamp != pd.Timestamp("2021-01-01T01:00:00Z") for ctx in contexts)
    if policy == "cancel":
        assert result.orders[0].status == "cancelled" and not result.ledger
    else:
        assert result.ledger[0].fill.timestamp == pd.Timestamp("2021-01-01T02:00:00Z")
    assert any(gap_kind in warning for warning in result.warnings)


@pytest.mark.parametrize("problem", ["order", "duplicate", "unaligned", "naive"])
def test_malformed_clock_is_rejected(problem):
    data = market([1, 2, 3])
    if problem == "order":
        data = data.iloc[::-1]
    elif problem == "duplicate":
        data.loc[1, "timestamp"] = data.timestamp[0]
    elif problem == "unaligned":
        data.loc[1, "timestamp"] += pd.Timedelta(minutes=1)
    else:
        data["timestamp"] = data.timestamp.dt.tz_localize(None)
    with pytest.raises(ValueError, match="Candle opens"):
        run(data)


def test_terminal_values_and_unfilled_close_signal():
    data = market([100, 100, 120], close=[100, 100, 125])
    result = run(data, {0: qty("buy", 1), 2: qty("sell", 1)})
    assert result.equity[-1].quantity == 1
    assert result.ending_equity == Decimal("10024.90")
    assert result.hypothetical_liquidation_value == Decimal("10024.775")
    assert len(result.ledger) == 1 and result.performance.completed_trades == 0
    assert result.orders[-1].status == "cancelled"


def test_causal_next_open_and_future_changes():
    def strategy(ctx):
        if ctx.candle.close > 105 and ctx.position.quantity == 0:
            return qty("buy", 1)
        return None

    a = market([100, 150, 170, 180], close=[110, 140, 170, 180])
    b = market([100, 150, 300, 320], close=[110, 140, 310, 330])
    first = run(a, strategy=strategy)
    second = run(b, strategy=strategy)
    assert first == run(a, strategy=strategy)
    assert first.ledger[0] == second.ledger[0]
    assert first.orders[0].order.submitted_at == a.timestamp[1]
    assert first.ledger[0].fill.price == 150
    assert first.equity[:3] == second.equity[:3]
    assert first.ending_equity != second.ending_equity
    changed_same_bar_close = market([100, 150, 170, 180], close=[110, 155, 170, 180])
    assert run(changed_same_bar_close, strategy=strategy).ledger[0] == first.ledger[0]


def test_slippage_and_spread_are_adverse_and_separate():
    result = run(market([100, 100, 100]), {0: qty("buy", 1), 1: qty("sell", 1)}, config=Config(costs=Costs(10, 5, 2)))
    purchase, sale = [tx.fill for tx in result.ledger]
    assert purchase.price == Decimal("100.07") and sale.price == Decimal("99.93")
    assert result.performance.slippage_cost == pytest.approx(0.10)
    assert result.performance.spread_cost == pytest.approx(0.04)
    assert result.performance.fees == pytest.approx(0.2)
    assert result.ending_equity == Decimal("9999.66")


@pytest.mark.parametrize(("signal", "quantity"), [(Signal("notional", 5000, "buy"), 50), (Signal("equity_fraction", ".25", "buy"), 25), (Signal("target_exposure", ".5"), 50)])
def test_sizing_modes(signal, quantity):
    result = run(market([90, 100, 100]), {0: signal, 1: Signal("target_exposure", 0)}, config=Config(costs=COST_SCENARIOS["zero"]))
    assert result.ledger[0].fill.quantity == quantity and result.ledger[1].fill.quantity == quantity
    assert not result.equity[-1].quantity


def test_target_exposure_accounts_for_friction():
    result = run(market([100, 100, 100]), {0: Signal("target_exposure", ".8"), 1: Signal("target_exposure", ".3")}, config=Config())
    assert float(result.ledger[0].balance.exposure) == pytest.approx(0.8)
    assert result.ledger[1].fill.side == "sell" and float(result.ledger[1].balance.exposure) == pytest.approx(0.3)


def test_daily_sharpe_sortino_and_drawdown_by_hand():
    config = Config(timeframe="1d", costs=COST_SCENARIOS["zero"])
    result = run(market([100, 100, 110, 99, 110], timeframe="1d", close=[100, 110, 99, 110, 110]), strategy=buy_and_hold, config=config)
    daily = [0, .1, -.1, 1/9, 0]
    mean = sum(daily) / 5
    sd = sqrt(sum((value - mean) ** 2 for value in daily) / 4)
    m = result.performance
    assert m.daily_return_count == 5
    assert m.sharpe == pytest.approx(sqrt(365) * mean / sd)
    assert m.annualized_volatility == pytest.approx(sqrt(365) * sd)
    assert m.sortino == pytest.approx(sqrt(365) * mean / sqrt(.01 / 5))
    assert m.max_drawdown == pytest.approx(.1) and m.max_drawdown_days == 2
    assert m.annualized_return == pytest.approx(1.1 ** (365 / 5) - 1)
    cash = run(market([100, 100, 100], timeframe="1d"), strategy=cash_only, config=config).performance
    assert cash.sharpe is cash.sortino is cash.profit_factor is cash.win_rate is None
    assert cash.annualized_volatility == 0


def test_daily_returns_do_not_bridge_missing_utc_boundaries():
    data = market([100, 100, 110, 120], timeframe="1d").drop(index=2)
    metrics = run(data, strategy=buy_and_hold, config=Config(timeframe="1d", costs=COST_SCENARIOS["zero"])).performance
    assert metrics.daily_return_count == 2
    assert metrics.unavailable_daily_returns == 2
    assert metrics.annualized_volatility is metrics.sharpe is metrics.sortino is None


def test_pending_exit_is_cancelled_and_position_absorbs_gap():
    frame = market([100, 100, 100, 60, 90], close=[100, 100, 100, 90, 90]).drop(index=2)
    result = run(frame, {0: qty("buy", 50), 1: qty("sell", 50)}, config=Config(costs=COST_SCENARIOS["zero"]))
    assert [order.status for order in result.orders] == ["filled", "cancelled"]
    assert result.orders[1].timestamp.hour == 2
    assert len(result.ledger) == 1 and result.equity[-1].quantity == 50
    assert result.ending_equity == 9500
    assert result.performance.max_drawdown == pytest.approx(.05)
    assert result.intrabar_drawdown_lower_bound == pytest.approx(.20)
    changed = frame.copy()
    changed.loc[3, ["open", "low"]] = 20
    later = run(changed, {0: qty("buy", 50), 1: qty("sell", 50)}, config=Config(costs=COST_SCENARIOS["zero"]))
    assert later.orders == result.orders and later.ledger == result.ledger


def test_intrabar_bound_uses_post_fill_position_and_no_same_bar_high_low_order():
    frame = market([100, 100])
    frame.loc[0, "low"] = 5  # No position during the signal bar.
    frame.loc[1, ["high", "low"]] = [200, 90]
    result = run(frame, {0: qty("buy", 100)}, config=Config(costs=COST_SCENARIOS["zero"]))
    assert result.performance.max_drawdown == 0
    assert result.intrabar_drawdown_lower_bound == pytest.approx(.10)
