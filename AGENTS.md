# QuantEdge development instructions

QuantEdge is the Adaptive Alpha Generation & Strategy Optimization Engine. Its primary research question is whether statistical regime detection improves chronological out-of-sample performance after realistic costs. Treat positive and negative findings as research results and report them accurately.

## Development conventions

- Read `PROJECT_PLAN.md`, `PROGRESS.md`, and `docs/RESEARCH_PROTOCOL.md` before changing research behavior. Check `research/EXPERIMENT_LOG.md` before proposing an experiment.
- Use Python 3.12 and the project `.venv`. On Windows, invoke `.\.venv\Scripts\python.exe` directly when activation is restricted. Add dependencies as needed and update the pinned environment when dependencies change.
- Prefer small, independently testable implementations and conventional statistical baselines. Establish those baselines before introducing machine learning. Explain important financial, mathematical, and implementation decisions in terms the project owner can discuss in an interview.
- Read existing files before modifying them. Verify the work through its normal entry point and record actual test outcomes and next steps in `PROGRESS.md` at each milestone.
- Keep secrets, market datasets, and generated logs outside version control. Respect data terms and independently implement the system. Preserve existing work, and obtain approval before deleting significant work, making purchases, publishing, or pushing changes.

## Research integrity

- Use UTC, completed candles, and causal features. Keep the earliest modeled execution at the next candle's open. Charge commissions, spread, and slippage once per applicable cost component. Resolve ambiguous fills conservatively and document the implied execution timing.
- Preserve the locked chronological split. Keep final holdout prices and derived statistics inaccessible during development and model selection. Fit transformations, regimes, thresholds, and allocations solely on the history available at each decision point.
- The research universe is Binance spot BTC/USDT and ETH/USDT. Keep source data, data-derived outputs, and support correspondence local. Commercial use, redistribution, machine learning, and external publication require separately established rights. Confirm authorization before acquisition or historical evaluation.
- Compare adaptive results with static, passive, cash, and risk-matched benchmarks under common assumptions. Use walk-forward evaluation and report parameter sensitivity, cost sensitivity, liquidity and capacity constraints, uncertainty, and multiple testing.
- Record every material experiment, including unsuccessful attempts, with data lineage, configuration, and artifact references. Label historical simulations, prospective paper results, and realized live results distinctly.
- Use simulated capital and long-or-cash spot exposure for the initial study. Real financial transactions and live exchange orders require separate explicit authorization.
