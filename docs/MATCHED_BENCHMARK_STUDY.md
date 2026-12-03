# Phase 5C matched static benchmark study

This protocol was registered before scoring the new comparisons. The purpose is to test whether existing fixed strategies have economic value beyond passive market exposure. Each of four asset and strategy-clock groups uses the same two chronological folds from the accepted 2021–2023 development snapshots.

| Fit window | Evaluation window |
| --- | --- |
| 2021 | 2022 |
| 2021–2022 | 2023 |

Training uses the original continuous accounts and common hourly marks from the registered fit start through the observation strictly before the evaluation start. Use only complete UTC day returns for volatility fitting. The close mark coinciding with the first evaluation open is excluded from fitting. Exposure matches use the arithmetic mean of the earlier eligible hourly risky allocations after initialization. Volatility matches use the training daily strategy-to-full-passive sample-volatility ratio, clipped to [0, 1]. Freeze each initial weight before evaluating the fold and record achieved evaluation risk and mismatch.

Restart every evaluation account in cash with a fresh strategy state and no orders or indicator history carried across the boundary. Passive accounts use their first completed native candle to signal entry and the same next-open execution rules as active accounts. Preserve the original frozen strategy parameters, capital, gap policy and fee, spread and slippage assumptions. Common hourly marking preserves native orders and omits missing prices. End at the final marked position without forced liquidation. Folds are independent restart comparisons. An operational continuous strategy would require a separately designed warm-up and carry procedure.

Each fold includes three fixed active accounts, cash, full passive, 95%-initial passive, six matched passive accounts, and an equal-initial-weight portfolio of the three active sleeves. Sleeve holdings drift and are never rebalanced across strategy accounts. Each sleeve retains its proportional cost from the full-size simulation. This requires proportional fills and costs and assumes no cross-sleeve netting. Portfolio turnover uses combined scaled fill notional divided by common-hourly average portfolio equity. No pool-level round-trip profit factor applies. Compute a conservative intrabar lower bound at common hourly lows using the post-open long holdings and prior observed equity peaks. Native intrabar bounds remain separate where applicable.

Use annualized zero-rate Sharpe, net compounded return, and observed drawdown magnitude. Report paired annualized relative wealth and Sharpe differences via stationary bootstrap with 4,000 draws, seed 52105, primary expected block length 10 calendar days and sensitivity lengths 5 and 20. The 48 matched contrasts comprise three strategies, two training-only benchmarks, two years and four groups. Use family-adjusted relative-wealth intervals for those contrasts. All other comparator intervals and Sharpe intervals are marginal, and every interval is exploratory. Report allocation and volatility gaps, turnover, fees, adverse slippage, spread, exposure, and profit factor where applicable. Describe complementarity using net daily strategy correlations, the costed static sleeve mix, and environment-conditioned returns. Label environments using the prior 30 days of net full-passive returns with the Phase 5B ±10% thresholds and no historical ranking used as a trading signal.

## Decision gate

The gate is a research triage rule, not confirmatory inference. For the same strategy and timeframe on both assets and both folds, require all of the following against both matched accounts:

- Positive net return and annualized Sharpe advantage of at least 0.10.
- At least 10% proportional reduction in observed common-hourly maximum drawdown.
- A family-adjusted annualized relative-wealth lower endpoint above −2% at all three registered block lengths.
- An absolute difference in realized mean risky allocation at most 10 percentage points versus the exposure match, and a relative volatility difference at most 25% versus the volatility match.

Passing those numerical checks only qualifies a candidate for further review. Proceed to a simple causal allocation prototype only if the matched, costed evidence and the static sleeve comparison give a plausible mechanism for improvement that retrospective labels alone cannot support. If the matched evidence fails the gate, record whether static diversification or simpler risk controls warrant a new development experiment. Keep validation and holdout closed.
