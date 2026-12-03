"""Dated identity, status and causal eligibility for the expanded data pilot."""

import numpy as np
import pandas as pd

DAY = pd.Timedelta(days=1)
HOUR = pd.Timedelta(hours=1)
START, END = pd.to_datetime(["2021-01-01", "2024-01-01"], utc=True)
LUNA_PAUSE = pd.Timestamp("2022-05-13", tz="UTC")
LUNA_NEW = pd.Timestamp("2022-05-31 06:00", tz="UTC")
SUSPEND = {"BETHUSDT": "eth_staking_receipt", "LUNAUSDT": "recycled_ticker_quarantine"}


def identities(symbol, stamps, evidence=None):
    base = f"binance:spot:{symbol}"
    if symbol == "LUNAUSDT":
        return np.select([stamps < LUNA_PAUSE, stamps >= LUNA_NEW],
                         [base + ":legacy-terra", base + ":terra-2"], default=base + ":unresolved-transition")
    if symbol in ("BTTUSDT", "BTTCUSDT"):
        base += ":old-denomination" if symbol == "BTTUSDT" else ":new-denomination"
    reopened = [] if evidence is None else [pd.Timestamp(e["effective_utc"]) for e in event_set(symbol, evidence)
                                             if e["event"] == "relisting"]
    if reopened:
        return np.where(stamps >= reopened[0], base + ":reopened", base + ":original")
    return np.repeat(base, len(stamps))


def event_set(symbol, evidence):
    return [event for event in evidence["events"] if symbol in event["symbols"]]


def status_at(symbol, stamp, evidence, listing_observed):
    if symbol in SUSPEND:
        return SUSPEND[symbol], False
    # Date-only announcement timestamps become known at the next UTC day.
    known = [e for e in event_set(symbol, evidence)
             if (pd.Timestamp(e["published_utc"]) if "published_utc" in e
                 else pd.Timestamp(e["published_date_utc"], tz="UTC") + DAY) <= stamp]
    last_relisting = max((pd.Timestamp(event["effective_utc"]) for event in known
                          if event["event"] == "relisting" and pd.Timestamp(event["effective_utc"]) <= stamp), default=START)
    for event in known:
        effective = pd.Timestamp(event["effective_utc"])
        if event["event"] == "delisting" and effective > last_relisting:
            return ("ceased" if stamp >= effective else "exit_only"), False
        if event["event"] == "spot_suspension" and effective <= stamp < pd.Timestamp(event["resume_utc"]):
            return "suspended", False
    entries = [pd.Timestamp(e["effective_utc"]) for e in known if e["event"] == "listing"]
    if pd.isna(listing_observed) or stamp <= listing_observed or any(stamp < entry for entry in entries):
        return "unobserved_or_prelisting", False
    return "observed_history_only", True


def eligibility(symbol, hourly, daily, decisions, evidence, thresholds):
    h = hourly.loc[hourly.usable & hourly.trade_count.gt(0)].set_index("timestamp").sort_index()
    d = daily.loc[daily.usable & daily.trade_count.gt(0)].set_index("timestamp").sort_index()
    opening = h.reset_index().groupby("instrument_id").timestamp.min().to_dict()
    rows = []
    for stamp in decisions:
        current_identity = identities(symbol, pd.DatetimeIndex([stamp]), evidence)[0]
        historical_first = opening.get(current_identity, pd.NaT)
        state, can_enter = status_at(symbol, stamp, evidence, historical_first)
        observed_age = (stamp - historical_first).days if can_enter else None
        preceding_h = h.loc[(h.index >= stamp - thresholds["liquidity_days"] * DAY) & (h.index + HOUR <= stamp)]
        preceding_d = d.loc[(d.index >= stamp - thresholds["liquidity_days"] * DAY) & (d.index + DAY <= stamp)]
        feature_window = d.loc[(d.index >= stamp - (thresholds["feature_days"] + 1) * DAY) & (d.index + DAY <= stamp)]
        preceding_h = preceding_h.loc[preceding_h.instrument_id.eq(current_identity)]
        preceding_d = preceding_d.loc[preceding_d.instrument_id.eq(current_identity)]
        feature_window = feature_window.loc[feature_window.instrument_id.eq(current_identity)]
        coverage = len(preceding_h) / (thresholds["liquidity_days"] * 24)
        median_quote = preceding_d.quote_asset_volume.median() if len(preceding_d) else np.nan
        reasons = []
        if not can_enter:
            reasons.append(state)
        if observed_age is None or observed_age < thresholds["listing_age_days"]:
            reasons.append("listing_age")
        if len(feature_window) < thresholds["feature_days"]:
            reasons.append("feature_history")
        if len(preceding_d) < thresholds["min_valid_daily"]:
            reasons.append("daily_history")
        if coverage < thresholds["hourly_coverage"]:
            reasons.append("hourly_coverage")
        if not np.isfinite(median_quote) or median_quote < thresholds["min_median_quote"]:
            reasons.append("quote_turnover")
        if stamp - HOUR not in preceding_h.index:
            reasons.append("recent_hourly_observation")
        rows.append({"symbol": symbol, "instrument_id": current_identity, "decision_utc": stamp,
                     "status": state, "new_allocation_eligible": not reasons,
                     "held_position_treatment": "exit_only_before_cessation_if_executable" if state == "exit_only"
                     else "retain_quantity_and_resolve_or_review" if not can_enter
                     else "manage_separately_verify_execution",
                     "observed_age_days": observed_age, "valid_daily_last_30": len(preceding_d),
                     "valid_feature_days": len(feature_window), "hourly_coverage": coverage,
                     "median_quote_usdt": median_quote, "reasons": "|".join(reasons)})
    return pd.DataFrame(rows)
