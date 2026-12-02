"""Render the private Phase 5B diagnostic tables and decision record."""

import pandas as pd

PERCENT = {
    "total_net_return", "common_exposure", "execution_costs_over_initial_equity", "top5_win_share",
    "return_2021", "return_2022", "return_2023", "common_drawdown", "net_return",
    "candle_close_max_drawdown", "intrabar_drawdown_lower_bound", "mean_net_daily", "mean_daily_excess_95",
}
HEADERS = {
    "total_net_return": "Net return", "daily_sharpe": "Daily Sharpe (annualized)",
    "common_exposure": "Mean hourly allocation", "execution_costs_over_initial_equity": "Costs / initial cash",
    "candle_close_max_drawdown": "Native close MDD", "intrabar_drawdown_lower_bound": "Native intrabar bound",
    "common_drawdown": "Hourly close MDD", "worst_recovery_days": "Worst episode duration if recovered (days)",
    "top5_win_share": "Top-five share of positive closed P&L", "closed_pnl_ex_top5": "Closed P&L excluding top five",
    "market_residual": "Passive-residual correlation", "all": "All-day correlation",
    "drawdown": "Drawdown-day correlation", "beta": "Full passive beta", "turnover": "Turnover (multiple)",
    "best_active_sharpe": "Best active Sharpe", "best_passive_sharpe": "Best passive Sharpe",
}


def table(frame: pd.DataFrame, columns: str, *, percent: set | None = None) -> str:
    fields = columns.split()
    fmt_percent = PERCENT if percent is None else percent
    labels = [HEADERS.get(key, key.replace("_", " ").capitalize()) for key in fields]
    text = ["| " + " | ".join(labels) + " |", "| " + " | ".join(["---"] * len(labels)) + " |"]
    for record in frame[fields].itertuples(index=False, name=None):
        values = []
        for key, value in zip(fields, record, strict=True):
            if pd.isna(value):
                values.append("—")
            elif key in fmt_percent:
                values.append(f"{value:.2%}")
            elif isinstance(value, float):
                values.append(f"{value:.3f}")
            else:
                values.append(str(value))
        text.append("| " + " | ".join(values) + " |")
    return "\n".join(text)


def render(performance, correlations, environments, uncertainty, static_sleeves) -> str:
    active = performance[performance["strategy"].isin(("EMA", "Z-score", "Donchian"))]
    passive = performance[performance["strategy"].str.startswith("Passive")]
    best_sharpe = passive.groupby("experiment")["daily_sharpe"].max()
    best_return = passive.groupby("experiment")["total_net_return"].max()
    positive = active["total_net_return"].gt(0)
    wins = active["daily_sharpe"].gt(active["experiment"].map(best_sharpe))
    beats_return = active["total_net_return"].gt(active["experiment"].map(best_return))
    primary = uncertainty[(uncertainty["method"] == "stationary") & (uncertainty["length"] == 10)]
    primary_family = primary[primary["statistic"] == "relative_growth_family"]
    mix_wins = static_sleeves["sharpe"].gt(static_sleeves["best_active_sharpe"])
    mix_beats_passive = static_sleeves["sharpe"].gt(static_sleeves["best_passive_sharpe"])
    cost_groups = active.groupby("timeframe")[["execution_costs_over_initial_equity", "fills_per_year", "turnover"]].median()
    cross = active.groupby(["asset", "timeframe"], sort=False).agg(
        positive=("total_net_return", lambda values: int(values.gt(0).sum())),
        median_net=("total_net_return", "median"),
        median_sharpe=("daily_sharpe", "median"),
    ).reset_index()
    annual = active.groupby("asset")[["return_2021", "return_2022", "return_2023"]].median().reset_index()
    pivots = environments.pivot(index=["experiment", "strategy"], columns="environment", values="mean_net_daily")
    down_cash = int(pivots["falling"].lt(0).sum())
    positive_rising = int(pivots["rising"].gt(0).sum())
    median_corr = correlations[["all", "drawdown", "market_residual"]].median()
    median_beta = active["beta"].median()
    median_passive_exposure = passive.loc[passive["strategy"] == "Passive 95%", "common_exposure"].median()
    median_active_exposure = active["common_exposure"].median()
    regime_leaders = environments.loc[environments.groupby(["experiment", "environment"])["mean_net_daily"].idxmax()]
    mixed_leadership = int(regime_leaders.groupby("experiment")["strategy"].nunique().gt(1).sum())
    stable = (uncertainty[uncertainty["statistic"] == "relative_growth_family"].groupby(["experiment", "strategy"])["lower"]
              .min().gt(0).sum())
    different_resolution = performance[(performance["timeframe"] == "4h") & (performance["strategy"] != "Cash")]
    largest_mark_change = (different_resolution["common_drawdown"] - different_resolution["candle_close_max_drawdown"]).max()
    diversified = int(mix_wins.sum())
    qualified = int((positive & wins).sum())
    recommend = (
        "The combined observations justify a narrow development-only comparison of causal exposure controls, conditional on "
        "risk matching and a fresh registration. Treat the allocation hypothesis as exploratory."
        if qualified and diversified else
        "Defer a regime allocation model. Establish exposure-matched baselines and investigate simpler or lower-turnover signals "
        "under a separately approved development registration before reconsidering allocation."
    )
    identification = lambda selected: ", ".join(
        f"{row.experiment} {row.strategy}" for row in active.loc[selected].itertuples()
    ) or "None"
    return f"""# Phase 5B baseline diagnostics

**Private.** Historical simulation and exploratory development work. Keep this report, the underlying candles, and any quantitative or qualitative findings local. The existing usage authorization covers private non-production historical research.

## Research recommendation

{recommend}

- **Economic value.** Positive net outcomes ({int(positive.sum())}/12) were {identification(positive)}. Outperformance of both passive accounts by total net return ({int(beats_return.sum())}/12) occurred in {identification(beats_return)}. Higher daily Sharpe than both passive accounts ({int(wins.sum())}/12) occurred in {identification(wins)}. Use the paired intervals, cost and exposure columns to assess the strength of each result. {int(primary_family["lower"].gt(0).sum())}/12 primary family-adjusted relative-wealth intervals have positive lower endpoints, and {stable}/12 retain that sign across both methods and all three lengths.
- **Potential allocation benefit.** The net equal-initial-sleeve mix exceeded the best active daily Sharpe in {diversified}/4 comparisons and the best passive Sharpe in {int(mix_beats_passive.sum())}/4. The leading strategy under the three historical environment labels changed in {mixed_leadership}/4 comparisons. During falling environments, {down_cash}/12 active paths averaged a negative net daily return. In rising environments, {positive_rising}/12 averaged a positive net daily return. Median pairwise return correlation was {median_corr["all"]:.2f} overall, {median_corr["drawdown"]:.2f} in lagged market drawdowns, and {median_corr["market_residual"]:.2f} after subtracting the common linear market component. These historical rankings and cash months describe variation in realized outcomes. They contain no test of a predictive switching rule.
- **Costs and frequency.** Median active cost burden was {cost_groups.loc["1h", "execution_costs_over_initial_equity"]:.2%} of initial cash at 1h and {cost_groups.loc["4h", "execution_costs_over_initial_equity"]:.2%} at 4h, with median fills per year of {cost_groups.loc["1h", "fills_per_year"]:.1f} and {cost_groups.loc["4h", "fills_per_year"]:.1f}. These are meaningful implementation frictions to compare with small closed-trade payoffs and passive costs. Ledger costs alone cannot identify zero-cost strategy outcomes. Positions, fees paid and compounding can interact. Favor turnover scrutiny and frozen higher-cost scenarios before committing to a trading frequency.
- **Commercial research priority.** Test risk reduction against equivalent exposure or volatility before claiming additional alpha. Median active allocation was {median_active_exposure:.1%}, median 95%-passive marked allocation was {median_passive_exposure:.1%}, and median active daily market beta was {median_beta:.2f}. A lower drawdown or higher daily Sharpe can arise from holding more cash, including for the equal-sleeve account. Results on two assets from the same market and one period cannot establish portability or economics at scale.
- **Signal and regime priorities.** Try simple fixed-exposure and lower-turnover signal comparisons first. If a matched static comparison leaves a useful hypothesis, begin with transparent lagged thresholds and fixed long-or-cash allocations. A causal filtered probabilistic model is a later candidate if simple exposure controls justify that complexity.

## All original outcomes

Sharpe is recalculated on aligned UTC calendar-day net returns, with the original account marks reconciled. Cash has zero volatility and an undefined Sharpe. Mean allocation is the arithmetic mean across accepted hourly close marks after initialization. Passive accounts are subject to the registered execution costs. End marks carry any remaining positions without a new liquidation.

{table(performance, "experiment asset timeframe strategy total_net_return daily_sharpe common_exposure beta return_2021 return_2022 return_2023")}

The following rows summarize active accounts only. BTC and ETH results share economic risk and the same years. The 1h and 4h strategy lookbacks use the registered candle counts, so their elapsed lookbacks differ as well as their opportunity to trade. Resolution comparisons mix those effects and cannot isolate a pure sampling effect.

{table(cross, "asset timeframe positive median_net median_sharpe", percent={"median_net"})}

{table(annual, "asset return_2021 return_2022 return_2023")}

## Trading costs and concentration

Turnover uses the original traded notional divided by average marked account equity. Costs sum simulated fees, adverse slippage and modeled spread. Closed trade P&L is net and excludes remaining open positions. Removing the five largest positive closed trades is an attribution calculation. It leaves the historical fills and ending equity as executed and cannot represent a new account path. Amounts are in simulated USDT.

{table(performance, "experiment strategy fills fills_per_year turnover execution_costs_usdt execution_costs_over_initial_equity completed_trades average_closed_pnl top5_win_share closed_pnl_ex_top5")}

## Drawdown and recovery

Drawdown is a positive loss magnitude from a prior marked high. The common hourly close grid keeps each account's original fill time, held units, cash, and fees. It omits unavailable closes and reproduces every native equity and exposure mark. The largest 4h-to-common-grid increase in reported close drawdown is {largest_mark_change:.2%}. An intrabar bound from the original evaluation is conditional on its native OHLC bars and executed positions. Hourly marking still cannot resolve intrabar path or price during removed intervals. Use the same grid when comparing horizons.

Recovery starts from the peak of the deepest observed episode and ends at the first return to that peak after its trough. A blank indicates no recovered deepest episode or no drawdown. Longest underwater time includes unresolved episodes and measures elapsed time. Unrecovered days capture the final open episode.

{table(performance, "experiment strategy candle_close_max_drawdown common_drawdown intrabar_drawdown_lower_bound peak_to_trough_days worst_recovery_days longest_underwater_days unrecovered_days")}

## Complementarity after costs

Correlations use paired net daily returns. Drawdown days are selected by full passive drawdown of at least 10% at the prior daily close. Residuals remove the in-sample linear component associated with daily full passive returns. This diagnostic does not match nonlinear or time-varying exposures and cannot estimate causal alpha. One-third capital per sleeve at inception, drifting weights, zero cross-sleeve reallocation, and already charged fill costs define the static portfolio. Exact reconstruction at smaller capital would require separate checks of rounding, liquidity, and fees.

{table(correlations, "experiment left right all drawdown drawdown_days market_residual")}

{table(static_sleeves, "experiment net_return sharpe best_active_sharpe best_passive_sharpe common_drawdown months cash_beats_all_months")}

Cash months use calendar-month compounding and realized returns. Every entry is an ex-post observation. A prospective policy would need a causal decision rule.

## Sustained market environments

The prior 30 UTC days of full passive returns determine rising at +10% or higher, falling at −10% or lower, and middle otherwise. The first 30 observations lack a complete prior window. Outcomes are mean one-day net returns and arithmetic daily excess against corresponding 95% passive. Adjacent environment labels share most inputs and observations can cluster by year. Equal-sleeve and environment comparisons include original execution costs.

{table(environments, "experiment strategy environment days mean_net_daily mean_daily_excess_95")}

## Exploratory uncertainty

Primary paired stationary bootstrap uses expected length 10 daily returns. Other methods and lengths are sensitivity checks. Tables present point estimates and 95% marginal percentile intervals, with Bonferroni-adjusted family intervals for annualized relative wealth growth. No interval establishes a deployable edge. A wide interval can reflect weak identifiability, serial and regime clustering, and only three years of economic history. Family correction addresses the 12 registered active-minus-95%-passive comparisons for this statistic only.

### Sharpe and paired Sharpe difference

{table(primary[primary["statistic"].isin(("sharpe", "sharpe_difference"))], "experiment strategy statistic estimate lower upper valid_draws")}

### Annualized relative wealth versus 95% passive

{table(primary[primary["statistic"].isin(("relative_growth", "relative_growth_family"))], "experiment strategy statistic estimate lower upper valid_draws", percent={"estimate", "lower", "upper"})}

### Dependence and block-length sensitivity

{table(performance, "experiment strategy lag1 lag5")}

{table(uncertainty[uncertainty["statistic"] == "relative_growth_family"], "experiment strategy method length lower upper valid_draws", percent={"lower", "upper"})}

## Reproducibility and scope

Run `python -m src.analytics.phase5b_diagnostics` in a workspace with the frozen inputs and an empty Phase 5B output destination. The private `experiments/runs/phase5b/` directory contains the full sensitivity grid, diagnostic tables, common-grid equity and allocation for all 24 accounts, and a checksum receipt. Original fill and trade ledgers and all original metrics remain under `experiments/runs/phase5-initial/`. The original Phase 5 records are hash-verified before analysis. Only the 2021–2023 development window was used. The ending midnight is the close mark for 2023 and uses the final development candle. No strategies were rerun and there were no changes to parameters, original outputs, or execution behavior.

[Statistical validation](../docs/STATISTICAL_VALIDATION.md) · [Conditional Phase 6 research proposal](../docs/PHASE_6_RESEARCH_PROPOSAL.md)
"""
