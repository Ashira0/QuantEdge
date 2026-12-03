import numpy as np
import pandas as pd
import pytest

from src.analytics.phase5b_diagnostics import ACTIVE, MARKET
from src.analytics.phase5c_matched import assess_gate, fit_from_history, intrabar_bound, post_open_balances


def test_fold_fitting_is_invariant_to_boundary_and_future_marks():
    marks = pd.date_range("2021-01-01", periods=9 * 24, freq="h", tz="UTC")
    market = 100 + np.arange(len(marks)) * .3 + 10 * np.cos(np.arange(len(marks)) / 24)
    history = {
        MARKET: pd.DataFrame({"equity": market}, index=marks),
        ACTIVE[0]: pd.DataFrame({"equity": (market + 100) / 2, "exposure": .4}, index=marks),
    }
    cutoff = marks[6 * 24]
    before = fit_from_history(history, ACTIVE[0], marks[0], cutoff)
    for grid in history.values():
        grid.loc[cutoff:] = 900
    after = fit_from_history(history, ACTIVE[0], marks[0], cutoff)
    assert after == before
    assert all(match.training_end < cutoff for match in before)
    assert before[0].initial_allocation == pytest.approx(.4)


def test_intrabar_bound_uses_prior_high_and_current_open_only():
    opens = pd.date_range("2021-01-01", periods=3, freq="h", tz="UTC")
    bars = pd.DataFrame({"open": [100, 100, 105], "high": [100, 150, 500], "low": [100, 90, 100]})
    fills = pd.DataFrame({"timestamp": opens[1:2], "cash": [0], "quantity": [1]})
    holdings = post_open_balances(fills, opens, 100)
    assert intrabar_bound(bars, holdings, 100) == pytest.approx(1 - 100 / 150)


def test_decision_requires_all_matched_cells_and_block_lengths():
    metrics, comparisons = [], []
    for registration in ("fixture-btc", "fixture-eth"):
        for year in (2022, 2023):
            cell = {"registration": registration, "timeframe": "1h", "year": year, "strategy": ACTIVE[0]}
            metrics.append({**cell, "total_net_return": .05})
            for match in ("exposure", "volatility"):
                for length in (5, 10, 20):
                    comparisons.append({
                        **cell, "benchmark": f"{ACTIVE[0]}:{match}", "length": length,
                        "interval_scope": "family-adjusted", "exposure_gap": .05,
                        "volatility_gap": .10, "sharpe_difference": .20, "drawdown_reduction": .20,
                        "wealth_lower": -.01,
                    })
    spec = {"decision": {"min_sharpe_improvement": .10, "min_relative_drawdown_reduction": .10,
                         "max_annual_relative_wealth_sacrifice": .02, "max_exposure_gap": .10,
                         "max_relative_volatility_gap": .25}}
    assert assess_gate(pd.DataFrame(metrics), pd.DataFrame(comparisons), spec).eligible_for_review.all()
    comparisons[-1]["wealth_lower"] = -.03
    result = assess_gate(pd.DataFrame(metrics), pd.DataFrame(comparisons), spec)
    assert not result.wealth_ok.any()
    assert not result.eligible_for_review.any()
