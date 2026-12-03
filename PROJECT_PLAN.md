# QuantEdge project plan

## Objectives

Develop the Adaptive Alpha Generation & Strategy Optimization Engine and test whether it finds trading opportunities with positive risk-adjusted returns after realistic costs. Produce reproducible research and components that a quantitative trading team could evaluate independently. Use the work to develop quantitative finance skills, pursue industry relationships and career or commercial opportunities, and assess whether independent trading income is plausible. Once there is evidence worth presenting, prepare a demonstration for outreach to approximately 100 quantitative finance executives.

## Hypotheses and scope

- Statistical detection of trending, ranging, and high-volatility conditions may improve strategy selection or exposure. Test momentum and trend following, mean reversion, and volatility breakout strategies first as standalone baselines.
- Dynamic allocation or holding more cash in unfavorable conditions may improve returns, drawdowns, or turnover relative to static exposures. Measure the incremental benefit after execution costs and assess whether individual components could integrate with existing trading infrastructure.
- Use Binance spot BTC/USDT and ETH/USDT at one-hour and four-hour resolutions under the data quality gate and locally recorded authorization. Evaluate cash, passive, static, and risk-matched comparisons under the same constraints. The [research protocol](docs/RESEARCH_PROTOCOL.md) records the study scope, stablecoin risk, locked dates, and information boundaries.
- The owner confirms authorization for QuantEdge data use and research reporting, including sharing derived findings with the owner and ChatGPT for continued analysis and development. The correspondence was not independently verified. Report actual numerical results, uncertainty, failed and successful outcomes, gate criteria, and recommended improvements in every financial milestone. Protect raw data and credentials. External publication and live trading require separate authorization. [Standing instructions](AGENTS.md)

## Research targets

These targets guide evaluation. Record the actual outcomes even when they fall short.

| Measure | Target |
| --- | --- |
| Net out-of-sample return | Positive after transaction costs |
| Annualized out-of-sample Sharpe | At least 1.5 |
| Sharpe improvement | At least 0.30 over an appropriate static baseline |
| Profit factor | At least 1.5 |
| Maximum drawdown | Below 10% as a strong-result target |
| Maximum drawdown reduction | At least 25% relative to the relevant baseline |
| Historical trades | Approximately 200–500 or more where appropriate |
| Historical coverage | Approximately five years, subject to verified availability |
| Robustness | Multiple market conditions and cross-asset validation |
| Prospective evidence | At least 90 days of live paper trading as a longer-term objective |
| Statistical evidence | Account for uncertainty, serial and cross-strategy dependence, multiple testing, and overfitting |
| Reproducibility | Versioned code and configuration, data provenance and checksums, and documented commands |

## Architecture

| Location | Responsibility |
| --- | --- |
| `data/raw`, `data/processed` | Preserve source data and store validated datasets locally |
| `src/data_engine` | Acquisition, normalization, and validation |
| `src/indicators`, `src/strategies` | Causal features and strategy signal definitions |
| `src/backtesting`, `src/execution`, `src/risk` | Simulation, fills and costs, portfolio constraints and sizing |
| `src/regimes`, `src/models` | Statistical classifiers and later optional models |
| `src/analytics` | Metrics, benchmark comparisons, and uncertainty estimates |
| `configs`, `experiments`, `research` | Run specifications, experiment orchestration, and decision records |
| `tests`, `docs`, `reports`, `logs`, `dashboard` | Verification, protocol, research outputs, runtime logs, and eventual presentation |

Start with Python 3.12, pandas, NumPy, Requests, and pytest. Evaluate CCXT, Parquet, and DuckDB for data work, SciPy and Statsmodels for analysis, and Scikit-learn only after statistical baselines. Consider Plotly, Streamlit, Docker, and GitHub Actions as later milestones justify them. Prefer freely available data and tools and obtain approval for paid resources.

## Roadmap

1. Initialize the workspace, pin dependencies, and lock the research protocol.
2. Build historical data collection, cleaning, storage, and quality checks for development and validation data.
3. Implement backtesting with causal timing, portfolio accounting, transaction costs, and conservative execution. The synthetic engineering milestone is complete. Real-data evaluation can proceed once Phase 2 acquisition and validation are complete.
4. Build momentum, mean-reversion, and volatility-breakout baselines. The three implementations and comparison runner are verified on synthetic data. [Baseline strategy specification](docs/BASELINE_STRATEGIES.md)
5. Evaluate performance, benchmarking, and statistical uncertainty. Phases 5 through 5D are complete, including matched passive comparisons and a bounded exposure-control study. See the [exposure protocol](docs/EXPOSURE_CONTROL_STUDY.md).
6. Phases 5E and 5F completed the relative and 180-day time-series momentum studies. Both failed their gates. Close indicator-based testing on the current two-asset candles and consider new information sources under a new approval. Keep validation and holdout reserved. [Strategic reassessment](docs/STRATEGIC_RESEARCH_REASSESSMENT.md)
7. Phases 6A and 6B tested aggregate signed taker volume and realized funding. Both failed their predictive gates. Close single-feature research on the current two-asset universe. Evaluate research expansion only with separate authorization. [Expansion proposal](docs/RESEARCH_EXPANSION_PLAN.md)
8. Phase 7A inventoried 452 historical Binance USDT spot markets and identified a 388-name provisional spot pool. Phase 7B passed the bounded development data-quality pilot across 15 markets. Propose acquiring all usable provisional spot markets under separate approval, using dated identity and status evidence, checksum-backed partitions, and causal eligibility. Use 20–50 eligible names per week as a planning range. Portfolio construction and breadth decisions require a later registration. Keep validation and holdout closed. [Universe protocol](docs/HISTORICAL_UNIVERSE_PROTOCOL.md) · [Expanded data architecture](docs/EXPANDED_DATA_ARCHITECTURE.md) · [Cross-sectional plan](docs/CROSS_SECTIONAL_RESEARCH_PLAN.md)
9. Run prospective paper trading with risk controls, logging, and monitoring.
10. Produce a dashboard, a reproducible research report, and a presentation suitable for technical reviewers.
11. Develop commercial positioning and quantitative finance career outreach grounded in measured results.

## Scope references

Use these public projects to gauge the scope of a technical demonstration. Implement QuantEdge independently and respect each project's license.

- [NQ trading bot](https://github.com/kadennaj/nq-trading-bot)
- [NQ futures strategy](https://github.com/kadennaj/nq-futures-strategy)
- [Futures backtesting engine](https://github.com/kadennaj/futures-backtesting-engine)
- [GC futures strategy](https://github.com/kadennaj/gc-futures-strategy)
