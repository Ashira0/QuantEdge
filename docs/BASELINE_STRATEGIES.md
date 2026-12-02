# Phase 4 baseline strategies

These are fixed research defaults specified before any real performance was observed. The runner builds a fresh callback for each backtest from its immutable strategy specification. The callback sees the current completed candle, portfolio state at its close, and a gap flag. It retains only past observations. An order can fill at the next eligible open under the same pricing and cost model as the benchmarks. Gaps reset indicator windows and prior crossing values. Existing positions remain marked to the next valid close and can exit when the applicable rule becomes available again. The default simulator cancels a pending order at a gap.

## Rules and hypotheses

| Baseline | Fixed initial parameters and trading rules | Economic hypothesis and failure modes |
| --- | --- | --- |
| EMA crossover | Fast 20, slow 50. Enter when the prior fast-minus-slow is at or below zero and the current difference is positive. Exit on the opposite crossing. Both EMA values and a previous valid difference are required. | Persistent directional moves may last beyond the initial price adjustment. Lags can miss short trends and repeated crossings can generate costs in range-bound markets. |
| Rolling z-score | Lookback 20, entry −2.0, exit 0.0. Enter when a valid z-score crosses strictly below entry while flat. Exit when z is at or above exit. A flat window with zero deviation gives no z-score and resets the crossing state. | A large decline in a stationary price range may revert toward a local mean. Breakdown in stationarity can keep the strategy exposed while price falls. Abrupt changes in volatility can shift the measured thresholds. |
| Donchian breakout | Entry 20, exit 10, ATR 14. Enter on a close above the highest high of the preceding 20 bars. Exit on a close below the lowest low of the preceding 10 bars. Current bar is excluded from both channels. Record ATR in the full runner output as a diagnostic. | A move beyond a prior range may reflect persistent order flow or repricing. False breakouts, shock reversals, and costly execution at the next open can remove the signal's benefit. |

All baselines use 95% target exposure on long entry and 0% on exit. Once invested they allow allocation to drift until an exit. No baseline shorts, uses leverage, or adds a new position in response to a repeated entry condition. A new signal uses only explicitly observed crossings where crossings are required. In particular, the first warmed-up EMA difference or first defined z-score cannot generate a crossover by itself.

## Indicator definitions

Let `C`, `H`, and `L` denote candle close, high, and low. A trailing window includes the current completed observation unless noted.

| Indicator | Formula and contiguous warm-up |
| --- | --- |
| SMA | Arithmetic mean of the last `n` values. Requires `n` observations. |
| EMA | Seed with the SMA of the first `n` values. Update `EMA[t] = EMA[t−1] + 2/(n+1) × (C[t] − EMA[t−1])`. Requires `n` observations for the seed. |
| Rolling standard deviation | `sqrt(mean((C − SMA)²))` over the last `n` closes, using the population denominator `n`. |
| Rolling z-score | `(C[t] − SMA[t]) / standard_deviation[t]`. Requires `n` closes and positive standard deviation. |
| True range | `max(H−L, abs(H−previous_close), abs(L−previous_close))`. The first candle of a contiguous block uses `H−L`. |
| ATR | SMA of the last `n` true ranges. Uses the current completed true range. |
| Donchian | Maximum high and minimum low over the previous `n` complete bars in the strategy. The helper evaluates the supplied trailing bars. Excluding the decision bar requires supplying just the preceding candles. |
| Realized volatility | `sqrt(A × mean(log(C[t]/C[t−1])²))` over `n` log returns from `n+1` positive closes. `A` is the number of periods per year, initially 8,760 for hourly or 2,190 for four-hour crypto candles. This is uncentered RMS log-return volatility for an indicator. Strategy daily equity volatility uses the sample standard deviation instead. |

Callers supply chronological, valid observations from a single contiguous block. The baseline callbacks start a new block after a gap or an invalid candle and return unavailable values during warm-up. They do not fill missing observations or use any later bars. Parameters are measured in candles, so the same setting means four times the elapsed lookback at four-hour resolution.

## Comparison and future trials

- Use the same dataset, window, starting equity, quote currency, fee and slippage, next-open convention, and performance formulas for all baselines. The illustrative base costs are 10 bps fee and 5 bps slippage per side. Half-spread defaults to zero. Zero, elevated, and severe scenarios are available as sensitivity cases. [Backtesting methodology](BACKTESTING_METHODOLOGY.md)
- Compare with cash at zero interest, 95%-initial-allocation buy-and-hold, and full-investment buy-and-hold. The passive benchmarks use the first eligible next-open fill, incur costs, and hold their allocation without periodic rebalancing. Report both the fraction of periods invested and mean close allocation since active and passive realized exposures differ. A separate training-derived risk-matched benchmark is reserved for the evaluation phase.
- Freeze the initial setup before scoring development. Keep development and validation runs separate and preserve the 2026 holdout. The runner implements one window at a time and starts each in cash with cold indicators. A future walk-forward orchestration step will use causal warm-up and the common portfolio transition rules. Real validation requires approved and verified 2021–2025 data.
- Future parameter trials may use these prespecified ranges. EMA fast 10–30 and slow 40–100 candles with fast below slow. Z-score lookback 10–60 candles, entry −3.0 to −1.5, exit −0.5 to 0.5 with entry below exit. Donchian entry 10–60 and exit 5–30 candles with exit below entry. ATR may use 7–28 candles as a diagnostic. Any ATR filter needs its own experiment. These are ranges for later preregistered trials. No sweep has been run.
- Register a unique attempt in the [experiment log](../research/EXPERIMENT_LOG.md) before viewing real results. Count each distinct combination of rules, parameters, asset, timeframe, evaluation window, or costs that influences selection, including abandoned and unsuccessful attempts. Link a deterministic runner ID to the attempt. Exact reruns for reproducibility reference the original attempt and do not count as new variants. Record correlated trials and account for multiple testing before making benchmark-relative claims.
