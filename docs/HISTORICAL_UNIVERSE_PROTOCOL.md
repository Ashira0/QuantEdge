# Historical Binance spot universe protocol

## Level of evidence

The Phase 7A census records any USDT spot market with at least one 2021–2023 Binance Vision daily or hourly object. The archive directory is a discovery index. Object presence, byte count, checksum sidecar, and last-modified date cannot establish pair launch time, continuous execution, historic publication vintage, or completeness. The 452 market strings include prior delistings, fiat pairs, and wrapped and leveraged instruments. A reused symbol can contain more than one economic identity.

Record the original source URL and revision, publication and effective timestamps, confidence, exact pair, instrument identifier, and market scope. A curated announcement establishes the provider's announced event. A tentative date needs corroboration. A publication date without a verified time is retrospective evidence and cannot authorize an intraday decision. Distinguish spot trading, margin, futures, withdrawals and other quote currencies. An absent month cannot date a delisting. An object last-modified time may reflect a later archive refresh.

Without a dated official start, use the first confirmed trade or accepted executable bar from a separately authorized review as a conservative lower bound on age. An archive month by itself cannot start the age clock. Require a validated identity timeline before pooling a reused ticker. Keep unresolved names out of the initial trading pilot and count the proportion excluded by year. Preserve them in the historical inventory.

## Development pilot eligibility

Reconstitute each Monday at 00:00 UTC using completed observations available by that decision and status events known by then. The 01:00 UTC open is the proposed execution observation for a later simulation. Phase 7B froze the rules in the pilot registration before payload inspection.

- **Instrument identity and type.** Require ordinary Binance spot quoted in USDT. Exclude fiat, stablecoins and other pegged assets, leveraged tokens, and wrapper or staking-receipt duplicates. Require review of unclassified assets. Keep one canonical economic exposure. A redenomination or migration resets feature history unless a separately verified point-in-time conversion justifies a link. Keep separate effective-dated records for reused tickers.
- **Listing age and feature history.** Require 90 calendar days from the verified or conservatively observed start of the current trading episode. Require 60 usable days within the previous 61 completed UTC days, 29 valid native daily values within the previous 30 completed UTC days, and at least 99% of the 720 preceding hourly slots. Reset feature history after a relisting or identity break.
- **Liquidity.** Require median trailing 30-day daily quote turnover of at least 5 million USDT as an initial planning floor. Compute it on observed completed days. Distinguish missing observations from zero turnover. Review unusual turnover and fee promotions.
- **Tradability.** No unresolved market status, identity break, or scheduled suspension. Require a recent accepted observation at decision time. Cancel an affected order when its registered execution observation is missing or the market is unavailable. Keep the holding and stale mark flagged.
- **Universe size.** Keep the 452-name historical census, 388-name provisional review pool, weekly point-in-time eligible set, and actual holdings separate. Evaluate all usable provisional spot markets subject to separate approval. The 20–50 weekly eligible-name range is a planning assumption. Holdings, incumbent retention and rebalancing require a separate registration.

Phase 7A measured archive coverage. Phase 7B measured eligibility across a deliberately selected 15-name engineering sample, with detailed results in the local pilot report. The sample cannot estimate full-universe breadth. Do not use future file completeness, eventual survival, or future returns in ranking or admission. [Pilot registration](../configs/phase7b_pilot.json)

## Optional funding and exits

The core spot portfolio has no funding requirement. The optional funding subset requires an effective-dated spot-to-perpetual underlier map, realized settlements, a preregistered availability lag, and a complete qualifying history. Missing funding removes the feature and subset record. The asset may remain spot-eligible. Compare funding-enhanced forecasts with spot-only forecasts on the same funding-eligible dates and instruments.

When a scheduled spot removal is known, disable new entries and attempt a feasible exit before cessation under frozen timing. Retain units and flag absent execution for an unannounced halt. Keep stale marks distinct from fill prices, and recognize a recovery or conversion only with documented terms and an accountable transaction. Report a preregistered conservative recovery sensitivity including zero where applicable. Keep failed and unresolved positions in the outcome records. Do not retrospectively exclude them because a forward label or final return is unavailable.

[Instrument identity and exit protocol](INSTRUMENT_IDENTITY_PROTOCOL.md) · [Expanded data architecture](EXPANDED_DATA_ARCHITECTURE.md)
