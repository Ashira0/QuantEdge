# Experiment log

The Phase 3 transaction example is an engineering check. It uses three synthetic hourly candles and scripted signals. With a 10 bps fee per side and zero slippage, the example reconciles 10,000 starting equity to 10,391.60 after one completed trade. The fixture result says nothing about market performance. The first financial runs are the Phase 5 development comparisons below. [Phase 3 validation](../reports/PHASE_3_ENGINE_VALIDATION.md)

## Phase 4 engineering check

- `ENG-004` exercises the fixed baselines and common benchmark path on deterministic January 2021 fixtures, at 1h for BTC/USDT and 4h for ETH/USDT. Use the README commands with the base fee and slippage assumptions. Verify each run exports its data and code hashes, configuration, portfolio marks and ledgers. Treat any calculated performance as a fixture property. This check adds zero real-data experiments. [Baseline rules and trial counting](../docs/BASELINE_STRATEGIES.md)
- Verified both runs and their local artifact IDs `e0e76f82f3fbfec9cd6e58dac47f79fe97d281136ca0bb1b4b54203e1fa7c1a7` and `08494a8d39f6b7765b205b6df17598ff2f0898c9e7be77aa766f8be16a87a012`. All three strategies filled entries and exits in both fixtures. Repeated execution produced identical artifacts in the automated tests.

## Phase 5 registrations · 2026-12-02

Registered before financial results. These are four exploratory in-sample comparisons for Binance Vision spot from `2021-01-01T00:00:00Z` inclusive through `2024-01-01T00:00:00Z` exclusive. Execution is conditional on the full data quality checks and correctness audit. The registered endpoint artifacts are the checksummed hourly dataset and the four-hour dataset aggregated from complete hourly candles, cross-checked against native four-hour candles. Record the exact manifest and SHA-256 before each run.

| ID | Asset | Input series | Registered dataset identifier |
| --- | --- | --- | --- |
| EXP-001 | BTC/USDT | 1h | Binance Vision BTCUSDT hourly development snapshot |
| EXP-002 | BTC/USDT | 4h | Binance Vision BTCUSDT aggregated four-hour development snapshot |
| EXP-003 | ETH/USDT | 1h | Binance Vision ETHUSDT hourly development snapshot |
| EXP-004 | ETH/USDT | 4h | Binance Vision ETHUSDT aggregated four-hour development snapshot |

Each comparison evaluates EMA 20/50, rolling z-score 20/−2/0, and Donchian 20/10 with diagnostic ATR 14. EMA tests persistence after directional moves. Z-score tests reversion after local deviations. Donchian tests persistence after range breaks. Compare each against cash, passive 95% initial allocation, and passive full investment. Record allocation, costs, turnover, development calendar-year returns, and plain risk metrics alongside net returns. Each account starts in cash at 10,000 USDT and uses next-open market fills, 10 bps fee, 5 bps adverse slippage and zero modeled half-spread per side, a 95% long-entry target, and no shorts or leverage. Use daily UTC equity returns, 365-day annualization and a zero risk-free rate. No tuning or cross-account pooling. The run fingerprint will link private outputs. [Frozen configuration](../configs/phase5_initial.json) · [Baseline rules](../docs/BASELINE_STRATEGIES.md)

EXP-001 through EXP-004 completed six evaluations each. Before scoring, the approved gap policy and the exact frozen code and development dataset digests were verified. After scoring, the registration contents, configuration, ledgers, and reports were verified. Only the 2021–2023 development snapshots were used for evaluation. The data quality evidence is stored locally.

All 24 outcomes are preserved in the ignored private directory `experiments/runs/phase5-initial/`. `registered-inputs.json` records the exact settings and UTC freeze timestamp. `execution-receipt.json` points to the four hashed run folders. `verification-receipt.json` records file digests for the 24 results, summaries, figures, tables, and private report. See the ignored local `reports/PHASE_5_INITIAL_RESEARCH.md` for interpretation. This log records completion metadata.

`EXEC-ROB-01` through `EXEC-ROB-05` are separately registered future execution assumptions. They cover added delay, elevated fees, increased adverse slippage, a trailing-volume liquidity cap, and a more adverse opening price proxy. None has run. A change to the crossover rule or the frozen execution assumptions requires a new experiment identity. [Independent audit and frozen perturbations](../docs/INDEPENDENT_AUDIT.md)

## Phase 5B diagnostic registrations

- `DIAG-001` verifies the original Phase 5 artifact receipts, then analyzes the existing 2021–2023 equity, fills and completed trades. It compares net results, turnover, costs, trade concentration, annual results, and recoveries. Revalue existing positions on the accepted hourly close grid for both resolutions, without replaying signals or changing fills.
- `DIAG-002` examines paired net daily correlations and lagged passive drawdowns of 10% or more. It reports passive beta and residual correlations, as well as realized month-end cash comparisons. Sustained market environments use the prior 30-day passive return with fixed +10% and −10% thresholds. Compare a one-third initial split across the three independent net strategy sleeves with the strongest static benchmark as a descriptive diagnostic, with zero reallocations and original sleeve costs retained.
- `DIAG-003` estimates exploratory Sharpe and benchmark-relative intervals for the 12 active comparisons against the corresponding 95% passive account. Use paired stationary bootstrap with expected length 10 days, moving blocks as a cross-check, and lengths 5 and 20 as sensitivities. Use 4,000 resamples per case, a fixed seed of 52105, and a prespecified 12-comparison family. Report nominal and family-adjusted intervals for annualized relative wealth growth. These analyses use the same development window. No strategy is rerun or optimized.

### Phase 5B execution record

- `DIAG-ATTEMPT-001` stopped on a pandas deprecation warning during input table loading. It published no outputs.
- `DIAG-ATTEMPT-002` reached reporting and failed on Markdown table formatting. It published no outputs. Neither repair changed the registered input, comparison, metric or bootstrap definitions.
- `DIAG-ATTEMPT-003` completed `DIAG-001` through `DIAG-003` under Python 3.12 with `python -W error -m src.analytics.phase5b_diagnostics`. Verified the 35 original artifacts and 30 new hashes. The ignored `experiments/runs/phase5b/receipt.json` records the implementation digests, original receipt digest, exact seed, and scope. Private results and the decision are recorded in `reports/PHASE_5B_BASELINE_DIAGNOSTICS.md`. No registered trading run was replayed, and the reserved windows were excluded. [Statistical validation](../docs/STATISTICAL_VALIDATION.md)

Record every material run or attempted variant, including abandoned, unsuccessful, or incomplete ones. Give each attempt a unique ID and mark its status. Create the entry before reviewing results, then update it with the measured outcomes.

## Entry template

- Experiment ID, UTC date, status, and related experiment IDs
- Hypothesis, decision rule, and reason for the trial
- Code revision, environment, exact command, configuration, and seed where applicable
- Venue, assets, timeframes, UTC data intervals and split roles, dataset identifier and checksum, and known data issues
- Features, model or strategy parameters, fit windows, timing, exposure constraints, execution, cost assumptions, and benchmarks
- Net results by window and benchmark, uncertainty, sensitivity checks, and artifact locations
- Limitations, failures, multiple-testing implications, interpretation, and decision
