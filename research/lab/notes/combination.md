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
