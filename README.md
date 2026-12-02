# QuantEdge

QuantEdge is a Python research platform for testing systematic spot trading strategies. It combines a historical data pipeline, a chronological backtesting engine, and tools for comparing strategies after simulated execution costs. The research question is whether rules that adjust exposure to market conditions can improve risk-adjusted performance against static and risk-matched benchmarks.

## Architecture

| Component | Responsibility |
| --- | --- |
| `src/data_engine/` | Checksum-verified archive and CSV imports, UTC normalization, data quality checks, and four-hour aggregation from complete hourly intervals |
| `src/backtesting/` | Chronological simulation, cash and position accounting, equity marks, trade ledgers, and passive benchmarks |
| `src/execution/`, `src/risk/` | Next-open execution, fees, spread and adverse slippage, order outcomes, and long-or-cash position sizing |
| `src/indicators/`, `src/strategies/` | Causal indicators, fixed EMA crossover, z-score mean reversion, and Donchian breakout strategies, and an experiment runner |
| `src/analytics/` | Return, drawdown, and exposure metrics, common hourly portfolio valuation, training-only risk matching, equal-initial-weight strategy sleeves, and paired block-bootstrap intervals |
| `tests/` | Deterministic synthetic fixtures, simulated costs, data-quality cases, and mocked network requests |

## Local development

Use Python 3.12. From PowerShell in the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q -W error
```

Run the synthetic transaction example and baseline comparison:

```powershell
.\.venv\Scripts\python.exe -m src.backtesting
.\.venv\Scripts\python.exe -m src.strategies --dataset synthetic --asset BTC/USDT --timeframe 1h --strategy all --costs base
```

Both examples use generated candles. The comparison runner writes configuration, ledgers, and metrics under the ignored `experiments/runs/` directory. The tests and examples require no exchange account, credentials, or market data.

## Research methodology

Strategies act on completed UTC candles. Orders use the next eligible open, with explicit trading costs and gap handling. The research design uses Binance spot BTC/USDT and ETH/USDT at one-hour and four-hour resolutions. Benchmarks include cash, passive holdings, static strategy allocations, and training-only exposure and volatility matches.

Development spans 2021–2023. Quarterly walk-forward validation is reserved for 2024–2025, with 2026 reserved for a single final holdout. The methodology specifies causal timing, dataset and source fingerprints, common-clock risk measurements, and uncertainty estimates that account for serial dependence. See the [research protocol](docs/RESEARCH_PROTOCOL.md), [backtesting methodology](docs/BACKTESTING_METHODOLOGY.md), [baseline rules](docs/BASELINE_STRATEGIES.md), and [statistical validation](docs/STATISTICAL_VALIDATION.md).

## Current status

The data pipeline, simulator, baseline comparisons, and Phase 5B development diagnostics are complete. Phase 5C and Phase 6 work is paused, including implementation of adaptive allocation. Validation and holdout strategy evaluation remain reserved. The exploratory development work has yet to establish profitability, persistent alpha, or commercial effectiveness. See the [project plan](PROJECT_PLAN.md), [progress record](PROGRESS.md), and [experiment registrations](research/EXPERIMENT_LOG.md).

Market data, publisher checksum files, dataset-specific acceptance records, provider correspondence, and restricted financial reports stay local. Reproducing a historical run requires separate access to the authorized inputs, local quality approval, and frozen run records. The checked-in [Phase 5 settings](configs/phase5_initial.json) describe the evaluation design without embedding those artifacts.
