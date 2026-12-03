# Phase 5F 180-day time-series momentum

TSM-001 is one fixed hypothesis. An asset's own prior 180-calendar-day log return may predict its next-week return and improve a costed long-or-cash account beyond passive exposure. Use the accepted hourly BTC/USDT and ETH/USDT development inputs and separate 10,000 USDT accounts. No alternative lookbacks, reversal, or threshold search.

## Signal and execution

At Monday 00:00 UTC use the completed midnight close and the close exactly 180 calendar days earlier. Compute the difference of log prices. Target 95% asset exposure if strictly positive and 0% otherwise, including exact ties. Enter when flat and positive, exit when invested and nonpositive, and allow the weight to drift between state changes. At the first completed hourly close of each restarted account, apply the latest completed midnight signal, including warm-up history. If either endpoint or the scheduled decision bar is missing, retain holdings and wait for the next Monday. A signal enters the existing next-open engine and cancels on a missing execution bar. No forced liquidation, leverage, or shorts. The 95% cap is an entry target and observed allocation can drift. Use accepted hourly marks for both strategy and comparators. The final midnight ending mark uses the last development candle.

Use the established resource reduction policy to cover simulated fees and rounding without overspending or overselling. Forecast accuracy excludes exactly zero forward returns from its binary direction denominator. The descriptive constant-direction benchmark uses the larger observed up/down frequency.

## Folds and comparisons

Use expanding training from July 1, 2021 through marks strictly before each evaluation start. The close from the prior candle can serve as a live decision input at the boundary but cannot enter the frozen benchmark fit. Evaluate 2022 and 2023 separately from cash. Compare each path with cash, full buy-and-hold, 95%-initial passive, 50%-initial passive, and fixed-initial training-derived exposure and volatility matches. Use common next-open costs and clocks throughout. Fit the mean training allocation and the daily realized-volatility ratio to costed full passive separately by asset, cutoff, and fee case. Clip the initial match to [0,1] and report remaining risk differences. Phase 5D's 120-day control is a previous-stage reference, with its output left intact.

Evaluate zero costs, base 10 bps fees and 5 bps adverse slippage, and stress 20 bps fees and 10 bps adverse slippage per side, with zero separate spread. The zero-cost path is diagnostic. There are 84 evaluated paths, 12 of which are TSM-001. Preserve returns, risk metrics, orders, fills, completed trades, match weights and all uncertainty estimates.

## Independent prediction test

Use nonoverlapping Monday-to-Monday seven-day forward simple returns. Include weeks within the annual evaluation interval with observable exact endpoints. Labels may close at the annual ending boundary. Report unconditional return and up-week frequency, conditional means for positive and nonpositive signals, accuracy, best constant-direction accuracy as a descriptive reference, Pearson, and pairwise-complete Spearman. The primary predictive metric is the equal-asset average of the two within-asset conditional return contrasts, positive minus nonpositive signal. This comparison adjusts for different unconditional return levels. Report estimates by asset and year, including sparse or undefined cells.

Use stationary blocks with expected lengths 1, 2 and 4 weeks, seed 52105 and 4,000 draws. Sample common weeks jointly across assets within each fold, preserving missing weeks as missing. An undefined conditional contrast stays undefined. For portfolio relative wealth and Sharpe, pair daily returns, resample within folds, and use 5-, 10- and 20-day expected lengths. The two pooled matched contrasts per asset and per cost scenario form an eight-comparison family for relative wealth. Other intervals are nominal.

## Decision gate

Require at least ten positive-signal and ten nonpositive-signal usable observations per asset across the evaluation years. The pooled conditional return contrast must be positive for each asset. The equal-asset average must be at least +25 bps per week, with its 95% lower bound above zero at all registered weekly lengths.

For each asset and matched comparator, base and stress pooled annualized relative wealth must be at least +2%, the pooled Sharpe difference at least +0.10, and adjusted relative-wealth lower bounds strictly positive at all daily lengths. In each year and cost case, the mean of the two assets' benchmark-relative growth must be positive versus both matching methods. Achieved allocation gaps must stay within ten percentage points for exposure-matched folds and achieved relative volatility gaps within 25% for volatility-matched folds. The economic gate does not require absolute profit in each individual year. Only prospective independent evidence could support commercial conclusions.

Failure stops indicator-based research on the current two-asset universe. Success can freeze a candidate for separately approved independent validation. Earlier experiment gates remain unchanged. The fixed momentum study does not authorize an adaptive model, added datasets or a reserved-window evaluation.
