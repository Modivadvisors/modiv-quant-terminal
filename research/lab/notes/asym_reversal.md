# asym_reversal: what a reversal needs to pay its costs

**Written on 24 Dec 2026, before any run on market data.** That session had no access to GitHub Actions. The code was checked on made-up data only, so there are 0 trials.

## 1. The idea and where it comes from
Baldi-Lanfranchi, Collin-Dufresne and Daniel, "Asymmetric Reversals" (2026, https://www.nber.org/papers/w35840), report that the stock-specific part of a move
reverses, and that **rises reverse much more slowly than falls**. I read only search extracts of the abstract: no half-lives, Sharpe ratios or costs were visible.
- **Who pays:** after a rise, buyers who want the stock now. Correcting them means shorting, which is costly and risky, so it takes weeks. After a fall, sellers who need cash now; anyone can buy, so it takes days.
- **Not independent evidence:** the paper is from 2026 and its sample may include our development years, and even the exam years. A pass here would partly repeat it.

## 2. New here: the breakeven law
A shock e has a transitory share pi that decays at rate k a day; the rest is permanent. Residual volatility is s. A book linear in the pending reversal earns, per dollar held,

    gross a day = k pi s sqrt(pi_c/2) / sqrt(1-(1-k)^2),    turnover a day ~ sqrt(2k),    pi_c = 3.14159...

so for slow decay **breakeven cost a side = 0.63 x pi x s. The speed k cancels.** Slow reversals trade less, but earn less in the same proportion. So slowing the
signal alone doesn't help **a book that follows its target every day**. A no-trade band changes this: see section 2b.

Check by simulation (s = 1.7%; the law gives 3.2 and 10.7 bps, a little more at the shortest half-lives):

| Half-life, days | 1 | 3 | 10 | 21 | 63 |
|---|---|---|---|---|---|
| breakeven, share 3% | 3.7 | 3.6 | 3.2 | 3.1 | 3.1 |
| breakeven, share 10% | 12.4 | 11.0 | 11.5 | 10.8 | 8.2 (short sample, noisy) |

**Read against our own results** (rough: assumes s = 1.7%, and those books were not exactly linear): the always-on residual reversal broke even at 3.3 bps, so its share is about 3%. Costs of 6.5 / 9.5 / 13.5 bps by rank
need about 6% / 9% / 13% in such a book.

## 2b. Two corrections, made the same night
**A band matters a lot.** Simulated with 1,000 independent stocks, s = 1.7%, 6.5 bps a side, best of six band widths (so slightly flattered). Net Sharpe:

| Half-life, days | share 3% | 6% | 10% | 15% |
|---|---|---|---|---|
| 3 | 1.8 | 5.6 | 11.6 | 19.4 |
| 21 | 1.0 | 2.8 | 5.3 | 8.3 |

In that ideal world even a 3% share pays, and faster is better. My first draft said that smoothing can't rescue a reversal; with a band that is wrong.

**So why did our real books fail? Partly because their risk is shared.** From trial 353 in the ledger (residual reversal, always on, nothing rerun): yearly volatility 6.9% at gross 1. The book holds the 10% tails, about 160-200 names.
If those were independent, volatility would be about 1.9% (at 1.7% a day per name) to 2.8% (at 2.5% a day, since the tails may hold wilder names). So it is **2.5 to 3.6 times too volatile and behaves like about 15 to 35 bets**.
Its gross Sharpe is 0.72; with independent risk the same profit would give about 1.8 to 2.6. (A first draft compared it with 1,000 names. That overstated the gap.)
- With about 25 bets the table above shrinks by 0.16: a net Sharpe of 1 then needs a share of about 7% at 3 days, or 12% at 21 days.
- The lab's known factors explain 62% of its variance, with the largest loadings on the max effect (0.52) and low volatility (-0.32). So much of the shared risk has a name.
- **"Costs, not ideas, are the binding constraint" (diary, 22 Dec) is therefore not the whole story.** Shared risk matters too.

**Tried on made-up data and dropped: a minimum-risk book.** Same signal, weights from the inverse of a shrunk 252-day correlation matrix. In two made-up worlds with 40 hidden baskets it was worse than plain equal-risk weights: gross Sharpe 2.36 against
2.86 and 2.04 against 2.41, with about 50% more turnover. A matrix with wrong names did about as well. So it was not made into a real test. The planted shared risk was milder than the real one, so this is a reason not to start there, not a proof.

**Left open, not designed:** make the signal neutral to the two named exposures (volatility and max effect) before forming the tails. It must come with a prediction and a kill rule, and it gets one attempt, because it is close to the closed reversal work.

## 3. Predictions, and what would kill the story
Day by day, regress the next open-to-open return on four pending reversals (rises and falls, half-lives 3 and 21 days, fixed in advance) and on volatility. States are scaled so that a slope **is** a transitory share.
- Rises: negative slope at 21 days, bigger than falls at 21 days. Falls: positive slope at 3 days, bigger than rises at 3 days.
- Volatility is in the regression because rises plus falls is close to volatility: without it, "low-volatility stocks do better" could pass for asymmetry.
- Placebo: each stock keeps the size of its moves but takes its directions from another stock. Rises and falls must then look the same. (The slopes themselves need not be zero: about half of any true effect leaks in. My first version
  demanded zero; made-up data showed that was wrong, and it was corrected before any real run.)

**My forecast: probably no.** The pooled share is about 3%. For one side to reach the bar, nearly all the reversal would have to sit in that side.

## 4. Fixed design (`work/daily/20261224_asym_reversal.py`)
Top 1,000 stocks, 2016-2023, residuals from 15 statistical factors (the setting `network` used). At most 3 trials.

| Step | Pass if |
|---|---|
| A1 asymmetry | rises at 21 days t < -3, falls at 3 days t > 2, and each larger than the opposite side at the same speed |
| A2 placebo | with borrowed directions, falls minus rises has abs(t) < 2.5 at both speeds |
| A3 pays | a side's share is above cost / (0.63 x median volatility), t > 3, same sign in both halves |

If A1, A2 or both sides of A3 fail, no book is run and the idea is closed. Otherwise **one** book: the sides that passed, 10% tails, 30% long and 30% short, then the usual `gates()`. No other half-lives, tails or factor counts.

## 5. Check on made-up data
- Planted shares of 0.15 and 0.15: found 0.20 and 0.15. Planted 0.08 and 0.08 with 700 stocks and 1,700 days: found 0.12 (t 4.9) and 0.08 (t 10.8).
- Look-ahead: cutting the future off changes no past state; the target is exactly next open to the open after.
- Twenty noise worlds: A1 and A3 never passed. The t values are somewhat too wide (typical size 1.1-1.2 instead of 1), which is why the marks are 3 rather than 2 where it matters. A2 failed in 2 of 20 by chance.
- **Warning:** even the world with 0.15 on both sides (net Sharpe 4.3) failed the "alpha t > 3 against known factors" gate, because the lab's 1-week and 1-month reversal factors already contain most of it, before costs. So a finalist from this
  idea is unlikely even if the effect is real. The gate stays as it is. What the run mainly gives is a measured transitory share for each side, which tells later work whether any reversal idea in these stocks can pay.

## 6. Result (trials 409-410, 25 Dec 2026): closed
Median residual volatility 0.0132, mean cost 10.3 bps, so the bar is a share of 0.124. Shares with the sign that means reversal:

| Side | 3 days | 21 days |
|---|---|---|
| rises | 0.012 (t 0.7) | -0.011 (t -0.3) |
| falls | 0.023 (t 1.4) | -0.084 (t -1.4) |

A1 fail, A2 pass, A3 fail on both sides: no book was run. None of the four is distinguishable from zero, and even two standard errors up they stay near half the bar or below. The table in section 2b used s = 1.7%; at 1.32% it is too kind.
