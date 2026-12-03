"""Render the registered Phase 5E portfolio and prediction findings."""

from .phase5b_report import table

PERCENT = {"net", "annualized", "drawdown", "volatility", "exposure", "btc_weight", "eth_weight",
           "end_btc_weight", "end_eth_weight", "relative_wealth", "wealth_lower", "wealth_upper",
           "forward_when_btc_leads", "forward_when_eth_leads", "signed_return", "signed_lower", "signed_upper",
           "hit", "hit_lower", "hit_upper"}


def render(performance, comparisons, prediction, fits, gate, spec):
    primary = comparisons[comparisons.length == spec["bootstrap"]["primary_days"]]
    prediction_primary = prediction[prediction.length == spec["bootstrap"]["primary_weeks"]]
    status = (
        "The registered gate passed. A candidate was frozen for a later independently authorized validation."
        if gate.passed.all()
        else "The registered gate failed. Keep the validation window sealed and leave the relative tilt unpromoted."
    )
    return f"""# Phase 5E relative BTC–ETH momentum

{status}

One registered 30-day signal, two annual 10,000 USDT restarts, three cost cases and 48 portfolio paths. Historical results are development-stage simulations. The zero-cost paths diagnose gross effects and are excluded from the net decision gate.

## Predictive evidence

Signed return is the trailing lead sign times the next-seven-day BTC-minus-ETH simple return. The next-week return is measured using completed synchronous marks. Accuracy excludes signal ties and uses raw forward direction. Correlations are descriptive. The independent annual folds are resampled separately.

{table(prediction_primary, "period scheduled observed btc_leads eth_leads hit hit_lower hit_upper pearson spearman forward_when_btc_leads forward_when_eth_leads signed_return signed_lower signed_upper", percent=PERCENT)}

## Portfolios

Both assets share one simulated cash account. Only differences from existing holdings trade. Sell proceeds fund buys, and every leg bears the scenario's fees and adverse slippage. Drawdown uses the common hourly close clock. Profit factor uses closed asset flat-to-flat cycles. It is undefined when there are no qualifying losses. Portfolio OHLC extrema across assets are not synchronous, so no synthetic intrabar extreme is inferred by adding individual highs or lows.

{table(performance, "year cost account start end net annualized sharpe sortino drawdown volatility exposure btc_weight eth_weight end_btc_weight end_eth_weight profit_factor notional turnover fee slippage costs fills missing_open_batches", percent=PERCENT)}

## Paired comparisons

Annualized relative wealth and Sharpe difference use common daily portfolio marks. Pooled comparisons concatenate the two years' returns, excluding artificial boundary gains from restarting. Both net-cost comparisons versus weekly equal carry the registered family adjustment. Other intervals are marginal.

{table(primary, "period cost benchmark relative_wealth wealth_lower wealth_upper sharpe_delta sharpe_lower sharpe_upper family_size", percent=PERCENT)}

## Numerical gate

Gate values are decimal fractions except for Sharpe. Every condition must pass.

{table(gate, "scope criterion actual comparison threshold passed")}

The training-fit table, all weekly samples, the bootstrap sensitivity tables, fill ledgers, and hourly marks are included in the run artifacts. Remaining limitations include same-market dependence, two annual restart paths, stylized execution with no market impact or liquidity modeling, and repeated development-window research. The study does not constitute independently validated alpha.

[Registered protocol](../docs/RELATIVE_MOMENTUM_STUDY.md)
"""
