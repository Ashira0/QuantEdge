# Phase 3 engine validation

**Engineering milestone complete.** Checks used synthetic OHLCV, scripted signals, generated ZIP files, and mocked network responses. There were no real-data profitability experiments.

| Scenario | Verified outcome |
| --- | --- |
| Profitable round trip | Bought 0.1 at 40,000 and sold 0.1 at 44,000 after separate close signals. With a 10 bps fee and zero slippage, fees were 8.40 and ending equity was 10,391.60. |
| Losing and flat-price round trips | Ending equity was 9,592.40 at a 36,000 exit and 9,992.00 at a 40,000 exit, using the same quantity and fee. |
| Weighted basis and partial exits | Multiple purchases, proportional basis allocation, realized and unrealized P&L, and per-fill equity reconciliation passed. Partial exits counted as one trade upon returning to flat. |
| Execution constraints | Cash and inventory checks, explicit reduction, gap cancellation and deferral, invalid data handling, adverse slippage, and separate fee and spread attribution passed. |
| Benchmarks and end handling | Cash and passive benchmarks used the same clock and cost model. An ending open position stayed in the portfolio and its hypothetical liquidation was separate. |
| Causality and repeatability | Changing future valid prices, including the close of an execution candle, preserved earlier orders and fills. Repeated runs matched. |
| Metrics | Daily Sharpe, Sortino, volatility, compounding, a 10% drawdown, and its two-day duration matched hand calculations. Missing daily marks and undefined ratios were tested. |
| Adapter | Both timestamp units, two symbols and timeframes, archive layout and SHA-256, HTTP retry and rate limiting, interrupted download, cache loading, missing and duplicate candles, and holdout rejection were tested. |

The complete suite passed with 58 tests and zero failures. Reproduce the transaction example from the repository root with `.\.venv\Scripts\python.exe -m src.backtesting`. Results use the assumptions in the [methodology](../docs/BACKTESTING_METHODOLOGY.md). Real-data evaluation remains blocked on source eligibility and validation, and the 2026 holdout remains untouched.
