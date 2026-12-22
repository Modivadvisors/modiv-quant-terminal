# Research diary

Newest first. Each entry: the question, what was tried, what was learned, dead ends, the exact next step.

## 2026-12-22, later: do the weak leads add up? No
**Question.** Six weak, different signals, frozen in advance, equal risk, trades netted: is the mix a real edge? (`notes/combination.md`, trials 394-397)
**Answer.** Failed both pre-registered tests; the exam stays sealed. Development data: net 0.09, gross 1.32, alpha t -0.5. Unseen stocks (ranks 1,001-2,000): net -1.97, gross 0.95.
**Learned.** (1) The signals really are different (mean correlation 0.05), but netting saves only 8% of the cost. (2) All six are positive *before* costs on data they never saw;
month-end stock reversal has gross t 3.3 there. So the effects exist and trading costs take them. (3) Sizing by past volatility breaks sleeves that are often out of the market.
**Dead end:** re-mixing or re-sizing these six on 2016-2023.
**Next step for the daily session:** thread 1 below. Measuring real half-spreads from historical quotes (section 8 of the note) needs market-data keys, which cloud tests don't
have, and Kai's yes, so it is **not** a job for the daily session. The cost assumptions stay as they are.

## 2026-12-22: opening night. Six programmes, no finalist
**Question.** Is there a tradeable edge in 2016-2023, after realistic costs and beyond ten known factors, in: forced flows, links between
stocks, time of day, who is trading, volatility and cross-asset pricing, or combining weak signals?

| Programme | Trials | Best honest result (net Sharpe / alpha t) | Verdict |
|---|---|---|---|
| Volatility, cross-asset (`notes/macro.md`) | 198 | short-vol with a term-structure gate, 0.88 / 1.8 | rests on one lucky day, 2018-02-02 |
| Forced flows (`notes/flows.md`) | 43 | month-end stock reversal, 0.74 / 1.8 | real but small; fails two of its own predictions |
| Who is trading (`notes/info.md`) | 35 | trade-count residual, top 300: 0.52 / 2.2 | sign opposite to the theory |
| Links between stocks, stat arb (`notes/network.md`) | 36 | residual reversal when liquidity is scarce, 0.32 / 0.7 | 2020 carries it |
| Combining weak signals (`notes/learning.md`) | 33 | "hurdle reversal" long picks vs same-volatility basket, 1.14 / 2.2 | failed a pre-registered replication on 1,000 unseen stocks (0.35 / 0.5) |
| Time of day (`notes/clock.md`) | 42 rows | index ETFs bounce after last-hour selling, 0.71 / 1.0 | failed a pre-registered retest on 8 unseen ETFs (t 1.57, needed 2) |

**What we now know**
1. The one gross effect that shows up everywhere is short-term reversal (gross Sharpe near 1 before costs). It breaks even at about 3 bps a side in
   normal markets and 15-18 bps when liquidity is scarce. We assume 5-20 bps. **Costs, not ideas, are the binding constraint.**
2. Signals slow enough to be cheap (21-63 days) showed no spread beyond luck in these names.
3. Index-rebalance days can be spotted from trade size alone, and that day's move reverses 14.5 bps per sigma the next day (t -3.5, 51 dates).
4. Leveraged-ETF rebalancing pressure is visible against its placebo, but from the next open it is already mostly gone.

**Dead ends (don't repeat without a new reason):** single-asset equity timing; PCA/OU stat arb in the top 1,000; Hodge lead-lag; correlation-mode fades;
crowd-vs-institution split from trade size; entropy as a warning signal; vol-control flow; more month-end variants; hurdle reversal retunes.

**Open threads, best first**
1. **Leveraged-ETF close pressure, traded inside the day** (flows M3): position at 15:30 from the return so far times the leveraged-ETF stack, out at the
   close or the next open. Needs half-hour bars and an intraday tester.
2. **Execution as the edge** (network): can a passive order earn part of the spread on reversal trades? First measure our real slippage from the fund's own
   fills. The assumed costs stay as they are until measured evidence and Kai say otherwise.
3. **News** (info, section 8 of its notes): moves with new news vs stale news vs none. At most 12 trials; needs the headline files.
4. **Closing-print fade on index-block days** (info): only if half-hour bars show it pays more than 10.7 bps.
5. The residual-dispersion gauge as a timing input for books we already run. Never tested.

**Next step:** thread 1. The cloud lab fills in half-hour bars and then headlines a few hours a night (`originals.yml`, mode `extra`); a test
script finds them in `engine/.cache/research/halfhour/` and `news/`. If they are still missing, do thread 5.

