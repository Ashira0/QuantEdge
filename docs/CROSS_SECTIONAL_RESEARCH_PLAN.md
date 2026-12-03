# Cross-sectional QuantEdge research plan

**Proposal only.** Phase 7A inventories archive metadata. Market acquisition, model implementation, simulation, and reserved-window validation remain separate owner decisions.

## Economic foundation and primary pilot

Liu, Tsyvinski and Wu find that market, size and momentum factors account for much of their reported cryptocurrency cross-section evidence. Their long-short factor design motivates a momentum comparison and common-market controls. The evidence does not establish a long-only Binance result. Liquidity research in equities motivates investigating the relation between return, volume and price impact. Quote turnover and trade counts can proxy for trading activity or attention, and relative volatility can capture risk rather than prediction. [Published cryptocurrency factor research](https://doi.org/10.1111/jofi.13119) · [NBER working paper](https://www.nber.org/papers/w25882) · [Amihud, Illiquidity and Stock Returns](https://doi.org/10.1016/S1386-4181(01)00024-6)

Order flow and funding are separate later hypotheses. Aggregate taker imbalance differs from order-book depth and international currency flow. Realized funding may reflect basis, crowding, arbitrage or contract mechanics. Phase 6A and 6B failures give no basis for assuming that the existing features will work when more symbols are added. [Anastasopoulos et al., Order Flow and Cryptocurrency Returns](https://www.sciencedirect.com/science/article/pii/S1386418126000029) · [Ackerer et al., Perpetual Futures Pricing](https://doi.org/10.1111/mafi.70018)

The proposed first hypothesis is that a short-lived liquidity deterioration predicts subsequent relative recovery after controlling for price movement, normal turnover and volatility. Freeze one liquidity shock proxy, the log ratio of the median absolute daily return divided by quote turnover over the last seven completed days to the median of the same measure over the preceding 30 days. The two windows do not overlap. A low- or zero-turnover day is not silently converted into a zero shock. This is a candle-based proxy for relative liquidity, and executable spreads still need their own evidence. The candidate adds one predictor to a fixed price, volatility and turnover baseline. Funding, signed flow, alternate windows and nonlinear models are deferred.

## Chronological predictive design

| Design element | Proposal |
| --- | --- |
| Decision and horizon | Monday 00:00 UTC using completed days. Use a simulated 01:00 hourly open and the same open seven days later for nonoverlapping labels. |
| Target | Subtract the seven-day return of the decision-eligible equal-weight basket from each asset's seven-day return. Preserve raw returns, incomplete labels, delisting outcomes, and a conservative recovery sensitivity. Freeze target membership at decision. |
| Transformations | Compute percentile ranks within each eligible decision cross-section, with a fixed tie method. Fit any pooled scale or clipping thresholds on prior training only. Track changing universe size and coverage. |
| Comparisons | Zero relative forecast, fixed 28-day momentum rank, ridge on price/turnover/volatility, and the same ridge plus the one liquidity-shock rank. Use equal date weights and a single preregistered regularization setting or a separately logged chronological training-only selection. Elastic Net is a later option if added features justify sparsity. Nonlinear models require simpler evidence first. |
| Chronology | Use 2021 for warm-up and initial training wherever earlier data and identities support it. Test development folds chronologically in 2022 and 2023 with strictly earlier fits, purging labels that cross evaluation boundaries. No random split. The reserved 2024–2025 and 2026 periods stay closed. |
| Evaluation | Use mean weekly Spearman information coefficient improvement over the frozen ridge baseline as the primary forecast endpoint. Report rank spread, fold direction, net top-bucket performance, turnover, achieved exposures and available labels. |
| Inference | Resample contiguous weekly date blocks within each fold, keeping each date's whole cross-section, common shocks and comparator returns together. Propose stationary expected lengths of 2, 4 and 8 weeks. Freeze the multiplicity family and record cumulative attempts. The number of independent dates governs uncertainty, with dependence across assets and across time. |

Proposed promotion requires a positive paired IC gain in both development years, a positive pooled lower interval after the registered family adjustment, and incremental net wealth versus the passive and static alternatives under base and stress. Establish a minimum effect size and enough eligible weeks at registration after a coverage-only review. Treat this design as exploratory even if the conditions pass.

## Future portfolio and benchmarks

Use one shared cash account. Target up to ten highest-ranked long positions with 95% total risky allocation, a 12.5% single-name cap, and a 35% cap on a validated common-risk group. Consider trailing inverse-volatility sizing and a portfolio volatility ceiling estimated from past observations. Hold cash above the risk cap. Use staged sells before buys, partial rebalances, a proposed 30% weekly one-way equivalent turnover cap after initialization, and at most 1% of trailing 20-day same-hour median quote turnover per fill. Record necessary exits separately from discretionary turnover. Freeze all values and holding rules before scoring.

Model fees, spread, slippage and stressed liquidity consistently. Cancel affected opens and preserve stale marks with age. Budget buys only from available cash and realized sells. Treat held delistings and migrations under the historical universe protocol. Compare against weekly equal-weight and capped liquidity-weighted eligible baskets, static BTC–ETH, fixed momentum rank, cash, and training-only exposure- and volatility-matched passive allocations. Use common marks and the same execution assumptions.

## Architecture and delivery sequence

| Component | Reuse and required extension |
| --- | --- |
| Acquisition | Keep bounded HTTPS, ZIP member checks, SHA-256 sidecars, atomic outputs and retry handling. Generalize the hardcoded two-symbol adapters through an approved acquisition manifest. Add asset/month progress, source revisions, consistent schema and a venue/time-boundary guard. |
| Normalization | Preserve existing frozen CSV stores. Add a typed long table with instrument identity, UTC open and close, OHLC, base/quote volume, trade count, taker volumes and audit flags. Keep funding and historical instrument events in separate effective- and known-at tables. |
| Local storage | Prototype compressed Parquet with a pinned Python 3.12 Windows PyArrow build. Partition by venue, interval and month, and sort within partitions by instrument and timestamp. Use column projection and one-month processing, retaining immutable raw ZIPs. Existing NumPy, pandas and CPU infrastructure is adequate for a pilot. DuckDB and any added dependency need an explicit implementation decision. |
| Ledger and valuation | Reuse shared cash, cost basis, sell-before-buy execution and per-leg reconciliation. Replace the all-asset inner join and all-symbol opening requirement with availability masks and a union clock. Reject fills at stale prices, and apply tick, lot, notional, volume and correlated exposure constraints by instrument. |
| Audit and inference | Reuse experiment configuration checksums, artifact receipts, and paired block sampling. Add whole-date cross-section data sets and point-in-time lineage. Test migrations, delistings, economic asset duplication, causal ranking, asset-order independence, cash conservation, missing prices, and deterministic replay. |

1. Resolve identity and historical status for a dated pilot and confirm the intended private-use scope. Allow 2–4 engineering days.
2. With separate authorization, acquire a small development-only payload pilot including removed and migrated instruments. Validate month/candle coverage, units, checksums and local memory. Allow 3–6 engineering days.
3. Freeze the breadth and candidate rules, populate a historically inclusive authorized candidate pool, and extend storage and the ledger. Allow 5–10 engineering days after a successful pilot.
4. Separately register one hypothesis, its comparison family, statistical and economic thresholds, and cost assumptions. Keep reserved data, simulated testing, and any later publication under their own approvals.
