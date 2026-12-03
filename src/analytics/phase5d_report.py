"""Render the private exposure study and review the frozen Phase 5C decision."""

from .phase5b_diagnostics import ACTIVE
from .phase5b_report import table
from .phase5c_matched import MIX

PERCENT = {"total_net_return", "annual_volatility", "common_drawdown", "common_intrabar_bound",
           "common_exposure", "relative_wealth", "wealth_lower", "wealth_upper",
           "exposure_gap", "volatility_gap", "drawdown_reduction", "initial_allocation"}


def review_prior(prior, prior_gate, prior_contrasts, prior_correlations) -> str:
    active = prior[prior.strategy.isin(ACTIVE)]
    daily_best = active.groupby(["registration", "year"]).daily_sharpe.max()
    mix = prior[prior.strategy == MIX].set_index(["registration", "year"])
    matched = prior_contrasts[(prior_contrasts.interval_scope == "family-adjusted") & (prior_contrasts.length == 10)]
    failed = {name: int((~prior_gate[name]).sum()) for name in ("match_ok", "return_ok", "sharpe_ok", "drawdown_ok", "wealth_ok")}
    return f"""## Review of the unchanged Phase 5C gate

- **Predictive characteristics.** {int(active.total_net_return.gt(0).sum())} of {len(active)} active path-years were positive after costs. {failed["return_ok"]} of {len(prior_gate)} strategy-clock pairs failed the positive-return requirement in at least one cell. Conditional environment rankings provide no out-of-sample evidence that a selector could forecast winners.
- **Costs.** Median active modeled charges were {active.execution_costs_usdt.median():.2f} USDT per path-year, on 10,000 USDT starting capital. The ledgers document actual simulated friction. Without a registered lower-cost comparison in Phase 5C, costs alone cannot be identified as the cause of failure.
- **Risk-adjusted outcomes.** {failed["sharpe_ok"]} pairs missed the Sharpe hurdle somewhere, and {failed["drawdown_ok"]} missed the relative drawdown hurdle. The checks apply jointly across assets, folds, and matched comparators.
- **Complementarity.** Equal-initial sleeves exceeded the highest component Sharpe in {int(mix.daily_sharpe.gt(daily_best).sum())} of {len(mix)} cells after costs. Median component return correlation was {prior_correlations.correlation.median():.2f}. Even a successful static mixture would provide no rule for timing strategy weights.
- **Passive exposure.** {failed["match_ok"]} pairs did not meet both matching tolerances in every cell. Unequal achieved exposure or volatility leaves passive risk as a plausible explanation for some apparent advantages. A matching failure signals attribution uncertainty and cannot prove that exposure explains the entire result.
- **Statistical evidence.** {failed["wealth_ok"]} pairs missed the adjusted relative-wealth threshold somewhere across block lengths. At the primary length, {int(matched.wealth_lower.gt(0).sum())} of {len(matched)} matched intervals had positive lower endpoints. The original gate is unchanged and its exploratory intervals cannot establish absence or presence of predictive ability generally.

{table(prior_gate, "timeframe strategy match_ok return_ok sharpe_ok drawdown_ok wealth_ok eligible_for_review")}
"""


def render(performance, comparisons, weights, gate, prior, prior_gate, prior_contrasts,
           prior_correlations, primary_length) -> str:
    primary = comparisons[comparisons.length == primary_length]
    controls = performance[performance.strategy.isin(gate.strategy)]
    stress = controls.pivot(index=["asset", "year", "strategy"], columns="cost", values=["total_net_return", "execution_costs_usdt"])
    stress_change = (stress["total_net_return"]["stress"] - stress["total_net_return"]["base"]).median()
    comparisons_full = primary[primary.benchmark == "buy-and-hold-full"]
    x = primary[primary.matched]
    state = (
        "At least one candidate cleared the numerical gate. Review its economic mechanism and reproducibility before any further study."
        if gate.passed.any()
        else "No candidate passed the registered gate. Do not pursue another exposure-control tuning round on these dates. Consider a separately authorized, bounded predictive-signal study."
    )
    return f"""# Phase 5D exposure controls

**Private development research.** All observations and derived findings stay local. This report evaluates three fixed candidates and 120 account paths across both assets, two chronological folds, and both cost cases.

## Decision

{state}

{table(gate, "strategy match_ok sharpe_ok drawdown_ok wealth_ok compounded_return_ok passed")}

Lower observed drawdown against full buy-and-hold occurred in {int(comparisons_full.drawdown_reduction.gt(0).sum())} of {len(comparisons_full)} candidate cells. Against the matched comparators, {int(x.sharpe_delta.gt(0).sum())} of {len(x)} primary Sharpe differences were positive and {int(x.wealth_lower.gt(0).sum())} adjusted relative-wealth intervals had positive lower endpoints. Risk reduction against full passive alone does not answer whether timing adds value. The gate instead compares to training-derived passive accounts and requires economically meaningful wealth, drawdown, and Sharpe results. The median stress-minus-base candidate net return was {stress_change:.2%}. Costs can change both order size and resulting next decisions.

{review_prior(prior, prior_gate, prior_contrasts, prior_correlations)}

## Net account performance

The partial passive portfolio has a fixed initial allocation that drifts. RISK-001 maintains its partial target using costed weekly opportunities. Volatility and trend controls share the same clock and use completed daily marks. The matched control target is fixed from the training period under the same cost case.

{table(performance, "asset year cost strategy total_net_return daily_sharpe annual_volatility common_drawdown common_intrabar_bound common_exposure turnover execution_costs_usdt fills", percent=PERCENT)}

## Frozen weights and primary matched comparisons

{table(weights, "asset year cost strategy criterion initial_allocation training_end", percent=PERCENT)}

{table(x, "asset year cost strategy benchmark relative_wealth wealth_lower wealth_upper sharpe_delta sharpe_lower sharpe_upper exposure_gap volatility_gap drawdown_reduction", percent=PERCENT)}

## Other primary benchmark comparisons

{table(primary[~primary.matched], "asset year cost strategy benchmark relative_wealth wealth_lower wealth_upper sharpe_delta sharpe_lower sharpe_upper", percent=PERCENT)}

The full sensitivity CSV retains intervals at all three lengths and records undefined Sharpe comparisons as missing, including comparisons against cash. Common close drawdowns use all accepted hourly marks, with a lower-bound intrabar estimate from observed lows and previously observed peaks. Unknown prices, intra-hour ordering, venue capacity, market impact, latency, and cash yield are outside the model. The cost stress case changes explicit charges and adverse price assumptions. It provides a bounded sensitivity comparison. Starting every evaluation year in cash is a separate experiment design and omits continuous carry-through. The compounded-return gate metric chains the two independent return factors as an economic screen. It does not represent a continuous account. Crypto co-movement and limited years restrict inference.

Local checksums, settings, ledger artifacts and full comparisons are in `experiments/runs/phase5d-exposure-v1/`. [Exposure protocol](../docs/EXPOSURE_CONTROL_STUDY.md) · [Unexecuted alpha research proposal](../docs/ALTERNATIVE_ALPHA_RESEARCH_PROPOSAL.md)
"""
