# combination: do six weak, different signals add up to one real edge?

**Sections 1-5 were written and pushed before any combined book was run** (22 Dec 2026, head of research). Kai approved the test.
Seen before writing: each signal's own dev results in `trials/`. Not seen: any combined result, any correlation between the sleeves
(except M1 with M6, trial 270), any result on ranks 1,001-2,000 for these sleeves, and any pre-2016 result for sleeve 2.

## 1. Mechanism
Each signal is paid by somebody else: funds trading back to target weights, index funds on rebalance days, impatient sellers when liquidity is scarce.
Their errors should be nearly independent, so risk shrinks faster than return: with n sleeves of Sharpe s and mean correlation rho the mix has
s*sqrt(n / (1 + (n-1) rho)). Trades that cancel between sleeves are not paid for. This is **not** a repeat of `learning.md`: there a machine chose weights among
31 price features; here the sleeves are finished rules, one per mechanism, and nothing is fitted.

## 2. The list, frozen
Rule for entry: positive net dev Sharpe, own placebo not violated, one version per mechanism, and the version that was *declared first*, not the best variant.

| # | Sleeve | Trial | Net dev Sharpe | Known weakness |
|---|---|---|---|---|
| 1 | Month-end stock reversal: form T-8..T-4, hold the last 3 sessions, top 500, 20% tails | 236 | 0.63 | two of its own predictions failed |
| 2 | Month-end rebalancing across nine policy ETFs, last 5 sessions | 261 | 0.33 | same calendar as 1 |
| 3 | Trade-count residual (eta), 10-day smoothing, top 300 | 284 | 0.52 | sign was the opposite of the theory |
| 4 | One-day reversal after index-block days, top 600, 10% tails | 317 | 0.38 | about 6.5 days a year |
| 5 | 5-day residual reversal, sized by residual dispersion | 354 | 0.32 | 2020 carries it |
| 6 | Learned blend: LightGBM, 31 features, five seeds, 21-day ageing | 371 | 0.57 | negative at 2x cost; starts 2018-07 |

**Left out, and staying out:** hurdle reversal (failed on 1,000 unseen stocks); last-hour bounce I4 (failed on 8 unseen ETFs) and I2, the same bounce under another
name; short-vol with a gate (0.88 rests on one day, 2018-02-02; one day later the same rule gives 0.21); the Kyle filter (contains 3 and 4); H6 (0.20, contains 5's inputs);
M4 (failed its placebo); everything with a negative net Sharpe. No signal is added or dropped after this point.

## 3. Weights, frozen
- All sleeves trade at the open of t+1. Sleeves 1 and 2 were tested at the close; here they hold the *same sessions*, entering at the open of the first one.
- Sleeve risk = standard deviation of its own gross daily returns (flat days included) over the previous 252 sessions, at least 126 since its first trade.
- Each sleeve gets the same risk. Total = 2% a year if they are uncorrelated, divided by sqrt(6) (so a missing sleeve is not replaced). Sharpe does not depend on this level.
- Sum the six books, let opposite trades net, scale a day down if gross exceeds 1. No band, no optimiser, no tilt to better sleeves.

## 4. Prediction
Mean net Sharpe of the six is 0.46. With correlation 0.05 the arithmetic gives about 1.0 net on 2016-2023. **That number is flattered**: these six are the survivors
of 393 logged trials on the same years. After a normal haircut of one half I expect a true Sharpe near 0.4-0.6 and an alpha t between 1.5 and 3, so failing
the alpha gate is the most likely outcome.

## 5. Decision rule, fixed now
- **Test A, development data, one run:** every gate in `lab.gates()`: net Sharpe > 1.0, > 0.3 at 2x cost, alpha t > 3, both halves >= 0.4, drawdown < 15%.
- **Test B, data these sleeves never touched, one run:** the five stock sleeves, identical code and weights, on ranks 1,001-2,000 (rank limits shifted by 1,000, 20 bps a side).
  Pass = gross t > 2 with both halves positive, **and** net Sharpe > 0.3. Next to it, sleeve 2 on the same nine ETFs in 2008-2015: gross Sharpe > 0.
- **A and B both pass:** freeze, look-ahead audit, independent rebuild, one exam sitting on 2024 onward. **Either fails:** the exam stays sealed.
- B is run even if A fails, because it tells which single leads are real.
- Reported, not decisive: leave-one-out, sleeve correlations, all 64 sign flips of the six sleeves (where does the true mix rank?), deflated Sharpe for all trials.
- No second version of this mix on 2016-2023, whatever comes out.

## 6. Results (trials 394-397): FAIL on both tests. The exam stays sealed
**Parity first.** The rebuilt sleeves reproduce the logged net Sharpes: 0.63, 0.33, 0.51 (logged 0.52), 0.38, 0.32. Sleeve 6 has the logged gross (1.23) but net 0.51
instead of 0.57, because its log row predates the tester that charges for drift.

**Test A (development data), fails four of five gates.**
| | net | gross | 2x cost | alpha t | halves | max DD |
|---|---|---|---|---|---|---|
| Six-sleeve mix | **0.09** | 1.32 | -1.13 | -0.5 | -0.39 / 0.65 | -9.9% |

Breakeven 7.6 bps a side. Mean correlation 0.05, as predicted. Netting saved only 8% of the cost. Bootstrap 5-95% of the net Sharpe: -0.55 to 0.75. Deflated Sharpe 0.00.
The true signs rank 2nd of 64 sign flips. Without sleeve 5: 0.58; without any other sleeve: 0.22 or less.

**Test B (unseen data): the effects are there, the money is not.** Every sleeve has a positive gross return on data it never touched.
| Sleeve, author's size | gross Sharpe (t) | gross halves | net | breakeven, against 20 bps charged |
|---|---|---|---|---|
| 1 Month-end stock reversal | 1.20 (3.3) | 0.74 / 1.53 | -0.42 | 14.7 bps |
| 4 Block-day reversal | 0.94 (2.5) | 1.02 / 0.95 | -0.59 | 12.4 |
| 3 Trade-count residual | 0.71 (1.9) | 0.38 / 0.95 | -1.04 | 8.1 |
| 5 Scarce-liquidity reversal | 0.54 (1.4) | 0.69 / 0.67 | -0.02 | 19.5 |
| 6 Learned blend | 0.38 (0.9) | 0.53 / 0.23 | -0.92 | 6.3 |
| **Mix of the five** | **0.95 (2.5)** | 0.86 / 1.10 | **-1.97** | 6.5 |
| 2 Policy ETFs, 2008-2015, 5 bps | 0.53 (1.5) | 0.61 / 0.48 | 0.23 | |

The gross half of B passes (t 2.52 > 2, both halves positive; sleeve 2 above zero). The net half fails (-1.97, needed 0.3).
Same calendar years as development, other stocks, so B is not independent of 2016-2023 market conditions.

**Why A came out below the prediction of about 1.0** (`work/combo/why.py`, single sleeves only)
1. *My sizing rule was bad for sleeve 5.* It is out of the market for long stretches, so its past volatility falls towards zero and the rule then bets too much just as it
   returns (2018). Net 0.32 at the author's size, -0.88 as sized here. A frozen mistake, not a bug: the code does what section 3 says.
2. *Sleeve 2 needs the close.* The same sessions entered at the open give gross 0.28 instead of 0.91. That fragility counts against it.
3. **Neither changes the verdict.** At the authors' sizes, all traded at the open, the six net Sharpes are 0.61, -0.31, 0.51, 0.38, 0.32, 0.51: mean 0.34. The formula in
   section 1 then gives at most about 0.75. The gate is 1.0, and these are the survivors' own flattered numbers.

**A bug of mine, fixed:** trial 396 used a calendar that starts in 2015, so 2008-2014 held nothing. Marked invalid; 397 is the same test with the calendar extended.

## 7. What it means
- Combining works on risk (correlation 0.05) and does nothing about cost. Six ideas that each lose most of their return to trading still do so together.
- The effects themselves are not just luck: six of six positive before costs on unseen data, two of them with t > 2.4. **Cost is the problem, now shown on fresh data.**
- The best single lead is month-end stock reversal: breakeven 15-16 bps in both universes, against an assumed 5-8 bps in the top 500 and 20 below rank 1,000.
- **Do not** re-mix these sleeves on 2016-2023 with another sizing rule. That would be choosing the answer.

## 8. Next step (a measurement, not another signal)
Our 5/8/12/20 bps are assumptions. Measure them: quoted half-spreads from historical quotes for a random sample of names and days per liquidity bucket, at the open, midday and
close, 2016-2023. Fix the sample before looking. Whatever comes out, up or down, goes to Kai: the assumed costs change only with their yes.
