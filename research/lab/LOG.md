# Research diary

Newest first. Each entry: the question, what was tried, what was learned, dead ends, the exact next step.

## 2026-12-24, late night: both waiting tests ran. Two noes
- **Leveraged funds at the close** (trials 405-408, run 51710264186): the late move does **not** go the way their forced trades push: slope -0.005 (t -1.7), predicted above 0 with t > 2.5. Overnight reversal t -1.5 (needed < -2);
  the leverage cut of March 2020 changed nothing (t 0.5). D1 failed, so no trading rule was run. **Thread 1 is closed.**
- **Rises against falls** (trials 409-410, run 51711029156): no asymmetry. Reversing share after falls at 3 days 2.3% (t 1.4), after rises at 21 days -1.1% (t 0.3, wrong side); both shrink to about nothing in the second half. The placebo behaved.
  **Closed**, no book was run.
- **What it adds:** the median stock-specific volatility is 1.32% a day, not the 1.7% assumed in the note, and costs average 10.3 bps, so a book that follows its target daily needs a 12.4% share. The upper end (two standard errors) of
  all four measured shares is about 3-6%. So plain price reversal in these stocks can't pay for itself in such a book, at either speed.
- **Access:** the scheduled task had no repository attached; waiting for `add_repo` could never help. These two runs were started from the main session.
- **Next step:** a new question that isn't price reversal. Section 2b's "neutral to volatility and max effect" idea now looks weak: the raw share is too small. Only take it up with a reason why the share should rise.

## 2026-12-24, night: what a reversal needs to pay its costs, and a test of rises against falls (no GitHub access again)
- **Missing tonight:** second night in a row in which this session could not start Actions or push. **0 trials, no result from here.**
- **Learned** (theory, simulation and trials already in the ledger; `notes/asym_reversal.md`, sections 2 and 2b):
  1. A reversal book that follows its target daily breaks even at 0.63 x transitory share x volatility, **whatever its speed**. Our residual reversal has a share near 3%; costs need 6% in the top 300. Slowing it alone doesn't help; a no-trade band does.
  2. **Shared risk hurts too, not only costs.** The always-on residual reversal (trial 353) is 2.5 to 3.6 times as volatile as independent names would make it: about 15-35 real bets from 160-200 names. Without that, its gross Sharpe of 0.72 would be
     nearer 2. Rough numbers. Its largest known loadings are the max effect and low volatility.
  3. Weights from an inverted correlation matrix don't fix that even on made-up data with planted shared risk (more turnover, lower gross Sharpe). Don't start there.
- **Question:** a 2026 paper says rises reverse much more slowly than falls. Is one side's share big enough to pay?
- **Ready:** `work/daily/20261224_asym_reversal.py`, at most 3 trials, pass marks fixed, checked on made-up data only. Forecast: probably no, and the known-factor gate would probably stop it even if the effect is real.
- **Next step:** (1) read the result of `20261223_letf_close.py`: another session with access says it started it tonight (run 51710264186; not seen from here). Don't start it twice.
  (2) Run `research/lab/remote.sh test research/lab/work/daily/20261224_asym_reversal.py`, once. It prints its own verdict (marks in section 4 of the note): A1 rises at 21 days t < -3 and falls at 3 days t > 2, each larger than the opposite side;
  A2 placebo gaps |t| < 2.5; A3 a side's share above the printed cost bar, t > 3, same sign in both halves. A1, A2 and at least one side of A3 must pass, or no book is run and the idea is closed. If a book runs, `gates()` decides.
  (3) Then decide whether a reversal signal made neutral to volatility and max effect deserves one pre-registered attempt (section 2b).

## 2026-12-23, night: leveraged funds at the close, planned but not tested (no GitHub access)
- **Missing tonight:** the session could read the repo but not start Actions, read the trial ledger or push. **0 trials, no result.**
- **Question** (thread 1, `notes/letf_close.md`): do leveraged funds push ETFs from 15:30 to the close, and does that revert overnight?
- **Found in our own code:** `work/flows/m3base.py` keeps nine funds at 3x after the issuer cut them to 2x on 2020-03-31, so its flow is 2-3 times too large there. Only the M3 trials used it; their "costs win" verdict isn't reopened.
- **New idea:** that cut is a natural experiment. Forced demand halves or more in GDX, GDXJ, XLE, XOP and EWZ and not elsewhere, so the late-day slope must fall there.
- **Ready:** `work/daily/20261223_letf_close.py`, with pass marks fixed in advance; it stops by itself if the main effect fails. Checked on made-up data only. Forecast: a small effect that costs probably eat.
- **Next step:** `research/lab/remote.sh test research/lab/work/daily/20261223_letf_close.py`. If it says the half-hour bars are missing, run `mode=extra` first, or do thread 5. Don't change the pass marks after seeing the result.

## 2026-12-22, night: measured trading costs are in, and the six-signal mix is closed
- **Costs** (`notes/costs.md`, about 8,500 quote samples): a side, stocks 6.5 bps in the top 300, 9.5 to rank 600, 13.5 to 1,000, 21.5 beyond (were 5 / 8 / 12 / 20); eleven big ETFs 2 (was 5).
  `lab.py` now charges these. Trials 1-402 used the old numbers, so compare old and new net Sharpes with care.
- **The mix, rerun once with them** (trials 403-404, identical weights): net 0.01 on the top 1,000, -2.18 on ranks 1,001-2,000. Failed again. **Dead end, closed for good.**
- **What this opens:** the big ETFs are much cheaper than we assumed, and stock spreads at midday and the close are a third to a half of those at 09:45. A signal designed for either is a new idea, not a re-run.

## 2026-12-22, evening: "high/low-of-day reversal zones" from slides Kai sent. No.
- **Claim:** option surfaces (Dupire, SABR), Kyle's lambda, Hawkes, GARCH and optimal transport mark the zone where the day's high or low will form ("92.4% probability").
- **Rule** (`work/zones/zones.py`, fixed before the first run): fade the first touch of open +- k sigma (GARCH forecast), stop 0.5 sigma, out at the close. 15-minute bars, 2018-2023.
- **Net Sharpe at 1 bp, QQQ / SPY / IWM:** 2 sigma 0.57 / 0.45 / -0.22 (118-145 trades, best gross t 1.6); 1 sigma -0.99 / -1.51 / -0.56 (676-840 trades);
  1 sigma with a volume and price-impact "exhaustion" filter -0.51 / -0.52 / 0.10 (about 43 trades). At 5 bps the best is 0.23.
- **The zone doesn't hold the extreme:** after a touch, the day's high or low stayed within 0.25 sigma beyond the zone 20-29% of the time (1 and 2 sigma), about what coin-flip bars give (24-30%).
- **Not tested:** the option-surface parts (no option history before 2024). They fit today's option prices, which carry no view on where the day's high will be. Trials 400-402.
- **Verdict:** dropped. Don't tune k, the stop or the filter.

## 2026-12-22, afternoon: a volume-profile breakout rule from a video Kai sent. No.
- **Rule** (`work/video/profile.py`, settings read off the screen, fixed before the first run): levels at the thin spots of a volume-by-price histogram; trade breakouts of them, stop 3 ATR,
  target 6 ATR. The video shows one year of 5-minute Nasdaq futures; this is 15-minute QQQ, SPY and IWM, 2018-2023.
- **Result** (trials 398-399, net Sharpe at 1 bp / 5 bps a side): troughs + breakouts QQQ 0.57 / 0.11, SPY 0.38 / -0.23, IWM 0.01 / -0.43. Peaks and rejections added: 0.74 / -0.06, 0.02 / -1.02,
  0.07 / -0.64. On QQQ it beats 95-98% of random entries with the same exits, on SPY and IWM 64-85%.
- **Verdict:** below the 1.0 gate even at 1 bp, and it doesn't carry over from QQQ to SPY or IWM. The video's own numbers (478 trades, 37.2% winners, profit factor 1.18) give t about 1.7 before
  counting a dozen tuned parameters. Dropped; don't tune it.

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
1. (**closed 25 Dec 2026, failed**) **Leveraged-ETF close pressure, traded inside the day** (flows M3): position at 15:30 from the return so far times the leveraged-ETF stack, out at the
   close or the next open. Needs half-hour bars and an intraday tester.
2. **Execution as the edge** (network): can a passive order earn part of the spread on reversal trades? First measure our real slippage from the fund's own
   fills. The assumed costs stay as they are until measured evidence and Kai say otherwise.
3. **News** (info, section 8 of its notes): moves with new news vs stale news vs none. At most 12 trials; needs the headline files.
4. **Closing-print fade on index-block days** (info): only if half-hour bars show it pays more than 10.7 bps.
5. The residual-dispersion gauge as a timing input for books we already run. Never tested.

**Next step:** thread 1. The cloud lab fills in half-hour bars and then headlines a few hours a night (`originals.yml`, mode `extra`); a test
script finds them in `engine/.cache/research/halfhour/` and `news/`. If they are still missing, do thread 5.

