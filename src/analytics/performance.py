"""Daily UTC return metrics and transaction-ledger summaries."""

from dataclasses import dataclass
from math import sqrt

import numpy as np
import pandas as pd

from src.backtesting.portfolio import EquityPoint, Trade, Transaction

DAY = pd.Timedelta(days=1)


@dataclass(frozen=True)
class Performance:
    total_net_return: float
    annualized_return: float | None
    annualized_volatility: float | None
    sharpe: float | None
    sortino: float | None
    max_drawdown: float
    max_drawdown_days: float
    profit_factor: float | None
    win_rate: float | None
    completed_trades: int
    fees: float
    slippage_cost: float
    spread_cost: float
    turnover: float
    market_exposure: float | None
    daily_return_count: int
    unavailable_daily_returns: int


def daily_returns(equity: tuple[EquityPoint, ...]) -> tuple[np.ndarray, int]:
    boundaries = pd.Series({point.timestamp: float(point.equity) for point in equity if point.timestamp == point.timestamp.normalize()}, dtype=float)
    grid = pd.date_range(equity[0].timestamp.ceil("D"), equity[-1].timestamp.floor("D"), freq="D")
    observed = boundaries.reindex(grid).pct_change(fill_method=None).dropna().to_numpy()
    return observed, max(len(grid) - 1, 0) - len(observed)


def drawdowns(equity: tuple[EquityPoint, ...]) -> tuple[float, float]:
    peak = equity[0]
    maximum_depth, longest = 0.0, 0.0
    underwater = False
    for point in equity[1:]:
        if point.equity < peak.equity:
            underwater = True
            maximum_depth = max(maximum_depth, float(1 - point.equity / peak.equity))
        if underwater:
            longest = max(longest, (point.timestamp - peak.timestamp) / DAY)
        if point.equity >= peak.equity:
            peak, underwater = point, False
    return maximum_depth, longest


def evaluate(equity: tuple[EquityPoint, ...], ledger: tuple[Transaction, ...], trades: tuple[Trade, ...]) -> Performance:
    initial, terminal = equity[0], equity[-1]
    multiple = float(terminal.equity / initial.equity)
    days = (terminal.timestamp - initial.timestamp) / DAY
    with np.errstate(over="ignore", under="ignore"):
        growth = float(np.power(multiple, 365 / days) - 1) if days >= 1 else None
    annual = growth if growth is not None and np.isfinite(growth) else None
    returns, unavailable = daily_returns(equity)
    volatility = sharpe = sortino = None
    if len(returns) >= 2 and not unavailable:
        average, standard_deviation = float(np.mean(returns)), float(np.std(returns, ddof=1))
        downside = sqrt(float(np.mean(np.minimum(returns, 0) ** 2)))
        volatility = sqrt(365) * standard_deviation
        sharpe = sqrt(365) * average / standard_deviation if standard_deviation else None
        sortino = sqrt(365) * average / downside if downside else None
    depth, duration = drawdowns(equity)
    wins = [trade.net_pnl for trade in trades if trade.net_pnl > 0]
    loss = -sum(trade.net_pnl for trade in trades if trade.net_pnl < 0)
    # Every valid candle has the same configured duration. The first point is only the opening baseline.
    marks = equity[1:]
    average_equity = sum(point.equity for point in marks) / len(marks) if marks else initial.equity
    return Performance(
        multiple - 1, annual, volatility, sharpe, sortino, depth, duration,
        float(sum(wins) / loss) if loss else None,
        len(wins) / len(trades) if trades else None, len(trades),
        float(sum(item.fill.fee for item in ledger)), float(sum(item.fill.slippage_cost for item in ledger)),
        float(sum(item.fill.spread_cost for item in ledger)),
        float(sum(item.fill.notional for item in ledger) / average_equity),
        sum(mark.quantity > 0 for mark in marks) / len(marks) if marks else None, len(returns), unavailable,
    )
