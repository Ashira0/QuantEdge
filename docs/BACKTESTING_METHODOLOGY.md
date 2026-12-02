# Backtesting methodology

Phase 3 is a deterministic single-asset spot simulator. A run records the dataset and strategy identifiers, data kind, quote currency, configuration, order outcomes, fills, reconciled transactions, completed trades, equity marks, metrics, and warnings. The engine accepts a chronological OHLCV frame. Use only synthetic fixtures until suitable historical data is acquired and validated.

## Clock and execution

1. Ingest timezone-aware candle opens in order, convert to UTC, and require alignment and unique, strictly increasing timestamps. Rows with invalid OHLCV or missing intervals are unavailable for fills and signals. Row integrity can disqualify a candle retrospectively. On eligible bars, the execution price depends only on the open and fixed execution assumptions.
2. At a valid open, attempt the previously submitted order. Mark cash plus holdings at the close, then call the strategy with an immutable snapshot of the completed candle and portfolio. A close signal and the next open can have the same timestamp, but their event order is explicit. The change to any later valid close has no effect on that open's fill. Strategies can keep their own causal state and should reset contiguous feature windows when the context reports a gap.
3. By default cancel pending orders when their scheduled opening candle is invalid or missing. An explicit `defer` scenario keeps the same order until the next valid open. Both modes record gaps and create no prices for unavailable candles. Discard final pending signals and report the last valid mark. For an open position, report a separate hypothetical liquidation value using the last valid close and sell-side costs. The liquidation estimate creates no transaction or completed trade.
4. Use market orders and a single outstanding instruction. There are no intrabar stops, price impact curves, order queues, exchange tick or lot sizes, liquidity caps, partial fills due to liquidity, or real exchange interactions. Resource reductions model only available cash or holdings.

## Costs and sizing

A basis point is 0.0001 of the relevant value. A buy fills at the reference open times one plus proportional half-spread and slippage. A sell uses one minus the same adjustments. Fees are assessed once on executed notional. Slippage and spread costs report their individual price impacts at the reference open and are already embedded in the fill. The simulator does not deduct either a second time.

| Scenario | Fee per side | Slippage per side | Half-spread |
| --- | ---: | ---: | ---: |
| Zero diagnostic | 0 bps | 0 bps | 0 bps |
| Base | 10 bps | 5 bps | 0 bps |
| Elevated illustrative | 15 bps | 10 bps | 0 bps |
| Severe illustrative | 30 bps | 30 bps | 0 bps |

These are research scenarios. Exchange-specific fees, effective spreads, latency, and capacity are unverified. Fixed-quantity orders request base asset units. Fixed-notional orders divide quote notional by the adverse execution price before fees. Fraction orders size a buy or sell notional as a fraction of marked equity at the execution open. Target-exposure orders solve for the desired post-fee exposure using the open as the mark and accounting for the effect of fill costs on equity. Orders exceeding resources are rejected by default or explicitly reduced when `resource_policy="reduce"`. Every outcome is reported.

## Portfolio accounting

The ledger uses `Decimal` with 40 digits of arithmetic precision. Input numbers are interpreted through their decimal string form. Prices and fees use no simulated exchange quantization. Base quantity rounds down to 12 decimal places to avoid overspending or overselling. Buy fees are included in weighted-average entry basis. Sales credit executed notional less fees and allocate a proportional share of entry basis. Realized P&L is credited proceeds less allocated basis. Unrealized P&L is marked position value less remaining basis. After each fill the equity recorded at the reference open must equal initial cash plus realized and unrealized P&L within a relative decimal tolerance of `1e-28`. Analytics convert to floating point for reporting.

A completed trade is one full flat-to-flat position cycle. Multiple buys adjust basis and partial exits realize P&L immediately. Their P&L contributes to profit factor and win rate after the position returns to flat. Ending open cycles can contribute to equity and realized P&L without incrementing trade count. Cash-only starts and remains in cash at zero interest. Buy-and-hold submits a full-exposure target after the first valid close and uses the same order path, prices, and costs as a strategy. Both start at the same evaluation opening balance.

The Phase 4 runner also compares against a 95%-initial-allocation passive benchmark and reports mean close allocation alongside the fraction of valid periods invested. It instantiates a new stateful callback for every comparison. Callers that use the backtester directly should construct a fresh stateful callback for each independent run. [Baseline strategy specification](BASELINE_STRATEGIES.md)

## Metrics

Use the initial opening equity and valid close marks timestamped at period end. Daily risk metrics use returns between consecutive UTC midnight marks. If any expected daily return is unavailable, count it and withhold volatility, Sharpe and Sortino for that evaluation. Returns and risk statistics assume a zero risk-free rate and annualize using 365 calendar days. The candle-close drawdown uses valid close marks and opening equity. [Independent audit and intrabar method](INDEPENDENT_AUDIT.md)

| Metric | Definition |
| --- | --- |
| Total net return | Terminal marked equity divided by starting equity, minus one |
| Annualized compounded return | Equity multiple raised to `365 / elapsed calendar days`, minus one. Undefined for durations under one day or a nonfinite result. |
| Annualized volatility | Sample standard deviation of daily returns times `sqrt(365)` |
| Annualized Sharpe | Mean daily return divided by sample standard deviation, times `sqrt(365)`. Undefined for zero variation. |
| Annualized Sortino | Mean daily return divided by the root mean square of daily shortfalls below zero, times `sqrt(365)`. The denominator averages over all observed returns. Undefined with zero downside. |
| Candle-close maximum drawdown | Largest `1 - equity / running peak` at candle closes and the initial opening mark |
| Observed intrabar drawdown lower bound | Value the post-execution holdings at each bar's low. Compare with the greatest already-observed equity and the post-execution open. A bar's high can only establish a peak for later bars. |
| Drawdown duration | Longest elapsed time in days from a high-water mark to observed recovery or the last observation. Equal equity counts as recovery. |
| Profit factor | Sum of positive completed-cycle net P&L divided by absolute sum of negative completed-cycle net P&L. Undefined with no loss. |
| Win rate | Positive completed cycles divided by completed cycles. Undefined with no completed trades. |
| Completed trades | Count of flat-to-flat cycles, including cycles that break even |
| Fees, estimated slippage, and spread | Separate sums from executed fills |
| Portfolio turnover | Sum of absolute executed notionals divided by mean valid candle-close equity, without annualization |
| Market exposure | Fraction of valid candle periods with a nonzero position after the open. Each equity point also records position value divided by equity. |

Volatility, Sharpe, and Sortino require at least two observed daily returns. Undefined metrics serialize as JSON `null`. Drawdowns during gaps are unobserved, and incomplete coverage can affect reported risk. Observed drawdowns and returns from synthetic fixtures describe engineering checks only.
