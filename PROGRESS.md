# QuantEdge progress

This record covers engineering milestones and experiment status. Detailed historical records, raw market data, and dataset-quality evidence remain local. Derived results are authorized for reporting directly to the owner and for ChatGPT-assisted QuantEdge research.

| Milestone | Status |
| --- | --- |
| Phase 1 · Project setup | Established the Python 3.12 environment, folder structure, pinned dependencies, and chronological research protocol. |
| Phase 2 · Historical data | Implemented bounded imports, publisher checksum verification, UTC normalization, quality manifests, and four-hour aggregation. Accepted the registered development inputs under the documented conservative gap policy. |
| Phase 3 · Backtesting | Verified next-open simulated fills, cost accounting, position sizing, trade and fill ledgers, and daily risk metrics with synthetic fixtures. |
| Phase 4 · Fixed baselines | Implemented EMA crossover, z-score mean reversion, and Donchian breakout, with cash and two passive benchmarks. |
| Independent audit | Added explicit UTC risk-sample handling, observed intrabar drawdown bounds, and immutable experiment registration. |
| Phase 5 · Development experiments | Completed all 24 registered 2021–2023 evaluations. Verified the frozen inputs and original artifacts. Financial results are stored in ignored local files. |
| Phase 5B · Baseline diagnostics | Completed the registered diagnostics. Added common-hourly valuation, training-only risk matching, and paired block-bootstrap intervals. |
| Initial Git preparation | Reviewed repository content and separated local research records from the tracked source, tests, synthetic fixtures, and methodology. The test suite uses synthetic fixtures and mocked network responses. |
| Phase 5C · Matched benchmarks | Completed four registrations and eight development folds. Verified the frozen fitting boundaries, all 104 account paths, and the original and new artifact receipts. The adaptive implementation gate remains closed. |
| Phase 5D · Exposure controls | Completed three registered candidates, 24 candidate evaluations, 120 account paths including comparators, and 576 paired rows. Verified the Phase 5D and prior receipts, the training cutoffs, and the 12 repeated fixed hourly baselines. The gate did not authorize continuing exposure-control work. |
| Reporting authorization · 2026-12-02 | The owner confirms prior Binance authorization for QuantEdge data use and derived research reporting to the owner and ChatGPT. The correspondence was not independently verified. Future milestone responses include actual figures, benchmarks, uncertainty, gate outcomes, interpretation, and recommendations. |
| Phase 5E · Relative momentum | Completed one signal registration, 103 paired weekly observations, 48 portfolio paths and 189 paired comparison rows. The predictive and net portfolio gates failed. The implementation uses a reconciled shared cash book and asset-specific fills. Both attempts and prior milestone artifacts verified. |
| Phase 5F · Time-series momentum | Completed one signal registration, 103 synchronized weeks, 84 portfolio paths including 12 candidate paths, and 324 paired rows. The overall gate failed. All final and prior artifact receipts, fold boundaries and fill ledgers verified. |
| Phase 6A · Signed taker volume | Recovered three auxiliary volume columns and the source close timestamp from 72 local development archives. Completed one registered forecasting hypothesis across four asset-year cells. The predictive gate failed, and no portfolio candidate was implemented. |
| Phase 6B · Realized funding | Acquired 3,285 audited settlements per asset via official archives and a bounded December API splice. Completed one registered reversal study on 1,452 evaluation asset-days. The gate failed and no portfolio was simulated. |
| Phase 7A · Historical universe audit | Checked 776 USDT archive directory names and recorded 452 development candidates. Preserved 19 markets with curated notice anchors and flagged 64 instrument strings for identity or class review. Archive object coverage supports a bounded data-quality pilot. Dynamic eligibility has not been measured. |
| Phase 7B · Expanded universe data-quality pilot | Passed the engineering gate across 15 registered markets. Verified source receipts, typed Parquet round-trips, and causal eligibility. All 144 tests passed with warnings treated as errors, and `pip check` was clean. |

## Research status

Phase 7B is complete. The pilot measured data quality and eligibility and verified its own receipts and prior Phase 5–7A artifact receipts. Detailed coverage, reconciliation, and eligibility measurements are in the local pilot report. Research and development are paused before Phase 7C. The 2024–2025 validation period and 2026 holdout remain reserved. [Expanded data architecture](docs/EXPANDED_DATA_ARCHITECTURE.md)

The Phase 5–5D retrospective verified all four saved artifact receipts without rerunning or modifying the experiments. Complete retrospective account metrics are in the ignored `.local/phase5-retrospective/` directory. For Phases 5C and 5D, supplemental metrics use saved marks and fill ledgers only.

Verification used the Python 3.12 project environment. Phase 7A passed 136 tests with warnings treated as errors and cost USD 0.

[Project plan](PROJECT_PLAN.md) · [Experiment log](research/EXPERIMENT_LOG.md) · [Historical universe protocol](docs/HISTORICAL_UNIVERSE_PROTOCOL.md) · [Cumulative research dashboard](dashboard/README.md)
