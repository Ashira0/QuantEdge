# QuantEdge

QuantEdge is a Python research platform for testing systematic spot trading strategies. It combines a historical data pipeline, a chronological backtesting engine, and tools for comparing strategies after simulated execution costs. The research question is whether rules that adjust exposure to market conditions can improve risk-adjusted performance against static and risk-matched benchmarks.

## Architecture

| Component | Responsibility |
| --- | --- |
| `src/data_engine/` | Checksum-verified Binance spot and optional funding imports, UTC normalization, hourly-to-daily reconciliation, instrument identity and eligibility, partitioned Parquet, and four-hour candle aggregation |
| `src/backtesting/` | Chronological simulation, single- and multi-asset cash and position accounting, equity marks, trade ledgers, and passive benchmarks |
| `src/execution/`, `src/risk/` | Next-open execution, fees, spread and adverse slippage, order outcomes, and long-or-cash position sizing |
| `src/indicators/`, `src/strategies/` | Causal indicators, fixed EMA crossover, z-score mean reversion, and Donchian breakout strategies, and an experiment runner |
| `src/analytics/` | Return, drawdown, and exposure metrics, common hourly valuation, training-only risk matching, paired block-bootstrap intervals, and registered development studies |
| `configs/`, `research/`, `docs/` | Experiment protocols, public exchange notice references, and research methodology |
| `tests/` | Deterministic synthetic fixtures, simulated costs, data-quality cases, and mocked network requests |

## Local development

Use Python 3.12. Run these commands from PowerShell in the repository root.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q -W error
```

Run the synthetic transaction example and baseline comparison.

```powershell
.\.venv\Scripts\python.exe -m src.backtesting
.\.venv\Scripts\python.exe -m src.strategies --dataset synthetic --asset BTC/USDT --timeframe 1h --strategy all --costs base
```

Both examples use generated candles. The comparison runner writes configuration, ledgers, and metrics under the ignored `experiments/runs/` directory. The tests and examples require no exchange account, credentials, or market data.

## Research methodology

Strategies act on completed UTC candles. Orders use the next eligible open, with explicit trading costs and gap handling. The baseline studies use Binance spot BTC/USDT and ETH/USDT. Benchmarks include cash, passive holdings, static strategy allocations, and training-only exposure and volatility matches.

Development spans 2021–2023. Quarterly walk-forward validation is reserved for 2024–2025, with 2026 reserved for a single final holdout. The methodology specifies causal timing, dataset and source fingerprints, common-clock risk measurements, and uncertainty estimates that account for serial dependence. See the [research protocol](docs/RESEARCH_PROTOCOL.md), [backtesting methodology](docs/BACKTESTING_METHODOLOGY.md), [baseline rules](docs/BASELINE_STRATEGIES.md), and [statistical validation](docs/STATISTICAL_VALIDATION.md).

## Current status

Phase 7B completed a registered 15-market data-quality pilot using 2021–2023 hourly and native daily spot candles, plus optional funding on a separate subset. It tested storage and checksum integrity, historical instrument identity, and weekly point-in-time eligibility. The pilot evaluated data readiness only. Research is paused before Phase 7C, and validation and holdout remain reserved. The development studies have yet to establish profitability, persistent alpha, or commercial effectiveness. [Universe protocol](docs/HISTORICAL_UNIVERSE_PROTOCOL.md) · [Instrument identity and exit policy](docs/INSTRUMENT_IDENTITY_PROTOCOL.md) · [Data architecture](docs/EXPANDED_DATA_ARCHITECTURE.md)

See the [project plan](PROJECT_PLAN.md), [progress record](PROGRESS.md), and [experiment registrations](research/EXPERIMENT_LOG.md) for the completed benchmark, momentum, order-flow, and funding studies.

Raw and processed market data, publisher checksums, provider correspondence, and restricted research outputs stay local. Reproducing a historical run requires authorized inputs, local quality approval, and frozen run records. The [Phase 5 settings](configs/phase5_initial.json) and [Phase 7B registration](configs/phase7b_pilot.json) define their respective protocols.
