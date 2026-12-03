"""Summarize the registered Phase 5C study for the private workspace."""

from .phase5b_diagnostics import ACTIVE
from .phase5b_report import table


def render(performance, comparisons, environments, correlations, fitted_weights, gate) -> str:
    active = performance[performance.strategy.isin(ACTIVE)]
    primary = comparisons[comparisons.length == 10]
    matched = primary[primary.interval_scope == "family-adjusted"]
    mixes = performance[performance.strategy == "equal-initial-sleeves"]
    best = active.groupby(["registration", "year"]).daily_sharpe.max()
    mix_sharpe = mixes.set_index(["registration", "year"]).daily_sharpe
    mix_wins = int(mix_sharpe.gt(best).sum())
    leaders = environments[environments.days > 0].groupby(["registration", "year", "environment"]).mean_net_daily.idxmax()
    changes = int(environments.loc[leaders].groupby(["registration", "year"]).strategy.nunique().gt(1).sum())
    approved = bool(gate.eligible_for_review.any())
    decision = (
        "The numerical screen identified candidates requiring a mechanism review before adaptive authorization."
        if approved else
        "Keep Phase 6 implementation closed. No fixed strategy and timeframe cleared the preregistered risk-matched gate across both assets and both years."
    )
    alternative = (
        "Compare a fixed passive/cash mix and equally funded static sleeves with an unchanged, training-selected active baseline. "
        "Aim first to explain risk reduction with the cheapest plausible static exposure. Only if favorable results persist after matching "
        "and a registered higher-cost sensitivity, consider a single lower-turnover signal with one preregistered setting and an economic rationale. "
        "Evaluate development years chronologically, freeze matches before each fold, and require repeatable net relative wealth and drawdown evidence "
        "on both assets ahead of any regime work. Keep this proposal unexecuted pending a new registration."
    )
    return f"""# Phase 5C matched static benchmarks

**Private and exploratory.** Four registered groups and eight development-only evaluation folds. No live transactions or reserved-window strategy evaluation.

## Decision

{decision}

- {int(active.total_net_return.gt(0).sum())} of {len(active)} active path-years were profitable after modeled costs. Of {len(matched)} primary paired matched comparisons, {int(matched.sharpe_difference.gt(0).sum())} had a positive observed Sharpe difference and {int(matched.wealth_lower.gt(0).sum())} had a strictly positive family-adjusted lower endpoint for annualized relative wealth. Inspect the exposure and volatility gaps before attributing a performance difference to a strategy signal.
- After costs, equal initial sleeves beat the strongest active daily Sharpe in {mix_wins} of {len(mixes)} group-years. Median pairwise net daily correlation was {correlations.correlation.median():.2f}. Co-movement and static mixing do not validate a causal selector or show which sleeve could be identified in advance.
- The best realized strategy differed across available lagged environment categories in {changes} of {len(mixes)} group-years. Sparse or overlapping environments, shared market shocks, and the short evaluation span limit inference. These labels describe conditional behavior. This study does not show that subsequent winners can be identified predictively.

{table(gate, "timeframe strategy match_ok return_ok sharpe_ok drawdown_ok wealth_ok eligible_for_review")}

### Alternative research proposal

{alternative}

## Portfolio performance

All returns are net of the frozen execution model. Full passive and matched passive establish their positions under the same native fill clock as the strategy. The equal-sleeve account charges proportional component costs and never reallocates capital between sleeves. Its hourly drawdown and intrabar bound use aggregate holdings. Native risk metrics and profit factor are shown only where they have the corresponding account definition. Cash Sharpe is undefined.

{table(performance, "registration asset timeframe year strategy total_net_return daily_sharpe annual_volatility candle_close_max_drawdown common_drawdown intrabar_drawdown_lower_bound common_intrabar_bound common_exposure turnover profit_factor execution_costs_usdt", percent={"total_net_return", "annual_volatility", "candle_close_max_drawdown", "common_drawdown", "intrabar_drawdown_lower_bound", "common_intrabar_bound", "common_exposure"})}

## Training-only weights and primary matched comparisons

The initial allocations below are fixed using the training observations strictly before the evaluation boundary. Volatility and exposure can drift in evaluation. A small or large residual mismatch changes how confidently one can interpret a comparison. Sharpe intervals are marginal, and the wealth intervals in this table are family-adjusted for the matched comparisons.

{table(fitted_weights, "registration year strategy criterion initial_allocation training_end", percent={"initial_allocation"})}

{table(matched, "registration year strategy benchmark relative_wealth wealth_lower wealth_upper sharpe_difference sharpe_lower sharpe_upper exposure_gap volatility_gap drawdown_reduction", percent={"relative_wealth", "wealth_lower", "wealth_upper", "exposure_gap", "volatility_gap", "drawdown_reduction"})}

## Other primary benchmark comparisons

{table(primary[primary.interval_scope == "marginal"], "registration year strategy benchmark relative_wealth wealth_lower wealth_upper sharpe_difference sharpe_lower sharpe_upper", percent={"relative_wealth", "wealth_lower", "wealth_upper"})}

## Market environments and dependence

{table(environments, "registration year strategy environment days mean_net_daily mean_excess_full", percent={"mean_net_daily", "mean_excess_full"})}

{table(correlations, "registration year left right correlation")}

The sensitivity grid in the private comparison CSV retains every paired estimate at block lengths 5, 10 and 20. Phase 5C restarts accounts at each fold boundary and uses historical continuous account marks for fitting. It omits unknown prices and paths within removed bars. Illustrative costs omit market impact and any brokerage or venue capacity limits beyond the original model. The family-adjusted tails use few bootstrap order statistics with 4,000 resamples. Treat the interval estimates as exploratory and the decision as triage on two years from closely related assets.

Verified settings, common-grid paths, order and trade ledgers, detailed costs, checksums and dependency versions are stored under `experiments/runs/phase5c-matched-v1/`. [Registered design](../docs/MATCHED_BENCHMARK_STUDY.md)
"""
