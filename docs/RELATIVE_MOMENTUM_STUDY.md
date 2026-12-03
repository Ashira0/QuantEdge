# Phase 5E relative BTC–ETH momentum

Register one hypothesis, REL-001. Trailing relative performance may forecast next-week relative returns and support a costed, long-only tilt at the same total risky budget as an equal-weight portfolio. The existing alternative alpha proposal motivates the hypothesis. This registration uses one 30-day configuration. The optional 90-day sensitivity is excluded to preserve a single attempted signal hypothesis.

## Signal and decisions

Compare simple BTC and ETH returns over 30 calendar days using the exact paired completed UTC midnight closes. Use only the two registered endpoints, without interpolating missing closes. The portfolio decides each Monday at 00:00 UTC after completion of the previous hour. The leader receives 75% of the 95% total risky target and the laggard 25%, or 71.25% and 23.75% of portfolio equity. An exact tie targets 47.5% each. Hold cash before the first completed common hour of each restarted fold. At that close, initialize target weights using the latest midnight signal. If initialization lacks a signal, wait for the next eligible weekly decision with a signal. Missing signal inputs later leave the previous quantities in place.

Submit a batch for the next hourly opening, timestamped at the decision boundary, with no use of that opening in the signal. Rebalance only the difference between existing and target quantities, using both observed opening prices for sizing and accounting for modeled costs in target equity. Execute sells before buys; fund buys with portfolio cash and simulated immediate proceeds. The existing simulator applies adverse slippage, fees, available cash and inventory, and quantity precision to each asset leg. A missing paired opening cancels the batch. A missing paired valuation hour produces no mark or decision; retain positions and never fill against a stale price. A first-entry order for a fixed passive benchmark is retried at the next available close if the submitted batch was cancelled. No forced liquidation.

## Folds and benchmarks

Use only the frozen 2021–2023 hourly development inputs. Fit expanding risk benchmarks from February 1, 2021 up to marks strictly preceding each evaluation boundary. Evaluate 2022 and 2023 as separate annual 10,000 USDT restarts, with prior completed closes available for features. Fit separately for each cost scenario.

Compare the tilt to weekly 95%-risky 50/50, 95%-risky initial-only 50/50, BTC-only at 95% initial, ETH-only at 95% initial, cash, and two equal-weight passive portfolios rebalanced weekly to frozen training-only risk budgets. Exposure matching uses the candidate's mean marked training allocation. Volatility matching scales the 95%-risky equal-weight target by the ratio of candidate and weekly equal-weight daily training volatility, clipped to [0, 1]. Record the achieved match and asset weight drift. Neither comparator uses evaluation observations in fitting.

Evaluate eight account paths per fold and cost case, 48 total including six candidate paths. Base costs are 10 bps fee and 5 bps adverse slippage per side. Stress uses 20 and 10 bps respectively. Both model zero separate spread. The zero-cost diagnostic uses a separate zero-cost accounting path. Both benchmark and candidate costs apply on each eligible leg. Only the base and stress scenarios count toward the gate.

## Predictive and economic endpoints

For each Monday with both signal endpoints and both forward endpoints observed, measure next-seven-day BTC simple return minus ETH simple return. Both the signal and its seven-day outcome must belong to their registered decision and evaluation horizons, with the outcome close allowed at the exclusive ending boundary. Report counts, accuracy, Pearson and Spearman correlation, conditional forward means, and the primary predictive endpoint of the mean signed spread, the forward return difference multiplied by signal direction. Exclude exact signal ties from directional accuracy and include them with zero signed spread. Resample nonoverlapping scheduled weekly observations within their original folds using stationary blocks of expected lengths 1, 2, and 4 weeks. Preserve the calendar gaps of omitted observations in the resampling input rather than relabeling remaining observations as consecutive weeks.

For portfolio comparisons, resample paired daily observations in each fold separately then concatenate those resamples for pooled comparisons. Use 4,000 draws, seed 52105, and expected block lengths of 5, 10, and 20 days. Report annualized geometric relative wealth, annualized Sharpe differences and exploratory percentile intervals. Adjust pooled relative wealth versus weekly 50/50 for the two co-primary cost comparisons. Per-year and secondary benchmark intervals are descriptive. Report Sortino, common-hourly close drawdown, exposure, asset weights, turnover, notionals, costs and flat-to-flat profit factor where defined.

## Decision gate

- Predictive evidence requires a positive mean signed spread in each year, pooled mean of at least 25 bps per week, and a pooled 95% stationary-bootstrap lower endpoint above zero at all registered weekly lengths.
- Each of base and stress requires pooled annualized relative wealth of at least +2% versus weekly 50/50, positive relative wealth in both annual folds, an adjusted lower wealth endpoint above zero at all daily lengths, and pooled Sharpe improvement of at least 0.10.
- The achieved mean allocation gap versus weekly 50/50 must stay within two percentage points in each fold and cost case, and pooled relative volatility must stay within 25%. Require positive pooled relative wealth versus both risk-matched passive controls at base and stress costs.

All conditions are required to freeze a candidate for a later independently authorized validation. The screen is developmental and no result opens a reserved period or supports commercial use. Prior phase gates remain unchanged.
