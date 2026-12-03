# Instrument identity and status protocol

## The four separate populations

1. **Historical candidates** are the Phase 7A archive census of 452 exchange-market strings that existed somewhere in the development object index.
2. **Provisional research candidates** are the 388 unflagged names selected for possible data and identity review. Some are unclassified or have missing periods. Record the removed and uncertain names outside this group too.
3. **Point-in-time eligible instruments** pass the registered rule at that decision. A ticker can enter, exit and re-enter as information changes. Twenty to fifty weekly eligible names is a planning range, with no permanent 30-name acquisition list.
4. **Actual holdings** are units on a simulated or live ledger. Removing eligibility cannot close an existing holding or erase a loss. This pilot has no positions, allocations or fills.

## Identity and availability clocks

Use venue, market type, quote, economic asset or contract identifier, and time-varying ticker. Keep separate identity, market episode, and status intervals. The current Parquet pilot carries explicit instrument IDs: BTT and BTTC have separate denominations; LUNA has old Terra, unresolved-transition, and Terra 2.0 segments retained for auditing and blocked from allocation. CVC and FTT retain the economic identity concept but their USDT market episodes are split at relisting and age and history reset. BETH is an ETH staking receipt excluded from new allocations. Do not use a dollar peg, cash conversion or duplicate instrument as a substitute for the original asset.

Prefer exact published and effective timestamps. If an anchor supplies only a publication date, conservatively treat it as known at the following UTC midnight. A tentative announcement requires corroboration, and age cannot start before the first accepted trade-bearing bar in the episode. Limit the pilot to availability inferred from completed, accepted archive bars plus curated notices. This does not recover complete historical status or execution conditions for each ordinary market.

The supplemental notice ledger anchors exact spot CVC and FTT cessations and relistings. BTT and BTTC are different denominations even though Binance documented **1 old BTT to 1,000 BTTC**. Do not splice histories or adjust returns across that ratio. Use conversions only if the old holding, amount, conversion eligibility and actual settlement are documented separately. Never apply the ratio to LUNA. [CVC cessation](https://www.binance.com/en/support/announcement/detail/13647176b1594beebe1a8aa3f9f843c8) · [CVC relisting](https://www.binance.com/en/support/announcement/detail/c968644475a74284a292ecd3af39e6ff) · [FTT cessation](https://www.binance.com/en/support/announcement/detail/47642955ae7f4a3688133df8067ac3c2) · [FTT relisting](https://www.binance.com/en/support/announcement/detail/fe93095a80944d31b42fa7eb2afdb12c) · [BTT migration](https://www.binance.com/en/support/announcement/detail/2722e6da4f5141dd9b2fb07b5b1f3f75)

The optional pilot funding subset stores separate USDⓈ-M contract IDs. Match only the explicitly registered BTC, ETH, ADA, LINK and SOL spot references used in this pilot. Do not equate funding payments with a spot holding's cash flows. Future research requires separately verified dated underlier mappings and rate publication assumptions.

## Future held-asset policy

| Event | New allocations | Existing units |
| --- | --- | --- |
| Removal announced before cessation | Switch to exit-only when known, even if still in the eligible liquidity rank | Attempt a size- and cash-constrained exit on the earliest permitted executable open before cessation. Audit every failed, delayed or partial order. |
| Unexpected suspension or missing opening | Stop new allocations and cancel pending target orders for that market | Retain units. Stop treating stale marks as executable equity. Use a stale mark with age and disclose unmarked value separately. Resume or seek an exit only from a newly observed permitted open. |
| Permanent closure or unresolved recovery | Exclude from new allocations until a verified new episode | Track a separate unresolved claim. Report last observed mark for reference and a zero-recovery downside scenario. Recognize a recovery amount only from a documented executable sale or actual conversion or distribution. |
| Migration or reused ticker | Quarantine across the identity break and requalify a known new listing | Preserve old quantity, basis, and identity. Record a conversion as an event with source, effective time, asset/quantity received and fees. No silent continuity. |

The simulation must obey the information clock. It cannot liquidate at the last observed price if the ability to trade disappeared before the strategy learned of it. Report stale duration, frozen capital, and recovery sensitivity without inventing a fill.
