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

## Phase 5C matched benchmark registrations · 2026-12-02

Registered `MATCH-001` through `MATCH-004` before execution, corresponding in order to `EXP-001` through `EXP-004`. The two development-only folds per group evaluate 2022 and 2023 with strictly prior training. Compare fixed strategies with cash, two fixed passive accounts, exposure and volatility matches, and equal initial sleeves. Freeze the code and exact input receipts before scoring. All registered outputs and the gate recommendation remain local. [Configuration](../configs/phase5c_matched.json) · [Protocol and decision gate](../docs/MATCHED_BENCHMARK_STUDY.md)

Executed `MATCH-001` through `MATCH-004` once with `python -W error -m src.analytics.phase5c_matched`. Completed eight folds, 104 account paths and 432 paired rows across three block lengths. Verified the new receipt, the previously frozen output receipts, and that all fitted weights use marks strictly before the evaluation boundary. Complete performance, including unsuccessful comparisons, and the rationale for the decision are under the ignored `experiments/runs/phase5c-matched-v1/` and `reports/PHASE_5C_MATCHED_BENCHMARKS.md`. No adaptive experiment was registered or run.

## Phase 5D exposure-control registrations · 2026-12-02

Registered `RISK-001` through `RISK-003` before scoring. The fixed candidates are a weekly 50% target, trailing volatility targeting, and a 120-day trend filter. Evaluate 2022 and 2023 separately for both approved assets at base and elevated costs using strictly prior match fitting. Keep all paths, comparisons and the frozen gate. [Protocol](../docs/EXPOSURE_CONTROL_STUDY.md) · [Configuration](../configs/phase5d_exposure.json)

- `RISK-ATTEMPT-001` stopped during the first training pass on a deprecated pandas timestamp accessor with warnings treated as errors. It produced no evaluation. Preserved its registration locally in `experiments/runs/phase5d-exposure-attempt-001/`. The compatibility fix kept the same weekday convention, settings and gate.
- `RISK-ATTEMPT-002` completed `RISK-001` through `RISK-003` with `python -W error -m src.analytics.phase5d_exposure`. Recorded 24 candidate evaluations and 120 total portfolio paths, 576 paired rows, 48 frozen match weights, and all decision conditions. Verified the private receipt and earlier experiment hashes. No candidate progressed to further risk optimization. The ignored `reports/PHASE_5D_EXPOSURE_CONTROLS.md` contains all findings and the review of the Phase 5C gate. No alternative alpha experiment was registered or run.

## Phase 5E relative momentum registration · 2026-12-02

Registered `REL-001` before execution. The lone candidate uses 30 calendar days and a weekly 75/25 tilt at a 95% risky target. Evaluate prediction separately from net portfolio value in the 2022 and 2023 development folds. Freeze the numerical gate, benchmark and cost settings, bootstrap, and input provenance before scoring. [Protocol](../docs/RELATIVE_MOMENTUM_STUDY.md) · [Configuration](../configs/phase5e_relative_momentum.json)

`REL-ATTEMPT-001` completed the registered study. Review identified a scheduling edge case when initialization lacks a signal and a paired-rank edge case when forward values are absent. All observed starting orders succeeded and all weekly pairs were complete. The original report, ledgers, settings, and comparisons were retained under the ignored `experiments/runs/phase5e-relative-attempt-001/` path.

`REL-ATTEMPT-002` corrected both edge cases without changing the registered parameters or acceptance criteria. Ran `python -W error -m src.analytics.phase5e_relative` with an updated implementation checksum. Verified both receipts and byte-for-byte equality of all 19 outcome artifacts, including the 48 account paths, ledgers, inference tables and report. The same single hypothesis failed its overall gate. No validation candidate or follow-up experiment was registered. [Cumulative research dashboard](../dashboard/README.md)

## Phase 5F registration · 2026-12-02

Registered `TSM-001` before scoring. One 180-calendar-day signal sets a weekly long-or-cash state in BTC and ETH separately. Evaluate only the established annual development folds, at zero, base, and stress costs. Freeze all predictive and economic thresholds, costed controls, and data and source checksums before scoring. [Protocol](../docs/TIME_SERIES_MOMENTUM_STUDY.md) · [Configuration](../configs/phase5f_time_series.json)

`TSM-ATTEMPT-001` stopped when the comparison step received a dictionary of daily paths instead of an aligned table. Preserved the frozen registration and partial artifacts in the ignored `experiments/runs/phase5f-time-series-attempt-001/` directory. The conversion fix left the research configuration and gate unchanged.

`TSM-ATTEMPT-002` completed with `python -W error -m src.analytics.phase5f_time_series`. This was the same single candidate. Verified the 33 artifact checksums, prior receipts, fold bounds and training-only matching, and independently reconciled the fill ledgers. Recorded 12 candidate paths, 84 total portfolios and 324 comparison rows. TSM-001 failed the overall gate. BTC and ETH indicator tests on the current candles end with this study. [Strategic reassessment](../docs/STRATEGIC_RESEARCH_REASSESSMENT.md)

## Phase 6A registration · 2026-12-02

Registered `FLOW-001` before evaluating any features or forecasts. Test 24-hour signed taker-volume continuation versus the same-window price return, with one-hour delay and 24-hour target. Fit on 2021 and evaluate 2022 and 2023 with fixed models. Use the existing development-hour cache only. A single preregistered predictive gate controls any trading prototype. [Protocol](../docs/ORDER_FLOW_RESEARCH_PROTOCOL.md) · [Configuration](../configs/phase6a_order_flow.json)

Completed `FLOW-001` with `python -W error -m src.analytics.phase6a_order_flow`. Verified 72 existing archives and their publisher checksums, the separate recovery dataset and experiment receipt, prior research artifact receipts, and training and evaluation clocks. All four model specifications completed on the same 1,452 asset-day observations. The predictive gate failed. No alternate direction, window, strategy, or portfolio was tested. See the local `reports/PHASE_6A_ORDER_FLOW_RESEARCH.md` and `experiments/runs/phase6a-order-flow-v1/`.

## Phase 6B registration · 2026-12-03

Registered `FUND-001` before scoring. Test a single funding reversal hypothesis using 24 hours of realized funding delayed by two hours, with 24-hour spot prediction. Freeze 2021 fits and evaluate only 2022–2023. No alternate direction or feature is registered. [Protocol](../docs/FUNDING_RATE_RESEARCH_PROTOCOL.md) · [Configuration](../configs/phase6b_funding.json)

`FUND-ATTEMPT-001` wrote prediction and gate tables and then stopped on two mismatched Markdown column names. Preserved the partial attempt separately. The rendering fix left the registered research settings and numerical methods unchanged.

`FUND-ATTEMPT-002` completed with `python -W error -m src.analytics.phase6b_funding`. Verified 17 artifact digests, raw source receipts, training and evaluation chronology, and the prior experiment receipts. All numerical CSV outputs exactly matched the first attempt. The same single hypothesis failed its overall gate. No spot portfolio, alternative forecast, or additional single-feature study was started. [Expansion proposal](../docs/RESEARCH_EXPANSION_PLAN.md)

## Phase 7A metadata audit · 2026-12-03

`UNIVERSE-AUDIT-001` inventoried development-month object metadata for 776 USDT spot directory names and produced 452 candidate records. All requested catalog prefixes resolved. Used `python -W error -m src.data_engine.universe_metadata` and `python -W error -m src.data_engine.universe_manifest`. The local `.local/phase7a-universe/` directory contains the discovered catalog, candidate JSON and CSV, and audit receipt. Curated notice anchors are stored with this log. Zero prediction hypotheses or strategies were evaluated. No raw candle or funding payloads were acquired and no reserved-window market observations were read. [Point-in-time protocol](../docs/HISTORICAL_UNIVERSE_PROTOCOL.md) · [Research proposal](../docs/CROSS_SECTIONAL_RESEARCH_PLAN.md)

## Phase 7B registration · 2026-12-03

Registered `DATA-PILOT-001` before inspecting expanded-universe payloads. Fix the 15 instruments and reasons, five optional funding instruments, 2021–2023 scope, weekly eligible-history rules, and engineering thresholds in the [pilot specification](../configs/phase7b_pilot.json). Acceptance requires all cataloged pilot objects and scoped optional funding files to verify, no unresolved parser errors, at least 99% valid daily and hourly coverage for each of five ordinary controls, and at least 99.5% native daily reconciliation across complete ordinary-control days. Identity segmentation and decision-time tests must pass, along with exact Parquet round-trips and source and output receipts. Known missing or anomalous observations must be retained in the audit and excluded causally. No signal, prediction, or portfolio is tested.

`PILOT-ATTEMPT-001` stopped before parsing when the weekly calendar received mixed naive and UTC endpoints. Preserved the attempt directories and corrected the calendar to explicit UTC endpoints.

`PILOT-ATTEMPT-002` stopped when pandas deprecated the lower-case day unit under warnings-as-errors. Preserved the attempt directories and switched daily time deltas to an explicit duration.

`PILOT-ATTEMPT-003` stopped on an out-of-interval hourly source close. Preserved the partial Parquet outputs. The pilot now retains and quarantines malformed in-development clock rows explicitly. The established legacy import path retains strict rejection.

`PILOT-ATTEMPT-004` stopped on a missing optional funding settlement. The pilot now records a missing nominal slot when the actual gap is an integral multiple of the reported cadence. No settlement or rate is fabricated, and the existing strict audit remains the default. Added sourced spot cessation and relisting evidence for CVC and FTT during identity review.

`PILOT-ATTEMPT-005` passed. Ran `python -W error -m src.data_engine.phase7b_pilot` after checksum-backed acquisition. Verified typed Parquet round-trips, source and output receipts, and prior Phase 5–7A artifact receipts. The local report and final run contain the detailed coverage, reconciliation, and weekly eligibility results. Isolated directories preserve the four failed processing attempts. All 144 tests passed with warnings treated as errors, and `pip check` was clean. Cost USD 0. The 2024–2025 and 2026 windows stayed closed. [Source event evidence](PHASE_7B_EVENT_EVIDENCE.json)

Record every material run or attempted variant, including abandoned, unsuccessful, or incomplete ones. Give each attempt a unique ID and mark its status. Create the entry before reviewing results, then update it with the measured outcomes.

## Entry template

- Experiment ID, UTC date, status, and related experiment IDs
- Hypothesis, decision rule, and reason for the trial
- Code revision, environment, exact command, configuration, and seed where applicable
- Venue, assets, timeframes, UTC data intervals and split roles, dataset identifier and checksum, and known data issues
- Features, model or strategy parameters, fit windows, timing, exposure constraints, execution, cost assumptions, and benchmarks
- Net results by window and benchmark, uncertainty, sensitivity checks, and artifact locations
- Limitations, failures, multiple-testing implications, interpretation, and decision
